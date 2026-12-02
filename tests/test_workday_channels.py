import unittest
from dataclasses import replace

from jobradar.pipeline import Registry, company_row
from jobradar.workday import alert_vacancies

from test_pipeline import COMPANY


BOARD = "https://example.wd5.myworkdayjobs.com/External"


class WorkdayChannelTests(unittest.TestCase):
    def test_offline_alert_accepts_only_curated_board_postings(self):
        company = replace(COMPANY, career_page=BOARD)
        links = [
            BOARD + "/job/Pune/Backend-Engineer_R123?source=private",
            "https://example.wd5.myworkdayjobs.com/en-US/External/job/Pune/Backend-Engineer_R123",
            BOARD + "/job/Pune/Backend-Engineer_R123/apply",
            BOARD.replace("/External", "/Unverified") + "/job/Pune/Backend-Engineer_R123",
            "https://tracking.example.org/path",
        ]
        result = alert_vacancies(links, [company])
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["official_url"], BOARD + "/job/Pune/Backend-Engineer_R123")
        self.assertIsNone(result[0]["publication_date"])

    def test_repair_uses_curated_same_domain_without_resetting_checkpoint(self):
        original = replace(COMPANY, career_page="https://example.wd5.myworkdayjobs.com/",
                           ats_platform="workday", monitoring_status="unsupported", consecutive_failures=2,
                           india_engineering_locations=("Pune",))
        verified = replace(original, career_page=BOARD, discovery_source="India verified bootstrap")
        registry = Registry([(1, company_row(original))])
        repaired = registry.register(verified)
        self.assertEqual(repaired.career_page, BOARD)
        self.assertEqual(repaired.monitoring_status, "unsupported")
        self.assertEqual(repaired.consecutive_failures, 2)
