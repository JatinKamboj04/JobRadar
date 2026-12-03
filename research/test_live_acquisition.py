import csv
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import live_acquisition as acquisition

NOW = datetime(2026, 12, 3, 12, tzinfo=timezone.utc)
GREENHOUSE = next(source for source in acquisition.SOURCES if source.kind == "greenhouse")


def sample(**overrides):
    return {
        "title": "Software Engineer II", "location": {"name": "Pune"},
        "content": "Java and Spring Boot. 3+ years of software development experience.",
        "absolute_url": "https://example.com/jobs/123",
        **overrides,
    }


class AcquisitionTests(unittest.TestCase):
    def test_original_publication_boundary_and_update_date(self):
        for age, expected in ((24, "Fresh"), (48, "Recent"), (49, "Older than 48 hours"), (-1, "Date not mentioned")):
            with self.subTest(age=age):
                original = (NOW - timedelta(hours=age)).isoformat()
                job = acquisition.screen(acquisition.normalize(GREENHOUSE, sample(first_published=original)), NOW)
                self.assertEqual(job["freshness"], expected)
                self.assertEqual(bool(job["rejection_reason"]), age > 48)
        job = acquisition.screen(acquisition.normalize(GREENHOUSE, sample(updated_at=NOW.isoformat())), NOW)
        self.assertIsNone(job["publication_date"])
        self.assertEqual(job["decision"], "potentially eligible")

    def test_reset_filters(self):
        for title, place, jd, reason in (
            ("Node.js Developer", "Bangalore", "4+ years of experience in Node.js. Python optional.", ""),
            ("Java Developer", "Pune", "5+ years of experience in Java.", "minimum experience"),
            ("Python Backend Engineer", "Pune", "2+ years of experience.", "excluded stack"),
            ("Software Engineer", "Remote US only", "", "location outside"),
            ("Software Engineer Intern", "Pune", "", "non-full-time"),
            ("Java Developer", "Remote India", "", ""),
        ):
            with self.subTest(title=title, place=place):
                job = acquisition.screen(acquisition.normalize(GREENHOUSE, sample(
                    title=title, location={"name": place}, content=jd)), NOW)
                if reason:
                    self.assertIn(reason, job["rejection_reason"])
                else:
                    self.assertFalse(job["rejection_reason"])

    def test_robots_specific_and_longest_match(self):
        row = {"http_status": 200, "outcome": "ok"}
        status, rules = acquisition.robots_policy(row, b"""User-agent: *
Disallow: /
User-agent: JobRadarResearch
Disallow: /v1/*
Allow: /v1/boards/example/jobs
Crawl-delay: 5
""")
        self.assertEqual(status, "robots_available")
        self.assertEqual(acquisition.robots_access(rules, "https://example.com/v1/boards/example/jobs"), (True, 5))
        self.assertFalse(acquisition.robots_access(rules, "https://example.com/v1/private")[0])
        self.assertEqual(acquisition.robots_policy({"http_status": 401, "outcome": "authentication_or_forbidden"}, b"")[0],
                         "robots_authentication_or_forbidden")

    def test_payload_errors_distinguished_from_valid_empty(self):
        for body in (b"{}", b"<html>Blocked</html>", b'{"jobs":null}'):
            with self.assertRaises(ValueError):
                acquisition.payload(GREENHOUSE, body)
        self.assertEqual(acquisition.payload(GREENHOUSE, b'{"jobs":[]}')[0], [])

    def test_mocked_end_to_end_and_cross_source_overlap(self):
        empty = acquisition.Source("Empty board", "greenhouse", "https://board.example/empty", "Company", 0)
        first = acquisition.Source("First board", "greenhouse", "https://board.example/first", "Company", 0)
        second = acquisition.Source("Second board", "greenhouse", "https://board.example/second", "Company", 0)
        forbidden = acquisition.Source("Forbidden board", "greenhouse", "https://blocked.example/jobs", "Company", 0)
        bad = acquisition.Source("Bad board", "greenhouse", "https://board.example/bad", "Company", 0)
        requests = []

        def request(url, limit):
            requests.append(url)
            if "blocked.example" in url:
                return {"http_status": 403, "outcome": "authentication_or_forbidden"}, b""
            if url.endswith("robots.txt"):
                return {"http_status": 404, "outcome": "http_error"}, b""
            if url.endswith("/bad"):
                return {"http_status": 200, "outcome": "ok"}, b'{"jobs":[null]}'
            records = [] if url.endswith("/empty") else [sample()]
            return {"http_status": 200, "outcome": "ok"}, json.dumps({"jobs": records}).encode()

        with TemporaryDirectory() as tmp, patch.object(acquisition, "SOURCES", (first, second, empty, forbidden, bad)):
            folder = Path(tmp)
            self.assertEqual(acquisition.collect(folder, request, NOW), 3)
            self.assertEqual(len(list(folder.iterdir())), 7)
            with (folder / "undated_vacancies.csv").open() as handle:
                jobs = list(csv.DictReader(handle))
                self.assertEqual(len(jobs), 1)
                self.assertEqual(jobs[0]["publication_date"], "Date not mentioned")
            with (folder / "source_acquisition_results.csv").open() as handle:
                outcomes = [r["outcome"] for r in csv.DictReader(handle)]
            self.assertEqual(outcomes, ["matches_found", "matches_found", "valid_empty",
                                        "robots_authentication_or_forbidden", "record_parse_failure"])
            self.assertNotIn(forbidden.url, requests)
            self.assertEqual(requests.count("https://board.example/robots.txt"), 1)

    def test_himalayas_update_is_not_original_publication(self):
        source = acquisition.SOURCES[0]
        job = acquisition.normalize(source, {"title": "Backend Engineer", "companyName": "Example",
                                             "pubDate": NOW.timestamp(), "employmentType": "Full Time"})
        self.assertIsNone(job["publication_date"])
        self.assertIn("last updated", job["publication_evidence"])

    def test_rss_parser_rejects_dtd_and_preserves_source_links(self):
        source = next(source for source in acquisition.SOURCES if source.kind == "rss")
        with self.assertRaises(ValueError):
            acquisition.payload(source, b'<!DOCTYPE rss><rss><channel/></rss>')
        records, _ = acquisition.payload(source, b"<rss><channel><item><title>A: Backend Engineer</title>"
                                        b"<link>https://weworkremotely.com/job/a</link></item></channel></rss>")
        job = acquisition.normalize(source, records[0])
        self.assertEqual(job["company"], "A")
        self.assertEqual(job["source_url"], "https://weworkremotely.com/job/a")


if __name__ == "__main__":
    unittest.main()
