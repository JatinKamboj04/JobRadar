import io
import os
import unittest
from contextlib import redirect_stderr
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from jobradar.cli import main
from jobradar.config import CREDENTIAL_NAMES, ConfigurationError, Credentials, load_settings
from jobradar.models import Job, format_timestamp


class FoundationTests(unittest.TestCase):
    def test_profile_override_preserves_defaults(self):
        with TemporaryDirectory() as folder:
            config = Path(folder) / "override.toml"
            config.write_text('[profile]\ncities = ["Pune"]\n', encoding="utf-8")
            settings = load_settings(config)
        self.assertEqual(settings.profile.cities, ("Pune",))
        self.assertEqual(settings.scoring.skills, 35)
        self.assertIn("Kafka", settings.profile.adjacent_knowledge)
        self.assertNotIn("Kafka", settings.profile.primary_skills)

    def test_invalid_settings(self):
        overrides = ["[scoring]\nskills = 50", "[polling]\nconcurrency = true",
                     "[profile]\nextended_experience = [4, 6]"]
        with TemporaryDirectory() as folder:
            for override in overrides:
                with self.subTest(override=override):
                    config = Path(folder) / "override.toml"
                    config.write_text(override, encoding="utf-8")
                    with self.assertRaises(ConfigurationError):
                        load_settings(config)

    def test_posted_date_remains_unknown(self):
        job = Job(
            job_id="test-job", company_id="test-company", company_name="Test Company",
            title="Backend Engineer", description="", source_url="https://example.com/job",
            first_detected_at=datetime(2026, 1, 1, tzinfo=UTC),
        )
        self.assertIsNone(job.posted_date)
        self.assertEqual(format_timestamp(job.first_detected_at), "2026-01-01T05:30:00+05:30")
        self.assertEqual(format_timestamp(job.added_at), "Unknown")

    def test_doctor_redacts_credentials(self):
        credentials = dict.fromkeys(CREDENTIAL_NAMES, "redaction-sentinel")
        stderr = io.StringIO()
        with patch.dict(os.environ, credentials, clear=True), redirect_stderr(stderr):
            self.assertEqual(main(["doctor"]), 1)
        self.assertIn("GOOGLE_SERVICE_ACCOUNT_JSON", stderr.getvalue())
        self.assertNotIn("redaction-sentinel", stderr.getvalue())
        self.assertNotIn("redaction-sentinel", repr(Credentials.from_environment(credentials)))

    def test_doctor_reports_missing_credentials(self):
        stderr = io.StringIO()
        with patch.dict(os.environ, clear=True), redirect_stderr(stderr):
            self.assertEqual(main(["doctor"]), 1)
        for name in CREDENTIAL_NAMES:
            self.assertIn(name, stderr.getvalue())
