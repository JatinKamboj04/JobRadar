import io
import json
import unittest
from contextlib import redirect_stdout
from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from jobradar.cli import activate_curated
from jobradar.discovery import UnsupportedPlatform
from jobradar.pipeline import company_row, execute, resolution_batch
from jobradar.sheets import COMPANIES
from jobradar.workday import tenant_site

from test_pipeline import COMPANY, NOW, SETTINGS, MemorySheets, opportunity


class ActivationTests(unittest.IsolatedAsyncioTestCase):
    def test_observed_workday_identity_does_not_guess_regions(self):
        self.assertEqual(
            tenant_site("https://nvidia.wd5.myworkdayjobs.com/en-US/NVIDIAExternalCareerSite"),
            ("nvidia.wd5.myworkdayjobs.com", "wd5", "nvidia", "NVIDIAExternalCareerSite"),
        )
        self.assertEqual(
            tenant_site("https://wd5.myworkdaysite.com/recruiting/microchiphr/External"),
            ("wd5.myworkdaysite.com", "wd5", "microchiphr", "External"),
        )
        self.assertIsNone(tenant_site("https://nvidia.wd5.myworkdayjobs.com.example.org/Ext"))

    def test_known_board_precedes_generic_curated_homepage(self):
        indirect = replace(COMPANY, india_engineering_locations=("Pune",))
        direct = replace(indirect, company_id="direct", career_page="https://jobs.lever.co/test",
                         company_type="saas")
        self.assertEqual(resolution_batch([indirect, direct], 1), [direct])

    async def test_bootstrap_excludes_global_and_persists_unsupported_without_retry(self):
        curated = replace(COMPANY, india_engineering_locations=("Pune",))
        global_lead = replace(COMPANY, company_id="global", name="Global",
                              official_website="https://example.org")
        store = MemorySheets()
        store.rows[COMPANIES].append((1, company_row(global_lead)))
        with patch("jobradar.pipeline.india_bootstrap", return_value=[curated]), patch(
            "jobradar.pipeline.resolve", side_effect=UnsupportedPlatform("workday"),
        ) as resolve:
            await execute(store, SETTINGS, "bootstrap", "sheet", http=object(), now=NOW)
            result = await execute(store, SETTINGS, "bootstrap", "sheet", http=object(), now=NOW + timedelta(days=2))
        self.assertEqual(resolve.await_count, 1)
        metrics = json.loads(result["Coverage Metrics"])
        self.assertEqual(metrics["unsupported"], 1)
        self.assertEqual(metrics["curated_resolution_due"], 0)
        self.assertEqual(metrics["unresolved"], 1)

    async def test_multi_batch_reloads_durable_state_and_stops_when_drained(self):
        store = MemorySheets()
        store.load = Mock()
        coverage = {
            "active": 41, "active_verified_indian": 39, "unsupported": 1,
            "unresolved": 10, "policy_blocked_registered": 2, "resolution": {"selected": 4},
        }
        results = [{"Coverage Metrics": json.dumps(coverage | {"curated_resolution_due": due})}
                   for due in (3, 0)]
        output = io.StringIO()
        with patch("jobradar.cli.execute", new=AsyncMock(side_effect=results)) as execute_batch, redirect_stdout(output):
            self.assertEqual(await activate_curated(store, SETTINGS, "sheet", 12, False), 0)
        self.assertEqual(execute_batch.await_count, 2)
        store.load.assert_called_once_with()
        self.assertEqual(json.loads(output.getvalue().splitlines()[-1])["active_after"], 41)

    async def test_relevant_detail_first_and_old_unseen_posting_skips_detail(self):
        company = replace(COMPANY, ats_platform="greenhouse", monitoring_status="active")
        store = MemorySheets()
        store.rows[COMPANIES].append((1, company_row(company)))
        jobs = [
            opportunity(job_id="ambiguous", ats_job_id="01", location="London", description=""),
            opportunity(job_id="pune", ats_job_id="02", location="Pune", description=""),
            opportunity(job_id="old", ats_job_id="03", published_at=NOW - timedelta(days=7), description=""),
            opportunity(job_id="senior", ats_job_id="04", title="Staff Software Engineer", description=""),
        ]

        async def detail(job, *args):
            return replace(job, description="Java backend application engineering")

        settings = replace(SETTINGS, polling=replace(SETTINGS.polling, greenhouse_detail_budget=1))
        with patch("jobradar.pipeline.adapter_for", return_value=SimpleNamespace(fetch=AsyncMock(return_value=jobs))), patch(
            "jobradar.pipeline.greenhouse_detail", side_effect=detail,
        ) as get_detail:
            result = await execute(store, settings, "verify-jobs", "sheet", dry_run=True, http=object(), now=NOW)
        self.assertEqual([call.args[0].job_id for call in get_detail.await_args_list], ["pune"])
        metrics = json.loads(result["Coverage Metrics"])
        self.assertEqual(metrics["publication_availability"]["detail_deferred"], 1)
        self.assertEqual(metrics["complete_scans"], 0)
        self.assertEqual(metrics["partial_scans"], 1)
