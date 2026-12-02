"""Command-line interface for JobRadar."""

import argparse
import asyncio
import json
import logging
import os
import sys
import tempfile
from contextlib import contextmanager, nullcontext
from hashlib import sha256
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfoNotFoundError

from jobradar.config import ConfigurationError, Credentials, load_settings
from jobradar.gmail import Gmail, GmailError
from jobradar.models import format_timestamp
from jobradar.pipeline import configuration_rows, execute, stored_settings
from jobradar.sheets import CONFIG, EMAIL_LEADS, EMAIL_STATE, HEADERS, Sheets, SheetsError
from jobradar.telegram import TelegramError, send


COMMANDS = {
    "init": "Initialize the Google Sheets schema.",
    "bootstrap": "Import curated India employer evidence and activate resumable batches.",
    "discover": "Discover companies independently of job monitoring.",
    "gmail-scan": "Process subscribed alerts from the dedicated Gmail label.",
    "lead-scan": "Validate official vacancy links from a local CSV or saved alert.",
    "scan": "Scan companies for vacancies.",
    "run": "Run scheduled discovery, scans, and notifications.",
    "test-telegram": "Send a Telegram test notification.",
    "verify-jobs": "Verify the status of previously detected jobs.",
    "probe-sources": "Validate official job boards and report request diagnostics.",
    "workday-alert-links": "Extract direct vacancy links from a saved employer alert.",
    "probe-workday": "Check robots policy for registered Workday tenants.",
    "probe-india": "Verify the public India discovery sources.",
    "watch": "Continuously poll from a local terminal.",
}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="jobradar", description=__doc__)
    parser.add_argument("--config", type=Path, help="Path to a TOML configuration override.")
    commands = parser.add_subparsers(dest="command", required=True)
    benchmark = commands.add_parser("benchmark", help="Compare a verified market sample with a Sheets CSV export.")
    benchmark.add_argument("reference", type=Path)
    benchmark.add_argument("results", type=Path)
    commands.add_parser("doctor", help="Validate local settings and credential presence.")
    for name, help_text in COMMANDS.items():
        command = commands.add_parser(name, help=help_text)
        if name in {"run", "bootstrap", "scan", "lead-scan", "gmail-scan"}:
            command.add_argument("--dry-run", action="store_true", help="Disable Sheets writes and Telegram sends.")
        if name == "gmail-scan":
            command.add_argument("--limit", type=int, default=15, help="Maximum alert messages in one batch (1–30).")
        if name == "bootstrap":
            command.add_argument("--batches", type=int, default=1, help="Maximum activation batches (1–24).")
        if name == "probe-workday":
            command.add_argument("--production", action="store_true", help="Read the actual Sheets employer registry.")
            command.add_argument("--offset", type=int, default=0)
            command.add_argument("--limit", type=int, default=15)
        if name in {"lead-scan", "workday-alert-links"}:
            command.add_argument("file", type=Path)
    args = parser.parse_args(argv)
    if args.command == "gmail-scan" and not 1 <= args.limit <= 30:
        parser.error("Gmail scan limit must be between 1 and 30.")
    if args.command == "bootstrap" and (
        not 1 <= args.batches <= 24 or args.dry_run and args.batches != 1
    ):
        parser.error("Bootstrap supports 1–24 persisted batches or one dry-run batch.")

    if args.command == "workday-alert-links":
        from jobradar.bootstrap import india_bootstrap
        from jobradar.leads import read_leads
        from jobradar.workday import alert_vacancies

        try:
            urls = read_leads(args.file)
        except (OSError, ValueError, LookupError, TypeError):
            print("Unable to load saved alert or official-link CSV.", file=sys.stderr)
            return 2
        records = alert_vacancies(urls, india_bootstrap(datetime.now(UTC)))
        print(json.dumps({"links_extracted": len(records), "vacancies_fetched": 0, "records": records}))
        return 0

    if args.command == "benchmark":
        from jobradar.benchmark import report

        try:
            result = report(args.reference, args.results)
        except (OSError, ValueError) as error:
            print(f"Benchmark failed: {str(error) if isinstance(error, ValueError) else 'Unable to read CSV input.'}", file=sys.stderr)
            return 2
        print(json.dumps(result, ensure_ascii=False))
        return 0

    try:
        settings = load_settings(args.config)
    except ConfigurationError as error:
        print(error, file=sys.stderr)
        return 2

    if args.command == "probe-sources":
        return asyncio.run(probe(settings))
    if args.command == "probe-workday":
        from jobradar.workday import probe_workday, production_boards

        if args.offset < 0 or not 1 <= args.limit <= 20:
            parser.error("Workday probing requires a nonnegative offset and a limit between 1 and 20.")
        boards = None
        if args.production:
            credentials = Credentials.from_environment(os.environ)
            issues = credentials.issues(notifications_enabled=False)
            if issues:
                print("\n".join(issues), file=sys.stderr)
                return 1
            try:
                boards = production_boards(Sheets.connect(credentials))
            except (SheetsError, ImportError) as error:
                print(str(error) if isinstance(error, SheetsError) else "Install JobRadar dependencies.", file=sys.stderr)
                return 1
        return asyncio.run(probe_workday(settings, boards, args.offset, args.limit))
    if args.command == "probe-india":
        return asyncio.run(probe_india(settings))
    credentials = Credentials.from_environment(os.environ)
    sheets_enabled = args.command != "test-telegram"
    needs_telegram = args.command in {"test-telegram", "doctor"} and (
        args.command == "test-telegram" or settings.notifications.enabled
    )
    issues = credentials.issues(notifications_enabled=needs_telegram, sheets_enabled=sheets_enabled)
    if sheets_enabled:
        try:
            from google.auth.transport.requests import AuthorizedSession
        except ImportError:
            issues.append("Google authentication dependencies are missing. Install JobRadar with pip.")
    try:
        format_timestamp(datetime.now(UTC))
    except ZoneInfoNotFoundError:
        issues.append("Asia/Kolkata timezone data is unavailable. Install system timezone data or tzdata.")
    if issues:
        for issue in issues:
            print(issue, file=sys.stderr)
        return 1
    if args.command == "doctor":
        print("Local configuration and credential checks passed.")
        return 0

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
    logging.getLogger("google").setLevel(logging.CRITICAL)
    logging.getLogger("urllib3").setLevel(logging.CRITICAL)
    def sender(message):
        return send(credentials.bot_token, credentials.chat_id, message)

    try:
        if args.command == "test-telegram":
            sender(f"JobRadar test notification · {format_timestamp(datetime.now(UTC))} IST")
            print("Telegram test notification delivered.")
            return 0
        dry_run = getattr(args, "dry_run", False)
        lock = nullcontext() if dry_run else local_writer(credentials.sheet_id)
        with lock:
            return operate(args, credentials, sender, dry_run)
    except (ConfigurationError, GmailError, SheetsError, TelegramError) as error:
        print(error, file=sys.stderr)
        return 1
    except (ValueError, TypeError, KeyError):
        print("Invalid durable state or external response. Review the worksheet schema.", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130


@contextmanager
def local_writer(sheet_id):
    # GitHub Actions supplies its own repository-wide concurrency group.
    if os.name != "posix":
        yield
        return
    import fcntl

    digest = sha256(sheet_id.encode()).hexdigest()
    path = Path(tempfile.gettempdir()) / f"jobradar-{os.getuid()}-{digest}.lock"
    flags = os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW
    with os.fdopen(os.open(path, flags, 0o600), "r+") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SheetsError("A JobRadar writer is already running on this machine.") from None
        yield


def operate(args, credentials, sender, dry_run):
    store = Sheets.connect(credentials)
    store.load(initialize=args.command == "init")
    if args.command == "init":
        present = {row.get("Key") for _, row in store.rows[CONFIG]}
        defaults = [row for row in configuration_rows() if row["Key"] not in present]
        if defaults:
            store.batch([store.append(CONFIG, defaults)])
        print("Google Sheets schema and configuration initialized.")
        return 0
    optional = {EMAIL_STATE, EMAIL_LEADS} if args.command != "gmail-scan" else set()
    if not dry_run and any(not set(labels) <= set(store.columns.get(name, []))
                           for name, labels in HEADERS.items() if name not in optional):
        raise SheetsError("Run init to create or migrate the JobRadar worksheets.")
    if args.command == "watch":
        return asyncio.run(watch(store, args.config, credentials, sender))
    settings = stored_settings(store, args.config)
    if settings.notifications.enabled and not dry_run and args.command != "bootstrap":
        issues = credentials.issues(notifications_enabled=True, sheets_enabled=False)
        if issues:
            raise ConfigurationError(" ".join(issues))
    if args.command == "bootstrap":
        return asyncio.run(activate_curated(store, settings, credentials.sheet_id, args.batches, dry_run))
    gmail_batch = None
    if args.command == "gmail-scan":
        completed = {row["Message Key"] for _, row in store.rows[EMAIL_STATE]
                     if row.get("Message Key") and row.get("Status") != "retry"}
        gmail_batch = Gmail.connect(os.environ).batch(completed, args.limit)
    lead_urls = None
    if args.command == "lead-scan":
        from jobradar.leads import read_leads

        try:
            lead_urls = read_leads(args.file)
        except (OSError, ValueError, LookupError, TypeError):
            print("Unable to load lead file. Use a local .eml or CSV with an official_url column.", file=sys.stderr)
            return 2
    summary = asyncio.run(execute(store, settings, args.command, credentials.sheet_id,
                                  sender=sender, dry_run=dry_run,
                                  lead_urls=lead_urls, gmail_batch=gmail_batch))
    print(json.dumps(summary, ensure_ascii=False))
    return 1 if summary["Notification Status"].split(", ")[-1] != "0 failed" else 0


async def activate_curated(store, settings, sheet_id, batches, dry_run):
    from jobradar.pipeline import Registry, coverage_report
    from jobradar.sheets import COMPANIES

    before = coverage_report(Registry(store.rows[COMPANIES]), datetime.now(UTC))
    for iteration in range(batches):
        if iteration:
            store.load()
        summary = await execute(store, settings, "bootstrap", sheet_id, dry_run=dry_run)
        print(json.dumps(summary, ensure_ascii=False), flush=True)
        coverage = json.loads(summary["Coverage Metrics"])
        if not coverage["curated_resolution_due"] or not coverage["resolution"]["selected"]:
            break
    print(json.dumps({
        "event": "curated_activation_summary", "batches": iteration + 1, "dry_run": dry_run,
        "curated_due_remaining": coverage["curated_resolution_due"],
        "active_before": before["active"], "active_after": coverage["active"],
        "active_verified_indian_before": before["active_verified_indian"],
        "active_verified_indian_after": coverage["active_verified_indian"],
        "unsupported": coverage["unsupported"], "unresolved": coverage["unresolved"],
        "policy_blocked": coverage["policy_blocked_registered"],
    }), flush=True)
    return 0


async def watch(store, config, credentials, sender):
    while True:
        try:
            store.load()
            settings = stored_settings(store, config)
            if settings.notifications.enabled:
                issues = credentials.issues(notifications_enabled=True, sheets_enabled=False)
                if issues:
                    raise ConfigurationError(" ".join(issues))
            summary = await execute(store, settings, "run", credentials.sheet_id, sender=sender)
            print(json.dumps(summary, ensure_ascii=False), flush=True)
            interval = 60 * min(settings.polling.job_minutes, settings.polling.company_minutes,
                                settings.polling.remote_minutes, settings.polling.closure_minutes)
        except SheetsError as error:
            logging.getLogger("jobradar").warning("watch_storage_failure reason=%s", error)
            interval = 60
        await asyncio.sleep(interval)


async def probe(settings):
    from jobradar.adapters import BoardConfigurationError, board, greenhouse_detail
    from jobradar.discovery import SEEDS, company_candidate, resolve
    from jobradar.http import (
        BudgetExceeded, ConnectionFailure, DNSFailure, HTTP, HTTPStatusError,
        RequestTimeout, RobotsRejected, RobotsUnavailable, SourceError, diagnostic_url,
    )

    # Diagnostic boards are separate from the production bootstrap registry.
    boards = (*SEEDS,
              ("Zoox", "https://zoox.com", "https://jobs.lever.co/zoox", "technology"),
              ("SmartRecruiters", "https://www.smartrecruiters.com",
               "https://careers.smartrecruiters.com/smartrecruiters", "technology"))
    polling = settings.polling
    hard_failures = total_jobs = 0
    degraded = {}
    now = datetime.now(UTC)

    for name, website, career, category in boards:
        platform, endpoint = board(career)
        context = {"company": name, "ats": platform}
        last_attempt = {}

        def observe(attempt):
            last_attempt.update(attempt)
            print(json.dumps(context | attempt), flush=True)

        http = HTTP(polling.concurrency, polling.request_timeout_seconds, polling.per_domain_interval_seconds,
                    budget=polling.request_budget, deadline=polling.execution_deadline_seconds,
                    observe=observe, response_mib=polling.response_mib,
                    ats_response_mib=polling.ats_response_mib)
        company = company_candidate(name, website, "Probe", now, career, category)
        try:
            validated, jobs = await resolve(company, http, now)
            if platform == "greenhouse" and jobs:
                await greenhouse_detail(jobs[0], validated, http, now)
        except (SourceError, ValueError, TypeError, AttributeError, KeyError, IndexError, RecursionError) as error:
            if isinstance(error, RobotsRejected):
                outcome = "policy_blocked"
            elif isinstance(error, RobotsUnavailable):
                outcome = "provider_unavailable"
            elif isinstance(error, (DNSFailure, ConnectionFailure, RequestTimeout, BudgetExceeded)):
                outcome = "transient_failure"
            elif isinstance(error, HTTPStatusError) and (
                error.status in {408, 429} or 500 <= error.status <= 599
            ):
                outcome = "transient_failure"
            elif isinstance(error, HTTPStatusError) and error.status in {401, 403, 404, 410}:
                outcome = "provider_unavailable"
            elif isinstance(error, (BoardConfigurationError, HTTPStatusError)):
                outcome = "configuration_error"
            else:
                outcome = "implementation_error"
            hard_failures += outcome in {"configuration_error", "implementation_error"}
            degraded[name] = outcome
            count = None
            result = {
                "outcome": outcome, "exception_type": type(error).__name__,
                "message": str(error) if isinstance(error, SourceError) else "Unexpected job board response schema.",
            }
        else:
            count = len(jobs)
            total_jobs += count
            result = {"outcome": "ok" if count else "empty", "exception_type": None, "message": None}
        print(json.dumps(context | result | {
            "event": "board_probe", "url": diagnostic_url(endpoint), "jobs_retrieved": count,
            "last_request_url": last_attempt.get("url"),
            "last_request_stage": last_attempt.get("stage"),
            "http_status": last_attempt.get("http_status"),
        }), flush=True)
    passed = not hard_failures and total_jobs > 0
    print(json.dumps({"event": "ats_probe_summary", "passed": passed,
                      "jobs_retrieved": total_jobs, "degraded_providers": degraded}), flush=True)
    return 0 if passed else 1


async def probe_india(settings):
    from jobradar.http import (
        BudgetExceeded, ConnectionFailure, DNSFailure, HTTP, HTTPStatusError,
        RequestTimeout, ResponseParseError, RobotsRejected, RobotsUnavailable, SourceError,
    )
    from jobradar.india import CITIES, INDIA_TECH, appsutra_employers, city_employers, elevation_employers

    polling = settings.polling
    now = datetime.now(UTC)
    operations = [(city, city_employers, (city,)) for city in CITIES]
    operations[:0] = [("Elevation Capital", elevation_employers, ()), ("AppSutra", appsutra_employers, ())]
    operations.append((INDIA_TECH, city_employers, (INDIA_TECH,)))
    total = hard_failures = 0
    degraded = {}
    def observe(attempt):
        last_attempt.update(attempt)
        print(json.dumps({"source": label} | attempt), flush=True)

    http = HTTP(polling.concurrency, polling.request_timeout_seconds, polling.per_domain_interval_seconds,
                budget=polling.request_budget, deadline=polling.execution_deadline_seconds,
                response_mib=polling.response_mib, ats_response_mib=polling.ats_response_mib, observe=observe)
    for label, operation, arguments in operations:
        last_attempt = {}
        metrics = {}
        try:
            options = {"metrics": metrics} if label == "Elevation Capital" else {}
            companies, offset = await operation(http, now, *arguments, **options)
        except (SourceError, ValueError, TypeError, AttributeError) as error:
            if isinstance(error, RobotsRejected):
                outcome = "policy_blocked"
            elif isinstance(error, (RobotsUnavailable, HTTPStatusError, DNSFailure, RequestTimeout,
                                    ConnectionFailure, BudgetExceeded)):
                outcome = "provider_unavailable"
                if isinstance(error, HTTPStatusError) and error.status == 400:
                    outcome = "configuration_error"
            elif isinstance(error, (ResponseParseError, ValueError, TypeError, AttributeError)):
                outcome = "parsing_error"
            else:
                outcome = "failed"
            hard_failures += outcome in {"parsing_error", "configuration_error", "failed"}
            degraded[label] = outcome
            count = offset = None
            message = str(error) if isinstance(error, SourceError) else "Unexpected discovery response."
            exception = type(error).__name__
            http_status = getattr(error, "status", last_attempt.get("http_status"))
        else:
            count = len(companies)
            total += count
            outcome = "ok" if count else "empty"
            message = exception = None
            http_status = last_attempt.get("http_status")
        print(json.dumps({"event": "india_source_probe", "source": label, "outcome": outcome,
                          "leads": count, "next_offset": offset, "exception_type": exception,
                          "message": message, "last_request": last_attempt or None,
                          "http_status": http_status,
                          "profiles": metrics}), flush=True)
    passed = not hard_failures and total > 0
    print(json.dumps({"event": "india_probe_summary", "passed": passed, "leads": total,
                      "degraded_sources": degraded}), flush=True)
    return 0 if passed else 1
