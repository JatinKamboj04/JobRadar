"""Regression checks for publication windows, discovery, and run safety."""

import asyncio
import sys
import unittest
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlsplit

from jobradar.adapters import PUBLIC_ADAPTER, board, normalized
from jobradar.cli import local_writer
from jobradar.config import load_settings
from jobradar.discovery import UnsupportedPlatform, resolve
from jobradar.freshness import Freshness, display_publication, freshness, parse_publication
from jobradar.http import BudgetExceeded, HTTP, Response, SourceError, parse_robots
from jobradar.india import ELEVATION, PAGE_SIZE, city_employers, elevation_employers
from jobradar.matching import enrich, experience, remote_eligibility
from jobradar.models import JobStatus, RemoteEligibility
from jobradar.pipeline import Opportunities, company_row, execute
from jobradar.sheets import COMPANIES, HEADERS, JOBS, QUEUE, Sheets, SheetsError
from jobradar.telegram import message_for
from test_pipeline import CAREER_LINKS, COMPANY, MemorySheets, MockHTTP, NOW, SETTINGS, opportunity


class LookbackTests(unittest.TestCase):
    def test_exact_elapsed_boundaries(self):
        for age, expected in (
            (0, Freshness.FRESH), (24, Freshness.FRESH), (24.0001, Freshness.RECENT),
            (48, Freshness.RECENT), (48.0001, Freshness.OLD), (-1, Freshness.UNKNOWN),
        ):
            with self.subTest(age=age):
                candidate = opportunity(published_at=NOW - timedelta(hours=age))
                self.assertEqual(freshness(candidate, NOW, SETTINGS.freshness), expected)

    def test_utc_conversion_and_ist_display(self):
        _, instant = parse_publication("2026-01-01T03:15:00+05:30")
        self.assertEqual(instant, datetime(2025, 12, 31, 21, 45, tzinfo=UTC))
        self.assertEqual(display_publication(opportunity(published_at=instant)),
                         "2026-01-01T03:15:00+05:30")

    def test_unknown_preserves_precision_without_substitution(self):
        for value in (None, "January 1", "2026-01-01prefix", "2026-01-01T12:00:00", "2026-02-30"):
            self.assertEqual(parse_publication(value), (None, None))
        day, instant = parse_publication("2025-12-31")
        self.assertIsNone(instant)
        self.assertEqual(freshness(opportunity(posted_date=day), NOW, SETTINGS.freshness), Freshness.UNKNOWN)
        old, _ = parse_publication("2025-12-25")
        self.assertEqual(freshness(opportunity(posted_date=old), NOW, SETTINGS.freshness), Freshness.OLD)

    def test_future_api_value_does_not_become_publication(self):
        job = normalized(COMPANY, NOW, "future", "Backend Engineer", "", "Pune",
                         "https://example.com/jobs/1", publication="2026-01-02T00:00:00Z")
        self.assertIsNone(job.published_at)
        self.assertIsNone(job.posted_date)

    def test_old_updated_job_excluded_and_unknown_configurable(self):
        store = MemorySheets()
        items = Opportunities(store)
        old = opportunity(published_at=NOW - timedelta(hours=49), source_updated_at=NOW)
        self.assertFalse(items.observe(old, COMPANY, SETTINGS, NOW)[1])
        self.assertEqual(items.age_exclusions, 1)
        settings = load_settings(overrides={"freshness": {"include_unknown_posted_date": False}})
        self.assertFalse(items.observe(opportunity(), COMPANY, settings, NOW)[1])
        self.assertTrue(items.observe(opportunity(), COMPANY, SETTINGS, NOW)[1])
        self.assertEqual(items.new["job"]["Freshness"], "Unknown")

    def test_historical_record_can_reopen_outside_window(self):
        store = MemorySheets()
        job = opportunity(published_at=NOW, status=JobStatus.OPEN)
        initial = Opportunities(store)
        initial.observe(job, COMPANY, SETTINGS, NOW)
        initial.persist(SETTINGS, "sheet", 0, NOW)
        store.rows[JOBS][0][1].update({"Job Status": "closed", "Notes": "keep"})
        after = NOW + timedelta(hours=49)
        repeat = Opportunities(store)
        self.assertEqual(repeat.observe(job, COMPANY, SETTINGS, after), ("job", True, True))
        repeat.persist(SETTINGS, "sheet", 0, after)
        self.assertEqual(store.rows[JOBS][0][1]["Job Status"], "open")
        self.assertEqual(store.rows[JOBS][0][1]["Notes"], "keep")
        self.assertEqual(store.rows[JOBS][0][1]["Freshness"], "Outside lookback")
        self.assertEqual(len(store.rows[QUEUE]), 1)


