"""Response bounds and ATS availability policy."""

import gzip
import io
import json
import os
import unittest
from contextlib import redirect_stdout
from dataclasses import replace
from datetime import timedelta
from unittest.mock import Mock, patch
from urllib.parse import urlsplit

from jobradar.adapters import PUBLIC_ADAPTER, board, greenhouse_detail
from jobradar.cli import probe
from jobradar.http import (
    MIB, ConnectionFailure, HTTP, Response, ResponseTooLarge, RobotsRejected, _read_body, parse_robots,
)
from jobradar.pipeline import Opportunities, company_row, execute
from jobradar.sheets import COMPANIES, JOBS
from test_pipeline import COMPANY, MemorySheets, MockHTTP, NOW, SETTINGS, opportunity


class Body(io.BytesIO):
    status = 200
    chunked = False


class ResponseLimitTests(unittest.IsolatedAsyncioTestCase):
    def test_large_valid_payload_uses_provider_bound(self):
        payload = b'{"jobs": ["' + b"x" * (8 * MIB) + b'"]}'
        self.assertEqual(_read_body(Body(payload), {"content-length": str(len(payload))}, 16 * MIB, 10), payload)

    def test_declared_oversize_rejects_before_read(self):
        body = Body(b"unused")
        with self.assertRaises(ResponseTooLarge) as caught:
            _read_body(body, {"content-length": "100"}, 10, 10)
        self.assertEqual(body.tell(), 0)
        self.assertEqual(caught.exception.status, 200)
        self.assertEqual(caught.exception.sizes, {
            "content_length": 100, "observed_bytes_at_least": 0, "size_limit_bytes": 10, "size_layer": "wire",
        })

    def test_missing_length_checks_wire_boundary(self):
        self.assertEqual(_read_body(Body(b"1234"), {}, 4, 10), b"1234")
        with self.assertRaises(ResponseTooLarge) as caught:
            _read_body(Body(b"12345"), {}, 4, 10)
        self.assertEqual(caught.exception.sizes["observed_bytes_at_least"], 5)
        self.assertIsNone(caught.exception.sizes["content_length"])

    def test_truncated_body_is_not_a_successful_inventory(self):
        with self.assertRaises(ConnectionFailure):
            _read_body(Body(b"short"), {"content-length": "20"}, 100, 10)

    def test_compression_checks_both_wire_and_decoded_bounds(self):
        payload = b"A" * 1024
        compressed = gzip.compress(payload)
        headers = {"content-encoding": "gzip", "content-length": str(len(compressed))}
        self.assertEqual(_read_body(Body(compressed), headers, len(payload), 10), payload)
        with self.assertRaises(ResponseTooLarge) as caught:
            _read_body(Body(compressed), headers, 128, 10)
        self.assertEqual(caught.exception.sizes["size_layer"], "decoded")
        self.assertEqual(caught.exception.sizes["observed_bytes_at_least"], 129)
        with self.assertRaises(ConnectionFailure):
            _read_body(Body(compressed[:-4]), {"content-encoding": "gzip"}, len(payload), 10)

    async def test_size_limit_failure_reports_status_and_is_not_retried(self):
        transport = Mock(side_effect=[Response(404, {}, b"", ""),
                                      ResponseTooLarge(200, None, 11, 10, "wire")])
        events = []
        http = HTTP(1, 1, 0, transport, observe=events.append)
        with self.assertRaises(ResponseTooLarge):
            await http.get("https://example.com/jobs")
        self.assertEqual(transport.call_count, 2)
        self.assertEqual(http.remaining, 298)
        self.assertEqual(events[-1]["http_status"], 200)
        self.assertEqual(events[-1]["observed_bytes_at_least"], 11)
        self.assertEqual(events[-1]["size_limit_bytes"], 10)


