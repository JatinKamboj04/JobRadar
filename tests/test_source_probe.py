"""Public source diagnostics and failure isolation."""

import io
import json
import socket
import unittest
from contextlib import redirect_stdout
from dataclasses import replace
from unittest.mock import patch
from urllib.parse import urlsplit

from jobradar.adapters import board
from jobradar.cli import probe
from jobradar.http import DNSFailure, HTTP, InvalidRobots, Response, RobotsRejected, SSRFRejected, _transport
from jobradar.pipeline import company_row, execute
from jobradar.sheets import COMPANIES, JOBS
from test_pipeline import COMPANY, MemorySheets, MockHTTP, NOW, SETTINGS


class SourceProbeTests(unittest.IsolatedAsyncioTestCase):
    async def test_robots_redirect_applies_rules_to_original_host(self):
        calls = []

        def transport(url, timeout, headers):
            calls.append(url)
            if url.endswith("/robots.txt"):
                return Response(301, {"location": "/policy.txt?token=private"}, b"", url)
            return Response(200, {}, b"User-agent: *\nDisallow: /private", url)

        diagnostics = []
        http = HTTP(1, 2, 0, transport, observe=diagnostics.append)
        with self.assertRaises(RobotsRejected):
            await http.get("https://example.com/private")
        self.assertEqual(len(calls), 2)
        self.assertEqual([event["http_status"] for event in diagnostics], [301, 200])
        self.assertEqual(diagnostics[-1]["url"], "https://example.com/[redacted]")

    async def test_robots_redirect_rejects_private_target_before_transport(self):
        calls = []

        def transport(url, timeout, headers):
            calls.append(url)
            return Response(302, {"location": "https://127.0.0.1/robots.txt"}, b"", url)

        with self.assertRaises(SSRFRejected):
            await HTTP(1, 2, 0, transport).get("https://example.com/jobs")
        self.assertEqual(calls, ["https://example.com/robots.txt"])

    async def test_html_challenge_does_not_establish_robots_permission(self):
        calls = []

        def transport(url, timeout, headers):
            calls.append(url)
            return Response(200, {}, b"<html>Access denied</html>", url)

        with self.assertRaises(InvalidRobots):
            await HTTP(1, 2, 0, transport).get("https://example.com/jobs")
        self.assertEqual(calls, ["https://example.com/robots.txt"])

    def test_dns_failure_uses_safe_message(self):
        with patch("socket.getaddrinfo", side_effect=socket.gaierror("private-dns-data")):
            with self.assertRaisesRegex(DNSFailure, "^Public endpoint DNS resolution failed\\.$"):
                _transport("https://example.com/jobs", 1, {})

    async def test_probe_distinguishes_empty_and_failed_and_visits_other_boards(self):
        def transport(url, timeout, headers):
            host, path = urlsplit(url).hostname, urlsplit(url).path
            status, body = 200, b"{}"
            if path == "/robots.txt":
                status = 200 if host == "boards-api.greenhouse.io" else 404
                if status == 200:
                    body = b"User-agent: *\nDisallow: /"
            elif host == "api.ashbyhq.com":
                body = b'{"jobs":[]}'
            elif host == "api.lever.co":
                body = b'[{"id":"test","text":"Software Engineer"}]'
            else:
                body = b"<html>private-body</html>"
            return Response(status, {}, body, url)

        def client(concurrency, timeout, interval, **kwargs):
            return HTTP(concurrency, timeout, 0, transport, **kwargs)

        output = io.StringIO()
        with patch("jobradar.http.HTTP", side_effect=client), redirect_stdout(output):
            self.assertEqual(await probe(SETTINGS), 1)
        events = [json.loads(line) for line in output.getvalue().splitlines()]
        results = {event["company"]: event for event in events if event["event"] == "board_probe"}
        self.assertEqual(results["Linear"]["outcome"], "empty")
        self.assertEqual(results["Linear"]["jobs_retrieved"], 0)
        self.assertEqual(results["Cloudflare"]["exception_type"], "RobotsRejected")
        self.assertEqual(results["Cloudflare"]["http_status"], 200)
        self.assertEqual(results["Cloudflare"]["last_request_stage"], "robots")
        self.assertIsNone(results["Cloudflare"]["jobs_retrieved"])
        self.assertEqual(results["Zoox"]["outcome"], "ok")
        self.assertEqual(results["Zoox"]["jobs_retrieved"], 1)
        self.assertEqual(results["SmartRecruiters"]["exception_type"], "ResponseParseError")
        self.assertEqual(results["SmartRecruiters"]["http_status"], 200)
        self.assertNotIn("mode=json", output.getvalue())
        self.assertNotIn("private-body", output.getvalue())

    async def test_scan_persists_healthy_jobs_when_another_board_fails(self):
        store = MemorySheets()
        for index, slug in enumerate(("broken", "healthy"), 1):
            career = f"https://job-boards.greenhouse.io/{slug}"
            platform, endpoint = board(career)
            company = replace(COMPANY, company_id=slug, name=slug, career_page=career,
                              ats_platform=platform, ats_endpoint=endpoint, monitoring_status="active")
            store.rows[COMPANIES].append((index, company_row(company)))

        def response(url):
            if "/broken/" in url:
                return DNSFailure("Public endpoint DNS resolution failed.")
            return {"jobs": [{"id": 1, "title": "Backend Engineer", "location": {"name": "Pune"}}], "meta": {"total": 1}}

        summary = await execute(store, SETTINGS, "scan", "sheet", http=MockHTTP(response), now=NOW)
        self.assertEqual(summary["Errors"], 1)
        self.assertEqual(len(store.rows[JOBS]), 1)
        self.assertEqual(store.rows[JOBS][0][1]["Company"], "healthy")
