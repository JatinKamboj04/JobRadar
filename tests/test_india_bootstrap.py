"""India-first intake, scheduling and freshness provenance."""

import json
import unittest
from dataclasses import replace
from datetime import timedelta
from unittest.mock import patch

from jobradar.adapters import board, normalized
from jobradar.bootstrap import india_bootstrap
from jobradar.discovery import DIRECTORY_SOURCE
from jobradar.pipeline import Registry, company_row, execute, resolution_batch
from jobradar.sheets import COMPANIES, JOBS, QUEUE
from test_pipeline import COMPANY, MemorySheets, MockHTTP, NOW, SETTINGS


class BootstrapTests(unittest.IsolatedAsyncioTestCase):
    def test_manifest_has_evidence_and_never_marks_a_board_validated(self):
        companies = list(india_bootstrap(NOW))
        self.assertGreaterEqual(len(companies), 12)
        self.assertEqual(len({company.company_id for company in companies}), len(companies))
        self.assertTrue(all(company.discovery_evidence and company.india_engineering_locations for company in companies))
        self.assertTrue(all(company.monitoring_status == "unresolved" and company.ats_endpoint is None for company in companies))
        self.assertEqual(next(company for company in companies if company.name == "NVIDIA").ats_platform, "workday")

    def test_verified_cohort_gets_majority_and_lower_priority_makes_progress(self):
        local = [replace(COMPANY, company_id=f"local-{i}", india_engineering_locations=("Pune",))
                 for i in range(12)]
        global_leads = [replace(COMPANY, company_id=f"remote-{i}", discovery_source=DIRECTORY_SOURCE)
                        for i in range(100)]
        batch = resolution_batch(global_leads + local, 12)
        self.assertEqual(sum(item.company_id.startswith("local-") for item in batch), 9)
        self.assertEqual(sum(item.company_id.startswith("remote-") for item in batch), 3)

    def test_seed_enriches_matching_registry_row_without_duplicating_it(self):
        seed = next(iter(india_bootstrap(NOW)))
        previous = replace(seed, india_engineering_locations=(), geography="Unknown", discovery_source=DIRECTORY_SOURCE,
                           verification_status="lead", next_scan_at=NOW + timedelta(days=1))
        registry = Registry([(1, company_row(previous))])
        updated = registry.register(seed)
        self.assertEqual(len(registry.companies), 1)
        self.assertEqual(updated.india_engineering_locations, seed.india_engineering_locations)
        self.assertIsNone(updated.next_scan_at)

    async def test_manual_backfill_checkpoints_registry_without_opportunities_or_messages(self):
        store = MemorySheets()
        candidate = next(iter(india_bootstrap(NOW)))
        platform, endpoint = board(candidate.career_page)
        resolved = replace(candidate, ats_platform=platform, ats_endpoint=endpoint, monitoring_status="active")
        with patch("jobradar.pipeline.india_bootstrap", return_value=[candidate]), \
                patch("jobradar.pipeline.resolve", return_value=(resolved, [])) as resolver:
            summary = await execute(store, SETTINGS, "bootstrap", "sheet", http=MockHTTP({}), now=NOW)
            await execute(store, SETTINGS, "bootstrap", "sheet", http=MockHTTP({}), now=NOW)
        resolver.assert_awaited_once()
        self.assertEqual(store.rows[JOBS], [])
        self.assertEqual(store.rows[QUEUE], [])
        self.assertEqual(store.rows[COMPANIES][0][1]["ATS Endpoint"], endpoint)
        self.assertEqual(json.loads(summary["Coverage Metrics"])["resolved_ats_endpoints"], 1)

    async def test_freshness_audit_uses_original_publication_and_remains_read_only(self):
        store = MemorySheets()
        candidate = next(iter(india_bootstrap(NOW)))
        platform, endpoint = board(candidate.career_page)
        company = replace(candidate, ats_platform=platform, ats_endpoint=endpoint, monitoring_status="active")
        store.rows[COMPANIES].append((1, company_row(company)))
        old = normalized(company, NOW, "123", "Software Engineer II", "Java", "Bengaluru",
                         "https://example.com/job", publication="2025-12-27T00:00:00Z",
                         modification=NOW.isoformat())
        with patch("jobradar.pipeline.adapter_for") as adapter:
            from unittest.mock import AsyncMock
            adapter.return_value.fetch = AsyncMock(return_value=[old])
            result = await execute(store, SETTINGS, "scan", "sheet", http=MockHTTP({}), now=NOW, dry_run=True)
        coverage = json.loads(result["Coverage Metrics"])
        [rejection] = coverage["freshness_rejections"]
        self.assertEqual(coverage["matching_before_freshness"], 1)
        self.assertEqual(coverage["matching_after_freshness"], 0)
        self.assertTrue(rejection["publication_date"].startswith("2025-12-27"))
        self.assertEqual(rejection["publication_source"], "Greenhouse inventory first_published")
        self.assertEqual(rejection["date_precision"], "timestamp")
        self.assertEqual(store.rows[JOBS], [])