class SourceTests(unittest.IsolatedAsyncioTestCase):
    async def test_wikidata_pagination_retains_source_and_geography(self):
        row = {"company": {"value": "http://www.wikidata.org/entity/Q123"},
               "name": {"value": "Example Labs"}, "site": {"value": "https://example.com"}}
        network = MockHTTP({"results": {"bindings": [row] * PAGE_SIZE}})
        companies, offset = await city_employers(network, NOW, "Pune", PAGE_SIZE)
        self.assertEqual(offset, PAGE_SIZE * 2)
        self.assertEqual(companies[0].geography, "Pune, India")
        self.assertEqual(companies[0].company_type, "unknown")
        self.assertEqual(companies[0].discovery_evidence, "https://www.wikidata.org/wiki/Q123")
        request = parse_qs(urlsplit(network.urls[0]).query)["query"][0]
        self.assertIn("wd:Q1538", request)
        self.assertIn("OFFSET 60", request)

    async def test_elevation_uses_explicit_website_link(self):
        profile = ELEVATION + "/example-labs"
        links = {ELEVATION: '<a href="/portfolio/example-labs">Example Labs</a>',
                 profile: '<a href="https://example.com">Visit <span>Example Labs</span> website</a>'}
        [company], offset = await elevation_employers(MockHTTP(links.get), NOW)
        self.assertEqual(company.official_website, "https://example.com/")
        self.assertEqual(company.company_type, "startup")
        self.assertEqual(company.discovery_evidence, profile)
        self.assertEqual(offset, 0)

    async def test_workday_discovery_flags_unsupported_without_async_api_guess(self):
        career = "https://example.wd5.myworkdayjobs.com/Careers"
        client = MockHTTP("")
        with self.assertRaises(UnsupportedPlatform) as result:
            await resolve(replace(COMPANY, career_page=career), client, NOW)
        self.assertEqual(result.exception.platform, "workday")
        self.assertFalse(client.urls)

    async def test_greenhouse_rejects_incomplete_inventory(self):
        career = CAREER_LINKS["greenhouse"]
        company = replace(COMPANY, career_page=career, ats_platform="greenhouse", ats_endpoint=board(career)[1])
        http = MockHTTP({"jobs": [], "meta": {"total": 2}})
        with self.assertRaisesRegex(SourceError, "incomplete"):
            await PUBLIC_ADAPTER.fetch(company, http, NOW)

    async def test_smartrecruiters_release_timestamp_is_not_original_date(self):
        career = CAREER_LINKS["smartrecruiters"]
        company = replace(COMPANY, career_page=career, ats_platform="smartrecruiters", ats_endpoint=board(career)[1])
        item = {"id": "10", "name": "Backend Engineer", "releasedDate": "2025-12-31T00:00:00Z"}
        http = MockHTTP(lambda url: item if url.endswith("/10") else {"content": [item], "totalFound": 1})
        [job] = await PUBLIC_ADAPTER.fetch(company, http, NOW)
        self.assertIsNone(job.published_at)
        self.assertIsNone(job.posted_date)

    async def test_public_request_budget_defers_without_retry(self):
        transport = Mock(return_value=Response(404, {}, b"", ""))
        http = HTTP(1, 1, 0, transport, budget=1)
        with self.assertRaises(BudgetExceeded):
            await http.get("https://example.com/jobs")
        self.assertEqual(transport.call_count, 1)

    async def test_json_api_cannot_change_verified_host_on_redirect(self):
        transport = Mock(side_effect=[
            Response(404, {}, b"", ""), Response(302, {"location": "https://other.example/jobs"}, b"", ""),
        ])
        with self.assertRaisesRegex(SourceError, "verified API host"):
            await HTTP(1, 1, 0, transport).json("https://example.com/jobs")
        self.assertEqual(transport.call_count, 2)

    async def test_public_rate_limit_without_retry_hint_stops(self):
        transport = Mock(side_effect=[Response(404, {}, b"", ""), Response(429, {}, b"", "")])
        http = HTTP(1, 1, 0, transport)
        with self.assertRaisesRegex(SourceError, "rate limited"):
            await http.get("https://example.com/jobs")
        self.assertEqual(transport.call_count, 2)

    def test_robots_escaped_unreserved_characters_match(self):
        self.assertFalse(parse_robots("User-agent: *\nDisallow: /private", "/%70rivate/jobs")[0])


