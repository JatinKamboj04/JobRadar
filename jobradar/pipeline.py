"""Sheets-backed discovery, scan orchestration, and job lifecycle."""

import asyncio
import json
import logging
import re
from collections import Counter
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

from jobradar.adapters import board, greenhouse_detail, identifier, optional_url
from jobradar.config import ConfigurationError, load_settings
from jobradar.bootstrap import india_bootstrap
from jobradar.discovery import DIRECTORY_SOURCE, SEEDS, UnsupportedPlatform, adapter_for, company_candidate, directory, domain, employer_name, remote_feed, resolve
from jobradar.freshness import Freshness, display_publication, freshness, parse_publication
from jobradar.http import BudgetExceeded, HTTP, RobotsRejected, RobotsUnavailable, SourceError
from jobradar.india import CITIES, INDIA_TECH, appsutra_employers, city_employers, elevation_employers
from jobradar.matching import ROLE, enrich, exclusions, score
from jobradar.models import Company, format_timestamp
from jobradar.sheets import COMPANIES, CONFIG, EMAIL_LEADS, EMAIL_STATE, JOBS, LOGS, QUEUE, STATE
from jobradar.telegram import drain, message_for

LOG = logging.getLogger("jobradar")
INDIA_ENGINEERING_PATTERNS = {
    "Pune": re.compile(r"\b(?:pune|hinjawadi|hinjewadi|pimpri[- ]chinchwad)\b", re.I),
    "Bengaluru": re.compile(r"\b(?:bengaluru|bangalore)\b", re.I),
}
PARTIAL_PLATFORMS = {"jsonld", "teamtailor", "employer_feed", "personio"}

OFFICIAL_PLATFORMS = {"greenhouse", "lever", "ashby", "smartrecruiters", "recruitee", "workable", "teamtailor", "jsonld", "personio", "employer_feed"}


def supported_career(company):
    url = optional_url(company.career_page)
    return board(url) if url else None


def timestamp(value):
    if isinstance(value, str) and value and value != "Unknown":
        try:
            result = datetime.fromisoformat(value)
            return result.astimezone(UTC) if result.utcoffset() is not None else None
        except ValueError:
            return None
    return None


def due(value, now):
    parsed = timestamp(value)
    return parsed is None or parsed <= now


def configuration_rows():
    from importlib.resources import files
    import tomllib

    sections = tomllib.loads(files("jobradar.config").joinpath("defaults.toml").read_text())
    return [
        {"Key": f"{section}.{key}", "JSON Value": json.dumps(value)}
        for section, items in sections.items() for key, value in items.items()
    ]


def stored_settings(store, path):
    overrides = {}
    for _, row in store.rows[CONFIG]:
        key = row.get("Key", "")
        if not isinstance(key, str) or key.startswith("system.") or "." not in key:
            continue
        section, field = key.split(".", 1)
        try:
            overrides.setdefault(section, {})[field] = json.loads(str(row["JSON Value"]))
        except (KeyError, ValueError):
            raise ConfigurationError("A Configuration sheet value is missing or invalid JSON.") from None
    return load_settings(path, overrides)


def unpack_company(row):
    return Company(
        company_id=row["Company ID"], name=row["Company Name"], official_website=row.get("Official Website") or "",
        discovery_source=row.get("Discovery Source") or "Registry", discovery_confidence=float(row.get("Discovery Confidence") or 0),
        last_closure_at=timestamp(row.get("Last Closure Verification")),
        career_page=row.get("Career Page") or None, ats_platform=row.get("ATS Platform") or None,
        ats_endpoint=row.get("ATS Endpoint") or None, company_type=row.get("Company Type") or None,
        added_at=timestamp(row.get("Company Added Date")), last_scanned_at=timestamp(row.get("Last Scanned")),
        next_scan_at=timestamp(row.get("Next Scan")), active_jobs=int(row["Active Jobs"]) if row.get("Active Jobs") not in (None, "") else None,
        consecutive_failures=int(row.get("Consecutive Failures") or 0),
        discovery_evidence=row.get("Discovery Evidence"),
        detail_cursor=str(row.get("Detail Cursor") or ""),
        last_resolution_at=timestamp(row.get("Last Resolution Attempt")),
        india_engineering_locations=tuple(filter(None, str(row.get("India Engineering Locations") or "").split(", "))),
        verification_status=row.get("Employer Verification") or "lead",
        india_remote_evidence=row.get("India Remote Evidence") is True,
        geography=row.get("Geography") or "Unknown",
        classification_confidence=row.get("Classification Confidence") or None,
        monitoring_tier=row.get("Monitoring Tier") or "auto",
        monitoring_status=row.get("Monitoring Status") or "unresolved", last_error=row.get("Last Error") or None,
    )


def company_row(company):
    return {
        "Company ID": company.company_id, "Company Name": company.name, "Official Website": company.official_website,
        "Career Page": company.career_page, "ATS Platform": company.ats_platform, "ATS Endpoint": company.ats_endpoint,
        "Company Type": company.company_type, "Discovery Source": company.discovery_source,
        "Discovery Confidence": company.discovery_confidence, "Company Added Date": format_timestamp(company.added_at),
        "Last Scanned": format_timestamp(company.last_scanned_at),
        "Last Closure Verification": format_timestamp(company.last_closure_at), "Next Scan": format_timestamp(company.next_scan_at),
        "Active Jobs": company.active_jobs, "Consecutive Failures": company.consecutive_failures,
        "Monitoring Status": company.monitoring_status, "Last Error": company.last_error,
        "Geography": company.geography, "Classification Confidence": company.classification_confidence,
        "Monitoring Tier": company.monitoring_tier, "Discovery Evidence": company.discovery_evidence,
        "Detail Cursor": company.detail_cursor,
        "Last Resolution Attempt": format_timestamp(company.last_resolution_at),
        "India Engineering Locations": ", ".join(company.india_engineering_locations),
        "Employer Verification": company.verification_status,
        "India Remote Evidence": company.india_remote_evidence,
        "Classification Review": "Review" if not company.company_type or company.company_type == "unknown"
        or (company.classification_confidence or 0) < .7 else "",
    }


