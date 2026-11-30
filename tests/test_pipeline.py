"""Mocked contracts runnable with pytest or the standard library."""

import asyncio
import io
import json
import socket
import unittest
import zipfile
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, Mock, patch

from jobradar.adapters import PUBLIC_ADAPTER, STRUCTURED_ADAPTER, board, canonical_url
from jobradar.config import load_settings
from jobradar.discovery import company_candidate, directory, employer_name, remote_feed
from jobradar.http import BudgetExceeded, HTTP, Response, SourceError, _transport, parse_robots, public_url
from jobradar.matching import enrich, exclusions, experience, priority, remote_eligibility, score
from jobradar.models import Company, Job, JobStatus, RemoteEligibility, WorkMode
from jobradar.pipeline import Opportunities, Registry, company_row, execute, identity_keys, job_row
from jobradar.sheets import COMPANIES, CONFIG, HEADERS, JOBS, LOGS, QUEUE, STATE, Sheets, cell
from jobradar.telegram import TelegramError, drain, message_for, send

NOW = datetime(2026, 1, 1, tzinfo=UTC)
SETTINGS = load_settings()
COMPANY = Company(company_id="employer", name="Example", official_website="https://example.com",
                  discovery_source="test", discovery_confidence=.9, company_type="product")
CAREER_LINKS = {
    "greenhouse": "https://job-boards.greenhouse.io/test",
    "lever": "https://jobs.lever.co/test",
    "ashby": "https://jobs.ashbyhq.com/test",
    "smartrecruiters": "https://careers.smartrecruiters.com/test",
    "workable": "https://apply.workable.com/test",
    "recruitee": "https://test.recruitee.com/",
}


def opportunity(**overrides):
    return Job(**({
        "job_id": "job", "company_id": COMPANY.company_id, "company_name": COMPANY.name,
        "title": "Backend Engineer", "description": "3 to 5 years of experience. Java and PostgreSQL.",
        "source_url": "https://example.com/careers/1", "official_apply_url": "https://example.com/careers/1",
        "first_detected_at": NOW, "last_verified_at": NOW, "location": "Bangalore",
        "status": JobStatus.OPEN, "ats_platform": "greenhouse",
    } | overrides))


class MemorySheets(Sheets):
    """Apply Sheets requests in memory and preserve worksheet row positions."""

    def __init__(self):
        self.ids = {name: i for i, name in enumerate(HEADERS)}
        self.columns = HEADERS
        self.rows = {name: [] for name in HEADERS}
        self.batches = []

    def load(self):
        return None

    def refresh_queue(self):
        return None

    def batch(self, requests):
        if not requests:
            return
        self.batches.append(requests)
        names = {i: name for name, i in self.ids.items()}
        for request in requests:
            if "deleteDimension" in request:
                continue
            kind, options = next(iter(request.items()))
            start = options.get("start", {})
            name = names[options.get("sheetId", start.get("sheetId"))]
            if kind == "appendCells":
                for row in options["rows"]:
                    self.rows[name].append((len(self.rows[name]) + 1, self.values(name, row)))
            else:
                index = start["rowIndex"]
                self.rows[name][index - 1][1].update(self.values(name, options["rows"][0], start["columnIndex"]))

    def values(self, name, row, start=0):
        return {
            col: next(iter(item.get("userEnteredValue", {}).values()), "")
            for col, item in zip(self.columns[name][start:], row["values"])
        }


class MockHTTP:
    def __init__(self, data):
        self.data = data
        self.urls = []

    async def json(self, url):
        self.urls.append(url)
        result = self.data(url) if callable(self.data) else self.data
        if isinstance(result, Exception):
            raise result
        return result

    async def get(self, url):
        self.urls.append(url)
        result = self.data(url) if callable(self.data) else self.data
        if isinstance(result, Exception):
            raise result
        return Response(200, {}, result.encode() if isinstance(result, str) else result, url)


