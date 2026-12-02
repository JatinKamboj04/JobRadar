import base64
import json
import unittest
from dataclasses import replace
from unittest.mock import AsyncMock, patch

from jobradar.adapters import board
from jobradar.gmail import Alert, Gmail, Mail, parse_alerts
from jobradar.http import DNSFailure
from jobradar.leads import fetch_lead
from jobradar.pipeline import Registry, company_row, execute
from jobradar.sheets import COMPANIES, EMAIL_LEADS, EMAIL_STATE, JOBS

from test_pipeline import COMPANY, MemorySheets, MockHTTP, NOW, SETTINGS, opportunity


HTML = b"""From: alerts@example.com
MIME-Version: 1.0
Content-Type: text/html; charset=utf-8

<div>Company: Example</div><div>Location: Bengaluru</div><div>Experience: 3-5 years</div>
<div>Published: 2025-12-31</div><a href="https://example.com/jobs/123?campaign=private">Java Engineer II</a>
<div>Company: Example</div><div>Location: Pune</div>
<a href="https://example.com/jobs/456">Backend Software Engineer</a>
<script>https://tracking.invalid/jobs/fake</script>
"""

PLAIN = b"""From: alerts@linkedin.com
Content-Type: text/plain; charset=utf-8
Date: Thu, 1 Jan 2026 00:00:00 +0000

Title: Backend Engineer
Location: Pune
https://www.linkedin.com/comm/jobs/view/backend-engineer-12345?recipient=private

Title: Java Engineer
https://in.indeed.com/rc/clk?jk=abc123&tracking=private
https://www.naukri.com/job-listings-java-engineer-67890?src=private
"""


