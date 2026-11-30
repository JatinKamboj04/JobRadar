"""Regression checks for incremental discovery and explicit match evidence."""

import io
import json
import unittest
import zipfile
from contextlib import redirect_stdout
from dataclasses import replace
from datetime import timedelta
from unittest.mock import patch

from jobradar.cli import probe_india
from jobradar.discovery import resolve
from jobradar.http import DNSFailure, RobotsRejected, SourceError
from jobradar.india import APPSUTRA_SOURCE, ELEVATION, INDIA_TECH, appsutra_employers, city_employers, elevation_employers
from jobradar.matching import enrich, exclusions, score
from jobradar.pipeline import company_row, execute, resolution_batch, sanitized_label
from jobradar.sheets import COMPANIES, CONFIG
from test_pipeline import COMPANY, MemorySheets, MockHTTP, NOW, SETTINGS, opportunity


class DiscoveryCoverageTests(unittest.IsolatedAsyncioTestCase):
    async def test_resolution_runs_when_source_ingestion_is_not_due(self):
        store = MemorySheets()
        store.rows[CONFIG].append((1, {"Key": "system.discovery_due", "JSON Value": (NOW + timedelta(hours=1)).isoformat()}))
        store.rows[COMPANIES].append((1, company_row(COMPANY)))
        resolved = replace(COMPANY, ats_platform="ashby", monitoring_status="active")
        with patch("jobradar.pipeline.resolve", return_value=(resolved, [])) as resolver, \
                patch("jobradar.pipeline.india_bootstrap", return_value=[]), \
                patch("jobradar.pipeline.remote_feed", return_value=[]), patch("jobradar.pipeline.directory") as directory:
            summary = await execute(store, SETTINGS, "run", "sheet", http=MockHTTP({}), now=NOW)
        directory.assert_not_called()
        resolver.assert_awaited_once()
        metrics = json.loads(summary["Coverage Metrics"])
        self.assertEqual(metrics["resolution"]["validated"], 1)
        self.assertEqual(metrics["awaiting_first_resolution"], 0)
        self.assertTrue(store.rows[COMPANIES][0][1]["Last Resolution Attempt"].endswith("+05:30"))

    def test_batch_reserves_both_fresh_and_retry_work(self):
        fresh = [replace(COMPANY, company_id=f"new-{i}") for i in range(12)]
        retries = [replace(COMPANY, company_id=f"retry-{i}", last_resolution_at=NOW, consecutive_failures=1)
                   for i in range(10)]
        batch = resolution_batch(retries + fresh, 12)
        self.assertEqual(sum(company.company_id.startswith("new-") for company in batch), 9)
        self.assertEqual(sum(company.company_id.startswith("retry-") for company in batch), 3)

    async def test_observed_career_subdomain_and_failed_board_fallback(self):
        from jobradar.http import Response

        class Client:
            async def get(self, url):
                pages = {
                    "https://example.com": '<a href="https://jobs.lever.co/first">Jobs</a>'
                                           '<a href="https://careers.example.com/jobs">Jobs</a>',
                    "https://careers.example.com/jobs": '<a href="https://jobs.ashbyhq.com/second">Board</a>',
                }
                return Response(200, {}, pages[url].encode(), url)

            async def json(self, url):
                if "lever" in url:
                    raise SourceError("First public board unavailable.")
                return {"jobs": []}

        resolved, jobs = await resolve(COMPANY, Client(), NOW)
        self.assertEqual(resolved.ats_platform, "ashby")
        self.assertEqual(jobs, [])

    async def test_india_probe_reports_policy_and_dns_while_portfolio_succeeds(self):
        with patch("jobradar.india.city_employers", side_effect=[
            DNSFailure("Public source DNS unavailable."), RobotsRejected("Endpoint excluded by robots.txt policy."),
            ([], 0),
        ]), patch("jobradar.india.elevation_employers", return_value=([COMPANY], 1)), \
                patch("jobradar.india.appsutra_employers", return_value=([], 0)):
            stream = io.StringIO()
            with redirect_stdout(stream):
                result = await probe_india(SETTINGS)
        self.assertEqual(result, 0)
        events = [json.loads(line) for line in stream.getvalue().splitlines()]
        self.assertEqual(events[-1]["leads"], 1)
        self.assertEqual(events[-1]["degraded_sources"], {"Pune": "provider_unavailable", "Bengaluru": "policy_blocked"})
        self.assertEqual(events[-2]["outcome"], "empty")

    async def test_elevation_profiles_without_links_are_counted(self):
        profile = ELEVATION + "/example"
        unavailable = ELEVATION + "/unavailable"
        pages = {ELEVATION: '<a href="/portfolio/example">Example</a><a href="/portfolio/unavailable">Unavailable</a>',
                 profile: "<p>No company website listed.</p>", unavailable: DNSFailure("DNS failed.")}
        metrics = {}
        leads, cursor = await elevation_employers(MockHTTP(pages.get), NOW, metrics=metrics)
        self.assertEqual((leads, cursor), ([], 0))
        self.assertEqual(metrics["profiles_without_website"], 1)
        self.assertEqual(metrics["profile_request_failures"], {"DNSFailure": 1})

    async def test_appsutra_uses_employer_name_and_explicit_url(self):
        archive = io.BytesIO()
        with zipfile.ZipFile(archive, "w") as output:
            output.writestr("appsutra-main/listings/finance/payments.md",
                            '---\ncompany: "Example Labs"\nwebsite: "https://example.com/"\ncategory: "Payments"\n---\n')
        [company], offset = await appsutra_employers(MockHTTP(archive.getvalue()), NOW)
        self.assertEqual(company.name, "Example Labs")
        self.assertEqual(company.company_type, "fintech")
        self.assertEqual(company.discovery_source, APPSUTRA_SOURCE)
        self.assertEqual(company.geography, "Unknown")
        self.assertEqual(offset, 0)

    async def test_india_technology_scope_keeps_published_geography(self):
        row = {"company": {"value": "http://www.wikidata.org/entity/Q123"},
               "name": {"value": "Example Labs"}, "site": {"value": "https://example.com"}}
        [company], _ = await city_employers(MockHTTP({"results": {"bindings": [row]}}), NOW, INDIA_TECH)
        self.assertEqual((company.geography, company.company_type), ("India", "technology"))

    def test_compact_title_and_pune_metro_match_without_experience_metadata(self):
        job = enrich(opportunity(title="SDE2", location="Hinjawadi, Maharashtra", description=""))
        self.assertEqual(exclusions(job, COMPANY, SETTINGS.profile), [])
        self.assertIsNone(job.minimum_experience)
        self.assertEqual(score(job, COMPANY, SETTINGS), score(replace(job, title="SDE-2"), COMPANY, SETTINGS))

    def test_explicit_india_remote_and_foreign_only_are_distinct(self):
        for location, description, expected in (
            ("London", "Work remotely from India.", []),
            ("", "This role is remote only from the United States.", ["Remote eligibility outside preferences"]),
        ):
            job = enrich(opportunity(title="Software Engineer II", location=location, description=description))
            self.assertEqual(exclusions(job, COMPANY, SETTINGS.profile), expected)

    def test_rejection_samples_redact_contact_fields(self):
        label = "Backend Engineer hire@example.com https://example.com/private +91 99999 12345"
        self.assertEqual(sanitized_label(label), "Backend Engineer [redacted] [redacted] [redacted]")