class MatchingTests(unittest.TestCase):
    def test_experience_ranges(self):
        self.assertEqual(experience("3–5 years of professional experience"), (3, 5))
        self.assertEqual(experience("At least 4+ years of development experience"), (4, None))
        self.assertEqual(experience("Up to 5 years of experience"), (None, 5))
        self.assertEqual(experience("Company founded 25 years ago"), (None, None))

    def test_locations_and_eligibility(self):
        self.assertEqual(remote_eligibility("APAC", "Candidates based in India"), RemoteEligibility.APAC_INDIA)
        self.assertEqual(remote_eligibility("Worldwide", ""), RemoteEligibility.WORLDWIDE)
        self.assertEqual(remote_eligibility("APAC", ""), RemoteEligibility.UNKNOWN)
        self.assertEqual(remote_eligibility("Remote US", ""), RemoteEligibility.RESTRICTED)
        self.assertEqual(remote_eligibility("Worldwide excluding India", ""), RemoteEligibility.RESTRICTED)
        self.assertEqual(remote_eligibility("", "", ["IN", "US"]), RemoteEligibility.INDIA)
        self.assertEqual(remote_eligibility("", "", ["DE", "US"]), RemoteEligibility.RESTRICTED)

    def test_eligibility_is_independent_of_scoring(self):
        for title in ("Senior Software Engineer", "SDE-2", "Member of Technical Staff", "Platform Engineer"):
            with self.subTest(title=title):
                self.assertEqual(exclusions(enrich(opportunity(title=title)), COMPANY, SETTINGS.profile), [])
        for title in ("Staff Software Engineer", "Frontend Software Engineer", "Backend Intern", "Sales Director"):
            with self.subTest(title=title):
                self.assertTrue(exclusions(enrich(opportunity(title=title)), COMPANY, SETTINGS.profile))
        self.assertEqual(exclusions(enrich(opportunity(description="", location="Remote APAC")), COMPANY, SETTINGS.profile), [])
        self.assertTrue(exclusions(enrich(opportunity(description="Requires 8 years of professional experience")), COMPANY, SETTINGS.profile))

    def test_scoring_repetition_and_preferred_weights(self):
        first = opportunity(description="Required\nJava, Spring Boot and Postgres")
        repeated = replace(first, description=first.description + "\nJava Java Postgres")
        preferred = replace(first, description=first.description.replace("Required", "Preferred"))
        self.assertEqual(score(first, COMPANY, SETTINGS), score(repeated, COMPANY, SETTINGS))
        self.assertGreater(score(first, COMPANY, SETTINGS).score, score(preferred, COMPANY, SETTINGS).score)
        self.assertIn("PostgreSQL", score(first, COMPANY, SETTINGS).matched)
        kafka = score(replace(first, description="Kafka"), COMPANY, SETTINGS)
        self.assertNotIn("Kafka", kafka.matched)
        self.assertIn("adjacent knowledge: Kafka", kafka.explanation)
        self.assertEqual([priority(n) for n in (0, 79, 80, 89, 90, 100)],
                         ["Listed", "Listed", "Priority", "Priority", "High Priority", "High Priority"])

    def test_unknowns_and_posted_date(self):
        job = opportunity(description="", location="Remote APAC")
        row = job_row(enrich(job), score(enrich(job), COMPANY, SETTINGS), NOW)
        self.assertEqual(row["Job Posted Date"], "Unknown")
        self.assertIn("verify India eligibility", row["Match Explanation"])
        self.assertEqual(row["Application Status"], "Not Applied")


