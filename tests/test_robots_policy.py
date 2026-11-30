"""Robots availability and the narrow Ashby public GET exception."""

import unittest
from unittest.mock import Mock

from jobradar.http import (
    DNSFailure, HTTP, HTTPStatusError, InvalidRobots, Response, RobotsRejected, RobotsUnavailable,
)

ASHBY = "https://api.ashbyhq.com/posting-api/job-board/linear"


class RobotsAccessTests(unittest.IsolatedAsyncioTestCase):
    async def test_ashby_direct_robots_401_only_allows_documented_route(self):
        events = []

        def transport(url, timeout, headers):
            self.assertNotIn("Authorization", headers)
            if url.endswith("/robots.txt"):
                return Response(401, {}, b"", url)
            return Response(200, {}, b'{"jobs":[]}', url)

        client = HTTP(1, 1, 0, Mock(side_effect=transport), observe=events.append)
        self.assertEqual(await client.json(ASHBY), {"jobs": []})
        for target in (ASHBY + "?includeCompensation=true", ASHBY + "/extra",
                       "https://api.ashbyhq.com/posting-api/job/list",
                       "https://other.example/posting-api/job-board/linear"):
            with self.subTest(target=target), self.assertRaises(RobotsUnavailable):
                await client.json(target)
        self.assertEqual(client.transport.call_count, 3)
        self.assertEqual([event["stage"] for event in events[:3]], ["robots", "robots_policy", "endpoint"])
        self.assertEqual(client.remaining, 297)

    async def test_ashby_endpoint_authentication_is_enforced(self):
        transport = Mock(side_effect=[
            Response(401, {}, b"", "https://api.ashbyhq.com/robots.txt"),
            Response(401, {}, b"", ASHBY),
        ])
        with self.assertRaises(HTTPStatusError) as caught:
            await HTTP(1, 1, 0, transport).json(ASHBY)
        self.assertEqual(caught.exception.status, 401)
        self.assertEqual(transport.call_count, 2)

    async def test_explicit_disallow_forbidden_and_invalid_documents_stay_blocked(self):
        for status, body, expected in (
            (200, b"User-agent: *\nDisallow: /posting-api/", RobotsRejected),
            (200, b'{"error":"access denied"}', InvalidRobots),
            (403, b"", RobotsUnavailable),
        ):
            with self.subTest(status=status, body=body):
                transport = Mock(return_value=Response(status, {}, body, "https://api.ashbyhq.com/robots.txt"))
                with self.assertRaises(expected):
                    await HTTP(1, 1, 0, transport).json(ASHBY)
                self.assertEqual(transport.call_count, 1)

    async def test_robots_401_after_redirect_does_not_trigger_exception(self):
        transport = Mock(side_effect=[
            Response(302, {"location": "/policy.txt"}, b"", "https://api.ashbyhq.com/robots.txt"),
            Response(401, {}, b"", "https://api.ashbyhq.com/policy.txt"),
        ])
        with self.assertRaises(RobotsUnavailable):
            await HTTP(1, 1, 0, transport).json(ASHBY)
        self.assertEqual(transport.call_count, 2)

    async def test_missing_robots_preserves_existing_404_and_410_policy(self):
        for status in (404, 410):
            with self.subTest(status=status):
                transport = Mock(side_effect=[Response(status, {}, b"", ""), Response(200, {}, b"{}", "")])
                self.assertEqual(await HTTP(1, 1, 0, transport).json(ASHBY), {})

    async def test_rate_limit_server_error_and_dns_never_send_board_request(self):
        async def skip_sleep(seconds):
            pass

        for result, expected, attempts in (
            (Response(429, {}, b"", ""), HTTPStatusError, 1),
            (Response(503, {}, b"", ""), HTTPStatusError, 3),
            (DNSFailure("DNS test failure."), DNSFailure, 3),
        ):
            with self.subTest(result=result):
                transport = Mock(side_effect=[result] * attempts)
                with self.assertRaises(expected):
                    await HTTP(1, 1, 0, transport, sleep=skip_sleep).json(ASHBY)
                self.assertEqual(transport.call_count, attempts)
                self.assertTrue(all(call.args[0].endswith("/robots.txt") for call in transport.call_args_list))