class SourceAvailabilityTests(unittest.IsolatedAsyncioTestCase):
    def test_robots_groups_merge_case_insensitively_and_ignore_other_records(self):
        rules = ("User-agent: *\nDisallow: /\n"
                 "User-agent: JobRadar\nCrawl-delay: 2\nUser-agent: other\nAllow: /public\n"
                 "User-agent: JOBRADAR\nDisallow: /public/private\n")
        self.assertEqual(parse_robots(rules, "/public/job"), (True, 2))
        self.assertEqual(parse_robots(rules, "/public/private"), (False, 2))
        self.assertFalse(parse_robots("User-agent: *\nDisallow: /v1/companies/", "/v1/companies/test/postings")[0])

    async def test_live_gate_passes_with_real_parsing_and_policy_degradation(self):
        def transport(url, timeout, headers):
            host, path = urlsplit(url).hostname, urlsplit(url).path
            if path == "/robots.txt":
                return Response(200, {}, b"User-agent: *\nDisallow: /v1/companies/" if
                                host == "api.smartrecruiters.com" else b"", url)
            if host == "api.lever.co":
                return Response(200, {}, b'[{"id":"test","text":"Software Engineer"}]', url)
            return Response(200, {}, b'{"jobs":[],"meta":{"total":0}}', url)

        def client(concurrency, timeout, interval, **kwargs):
            return HTTP(concurrency, timeout, 0, transport, **kwargs)

        for environment in ({}, {"GITHUB_ACTIONS": "true"}):
            with self.subTest(environment=environment):
                output = io.StringIO()
                with patch.dict(os.environ, environment, clear=True), \
                        patch("jobradar.http.HTTP", side_effect=client), redirect_stdout(output):
                    self.assertEqual(await probe(SETTINGS), 0)
                events = [json.loads(line) for line in output.getvalue().splitlines()]
                summary = events[-1]
                self.assertEqual(summary["event"], "ats_probe_summary")
                self.assertEqual(summary["jobs_retrieved"], 1)
                self.assertEqual(summary["degraded_providers"], {"SmartRecruiters": "policy_blocked"})

    async def test_greenhouse_legacy_registry_uses_minimal_list_and_validates_detail(self):
        career = "https://job-boards.greenhouse.io/test"
        platform, endpoint = board(career)
        company = replace(COMPANY, career_page=career, ats_platform=platform, ats_endpoint=endpoint + "?content=true")
        inventory = {"jobs": [{"id": 17, "title": "Backend Engineer"}], "meta": {"total": 1}}
        http = MockHTTP(lambda url: {"id": 17, "content": "Java", "first_published": "2025-12-31T00:00:00Z"}
                        if url.endswith("/17") else inventory)
        [job] = await PUBLIC_ADAPTER.fetch(company, http, NOW)
        job = await greenhouse_detail(job, company, http, NOW)
        self.assertEqual(http.urls, [endpoint, endpoint + "/17"])
        self.assertEqual(job.description, "Java")
        self.assertEqual(job.published_at, NOW - timedelta(days=1))

    async def test_incomplete_detail_scan_does_not_close_previous_job(self):
        career = "https://job-boards.greenhouse.io/test"
        platform, endpoint = board(career)
        company = replace(COMPANY, career_page=career, ats_platform=platform, ats_endpoint=endpoint,
                          monitoring_status="active")
        store = MemorySheets()
        store.rows[COMPANIES].append((1, company_row(company)))
        opportunities = Opportunities(store)
        opportunities.observe(opportunity(), company, SETTINGS, NOW)
        opportunities.persist(SETTINGS, "sheet", 0, NOW)
        inventory = {"jobs": [{"id": 7, "title": "Backend Engineer",
                                "absolute_url": career + "/jobs/7", "location": {"name": "Pune"}}], "meta": {"total": 1}}
        http = MockHTTP(lambda url: ResponseTooLarge(200, None, 9, 8, "wire") if url.endswith("/7") else inventory)
        result = await execute(store, SETTINGS, "verify-jobs", "sheet", http=http, now=NOW + timedelta(days=1))
        self.assertEqual(store.rows[JOBS][0][1]["Job Status"], "open")
        self.assertEqual(json.loads(result["Coverage Metrics"])["partial_scans"], 1)

    async def test_policy_blocked_board_is_revalidated_after_one_day(self):
        career = "https://careers.smartrecruiters.com/example"
        platform, endpoint = board(career)
        company = replace(COMPANY, career_page=career, ats_platform=platform, ats_endpoint=endpoint,
                          monitoring_status="active")
        store = MemorySheets()
        store.rows[COMPANIES].append((1, company_row(company)))
        denied = MockHTTP(RobotsRejected("Endpoint excluded by robots.txt policy."))
        await execute(store, SETTINGS, "scan", "sheet", http=denied, now=NOW)
        self.assertIn("Policy blocked", store.rows[COMPANIES][0][1]["Last Error"])
        await execute(store, SETTINGS, "verify-jobs", "sheet", http=denied, now=NOW + timedelta(hours=1))
        self.assertEqual(len(denied.urls), 1)
        allowed = MockHTTP({"content": [], "totalFound": 0})
        await execute(store, SETTINGS, "scan", "sheet", http=allowed, now=NOW + timedelta(days=1))
        self.assertEqual(len(allowed.urls), 1)
        self.assertEqual(store.rows[COMPANIES][0][1]["Consecutive Failures"], 0)