class GmailTests(unittest.IsolatedAsyncioTestCase):
    def test_html_and_plain_multiple_jobs_without_receipt_date(self):
        first, second = parse_alerts(HTML)
        self.assertEqual((first.title, first.company, first.location, first.experience,
                          first.reported_date, second.location),
                         ("Java Engineer II", "Example", "Bengaluru", "3-5 years", "2025-12-31", "Pune"))
        self.assertNotIn("?", first.url)
        alerts = parse_alerts(PLAIN)
        self.assertEqual(len(alerts), 3)
        self.assertTrue(all(alert.reported_date is None for alert in alerts))
        self.assertEqual(alerts[0].url, "https://www.linkedin.com/jobs/view/12345")
        self.assertEqual(alerts[1].url, "https://in.indeed.com/viewjob?jk=abc123")

    def test_label_and_sender_verified_before_body_access(self):
        gmail = Gmail(None, "JobRadar Alerts", "secret", ["alerts@example.com"])
        calls = []

        def get(path, **params):
            calls.append((path, params))
            if path == "/labels":
                return {"labels": [{"name": "JobRadar Alerts", "type": "user", "id": "Label_1"}]}
            if path == "/messages":
                return {"messages": [{"id": "aa"}, {"id": "bb"}, {"id": "cc"}]}
            if params["format"] == "raw":
                self.assertEqual(path, "/messages/aa")
                return {"labelIds": ["Label_1"], "raw": base64.urlsafe_b64encode(HTML).decode()}
            return {"labelIds": ["Label_1"] if path != "/messages/cc" else ["INBOX"],
                    "payload": {"headers": [{"name": "From", "value": "alerts@example.com" if path != "/messages/bb"
                                            else "friend@example.net"}]}}
        gmail.get = get
        messages, stats = gmail.batch(set())
        self.assertEqual(len(messages[0].alerts), 2)
        self.assertEqual(stats["mail_scope_skipped"], 2)
        self.assertEqual(calls[1][1]["labelIds"], "Label_1")
        messages, _ = gmail.batch({messages[0].key})
        self.assertFalse(messages)

    async def test_gmail_leads_and_journal_recover_without_duplicate_writes(self):
        store = MemorySheets()
        store.rows[COMPANIES].append((1, company_row(COMPANY)))
        messages = [Mail("hashed", (Alert("https://example.com/jobs/123", "Employer or other alert"),
                                    Alert("https://www.linkedin.com/jobs/view/12345", "LinkedIn")))]
        with patch("jobradar.leads.fetch_lead", new=AsyncMock(side_effect=DNSFailure("DNS unavailable"))):
            result = await execute(store, SETTINGS, "gmail-scan", "sheet", http=object(), now=NOW,
                                   gmail_batch=(messages, {"messages_read": 1}))
        self.assertEqual(store.rows[EMAIL_STATE][0][1]["Status"], "retry")
        self.assertEqual(len(store.rows[EMAIL_LEADS]), 2)
        self.assertEqual(json.loads(result["Coverage Metrics"])["gmail"]["unresolved_links"], 2)
        with patch("jobradar.leads.fetch_lead", new=AsyncMock(return_value=[opportunity()])) as fetch:
            for _ in range(2):
                await execute(store, SETTINGS, "gmail-scan", "sheet", http=object(), now=NOW,
                              gmail_batch=(messages, {}))
        self.assertEqual(fetch.await_count, 1)
        self.assertEqual(len(store.rows[EMAIL_LEADS]), 2)
        self.assertEqual(len(store.rows[JOBS]), 1)
        self.assertEqual(store.rows[JOBS][0][1]["Job Posted Date"], "Unknown")
        self.assertEqual(store.rows[EMAIL_STATE][0][1]["Status"], "processed")

    async def test_greenhouse_alert_reads_official_details_by_board_identity(self):
        career = "https://job-boards.greenhouse.io/example"
        source = career + "/jobs/123"
        company = replace(COMPANY, career_page=career, ats_platform="greenhouse", ats_endpoint=board(career)[1])
        http = MockHTTP({"id": 123, "title": "Java Engineer II", "content": "<p>Spring Boot</p>",
                         "location": {"name": "Pune"}, "absolute_url": source,
                         "first_published": "2025-12-31T12:00:00Z"})
        jobs = await fetch_lead(company, http, NOW, source)
        self.assertEqual(http.urls, [company.ats_endpoint + "/123"])
        self.assertEqual((jobs[0].title, jobs[0].official_apply_url, jobs[0].location),
                         ("Java Engineer II", source, "Pune"))
        self.assertIsNotNone(jobs[0].published_at)

    async def test_automatic_discovery_waits_for_supported_curated_first_attempt(self):
        curated = replace(COMPANY, career_page="https://jobs.lever.co/example",
                          india_engineering_locations=("Pune",))
        store = MemorySheets()
        with patch("jobradar.pipeline.india_bootstrap", return_value=[curated]), patch(
            "jobradar.pipeline.resolve", new=AsyncMock(return_value=(replace(curated, monitoring_status="active"), []))
        ), patch("jobradar.pipeline.directory", new=AsyncMock()) as directory:
            result = await execute(store, SETTINGS, "run", "sheet", dry_run=True, http=object(), now=NOW)
        directory.assert_not_awaited()
        self.assertEqual(json.loads(result["Coverage Metrics"])["supported_curated_pending_at_start"], 1)

    def test_baxter_repair_updates_existing_employer_to_verified_first_party_careers(self):
        supplied = replace(COMPANY, name="Baxter", official_website="https://www.baxter.com/",
                           career_page="https://baxter.wd1.myworkdayjobs.com/", ats_platform="workday",
                           monitoring_status="unsupported", consecutive_failures=4, india_engineering_locations=("Bengaluru",))
        curated = replace(supplied, career_page="https://jobs.baxter.com/en", ats_platform=None,
                          discovery_source="India verified bootstrap")
        registry = Registry([(1, company_row(supplied))])
        adjusted = registry.register(curated)
        self.assertEqual(adjusted.career_page, curated.career_page)
        self.assertIsNone(adjusted.ats_platform)
        self.assertEqual(adjusted.consecutive_failures, 4)
        self.assertEqual(len(registry.companies), 1)
