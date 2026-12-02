import io
import json
import unittest
from contextlib import redirect_stdout
from unittest.mock import AsyncMock, Mock

from jobradar.http import HTTP, Response
from jobradar.workday import policy_result, probe_workday, production_boards

from test_pipeline import SETTINGS


CAREER = "https://example.wd5.myworkdayjobs.com/en-US/External"


class WorkdayPolicyTests(unittest.IsolatedAsyncioTestCase):
    def test_production_roster_retains_invalid_identified_rows(self):
        store = Mock()
        store.request.return_value = {"valueRanges": [{"values": [
            ["ATS Platform", "Career Page", "Company Name"],
            ["workday", "", "Missing URL"], ["unknown", CAREER, "Observed"],
            ["lever", "https://jobs.lever.co/example", "Other"],
        ]}]}
        self.assertEqual(production_boards(store), [("Missing URL", ""), ("Observed", CAREER)])
        self.assertEqual(store.request.call_args.args[0], "GET")

    def test_policy_outcomes(self):
        for status, headers, body, expected in [
            (200, {}, b"User-agent: *\nDisallow: /wday/cxs/", "robots_restricted"),
            (200, {}, b"User-agent: *\nDisallow:", "authorization_unverified"),
            (200, {}, b"<html>challenge</html>", "invalid_robots"),
            (429, {"cf-mitigated": "challenge"}, b"", "cloudflare_challenge"),
            (429, {}, b"", "rate_limited"),
        ]:
            with self.subTest(expected=expected):
                response = Response(status, headers, body, CAREER)
                result = policy_result(response, "/en-US/External", "/wday/cxs/example/External/jobs")
                self.assertEqual(result["outcome"], expected)

    async def test_probe_deduplicates_robots_fetches_and_reports_resume_offset(self):
        http = Mock()
        http._robots_response = AsyncMock(return_value=Response(200, {}, b"", CAREER))
        boards = [("A", CAREER), ("B", CAREER), ("C", "")]
        output = io.StringIO()
        with redirect_stdout(output):
            self.assertEqual(await probe_workday(SETTINGS, boards, offset=0, limit=2, http=http), 0)
        http._robots_response.assert_awaited_once_with("https://example.wd5.myworkdayjobs.com/robots.txt")
        http.get.assert_not_called()
        events = [json.loads(line) for line in output.getvalue().splitlines()]
        self.assertEqual(events[-1]["vacancy_requests"], 0)
        self.assertEqual(events[-1]["next_offset"], 2)

    async def test_http_returns_explicit_challenge_without_retries(self):
        transport = Mock(return_value=Response(429, {"cf-mitigated": "challenge"}, b"", CAREER))
        http = HTTP(1, 5, 0, transport)
        response = await http._robots_response(CAREER + "/robots.txt")
        self.assertEqual(response.headers["cf-mitigated"], "challenge")
        transport.assert_called_once()
