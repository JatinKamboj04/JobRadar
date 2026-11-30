"""Live checks against the configured private spreadsheet and Telegram chat."""

import os

import pytest

from jobradar.cli import main
from jobradar.config import Credentials
from jobradar.sheets import CONFIG, HEADERS, Sheets

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(os.environ.get("JOBRADAR_LIVE_TESTS") != "1", reason="live integration is opt-in"),
]


def test_sheets_initialization_is_repeatable():
    assert main(["init"]) == 0
    assert main(["init"]) == 0
    store = Sheets.connect(Credentials.from_environment(os.environ))
    store.load()
    for name, columns in HEADERS.items():
        assert set(columns) <= set(store.columns[name])
    keys = [row.get("Key") for _, row in store.rows[CONFIG]]
    for key in ("scoring.skills", "freshness.job_lookback_hours", "freshness.fresh_job_hours",
                "freshness.include_unknown_posted_date", "polling.execution_deadline_seconds"):
        assert keys.count(key) == 1


def test_telegram_delivers_a_test_message():
    assert main(["test-telegram"]) == 0