class AdapterTests(unittest.IsolatedAsyncioTestCase):
    def company(self, provider):
        career = CAREER_LINKS[provider]
        return replace(COMPANY, career_page=career, ats_platform=provider, ats_endpoint=board(career)[1])

    async def test_greenhouse_update_does_not_become_publication(self):
        jobs = await PUBLIC_ADAPTER.fetch(self.company("greenhouse"), MockHTTP({"jobs": [{
            "id": 17, "title": "Backend Engineer", "absolute_url": "https://job-boards.greenhouse.io/test/jobs/17",
            "location": {"name": "Pune"}, "updated_at": "2025-01-01T00:00:00Z",
            "content": "<p>Java</p>",
        }], "meta": {"total": 1}}), NOW)
        self.assertEqual(jobs[0].description, "Java")
        self.assertIsNone(jobs[0].posted_date)
        self.assertEqual(jobs[0].source_updated_at.year, 2025)

    async def test_lever_pagination_preserves_work_mode(self):
        def page(url):
            return [{"id": str(index), "text": "Software Engineer", "workplaceType": "remote",
                     "categories": {"location": "India"}} for index in range(100)] if "skip=0" in url else []
        http = MockHTTP(page)
        jobs = await PUBLIC_ADAPTER.fetch(self.company("lever"), http, NOW)
        self.assertEqual(len(jobs), 100)
        self.assertIn("skip=100", http.urls[1])
        self.assertEqual(jobs[0].work_mode, WorkMode.REMOTE)

    async def test_ashby_filters_unlisted_jobs(self):
        rows = {"jobs": [{"title": "Backend Engineer", "jobUrl": "https://jobs.ashbyhq.com/test/23",
                          "isListed": True, "workplaceType": "Hybrid"},
                         {"title": "Backend Engineer", "id": "24", "isListed": False}]}
        jobs = await PUBLIC_ADAPTER.fetch(self.company("ashby"), MockHTTP(rows), NOW)
        self.assertEqual([job.work_mode for job in jobs], [WorkMode.HYBRID])

    async def test_smartrecruiters_reads_detail(self):
        def response(url):
            if "/postings/17" in url:
                return {"jobAd": {"sections": {"qualifications": {"text": "Java"}}},
                        "location": {"city": "Pune", "country": "in"}}
            return {"content": [{"id": "17", "name": "Backend Engineer"}], "totalFound": 1}
        jobs = await PUBLIC_ADAPTER.fetch(self.company("smartrecruiters"), MockHTTP(response), NOW)
        self.assertEqual(jobs[0].description, "Java")
        self.assertEqual(jobs[0].location, "Pune, India")

    async def test_workable_and_recruitee(self):
        fixtures = {
            "workable": {"jobs": [{"shortcode": "123", "title": "Backend Engineer",
                                   "location": {"location_str": "Pune", "workplace_type": "on_site"}}]},
            "recruitee": {"offers": [{"id": 123, "title": "Backend Engineer", "city": "Pune"}]},
        }
        for provider, payload in fixtures.items():
            with self.subTest(provider=provider):
                jobs = await PUBLIC_ADAPTER.fetch(self.company(provider), MockHTTP(payload), NOW)
                self.assertEqual(jobs[0].location, "Pune")

    async def test_teamtailor_rss_and_employer_details(self):
        career = "https://test.teamtailor.com"
        company = replace(COMPANY, career_page=career, ats_platform="teamtailor", ats_endpoint=board(career)[1])
        job_url = career + "/jobs/12"
        payload = {
            company.ats_endpoint: f"<rss><channel><item><guid>12</guid><title>Backend Engineer</title><link>{job_url}</link></item></channel></rss>",
            job_url: '<script type="application/ld+json">{"@type":"JobPosting","datePosted":"2025-04-01","description":"Java"}</script>',
        }
        [job] = await PUBLIC_ADAPTER.fetch(company, MockHTTP(payload.get), NOW)
        self.assertEqual(job.posted_date.isoformat(), "2025-04-01")
        self.assertEqual(job.official_apply_url, job_url)
        payload[company.ats_endpoint] = '<!DOCTYPE rss [<!ENTITY secret "blocked">]><rss/>'
        with self.assertRaises(SourceError):
            await PUBLIC_ADAPTER.fetch(company, MockHTTP(payload.get), NOW)

    async def test_sitemap_discovers_same_host_job_details(self):
        career = "https://example.com/careers"
        sitemap = "https://example.com/sitemap.xml"
        job_url = career + "/12"
        payload = {
            career: "<html></html>",
            sitemap: f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>{job_url}</loc></url></urlset>',
            job_url: '<script type="application/ld+json">{"@type":"JobPosting","title":"Backend Engineer","description":"Java"}</script>',
        }
        http = MockHTTP(payload.get)
        http.robots = {"example.com": f"Sitemap: {sitemap}"}
        [job] = await STRUCTURED_ADAPTER.fetch(replace(COMPANY, career_page=career), http, NOW)
        self.assertEqual(job.official_apply_url, job_url)

    async def test_schema_failure_does_not_return_empty_inventory(self):
        with self.assertRaises(SourceError):
            await PUBLIC_ADAPTER.fetch(self.company("greenhouse"), MockHTTP({"jobs": [None]}), NOW)
        with self.assertRaises(SourceError):
            await PUBLIC_ADAPTER.fetch(self.company("greenhouse"), MockHTTP({"jobs": [{"id": "missing-title"}]}), NOW)

    async def test_jsonld_uses_employer_date(self):
        company = replace(COMPANY, career_page="https://example.com/careers", ats_platform="jsonld")
        html = '<script type="application/ld+json">' + json.dumps({
            "@type": "JobPosting", "title": "Backend Engineer", "datePosted": "2025-02-01",
            "identifier": {"value": "REQ1"}, "description": "<p>3+ years of Java experience</p>",
            "applicantLocationRequirements": {"name": "India"}, "jobLocationType": "TELECOMMUTE",
        }) + "</script>"
        jobs = await STRUCTURED_ADAPTER.fetch(company, MockHTTP(html), NOW)
        self.assertEqual(jobs[0].posted_date.isoformat(), "2025-02-01")
        self.assertEqual(jobs[0].location, "India")

    async def test_discovery_reads_open_directory(self):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            archive.writestr("repo/src/companies/test.md",
                             '---\ntitle: "Example Labs"\nwebsite: https://www.example.com/\ncareers_url: https://jobs.lever.co/test\n---\nA SaaS company.')
        [company] = await directory(MockHTTP(buffer.getvalue()), NOW)
        self.assertEqual(company.name, "Example Labs")
        self.assertEqual(company.company_type, "saas")
        self.assertEqual(board(company.career_page)[0], "lever")

    async def test_remotive_resolves_only_matching_approved_ats_detail(self):
        company = self.company("greenhouse")
        link = CAREER_LINKS["greenhouse"] + "/jobs/55"
        row = {"id": 1, "title": "Backend Engineer", "company_name": "Example",
               "url": "https://remotive.com/jobs/1", "description": f'<a href="{link}">Apply</a>'}
        [job] = await remote_feed("Remotive", MockHTTP({"jobs": [row]}), NOW, lambda *_: company)
        self.assertEqual(job.official_apply_url, link)
        self.assertEqual(job.source_url, row["url"])

    async def test_remote_sources_keep_attribution_and_unknown_employer_date(self):
        fixtures = {
            "Remotive": {"id": 1, "title": "Backend Engineer", "company_name": "Example",
                         "url": "https://remotive.com/jobs/1", "candidate_required_location": "India",
                         "publication_date": "2025-01-01"},
            "Himalayas": {"guid": "1", "title": "Backend Engineer", "companyName": "Example",
                          "applicationLink": "https://example.com/careers/1",
                          "locationRestrictions": [{"alpha2": "IN", "name": "India"}], "pubDate": 1234567890000},
        }
        for provider, row in fixtures.items():
            with self.subTest(provider=provider):
                [job] = await remote_feed(provider, MockHTTP({"jobs": [row]}), NOW, lambda *_: COMPANY)
                self.assertEqual(job.remote_eligibility, RemoteEligibility.INDIA)
                self.assertIsNone(job.posted_date)
                self.assertEqual(job.ats_platform, provider)
                if provider == "Remotive":
                    self.assertIsNone(job.official_apply_url)