class OperationsTests(unittest.TestCase):
    def test_adaptive_company_intervals(self):
        career = CAREER_LINKS["greenhouse"]
        company = replace(COMPANY, career_page=career, ats_platform="greenhouse",
                          ats_endpoint=board(career)[1], monitoring_status="active")
        for jobs, tier, interval in (([], "auto", 180), ([{"id": 1, "title": "Backend Engineer",
                "location": {"name": "Pune"}}], "auto", 10), ([{"id": 1, "title": "Backend Engineer",
                "location": {"name": "Other"}}], "auto", 30), ([], "high", 10)):
            with self.subTest(tier=tier, expected=interval):
                store = MemorySheets()
                store.rows[COMPANIES].append((1, company_row(replace(company, monitoring_tier=tier))))
                result = asyncio.run(execute(store, SETTINGS, "scan", "sheet", http=MockHTTP({"jobs": jobs, "meta": {"total": len(jobs)}}), now=NOW))
                due = datetime.fromisoformat(store.rows[COMPANIES][0][1]["Next Scan"])
                self.assertEqual(due, NOW + timedelta(minutes=interval))
                self.assertEqual(result["Companies Scanned"], 1)

    def test_budget_exhaustion_leaves_company_immediately_due(self):
        career = CAREER_LINKS["greenhouse"]
        company = replace(COMPANY, career_page=career, ats_platform="greenhouse",
                          ats_endpoint=board(career)[1], monitoring_status="active")
        store = MemorySheets()
        store.rows[COMPANIES].append((1, company_row(company)))
        result = asyncio.run(execute(store, SETTINGS, "scan", "sheet",
                                     http=MockHTTP(BudgetExceeded("deferred")), now=NOW))
        row = store.rows[COMPANIES][0][1]
        self.assertEqual(row["Consecutive Failures"], 0)
        self.assertEqual(row["Next Scan"], "Unknown")
        self.assertIn('"deferred": 1', result["Coverage Metrics"])

    def test_ambiguous_sheet_append_is_never_retried(self):
        transport = Mock()
        transport.request.side_effect = TimeoutError("private")
        with self.assertRaises(SheetsError):
            Sheets("example", transport).batch([{"operation": {}}])
        self.assertEqual(transport.request.call_count, 1)

    def test_long_sheets_retry_after_defers(self):
        transport = Mock()
        transport.request.return_value = Mock(status_code=429, headers={"Retry-After": "60"})
        with self.assertRaisesRegex(SheetsError, "deferred"):
            Sheets("example", transport).request("GET")
        self.assertEqual(transport.request.call_count, 1)

    def test_short_sheets_quota_error_can_retry(self):
        transport = Mock()
        transport.request.side_effect = [
            Mock(status_code=429, headers={"Retry-After": "2"}), Mock(status_code=200, json=lambda: {}),
        ]
        with patch("jobradar.sheets.time.sleep") as sleep:
            self.assertEqual(Sheets("example", transport).request("GET"), {})
        self.assertGreaterEqual(sleep.call_args.args[0], 2)

    @unittest.skipUnless(sys.platform in {"darwin", "linux"}, "POSIX writer lock")
    def test_local_writers_for_same_sheet_cannot_overlap(self):
        with local_writer("unit-test-writer-lock"):
            with self.assertRaisesRegex(SheetsError, "already running"):
                with local_writer("unit-test-writer-lock"):
                    self.fail("Second writer acquired lock")

    def test_freshness_column_migrates_without_touching_existing_cells(self):
        properties = [{"properties": {"sheetId": idx, "title": name}, "basicFilter": {"range": {}}}
                      for idx, name in enumerate(HEADERS)]
        existing = HEADERS[JOBS][:-1]
        old_row = [""] * len(existing)
        old_row[existing.index("Job ID")] = "historical"
        old_row[existing.index("Notes")] = "manual note"
        values = [{"values": [list(headers)]} for headers in HEADERS.values()]
        values[0] = {"values": [existing, old_row]}
        transport = Mock()
        transport.request.side_effect = [
            Mock(status_code=200, json=lambda: {"sheets": properties}),
            Mock(status_code=200, json=lambda: {"valueRanges": values}),
            Mock(status_code=200, json=lambda: {}),
        ]
        store = Sheets("example", transport)
        store.load(initialize=True)
        requests = transport.request.call_args.kwargs["json"]["requests"]
        patch_header = next(item["updateCells"] for item in requests if "updateCells" in item)
        self.assertEqual(patch_header["start"]["rowIndex"], 0)
        self.assertEqual(patch_header["start"]["columnIndex"], len(existing))
        self.assertEqual(store.columns[JOBS], [*existing, "Freshness"])
        self.assertEqual(store.rows[JOBS][0][1]["Notes"], "manual note")

    def test_distinct_same_ats_jobs_do_not_merge_by_generic_url(self):
        store = MemorySheets()
        items = Opportunities(store)
        items.observe(opportunity(), COMPANY, SETTINGS, NOW)
        items.observe(opportunity(job_id="new-native-id"), COMPANY, SETTINGS, NOW)
        self.assertEqual(len(items.new), 2)

    def test_notification_includes_age_counts_and_official_link(self):
        rows = [{"Freshness": age, "Job Title": "Backend", "Company": "Example", "Priority": "Listed",
                 "Location": "Pune", "Work Mode": "remote", "Match Score": 70,
                 "Official Apply Link": "https://example.com/careers/1"} for age in ("Fresh", "Recent", "Unknown")]
        text = message_for(rows, 1, NOW, "sheet", top_jobs=1)
        for phrase in ("Fresh publication · 1", "Recent publication · 1", "Unknown publication · 1",
                       "https://example.com/careers/1", "Listed · 3"):
            self.assertIn(phrase, text)


class RelevanceTests(unittest.TestCase):
    def test_overall_experience_beats_specialist_minimum(self):
        self.assertEqual(experience("8 years of professional experience. 3+ years of Java experience."), (8, None))
        self.assertEqual(experience("Preferred:\n7 years of experience."), (None, None))

    def test_explicit_geo_restrictions_beat_incidental_locations(self):
        self.assertEqual(remote_eligibility("Remote India", "Candidates must be based in the US."), RemoteEligibility.RESTRICTED)
        self.assertEqual(remote_eligibility("Remote Worldwide", "Meet our teams based in the UK."), RemoteEligibility.WORLDWIDE)
        self.assertEqual(remote_eligibility("Remote APAC", "Candidates based in Singapore or India."), RemoteEligibility.APAC_INDIA)