class Registry:
    def __init__(self, entries):
        self.original = {row["Company ID"]: index for index, row in entries if row.get("Company ID")}
        self.companies = {row["Company ID"]: unpack_company(row) for _, row in entries if row.get("Company ID")}
        self.domains = {domain(company.official_website): company.company_id for company in self.companies.values() if company.official_website}
        self.names = {}
        for company in self.companies.values():
            self.names.setdefault(employer_name(company.name), set()).add(company.company_id)
        self.changed = {}

    def register(self, candidate):
        host = domain(candidate.official_website)
        name = employer_name(candidate.name)
        candidate_id = self.domains.get(host) or (
            candidate.company_id if candidate.company_id in self.companies else None
        )
        matches = self.names.get(name, set())
        if not candidate_id and len(matches) == 1:
            previous = self.companies[next(iter(matches))]
            if not host or not previous.official_website:
                candidate_id = previous.company_id
        if candidate_id:
            previous = self.companies[candidate_id]
            if candidate.india_engineering_locations and not previous.india_engineering_locations:
                unresolved = previous.monitoring_status == "unresolved"
                previous = replace(previous, india_engineering_locations=candidate.india_engineering_locations,
                                   verification_status=candidate.verification_status,
                                   geography=candidate.geography, discovery_evidence=candidate.discovery_evidence,
                                   discovery_source=candidate.discovery_source,
                                   discovery_confidence=candidate.discovery_confidence,
                                   company_type=candidate.company_type if previous.company_type in {None, "unknown"} else previous.company_type,
                                   classification_confidence=candidate.classification_confidence if previous.company_type
                                   in {None, "unknown"} else previous.classification_confidence,
                                   career_page=candidate.career_page if unresolved else previous.career_page,
                                   next_scan_at=None if unresolved else previous.next_scan_at)
                self.save(previous)
            if (candidate.discovery_source == "India verified bootstrap"
                    and previous.monitoring_status in {"unresolved", "unsupported"}
                    and previous.ats_platform == "workday"
                    and host and host == domain(previous.official_website)):
                from jobradar.workday import tenant_site

                if not tenant_site(previous.career_page):
                    if candidate.ats_platform == "workday" and tenant_site(candidate.career_page):
                        previous = replace(previous, career_page=candidate.career_page,
                                           discovery_evidence=candidate.discovery_evidence or previous.discovery_evidence)
                        self.save(previous)
                    elif host == "baxter.com" and domain(candidate.career_page) == "jobs.baxter.com":
                        previous = replace(previous, career_page=candidate.career_page, ats_platform=None,
                                           ats_endpoint=None, next_scan_at=None, monitoring_status="unresolved",
                                           discovery_evidence=candidate.discovery_evidence or previous.discovery_evidence)
                        self.save(previous)
            if (candidate.discovery_source == "India verified bootstrap"
                    and previous.monitoring_status in {"unresolved", "unsupported"}
                    and supported_career(candidate) and not supported_career(previous)):
                previous = replace(previous, career_page=candidate.career_page, ats_platform=candidate.ats_platform,
                                   monitoring_status="unresolved", next_scan_at=None, last_resolution_at=None)
                self.save(previous)
            if previous.monitoring_status == "unresolved" and (
                not previous.official_website and host or not previous.career_page and candidate.career_page
            ):
                previous = replace(previous, official_website=previous.official_website or candidate.official_website,
                                   career_page=previous.career_page or candidate.career_page,
                                   company_type=previous.company_type if previous.company_type not in {None, "unknown"} else candidate.company_type,
                                   discovery_source=candidate.discovery_source,
                                   discovery_confidence=max(previous.discovery_confidence, candidate.discovery_confidence),
                                   next_scan_at=None)
                self.save(previous)
            if previous.company_type in {None, "unknown"} and candidate.company_type not in {None, "unknown"}:
                previous = replace(previous, company_type=candidate.company_type,
                                   classification_confidence=candidate.classification_confidence)
                self.save(previous)
            if previous.geography == "Unknown" and candidate.geography != "Unknown":
                previous = replace(previous, geography=candidate.geography,
                                   discovery_evidence=candidate.discovery_evidence or previous.discovery_evidence)
                self.save(previous)
            return previous
        self.save(candidate)
        return candidate

    def save(self, company):
        self.companies[company.company_id] = company
        self.changed[company.company_id] = company
        if host := domain(company.official_website):
            self.domains[host] = company.company_id
        self.names.setdefault(employer_name(company.name), set()).add(company.company_id)

    def writes(self, store):
        new = []
        changes = []
        for key, company in self.changed.items():
            row = company_row(company)
            if key in self.original:
                changes.extend(store.update(COMPANIES, self.original[key], row))
            else:
                new.append(row)
        if new:
            changes.append(store.append(COMPANIES, new))
        return changes


def safe_source(url):
    return optional_url(url) or ""


def identity_keys(job):
    result = {"id:" + job.job_id}
    for raw in (job.official_apply_url, job.source_url):
        link = safe_source(raw)
        if not link or link == "https://himalayas.app/jobs":
            continue
        parts = urlsplit(link)
        if not parts.path.strip("/"):
            continue
        provider = board(link)
        if provider:
            platform, endpoint = provider
            segments = parts.path.strip("/").split("/")
            # ATS board paths and job paths share a prefix. Only key actual detail URLs.
            if platform == "greenhouse":
                job_ids = parse_qs(parts.query).get("gh_jid", [])
                if len(segments) >= 3 and segments[1] == "jobs":
                    job_ids.append(segments[2])
            elif platform in {"lever", "ashby"}:
                job_ids = segments[1:2]
            else:
                job_ids = []
            result.update(f"board:{endpoint}:{value}" for value in job_ids)
            if len(segments) == 1 and not job_ids:
                continue
        # An official source URL may be the board fallback.
        if raw == job.official_apply_url or job.ats_platform in {"Remotive", "Himalayas", "jsonld"}:
            result.add("url:" + link)
    return result


def job_row(job, match, now, age=Freshness.UNKNOWN):
    lower, upper = job.minimum_experience, job.maximum_experience
    experience = "Unknown"
    if lower is not None and upper is not None:
        experience = f"{lower:g}–{upper:g} years"
    elif lower is not None:
        experience = f"{lower:g}+ years"
    elif upper is not None:
        experience = f"Up to {upper:g} years"
    return {
        "Job ID": job.job_id, "Company": job.company_name, "Job Title": job.title,
        "Location": job.location or "Unknown", "Work Mode": job.work_mode.value,
        "Remote Eligibility": job.remote_eligibility.value, "Experience Required": experience,
        "Job Posted Date": display_publication(job) if not job.published_at or job.published_at <= now else "Unknown", "Freshness": age.value,
        "Job First Detected": format_timestamp(job.first_detected_at), "Job Added Date": format_timestamp(now),
        "Company Added Date": format_timestamp(job.company_added_at), "Match Score": match.score,
        "Priority": match.priority, "Matching Skills": ", ".join(match.matched), "Missing Skills": ", ".join(match.missing),
        "Match Explanation": match.explanation, "Official Apply Link": job.official_apply_url,
        "Source URL": job.source_url, "ATS Platform": job.ats_platform, "Job Status": job.status.value,
        "Last Verified": format_timestamp(job.last_verified_at), "Application Status": "Not Applied",
    }