class HTTPTests(unittest.IsolatedAsyncioTestCase):
    def test_url_and_robots_security(self):
        for url in ("http://example.com", "https://localhost", "https://user@example.com/",
                    "https://example.com:444", "https://example.com\\@elsewhere.com"):
            with self.subTest(url=url):
                with self.assertRaises(SourceError):
                    public_url(url)
        block = "User-agent: *\nDisallow: /private*\nAllow: /private/posts$\nCrawl-delay: 2"
        self.assertEqual(parse_robots(block, "/private/posts"), (True, 2))
        self.assertEqual(parse_robots(block, "/private/posts/1"), (False, 2))

    def test_private_dns_is_rejected_before_connect(self):
        with patch("socket.getaddrinfo", return_value=[(0, 0, 0, "", ("169.254.169.254", 443))]), \
                patch("socket.create_connection") as connect:
            with self.assertRaises(SourceError):
                _transport("https://example.com", 1, {})
            connect.assert_not_called()

    def test_transport_timeout_is_redacted(self):
        with patch("socket.getaddrinfo", side_effect=socket.timeout("private-sentinel")):
            with self.assertRaisesRegex(SourceError, "timed out") as error:
                _transport("https://example.com", 1, {})
            self.assertNotIn("private-sentinel", str(error.exception))

    async def test_rate_limiting_and_conditional_requests(self):
        calls = []
        now = 0

        async def advance(seconds):
            nonlocal now
            now += seconds

        def transport(url, timeout, headers):
            calls.append((url, now, headers.copy()))
            if url.endswith("robots.txt"):
                return Response(200, {}, b"User-agent: *\nCrawl-delay: 3", url)
            if headers:
                return Response(304, {}, b"", url)
            return Response(200, {"etag": "123"}, b'{"jobs": [1]}', url)

        delay = AsyncMock(side_effect=advance)
        http = HTTP(2, 2, 2, transport, budget=5, clock=lambda: now, sleep=delay)
        endpoint = "https://example.com/data"
        self.assertEqual(await http.json(endpoint), {"jobs": [1]})
        self.assertEqual(await http.json(endpoint), {"jobs": [1]})
        self.assertEqual([call.args for call in delay.await_args_list], [(3,), (3,)])
        self.assertEqual(calls, [
            ("https://example.com/robots.txt", 0, {}),
            (endpoint, 3, {}),
            (endpoint, 6, {"If-None-Match": "123"}),
        ])

        other = "https://other.example/data"
        self.assertEqual(await http.json(other), {"jobs": [1]})
        self.assertEqual(calls[3:], [
            ("https://other.example/robots.txt", 6, {}),
            (other, 9, {}),
        ])
        with self.assertRaises(BudgetExceeded):
            await http.json(endpoint)
        self.assertEqual(len(calls), 5)
        self.assertEqual(delay.await_count, 3)

    async def test_timeout_retry_and_malformed_json(self):
        transport = Mock(side_effect=[Response(404, {}, b"", ""), SourceError("Timed out"),
                                      Response(200, {}, b"<bad>", "https://example.com/")])
        now = 0

        async def advance(seconds):
            nonlocal now
            now += seconds

        http = HTTP(1, 2, 0, transport, clock=lambda: now, sleep=advance)
        with self.assertRaisesRegex(SourceError, "malformed JSON"):
            await http.json("https://example.com/")
        self.assertEqual(transport.call_count, 3)

    async def test_redirect_revalidates_destination(self):
        attempts = []
        def transport(url, *_):
            attempts.append(url)
            return Response(404 if url.endswith("robots.txt") else 302,
                            {"location": "http://127.0.0.1/"}, b"", url)
        with self.assertRaises(SourceError):
            await HTTP(1, 1, 0, transport).get("https://example.com/jobs")
        self.assertEqual(len(attempts), 2)


