import json
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from jobradar.benchmark import compare
from jobradar.feeds import EmployerFeed, personio_jobs
from jobradar.leads import fetch_lead, owner, read_leads
from jobradar.matching import enrich, exclusions
from jobradar.http import BudgetExceeded
from jobradar.pipeline import company_row, execute
from jobradar.sheets import COMPANIES

from test_pipeline import COMPANY, NOW, SETTINGS, MemorySheets, opportunity


class AcquisitionTests(unittest.IsolatedAsyncioTestCase):
    def test_market_sample_distinguishes_unreviewed_results(self):
        base = "https://jobs.lever.co/example/"
        sample = [
            {"official_url": base+"one", "relevant": "yes", "company": "Example",
             "published_at": "2025-01-01T09:00:00+05:30"},
            {"official_url": base+"two", "relevant": "yes", "channel": "Manual", "ats": "Workday"},
            {"official_url": base+"three", "relevant": "no"},
        ]
        results = [
            {"Official Apply Link": base+"one/apply", "detected_at": "2025-01-01T04:30:00Z"},
            {"Official Apply Link": base+"three"},
            {"Official Apply Link": base+"four"},
        ]
        report = compare(sample, results)
        self.assertEqual((report["recall"], report["precision_reviewed"]), (0.5, 0.5))
        self.assertEqual(report["unreviewed_results"], 1)
        self.assertEqual(report["median_detection_hours"], 1)
        self.assertEqual(report["missing_by_ats"], {"Workday": 1})

    def test_matching_rejects_infrastructure_platform_and_required_unrelated_stack(self):
        outcomes = [
            ("Platform Engineer", "Terraform and Kubernetes cluster administration", False),
            ("Platform Engineer", "Design and build backend application services in Java.", True),
            ("Software Engineer in Test II", "Java and test automation", False),
            ("Software Engineer II", "You must know Ruby for this role.", False),
            ("Software Engineer II", "Build our backend services in Java. Python is preferred.", True),
            ("Java Software Engineer", "Develop API services in Java and PostgreSQL.", True),
        ]
        for title, text, expected in outcomes:
            with self.subTest(title=title, text=text):
                job = enrich(opportunity(title=title, description=text))
                self.assertEqual(not exclusions(job, COMPANY, SETTINGS.profile), expected)

    def test_saved_alert_keeps_direct_links_only_after_registry_check(self):
        content = (b"Content-Type: text/html\n\n<a href='https://example.com/jobs/123'>Job</a>"
                   b"<a href='https://tracker.example.net/go'>Indirect</a>")
        with TemporaryDirectory() as temp:
            path = Path(temp) / "alert.eml"
            path.write_bytes(content)
            urls = read_leads(path)
        company = replace(COMPANY, official_website="https://example.com")
        self.assertEqual([owner(url, [company]) for url in urls], [company, None])

    async def test_lever_alert_uses_single_posting_and_secondary_indian_location(self):
        posting = "00000000-0000-4000-8000-000000000123"
        url = f"https://jobs.lever.co/example/{posting}"
        api = "https://api.lever.co/v0/postings/example"
        company = replace(COMPANY, career_page="https://jobs.lever.co/example",
                          ats_platform="lever", ats_endpoint=api + "?mode=json")
        http = MockHTTP({f"{api}/{posting}": {
            "id": posting, "text": "Java Software Engineer",
            "categories": {"location": "London", "allLocations": ["London", "Bengaluru"]},
            "hostedUrl": url, "applyUrl": url + "/apply",
        }})
        self.assertEqual(owner(url, [company]), company)
        jobs = await fetch_lead(company, http, NOW, url)
        self.assertEqual(http.requests, [f"{api}/{posting}"])
        self.assertEqual(jobs[0].location, "London, Bengaluru")
        self.assertFalse(exclusions(enrich(jobs[0]), company, SETTINGS.profile))

    async def test_active_inventory_is_processed_before_discovery_uses_remaining_budget(self):
        company = replace(COMPANY, ats_platform="lever", monitoring_status="active")
        store = MemorySheets()
        store.rows[COMPANIES].append((1, company_row(company)))
        events = []

        async def scan(*args):
            events.append("active")
            return [opportunity(ats_platform="lever")]

        async def discovery(*args, **kwargs):
            events.append("discovery")
            raise BudgetExceeded("Fixture discovery budget exhausted.")

        with patch("jobradar.pipeline.adapter_for", return_value=SimpleNamespace(fetch=scan)), \
                patch("jobradar.pipeline.elevation_employers", side_effect=discovery), \
                patch("jobradar.pipeline.india_bootstrap", return_value=[]), \
                patch("jobradar.pipeline.SEEDS", ()), \
                patch("jobradar.pipeline.directory", return_value=[]), \
                patch("jobradar.pipeline.remote_feed", return_value=[]):
            summary = await execute(store, SETTINGS, "run", "sheet", dry_run=True, http=MockHTTP({}), now=NOW)
        self.assertEqual(events[:2], ["active", "discovery"])
        self.assertEqual(summary["New Jobs"], 1)
        self.assertEqual(store.batches, [])

    async def test_personio_feed_leaves_created_date_unknown(self):
        url = "https://example.jobs.personio.de/xml?language=en"
        xml = b"""<workzag-jobs><position><id>123</id><name>Software Engineer II</name>
         <office>Pune</office><additionalOffices><office>Bengaluru</office></additionalOffices>
         <createdAt>2025-01-01T00:00:00Z</createdAt></position></workzag-jobs>"""
        company = replace(COMPANY, ats_endpoint=url, ats_platform="personio")
        jobs = await personio_jobs(company, MockHTTP({url: xml}), NOW)
        self.assertEqual(jobs[0].location, "Pune, Bengaluru")
        self.assertIsNone(jobs[0].posted_date)
        self.assertEqual(jobs[0].official_apply_url, "https://example.jobs.personio.de/job/123")

    async def test_employer_feed_does_not_follow_external_links_or_use_rss_date(self):
        url = "https://example.com/jobs.rss"
        detail = "https://example.com/jobs/123"
        xml = b"""<rss><channel><item><link>https://unsafe.example.net/jobs/1</link></item>
         <item><link>/jobs/123</link><pubDate>2025-01-01</pubDate></item></channel></rss>"""
        posting = json.dumps({"@type": "JobPosting", "title": "Java Engineer", "identifier": "123"})
        html = f'<script type="application/ld+json">{posting}</script>'.encode()
        company = replace(COMPANY, career_page="https://example.com/jobs", ats_platform="employer_feed",
                          ats_endpoint=url)
        http = MockHTTP({url: xml, detail: html})
        jobs = await EmployerFeed().fetch(company, http, NOW)
        self.assertEqual(http.requests, [url, detail])
        self.assertIsNone(jobs[0].published_at)


class MockHTTP:
    def __init__(self, responses):
        self.responses = responses
        self.requests = []

    async def json(self, url):
        self.requests.append(url)
        return self.responses[url]

    async def get(self, url, *, same_origin):
        if not same_origin:
            raise AssertionError("Expected redirects constrained to the source host")
        self.requests.append(url)
        return SimpleNamespace(url=url, body=self.responses[url])