class Opportunities:
    def __init__(self, store):
        self.store = store
        self.rows = {row["Job ID"]: (index, row) for index, row in store.rows[JOBS] if row.get("Job ID")}
        self.state = {row["Job ID"]: (index, row) for index, row in store.rows[STATE] if row.get("Job ID")}
        self.index = {}
        for job_id, (_, row) in self.rows.items():
            _, state = self.state.get(job_id, (None, {}))
            keys = set(json.loads(state.get("Identity Keys") or "[]")) | {"id:" + job_id}
            if link := safe_source(row.get("Official Apply Link")):
                keys.add("url:" + link)
            for key in keys:
                self.index.setdefault(key, set()).add(job_id)
        self.age_exclusions = 0
        self.unknown_dates = 0
        self.exclusion_counts = {}
        self.detection_ages = []
        self.new, self.new_states, self.updated, self.updated_states = {}, {}, {}, {}

    def can_merge_by_url(self, job, key):
        if job.ats_platform not in OFFICIAL_PLATFORMS:
            return True
        prior = self.updated.get(key) or self.new.get(key) or self.rows.get(key, (None, {}))[1]
        # The same link can point at a generic application form or be reused
        # after a requisition is replaced. Same-ATS native identities prevail.
        return prior.get("ATS Platform") != job.ats_platform

    def observe(self, job, company, settings, now):
        keys = identity_keys(job)
        direct = self.index.get("id:" + job.job_id, set())
        strong = set().union(*(self.index.get(key, set()) for key in keys if key.startswith("board:")))
        candidates = set().union(*(self.index.get(key, set()) for key in keys))
        matches = direct or strong or {
            key for key in candidates if self.can_merge_by_url(job, key)
        }
        if len(matches) > 1:
            LOG.warning("ambiguous_job_identity job_id=%s", job.job_id)
            return None, False, False
        key = next(iter(matches), job.job_id)
        prior = self.updated.get(key) or self.new.get(key) or self.rows.get(key, (None, {}))[1]
        age = freshness(job, now, settings.freshness)
        if age == Freshness.UNKNOWN:
            self.unknown_dates += 1
        if reasons := exclusions(job, company, settings.profile):
            for reason in reasons:
                self.exclusion_counts[reason] = self.exclusion_counts.get(reason, 0) + 1
            LOG.info("job_excluded job_id=%s reasons=%s", job.job_id, ", ".join(reasons))
            return key if prior else None, False, False
        if not prior and (age == Freshness.OLD or age == Freshness.UNKNOWN
                          and not settings.freshness.include_unknown_posted_date):
            self.age_exclusions += 1
            return None, False, False
        current_state = self.updated_states.get(key) or self.new_states.get(key) or self.state.get(key, (None, {}))[1]
        merged_keys = keys | set(json.loads(current_state.get("Identity Keys") or "[]"))
        for identity in merged_keys:
            self.index.setdefault(identity, set()).add(key)

        official = job.ats_platform in OFFICIAL_PLATFORMS
        if prior.get("ATS Platform") in OFFICIAL_PLATFORMS and not official:
            values = prior.copy()
            state = current_state | {"Job ID": key, "Identity Keys": json.dumps(sorted(merged_keys))}
        else:
            values = job_row(job, score(job, company, settings), now, age)
            values["Job ID"] = key
            for column in ("Job First Detected", "Job Added Date"):
                if prior.get(column):
                    values[column] = prior[column]
            previous_date, previous_instant = parse_publication(prior.get("Job Posted Date"))
            if previous_date and (previous_instant is not None or job.published_at is None):
                values["Job Posted Date"] = prior["Job Posted Date"]
                values["Freshness"] = freshness(
                    replace(job, posted_date=previous_date, published_at=previous_instant),
                    now, settings.freshness,
                ).value
            if not values["Official Apply Link"]:
                values["Official Apply Link"] = prior.get("Official Apply Link")
            state = {
                "Job ID": key, "Company ID": job.company_id, "Identity Keys": json.dumps(sorted(merged_keys)),
                "Successful Misses": 0, "Description": job.description, "Employment Type": job.employment_type,
                "Source Updated": format_timestamp(job.source_updated_at),
                "Minimum Experience": job.minimum_experience, "Maximum Experience": job.maximum_experience,
            }
        if key in self.rows:
            self.updated[key], self.updated_states[key] = values, state
        else:
            self.new[key], self.new_states[key] = values, state
            if not prior and job.published_at and job.published_at <= now:
                self.detection_ages.append((now - job.published_at).total_seconds() / 3600)
        return key, True, bool(prior)

    def lifecycle(self, verified, seen, threshold, now, min_interval=None):
        for key, (_, state) in self.state.items():
            if key not in self.rows or state.get("Company ID") not in verified:
                continue
            _, row = self.rows[key]
            if row.get("ATS Platform") not in OFFICIAL_PLATFORMS:
                continue
            if key in seen:
                if key not in self.updated:
                    self.updated[key] = {"Job Status": "open", "Last Verified": format_timestamp(now)}
                    self.updated_states[key] = state | {"Successful Misses": 0}
                continue
            if row.get("Job Status") == "closed":
                continue
            last_absence = timestamp(row.get("Last Verified"))
            if min_interval and row.get("Job Status") == "unknown" and last_absence and now - last_absence < min_interval:
                continue
            misses = int(state.get("Successful Misses") or 0) + 1
            self.updated_states[key] = state | {"Successful Misses": misses}
            self.updated[key] = {"Job Status": "closed" if misses >= threshold else "unknown",
                                 "Last Verified": format_timestamp(now)}

    def persist(self, settings, sheet_id, discovered, now):
        # Keep each new notification batch atomic with its job and state rows.
        keys = list(self.new)
        for start in range(0, len(keys), 30):
            group = keys[start:start + 30]
            rows = [self.new[key] for key in group]
            writes = [self.store.append(JOBS, rows), self.store.append(STATE, [self.new_states[key] for key in group])]
            if settings.notifications.enabled:
                writes.append(self.store.append(QUEUE, [{
                    "Batch ID": identifier("notification", *group), "Job IDs": json.dumps(group),
                    "Created": format_timestamp(now), "Status": "Pending", "Attempts": 0,
                    "Message": message_for(rows, discovered, now, sheet_id, settings.notifications.top_jobs,
                                           settings.freshness),
                }]))
            self.store.batch(writes)
        pending_states = []
        writes = []
        for key in self.updated.keys() | self.updated_states.keys():
            if key in self.updated:
                index, previous = self.rows[key]
                delta = {col: val for col, val in self.updated[key].items() if val != previous.get(col)}
                writes.extend(self.store.update(JOBS, index, delta))
            state = self.updated_states.get(key)
            if state is not None:
                if key in self.state:
                    index, previous = self.state[key]
                    delta = {col: val for col, val in state.items() if val != previous.get(col)}
                    writes.extend(self.store.update(STATE, index, delta))
                else:
                    pending_states.append(state)
            if len(writes) >= 100:
                self.store.batch(writes)
                writes = []
        if pending_states:
            writes.append(self.store.append(STATE, pending_states))
        self.store.batch(writes)


def _marker(store, key, value):
    for index, row in store.rows[CONFIG]:
        if row.get("Key") == key:
            return list(store.update(CONFIG, index, {"JSON Value": value}))
    return [store.append(CONFIG, [{"Key": key, "JSON Value": value}])]