class PersistenceTests(unittest.TestCase):
    def test_registry_domain_and_feed_name(self):
        self.assertEqual(employer_name("Example, Inc."), "example")
        registry = Registry([])
        first = registry.register(company_candidate("Example Inc", "https://www.example.com", "test", NOW))
        self.assertEqual(first, registry.register(company_candidate("Example", "https://example.com/jobs", "test", NOW)))
        self.assertEqual(first, registry.register(company_candidate("Example", "", "feed", NOW)))
        self.assertNotEqual(first, registry.register(company_candidate("Example", "https://other.example.com", "test", NOW)))

    def test_formula_protection_and_manual_columns(self):
        self.assertEqual(cell("=IMPORTXML()"), {"userEnteredValue": {"stringValue": "=IMPORTXML()"}})
        store = MemorySheets()
        request = list(store.update(JOBS, 5, {"Job Title": "Backend", "Notes": "override", "Applied Date": "x"}))
        self.assertEqual(len(request), 1)
        self.assertEqual(request[0]["updateCells"]["start"]["columnIndex"], 2)

    def test_atomic_batch_and_repeated_run_preserve_application_history(self):
        store = MemorySheets()
        first = Opportunities(store)
        job = opportunity()
        first.observe(job, COMPANY, SETTINGS, NOW)
        first.persist(SETTINGS, "sheet", 1, NOW)
        self.assertEqual([request["appendCells"]["sheetId"] for request in store.batches[0]],
                         [store.ids[JOBS], store.ids[STATE], store.ids[QUEUE]])
        store.rows[JOBS][0][1].update({"Application Status": "Applied", "Notes": "private"})
        second = Opportunities(store)
        self.assertTrue(second.observe(job, COMPANY, SETTINGS, NOW)[2])
        second.persist(SETTINGS, "sheet", 0, NOW)
        self.assertEqual(len(store.rows[JOBS]), 1)
        self.assertEqual(len(store.rows[QUEUE]), 1)
        self.assertEqual(store.rows[JOBS][0][1]["Application Status"], "Applied")
        self.assertEqual(store.rows[JOBS][0][1]["Notes"], "private")

    def test_cross_source_dedup_and_tracking_parameters(self):
        self.assertEqual(canonical_url("https://example.com/a?utm_source=x&job=1"), "https://example.com/a?job=1")
        store = MemorySheets()
        items = Opportunities(store)
        official = opportunity()
        feed = replace(official, job_id="feed-item", ats_platform="Himalayas",
                       official_apply_url=official.official_apply_url + "?utm_source=himalayas")
        items.observe(feed, COMPANY, SETTINGS, NOW)
        items.observe(official, COMPANY, SETTINGS, NOW)
        self.assertEqual(len(items.new), 1)
        self.assertEqual(items.new["feed-item"]["ATS Platform"], "greenhouse")
        self.assertNotIn("url:https://himalayas.app/jobs", identity_keys(replace(feed, source_url="https://himalayas.app/jobs")))

    def test_failure_does_not_close_successive_missing_scans_do(self):
        store = MemorySheets()
        items = Opportunities(store)
        items.observe(opportunity(), COMPANY, SETTINGS, NOW)
        items.persist(SETTINGS, "sheet", 0, NOW)
        for verified, expected in ((set(), "open"), ({"employer"}, "unknown"), ({"employer"}, "closed")):
            items = Opportunities(store)
            items.lifecycle(verified, set(), 2, NOW)
            items.persist(SETTINGS, "sheet", 0, NOW)
            self.assertEqual(store.rows[JOBS][0][1]["Job Status"], expected)
        reopened = Opportunities(store)
        reopened.observe(opportunity(), COMPANY, SETTINGS, NOW)
        reopened.persist(SETTINGS, "sheet", 0, NOW)
        self.assertEqual(store.rows[JOBS][0][1]["Job Status"], "open")
        self.assertEqual(len(store.rows[JOBS]), 1)

    def test_queue_recovers_failed_and_interrupted_attempts(self):
        store = MemorySheets()
        items = Opportunities(store)
        items.observe(opportunity(), COMPANY, SETTINGS, NOW)
        items.persist(SETTINGS, "sheet", 0, NOW)
        sender = Mock(side_effect=TelegramError("network"))
        self.assertEqual(drain(store, sender, NOW), (0, 1))
        self.assertEqual(drain(store, sender, NOW + timedelta(seconds=10)), (0, 0))
        # Simulate termination after the queue marked an attempt as Sending.
        store.rows[QUEUE][0][1]["Status"] = "Sending"
        sender = Mock(return_value="7")
        self.assertEqual(drain(store, sender, NOW + timedelta(minutes=5)), (1, 0))
        self.assertEqual(store.rows[QUEUE][0][1]["Telegram Message ID"], "7")
        self.assertEqual(len(store.rows[JOBS]), 1)

    def test_summary_and_telegram_redaction(self):
        rows = [{"Priority": label, "Location": city, "Work Mode": mode} for label, city, mode in
                [("High Priority", "Pune", "onsite"), ("Priority", "Bangalore", "hybrid"), ("Listed", "Remote", "remote")]]
        rows = [row | {"Match Score": 80} for row in rows]
        summary = message_for(rows, 2, NOW, "sheet")
        for expected in ("3 new jobs", "High Priority · 1", "Priority · 1", "Listed · 1", "Bengaluru · 1",
                         "Remote · 1", "New companies · 2", "https://docs.google.com/spreadsheets/d/sheet/edit"):
            self.assertIn(expected, summary)
        with patch("jobradar.telegram.build_opener", side_effect=OSError("private-sentinel")):
            with self.assertRaises(TelegramError) as error:
                send("123:private-sentinel", "1", "test")
        self.assertNotIn("private-sentinel", str(error.exception))

    def test_sheets_initialization_preserves_reordered_existing_columns(self):
        properties = [
            {"properties": {"sheetId": index, "title": name}, "basicFilter": {}}
            for index, name in enumerate(HEADERS)
        ]
        values = [{"values": [list(labels)]} for labels in HEADERS.values()]
        values[0] = {"values": [["Notes", "Job Title"], ["private", "Backend"]]}
        transport = Mock()
        transport.request.side_effect = [
            Mock(status_code=200, json=lambda: {"sheets": properties}),
            Mock(status_code=200, json=lambda: {"valueRanges": values}),
            Mock(status_code=200, json=lambda: {}),
        ]
        store = Sheets("sheetid", transport)
        store.load(initialize=True)
        self.assertEqual(store.rows[JOBS][0][1]["Notes"], "private")
        writes = transport.request.call_args.kwargs["json"]["requests"]
        header = next(request["updateCells"] for request in writes if "updateCells" in request)
        self.assertEqual(header["start"]["columnIndex"], 2)

    def test_dry_run_never_writes_or_notifies(self):
        store = MemorySheets()
        company = replace(COMPANY, monitoring_status="active", career_page=CAREER_LINKS["greenhouse"],
                          ats_platform="greenhouse", ats_endpoint=board(CAREER_LINKS["greenhouse"])[1])
        store.rows[COMPANIES].append((1, company_row(company)))
        sender = Mock()
        http = MockHTTP({"jobs": [{"id": 1, "title": "Backend Engineer", "location": {"name": "Pune"}}], "meta": {"total": 1}})
        result = asyncio.run(execute(store, SETTINGS, "scan", "sheet", sender, True, http, NOW))
        self.assertEqual(result["New Jobs"], 1)
        self.assertEqual(store.batches, [])
        sender.assert_not_called()


    def test_discovery_scan_and_notify_pipeline(self):
        store = MemorySheets()
        career = CAREER_LINKS["greenhouse"]
        candidate = company_candidate("Example", "https://example.com", "fixture", NOW, career)
        payload = {"jobs": [{"id": 17, "title": "Backend Engineer",
                             "absolute_url": "https://job-boards.greenhouse.io/test/jobs/17",
                             "location": {"name": "Pune"}}], "meta": {"total": 1}}
        sender = Mock(return_value="16")
        with patch("jobradar.pipeline.SEEDS", ()), patch("jobradar.pipeline.india_bootstrap", return_value=[]), patch("jobradar.pipeline.directory", return_value=[candidate]), \
                patch("jobradar.pipeline.city_employers", return_value=([], 0)), \
                patch("jobradar.pipeline.elevation_employers", return_value=([], 0)), \
                patch("jobradar.pipeline.appsutra_employers", return_value=([], 0)), \
                patch("jobradar.pipeline.remote_feed", return_value=[]):
            result = asyncio.run(execute(store, SETTINGS, "run", "sheet", sender, http=MockHTTP(lambda url: {"id": 17, "content": "<p>Java</p>"} if url.endswith("/17") else payload), now=NOW))
            repeated = asyncio.run(execute(store, SETTINGS, "run", "sheet", sender, http=MockHTTP(lambda url: {"id": 17, "content": "<p>Java</p>"} if url.endswith("/17") else payload),
                                           now=NOW + timedelta(minutes=11)))
        self.assertEqual(result["Companies Discovered"], 1)
        self.assertEqual(result["New Jobs"], 1)
        self.assertEqual(repeated["New Jobs"], 0)
        self.assertEqual(store.rows[QUEUE][0][1]["Status"], "Delivered")
        self.assertEqual(len(store.rows[JOBS]), 1)
        self.assertEqual(len(store.rows[COMPANIES]), 1)
        sender.assert_called_once()