def _retention(store, now, days):
    cutoff = now - timedelta(days=days)
    expired = []
    for index, row in store.rows[LOGS]:
        stamp = timestamp(row.get("Finished"))
        if stamp and stamp < cutoff:
            if expired and expired[-1][1] == index:
                expired[-1][1] += 1
            else:
                expired.append([index, index + 1])
    return [{"deleteDimension": {"range": {"sheetId": store.ids[LOGS], "dimension": "ROWS",
                                           "startIndex": start, "endIndex": end}}}
            for start, end in reversed(expired)]


async def execute(store, settings, command, sheet_id, sender=None, dry_run=False, http=None, now=None, lead_urls=None, gmail_batch=None):
    now = now or datetime.now(UTC)
    polling = settings.polling
    http = http or HTTP(polling.concurrency, polling.request_timeout_seconds, polling.per_domain_interval_seconds,
                        budget=polling.request_budget, deadline=polling.execution_deadline_seconds,
                        response_mib=polling.response_mib, ats_response_mib=polling.ats_response_mib)
    registry = Registry(store.rows[COMPANIES])
    curated_ids = set()
    supported_curated_pending = 0
    opportunities = Opportunities(store)
    markers = {row.get("Key"): row.get("JSON Value") for _, row in store.rows[CONFIG]}
    for company in list(registry.companies.values()):
        if company.company_type in settings.profile.excluded_company_types:
            if company.monitoring_status != "excluded":
                registry.save(replace(company, monitoring_status="excluded"))
        elif company.monitoring_status == "excluded":
            registry.save(replace(company, monitoring_status="unresolved", next_scan_at=None))
    discovery_due = command == "discover" or command == "run" and due(markers.get("system.discovery_due"), now)
    check_closure = command in {"verify-jobs", "run"}
    closure_cutoff = now - timedelta(minutes=polling.closure_minutes)
    errors, fetched, eligible, duplicates, scanned = 0, 0, 0, 0, 0
    seen, verified = set(), set()
    provider_success, provider_failure = Counter(), Counter()
    stage_errors = Counter()
    source_metrics = {}
    resolution_metrics = Counter()
    resolution_by_source = {}
    resolution_failures = []
    jobs_by_ats, jobs_by_employer, publication_availability = Counter(), Counter(), Counter()
    age_examples = []
    matches_before_freshness = 0
    matches_after_freshness = 0
    rejection_examples = {}
    match_examples = []
    deferred = 0
    policy_blocked = 0
    detail_budget = polling.greenhouse_detail_budget
    partial_scans = 0
    partial_scan_reasons = Counter()
    delivered = failed_count = 0
    if not dry_run and sender and settings.notifications.enabled:
        delivered, failed_count = drain(store, sender)
        errors += failed_count
        stage_errors["notification"] += failed_count
    updates = []
    discovered_batches = []

    def due_list(status, budget):
        companies = (company for company in registry.companies.values() if company.monitoring_status == status
                     and company.company_type not in settings.profile.excluded_company_types
                     and (company.next_scan_at is None or company.next_scan_at <= now
                          or command == "verify-jobs" and not company.consecutive_failures
                          and (company.last_closure_at is None or company.last_closure_at <= closure_cutoff)))
        oldest = datetime.min.replace(tzinfo=UTC)
        return sorted(companies, key=lambda company: (
            company.next_scan_at or oldest, -company.discovery_confidence, company.company_id
        ))[:budget]

    async def results(companies, operation):
        async def one(company):
            try:
                return company, await operation(company), None
            except (BudgetExceeded, UnsupportedPlatform, RobotsRejected, RobotsUnavailable) as error:
                return company, None, error
            except SourceError as error:
                return company, None, error
            except (AttributeError, TypeError, ValueError, KeyError, IndexError, RecursionError):
                return company, None, "Unexpected public source response schema."
        return await asyncio.gather(*(one(company) for company in companies))

    def failed(company, error, minutes, stage):
        nonlocal errors, deferred, policy_blocked
        if isinstance(error, BudgetExceeded):
            deferred += 1
            return
        company = getattr(error, "resolution_candidate", company)
        if stage == "resolution":
            company = replace(company, last_resolution_at=now)
        stage_errors[f"{stage}:{type(error).__name__}"] += 1
        platform = error.platform if isinstance(error, UnsupportedPlatform) else company.ats_platform
        provider_failure[platform or "unresolved"] += 1
        errors += 1
        count = company.consecutive_failures + 1
        blocked = isinstance(error, (RobotsRejected, RobotsUnavailable))
        policy_blocked += blocked
        next_delay = 1440 if isinstance(error, (RobotsRejected, RobotsUnavailable, UnsupportedPlatform)) else min(1440, minutes * 2 ** min(count, 8))
        label = f"Policy blocked · {error}" if blocked else str(error)
        registry.save(replace(company, ats_platform=platform, consecutive_failures=count, last_error=label,
                              monitoring_status="unsupported" if isinstance(error, UnsupportedPlatform)
                              else company.monitoring_status,
                              next_scan_at=None if isinstance(error, UnsupportedPlatform)
                              else now + timedelta(minutes=next_delay)))
        if stage == "resolution":
            resolution_failures.append({"company_id": company.company_id,
                                        "company": sanitized_label(company.name),
                                        "source": sanitized_label(company.discovery_source),
                                        "reason": str(error), "type": type(error).__name__,
                                        "stage": getattr(error, "resolution_stage", "adapter_validation"),
                                        "career_host": domain(company.career_page) or None})
        LOG.warning("company_scan_failed stage=%s company_id=%s reason=%s", stage, company.company_id, error)

    def interval(company, jobs):
        tier = company.monitoring_tier
        if tier == "inactive" or tier == "auto" and not jobs:
            return polling.inactive_company_minutes
        if tier == "high" or tier == "auto" and any(
            job.location and re.search(r"\b(?:pune|bengaluru|bangalore)\b", job.location, re.I) for job in jobs
        ):
            return polling.job_minutes
        return polling.regular_company_minutes

    async def record(jobs, company):
        nonlocal fetched, eligible, duplicates, detail_budget, deferred, errors, matches_before_freshness, matches_after_freshness
        fetched += len(jobs)
        jobs_by_employer[sanitized_label(company.name)] += len(jobs)
        jobs_by_ats.update(job.ats_platform or "unknown" for job in jobs)
        complete = True
        cursor = company.detail_cursor
        board_budget = min(8, detail_budget)
        if company.ats_platform == "greenhouse":
            def detail_priority(job):
                preliminary = enrich(job)
                reasons = exclusions(preliminary, company, settings.profile, preliminary=True)
                local = any(pattern.search(job.location or "") for city, pattern in INDIA_ENGINEERING_PATTERNS.items()
                            if city in settings.profile.cities)
                rank = 0 if not reasons and (local or preliminary.remote_eligibility.value in {
                    "india", "apac_india", "worldwide",
                }) else 1
                return rank, (job.ats_job_id or "") <= cursor, job.ats_job_id or ""

            jobs = sorted(jobs, key=detail_priority)
        for job in jobs:
            if company.ats_platform == "greenhouse" and job.ats_platform == "greenhouse" and not job.description:
                preliminary = enrich(job)
                known = opportunities.index.get("id:" + job.job_id, set())
                state = opportunities.state.get(next(iter(known), ""), (None, {}))[1]
                if (state.get("Description") and job.source_updated_at
                        and state.get("Source Updated") == format_timestamp(job.source_updated_at)):
                    job = replace(job, description=state["Description"])
                elif (job.official_apply_url and all(
                    reason == "Outside preferred cities" and preliminary.work_mode.value == "unknown"
                    for reason in exclusions(preliminary, company, settings.profile, preliminary=True)
                ) and (known or freshness(job, now, settings.freshness) != Freshness.OLD)):
                    publication_availability["detail_candidates"] += 1
                    if board_budget <= 0:
                        deferred += 1
                        publication_availability["detail_deferred"] += 1
                        partial_scan_reasons["greenhouse_detail_limit"] += 1
                        complete = False
                        continue
                    detail_budget -= 1
                    board_budget -= 1
                    try:
                        job = await greenhouse_detail(job, company, http, now)
                        cursor = job.ats_job_id or cursor
                        publication_availability["detail_retrieved"] += 1
                    except BudgetExceeded:
                        deferred += 1
                        publication_availability["detail_deferred"] += 1
                        partial_scan_reasons["greenhouse_http_budget"] += 1
                        complete = False
                        continue
                    except SourceError as error:
                        errors += 1
                        cursor = job.ats_job_id or cursor
                        partial_scan_reasons["greenhouse_detail_failed"] += 1
                        publication_availability["detail_failed"] += 1
                        stage_errors[f"greenhouse_detail:{type(error).__name__}"] += 1
                        complete = False
                        LOG.warning("job_detail_failed company_id=%s reason=%s", company.company_id, error)
                        continue
            job = enrich(job)
            precision = "timestamp" if job.published_at else "date" if job.posted_date else "unknown"
            publication_availability[precision] += 1
            reasons = exclusions(job, company, settings.profile)
            if (job.ats_platform in OFFICIAL_PLATFORMS and job.work_mode.value != "remote" and ROLE.search(job.title)
                    and "Role outside target engineering scope" not in reasons and "Internship" not in reasons):
                current = registry.companies[company.company_id]
                locations = tuple(city for city, pattern in INDIA_ENGINEERING_PATTERNS.items()
                                  if pattern.search(job.location or "") and city not in current.india_engineering_locations)
                if locations:
                    verified_locations = (*current.india_engineering_locations, *locations)
                    registry.save(replace(current, india_engineering_locations=verified_locations,
                                          geography=", ".join((*verified_locations, "India")),
                                          verification_status="official engineering evidence",
                                          discovery_evidence=current.discovery_evidence if current.india_engineering_locations
                                          else job.official_apply_url or job.source_url))
            if (job.ats_platform in OFFICIAL_PLATFORMS and job.work_mode.value == "remote"
                    and job.remote_eligibility.value in {"india", "apac_india"}
                    and not registry.companies[company.company_id].india_remote_evidence):
                registry.save(replace(registry.companies[company.company_id], india_remote_evidence=True))
            matches_before_freshness += not reasons
            age = freshness(job, now, settings.freshness).value
            matches_after_freshness += not reasons and (
                age in {"Fresh", "Recent"}
                or age == "Unknown" and settings.freshness.include_unknown_posted_date
            )
            previous_age_exclusions = opportunities.age_exclusions
            key, accepted, duplicate = opportunities.observe(job, company, settings, now)
            if not reasons and opportunities.age_exclusions > previous_age_exclusions:
                age_reason = "Original publication is outside configured lookback" if precision != "unknown" \
                    and age == "Outside lookback" else \
                    "Publication date is unknown and the profile excludes unknown dates"
                reasons = ["Excluded by age"]
                if len(age_examples) < 8:
                    age_examples.append({"company": sanitized_label(company.name), "title": sanitized_label(job.title),
                                         "location": sanitized_label(job.location), "publication_date": display_publication(job),
                                         "publication_source": job.publication_source, "date_precision": precision,
                                         "reason": age_reason})
            if dry_run:
                if accepted and len(match_examples) < 12:
                    match_examples.append({
                        "company": sanitized_label(company.name), "title": sanitized_label(job.title),
                        "location": sanitized_label(job.location), "work_mode": job.work_mode.value,
                        "freshness": age, "ats": job.ats_platform, "experience_min": job.minimum_experience,
                        "experience_max": job.maximum_experience, "publication_source": job.publication_source,
                    })
                for reason in reasons:
                    samples = rejection_examples.setdefault(reason, [])
                    if len(samples) < 3:
                        samples.append({"job_id": job.job_id, "ats": job.ats_platform,
                                        "title": sanitized_label(job.title),
                                        "location": sanitized_label(job.location),
                                        "work_mode": job.work_mode.value,
                                        "remote_eligibility": job.remote_eligibility.value,
                                        "experience_min": job.minimum_experience,
                                        "experience_max": job.maximum_experience,
                                        "freshness": age,
                                        "reasons": reasons})
            eligible += accepted
            duplicates += duplicate
            if key and job.ats_platform in OFFICIAL_PLATFORMS:
                seen.add(key)
        return complete, cursor

    # Protect due job retrieval from directory and unresolved-employer work.
    request_before_scan = getattr(http, "remaining", None)
    if command in {"scan", "run", "verify-jobs"}:
        for company, jobs, error in await results(
            due_list("active", polling.scan_budget),
            lambda item: adapter_for(item).fetch(item, http, now),
        ):
            scanned += 1
            if error:
                failed(company, error, polling.job_minutes, "scan")
                continue
            provider_success[company.ats_platform or "unknown"] += 1
            complete, cursor = await record(jobs, company)
            if company.ats_platform in PARTIAL_PLATFORMS:
                partial_scan_reasons["non_authoritative_inventory"] += 1
            partial_scans += not complete or company.ats_platform in PARTIAL_PLATFORMS
            verify = (complete and check_closure and company.ats_platform not in PARTIAL_PLATFORMS
                      and (company.last_closure_at is None or company.last_closure_at <= closure_cutoff))
            registry.save(replace(registry.companies[company.company_id], last_scanned_at=now, active_jobs=len(jobs), detail_cursor=cursor,
                                  last_closure_at=now if verify else company.last_closure_at,
                                  next_scan_at=now + timedelta(minutes=interval(company, jobs)),
                                  consecutive_failures=0, last_error=None))
            if verify:
                verified.add(company.company_id)
    scan_requests = (request_before_scan - http.remaining if request_before_scan is not None else None)

    lead_metrics = Counter()
    if command == "lead-scan":
        from jobradar.leads import fetch_lead, owner

        for url in lead_urls or ():
            lead_metrics["submitted"] += 1
            company = owner(url, registry.companies.values())
            if company is None:
                lead_metrics["unverified_owner"] += 1
                continue
            try:
                jobs = await fetch_lead(company, http, now, url)
            except BudgetExceeded:
                lead_metrics["deferred"] += 1
                continue
            except SourceError as error:
                errors += 1
                stage_errors[f"lead:{type(error).__name__}"] += 1
                lead_metrics["failed"] += 1
                continue
            lead_metrics["verified_vacancies"] += len(jobs)
            await record(jobs, company)

    if command == "gmail-scan":
        from jobradar.gmail import provider_for
        from jobradar.http import DNSFailure, HTTPStatusError, RequestTimeout
        from jobradar.leads import fetch_lead, owner

        messages, mail_stats = gmail_batch
        lead_metrics.update(mail_stats)
        checkpoints = {row["Message Key"]: (index, row) for index, row in store.rows[EMAIL_STATE]
                       if row.get("Message Key")}
        prior_leads = {row["Lead Key"]: (index, row) for index, row in store.rows[EMAIL_LEADS] if row.get("Lead Key")}
        discovered_leads = {}
        new_checkpoints = []
        verified_links = set()
        for mail in messages:
            entry = checkpoints.get(mail.key)
            attempts = int(entry[1].get("Attempts") or 0) + 1 if entry else 1
            retry = False
            budget_deferred = False
            for alert in mail.alerts:
                key = identifier("gmail-lead", alert.provider, alert.url)
                lead_metrics["submitted"] += 1
                lead_metrics["alerts_without_reported_date"] += not bool(alert.reported_date)
                if alert.url in verified_links or prior_leads.get(key, (None, {}))[1].get("Status") == "Verified":
                    lead_metrics["duplicate_alert_links"] += 1
                    status = "Verified"
                else:
                    provider = provider_for(urlsplit(alert.url).hostname)
                    company = owner(alert.url, registry.companies.values()) if provider == "Employer or other alert" else None
                    status = "Unresolved"
                    if company:
                        try:
                            jobs = await fetch_lead(company, http, now, alert.url)
                        except BudgetExceeded:
                            budget_deferred = True
                        except (DNSFailure, RequestTimeout):
                            retry = attempts < 3 or retry
                        except HTTPStatusError as error:
                            retry = (attempts < 3 and (error.status in {408, 429} or error.status >= 500)) or retry
                        except SourceError as error:
                            stage_errors[f"gmail_lead:{type(error).__name__}"] += 1
                        else:
                            await record(jobs, company)
                            verified_links.add(alert.url)
                            lead_metrics["verified_vacancies"] += len(jobs)
                            status = "Verified"
                if status == "Unresolved":
                    lead_metrics["unresolved_links"] += 1
                if discovered_leads.get(key, {}).get("Status") == "Verified":
                    continue
                discovered_leads[key] = {
                    "Lead Key": key, "Provider": alert.provider, "Alert URL": alert.url, "Status": status,
                    "Title": sanitized_label(alert.title), "Company": sanitized_label(alert.company),
                    "Location": sanitized_label(alert.location), "Experience": sanitized_label(alert.experience),
                    "Reported Date": (alert.reported_date if re.fullmatch(r"\d{4}-\d{2}-\d{2}", alert.reported_date or "")
                                      else sanitized_label(alert.reported_date)), "First Detected": format_timestamp(now),
                }
            checkpoint = {
                "Message Key": mail.key, "Status": "retry" if retry or budget_deferred else mail.outcome,
                "Attempts": attempts - int(budget_deferred), "Last Processed": format_timestamp(now),
            }
            lead_metrics[checkpoint["Status"]] += 1
            if entry:
                updates.extend(store.update(EMAIL_STATE, entry[0], checkpoint))
            else:
                new_checkpoints.append(checkpoint)
        new_leads = []
        for key, row in discovered_leads.items():
            if key in prior_leads:
                index, previous = prior_leads[key]
                if previous.get("Status") != "Verified" and row["Status"] == "Verified":
                    updates.extend(store.update(EMAIL_LEADS, index, {"Status": "Verified"}))
            else:
                new_leads.append(row)
        if new_leads:
            updates.append(store.append(EMAIL_LEADS, new_leads))
        if new_checkpoints:
            updates.append(store.append(EMAIL_STATE, new_checkpoints))

    if command in {"run", "discover", "bootstrap"}:
        before = len(registry.companies)
        seeded = list(india_bootstrap(now))
        for company in seeded:
            curated_ids.add(registry.register(company).company_id)
        source_metrics["india_bootstrap"] = {"leads": len(seeded), "new_companies": len(registry.companies) - before}
        supported_curated_pending = sum(
            company.monitoring_status == "unresolved" and company.last_resolution_at is None
            and company.company_type not in settings.profile.excluded_company_types and bool(supported_career(company))
            for company in (registry.companies[key] for key in curated_ids)
        )

    if discovery_due and not supported_curated_pending:
        for name, website, career, category in SEEDS:
            registry.register(company_candidate(name, website, "Bootstrap", now, career, category, .9))
        sources = [(f"wikidata_{city_id}", city_employers, (city,)) for city, city_id in CITIES.items()]
        # A single portfolio batch remains useful even when Wikidata is unavailable.
        sources[:0] = [("elevation", elevation_employers, ()), ("appsutra", appsutra_employers, ())]
        sources.append(("wikidata_india_technology", city_employers, (INDIA_TECH,)))
        wikidata_blocked = not due(markers.get("system.wikidata_policy_due"), now)
        for name, source, arguments in sources:
            if name.startswith("wikidata_") and wikidata_blocked:
                source_metrics[name] = {"outcome": "policy_cooldown"}
                continue
            cursor = f"system.{name}_offset"
            details = {}
            options = {"metrics": details} if name == "elevation" else {}
            try:
                leads, offset = await source(http, now, *arguments, offset=markers.get(cursor) or 0, **options)
            except BudgetExceeded:
                deferred += 1
                break
            except (SourceError, ValueError, AttributeError) as error:
                errors += 1
                stage_errors[f"{name}:{type(error).__name__}"] += 1
                source_metrics[name] = details | {"error": type(error).__name__}
                if name.startswith("wikidata_") and isinstance(error, RobotsRejected):
                    wikidata_blocked = True
                    updates.extend(_marker(store, "system.wikidata_policy_due",
                                           format_timestamp(now + timedelta(days=1))))
                LOG.warning("india_directory_failed source=%s type=%s reason=%s", name, type(error).__name__,
                            str(error) if isinstance(error, SourceError) else "Unexpected directory response.")
                continue
            before = len(registry.companies)
            for company in leads:
                registry.register(company)
            source_metrics[name] = details | {"leads": len(leads), "next_offset": offset,
                                             "new_companies": len(registry.companies) - before}
            updates.extend(_marker(store, cursor, offset))
        waiting_global = sum(
            company.discovery_source == DIRECTORY_SOURCE and company.monitoring_status == "unresolved"
            and bool(company.official_website or company.career_page)
            and company.last_resolution_at is None and not company.consecutive_failures
            for company in registry.companies.values()
        )
        if waiting_global >= 100:
            source_metrics["remote_in_tech"] = {"outcome": "backpressure", "unresolved": waiting_global}
        else:
            try:
                leads = sorted(await directory(http, now), key=lambda lead: lead.company_id)
                cursor = "system.remote_in_tech_offset"
                offset = int(markers.get(cursor) or 0)
                if offset >= len(leads):
                    offset = 0
                page = leads[offset:offset + 48]
                next_offset = offset + len(page)
                before = len(registry.companies)
                for company in page:
                    registry.register(company)
                updates.extend(_marker(store, cursor, next_offset if next_offset < len(leads) else 0))
                source_metrics["remote_in_tech"] = {"leads": len(page), "directory_size": len(leads),
                                                   "new_companies": len(registry.companies) - before}
            except BudgetExceeded:
                deferred += 1
            except SourceError as error:
                errors += 1
                stage_errors[f"remote_in_tech:{type(error).__name__}"] += 1
                source_metrics["remote_in_tech"] = {"error": type(error).__name__}
                LOG.warning("directory_failed reason=%s", error)
        updates.extend(_marker(store, "system.discovery_due",
                               format_timestamp(now + timedelta(minutes=polling.company_minutes))))

    if command in {"discover", "run", "bootstrap"}:
        for company in list(registry.companies.values()):
            if company.monitoring_status not in {"unresolved", "unsupported"}:
                continue
            direct = supported_career(company)
            if company.monitoring_status == "unsupported" and direct:
                registry.save(replace(company, monitoring_status="unresolved", next_scan_at=None))
            elif (company.monitoring_status == "unresolved" and not direct
                  and company.ats_platform not in {*OFFICIAL_PLATFORMS, None}
                  and (company.last_error or "").startswith("Observed ATS has no validated public adapter")):
                registry.save(replace(company, monitoring_status="unsupported", next_scan_at=None))
        due_companies = [company for company in due_list("unresolved", len(registry.companies))
                         if (company.official_website or company.career_page)
                         and (command != "bootstrap" and not supported_curated_pending or company.company_id in curated_ids)]
        limit = polling.bootstrap_company_budget if command == "bootstrap" else polling.company_budget
        remaining = getattr(http, "remaining", None)
        if remaining is not None:
            reserve = polling.resolution_request_reserve if command == "run" else 0
            limit = min(limit, max(0, remaining - reserve) // 6)
        batch = resolution_batch(due_companies, limit)
        resolution_metrics.update({"due_at_selection": len(due_companies), "selected": len(batch),
                                   "waiting_for_batch": len(due_companies) - len(batch)})
        remaining_before = getattr(http, "remaining", None)
        resolution_results = await results(batch, lambda item: resolve(item, http, now))
        if remaining_before is not None:
            resolution_metrics["requests"] = remaining_before - http.remaining
        for company, response, error in resolution_results:
            cohort = resolution_by_source.setdefault(company.discovery_source, Counter())
            cohort["selected"] += 1
            cohort["completed"] += not isinstance(error, BudgetExceeded)
            cohort["validated"] += error is None
            resolution_metrics["completed_attempts"] += not isinstance(error, BudgetExceeded)
            if error:
                if isinstance(error, BudgetExceeded):
                    resolution_metrics["budget_deferred"] += 1
                else:
                    outcome = ("unsupported" if isinstance(error, UnsupportedPlatform) else "policy_blocked"
                               if isinstance(error, (RobotsRejected, RobotsUnavailable)) else "failed")
                    resolution_metrics[outcome] += 1
                failed(company, error, polling.company_minutes, "resolution")
                continue
            resolved, jobs = response
            resolved = replace(resolved, last_resolution_at=now)
            resolution_metrics["validated"] += 1
            if resolved.company_type in settings.profile.excluded_company_types:
                registry.save(replace(resolved, monitoring_status="excluded"))
                continue
            registry.save(replace(resolved, last_scanned_at=now, active_jobs=len(jobs),
                                  next_scan_at=now if command in {"discover", "bootstrap"} else now + timedelta(minutes=interval(resolved, jobs)),
                                  consecutive_failures=0, last_error=None))
            discovered_batches.append((resolved, jobs))
            if command in {"discover", "bootstrap"}:
                scanned += 1
                fetched += len(jobs)
                jobs_by_employer[sanitized_label(resolved.name)] += len(jobs)
                jobs_by_ats.update(job.ats_platform or "unknown" for job in jobs)
                provider_success[resolved.ats_platform or "unknown"] += 1
                if resolved.ats_platform in PARTIAL_PLATFORMS:
                    partial_scans += 1
                    partial_scan_reasons["non_authoritative_inventory"] += 1

    if command == "run":
        for company, jobs in discovered_batches:
            scanned += 1
            provider_success[company.ats_platform or "unknown"] += 1
            complete, cursor = await record(jobs, company)
            if company.ats_platform in PARTIAL_PLATFORMS:
                partial_scan_reasons["non_authoritative_inventory"] += 1
            partial_scans += not complete or company.ats_platform in PARTIAL_PLATFORMS
            registry.save(replace(registry.companies[company.company_id], detail_cursor=cursor))

    if command == "run" and not supported_curated_pending:
        def find_company(name, link, provider):
            return registry.register(company_candidate(name, "", provider, now, career=link if link and board(link) else None, confidence=.4))

        for provider, minutes in (("Himalayas", max(120, polling.remote_minutes)), ("Remotive", max(360, polling.remote_minutes))):
            if dry_run and provider == "Remotive":
                continue
            marker = f"system.{provider.lower()}_due"
            if not due(markers.get(marker), now) or not due(markers.get(f"system.{provider.lower()}_policy_due"), now):
                continue
            # Record the attempt before calling rate-limited feeds, including across crashes.
            if not dry_run:
                store.batch(_marker(store, marker, format_timestamp(now + timedelta(minutes=minutes))))
            try:
                jobs = await remote_feed(provider, http, now, find_company)
            except BudgetExceeded:
                deferred += 1
                continue
            except (SourceError, TypeError, ValueError, AttributeError) as error:
                errors += 1
                stage_errors[f"{provider}:{type(error).__name__}"] += 1
                if isinstance(error, RobotsRejected):
                    updates.extend(_marker(store, f"system.{provider.lower()}_policy_due",
                                           format_timestamp(now + timedelta(days=1))))
                LOG.warning("remote_feed_failed provider=%s type=%s", provider, type(error).__name__)
                continue
            if provider == "Remotive":
                for job in jobs:
                    await record([job], registry.companies[job.company_id])

    if check_closure:
        opportunities.lifecycle(verified, seen, polling.closure_successful_misses, now,
                                timedelta(minutes=polling.closure_minutes))

    discovered = len(registry.companies.keys() - registry.original.keys())
    if not dry_run:
        opportunities.persist(settings, sheet_id, discovered, now)
        store.batch(registry.writes(store))
        store.batch(updates)
        if sender and settings.notifications.enabled:
            store.refresh_queue()
            new_delivered, new_failed = drain(store, sender)
            delivered += new_delivered
            failed_count += new_failed
            errors += new_failed
            stage_errors["notification"] += new_failed
    coverage = coverage_report(registry, now)
    new_companies = [company for key, company in registry.companies.items() if key not in registry.original]
    curated = [registry.companies[company_id] for company_id in curated_ids]
    coverage["curated_resolution_due"] = sum(
        company.monitoring_status == "unresolved" and (company.official_website or company.career_page)
        and (company.next_scan_at is None or company.next_scan_at <= now)
        for company in curated
    )
    coverage["supported_curated_pending_at_start"] = supported_curated_pending
    coverage["curated_status"] = dict(Counter(
        "policy_blocked" if (company.last_error or "").startswith("Policy blocked ·")
        else company.monitoring_status for company in curated
    ))
    coverage["relevant_employers_discovered"] = sum(employer_rank(company) < 6 for company in new_companies)
    coverage.update({
        "resolution": dict(resolution_metrics), "discovery_sources": source_metrics,
        "resolution_by_source": {source: dict(counts) | {
            "success_rate": round(counts["validated"] / counts["completed"], 3) if counts["completed"] else None,
        } for source, counts in resolution_by_source.items()},
        "resolution_failures": resolution_failures,
        "jobs_fetched_by_ats": dict(jobs_by_ats), "jobs_fetched_by_employer": dict(jobs_by_employer),
        "publication_availability": dict(publication_availability), "freshness_rejections": age_examples,
        "matching_after_freshness": matches_after_freshness,
        "active_scan_requests": scan_requests,
        "manual_leads": dict(lead_metrics) if command == "lead-scan" else {},
        "gmail": dict(lead_metrics) if command == "gmail-scan" else {},
        "complete_scans": sum(provider_success.values()) - partial_scans,
        "errors_by_stage": {key: value for key, value in stage_errors.items() if value},
        "matching_before_freshness": matches_before_freshness,
        "successful_scans": sum(provider_success.values()), "deferred": deferred,
        "policy_blocked_this_run": policy_blocked, "partial_scans": partial_scans,
        "partial_scan_reasons": dict(partial_scan_reasons),
        "ats_succeeded": dict(provider_success), "ats_failed": dict(provider_failure),
        "excluded_by_age": opportunities.age_exclusions, "unknown_dates": opportunities.unknown_dates,
        "exclusions": opportunities.exclusion_counts,
        "mean_detection_hours": round(sum(opportunities.detection_ages) / len(opportunities.detection_ages), 2)
        if opportunities.detection_ages else None,
        "detection_sample": len(opportunities.detection_ages),
    })
    if dry_run:
        coverage["rejection_examples"] = rejection_examples
        coverage["match_examples"] = match_examples
    finish = datetime.now(UTC)
    summary = {
        "Execution ID": uuid4().hex, "Started": format_timestamp(now), "Finished": format_timestamp(finish),
        "Duration Seconds": round((finish - now).total_seconds(), 2), "Companies Discovered": discovered,
        "Companies Scanned": scanned, "Jobs Fetched": fetched, "Eligible Jobs": eligible,
        "New Jobs": len(opportunities.new), "Duplicates": duplicates, "Errors": errors,
        "Notification Status": f"{delivered} delivered, {failed_count} failed",
        "Coverage Metrics": json.dumps(coverage, sort_keys=True),
    }
    if not dry_run:
        store.batch([*_retention(store, now, polling.log_retention_days), store.append(LOGS, [summary])])
    return summary


def coverage_report(registry, now):
    companies = list(registry.companies.values())
    active = [company for company in companies if company.monitoring_status == "active"]
    return {
        "registered": len(companies), "active": len(active),
        "active_verified_indian": sum(bool(company.india_engineering_locations) for company in active),
        "active_without_verified_indian_presence": sum(not company.india_engineering_locations for company in active),
        "verified_indian_engineering_presence": sum(bool(company.india_engineering_locations) for company in companies),
        "resolved_ats_endpoints": sum(company.ats_endpoint is not None for company in active),
        "awaiting_first_resolution": sum(company.monitoring_status == "unresolved"
                                         and company.last_resolution_at is None and not company.consecutive_failures
                                         for company in companies),
        "awaiting_employer_evidence": sum(company.monitoring_status == "unresolved"
                                          and not (company.official_website or company.career_page)
                                          for company in companies),
        "resolution_due_end": sum(company.monitoring_status == "unresolved"
                                  and bool(company.official_website or company.career_page)
                                  and (company.next_scan_at is None or company.next_scan_at <= now)
                                  for company in companies),
        "due": sum(company.next_scan_at is None or company.next_scan_at <= now for company in active),
        "unsupported": sum(company.monitoring_status == "unsupported" for company in companies),
        "policy_blocked_registered": sum((company.last_error or "").startswith("Policy blocked ·")
                                         for company in companies),
        "unresolved": sum(company.monitoring_status == "unresolved"
                          and not (company.last_error or "").startswith("Policy blocked ·") for company in companies),
        "geography": dict(Counter(company.geography for company in companies)),
        "company_type": dict(Counter(company.company_type or "Unknown" for company in companies)),
        "ats": dict(Counter(company.ats_platform or "Unknown" for company in companies)),
        "source": dict(Counter(company.discovery_source for company in companies)),
    }


def employer_rank(company):
    if company.india_engineering_locations:
        return {"product": 0, "gcc": 1, "startup": 2, "saas": 3, "fintech": 3}.get(company.company_type, 4)
    if re.search(r"\bindia\b", company.geography, re.I) or company.discovery_source in {
        "Elevation Capital", "https://github.com/SalesUpLabs/appsutra",
    }:
        return {"startup": 2, "saas": 3, "fintech": 3}.get(company.company_type, 4)
    return 5 if company.india_remote_evidence else 6


def resolution_batch(companies, budget):
    oldest = datetime.min.replace(tzinfo=UTC)

    def choose(candidates, capacity):
        ordered = sorted(candidates, key=lambda company: (
            not bool(company.india_engineering_locations), not bool(supported_career(company)),
            employer_rank(company), company.last_resolution_at or oldest,
            -company.discovery_confidence, company.added_at or oldest, company.company_id,
        ))
        fresh = [company for company in ordered if company.last_resolution_at is None and not company.consecutive_failures]
        retries = [company for company in ordered if company.last_resolution_at is not None or company.consecutive_failures]
        retry_quota = min(len(retries), capacity // 4)
        return (fresh[:capacity - retry_quota] + retries)[:capacity]

    relevant = [company for company in companies if employer_rank(company) < 6]
    other = [company for company in companies if employer_rank(company) == 6]
    reserved = max(1, budget // 4) if budget > 1 and other else 0
    selected = choose(relevant, max(0, budget - reserved))
    return selected + choose(other, budget - len(selected))


def sanitized_label(value):
    if not value:
        return None
    value = re.sub(r"https?://\S+|\b[^\s@]+@[^\s@]+\.[A-Za-z]+|(?:\+?\d[\d ().-]{7,}\d)",
                   "[redacted]", value, flags=re.I)
    return " ".join("".join(char if char.isprintable() else " " for char in value).split())[:100]
