"""Typed records shared by JobRadar components."""

from dataclasses import dataclass
from datetime import UTC, date, datetime
from enum import StrEnum
from zoneinfo import ZoneInfo


class WorkMode(StrEnum):
    ONSITE = "onsite"
    HYBRID = "hybrid"
    REMOTE = "remote"
    UNKNOWN = "unknown"


class RemoteEligibility(StrEnum):
    INDIA = "india"
    WORLDWIDE = "worldwide"
    APAC_INDIA = "apac_india"
    RESTRICTED = "restricted"
    UNKNOWN = "unknown"


class JobStatus(StrEnum):
    OPEN = "open"
    CLOSED = "closed"
    UNKNOWN = "unknown"


@dataclass(frozen=True, slots=True, kw_only=True)
class Company:
    company_id: str
    name: str
    official_website: str
    discovery_source: str
    discovery_confidence: float
    career_page: str | None = None
    ats_platform: str | None = None
    ats_endpoint: str | None = None
    company_type: str | None = None
    added_at: datetime | None = None
    last_scanned_at: datetime | None = None
    last_closure_at: datetime | None = None
    next_scan_at: datetime | None = None
    active_jobs: int | None = None
    consecutive_failures: int = 0
    monitoring_status: str = "unresolved"
    last_error: str | None = None
    geography: str = "Unknown"
    classification_confidence: float | None = None
    monitoring_tier: str = "auto"
    discovery_evidence: str | None = None
    detail_cursor: str = ""
    last_resolution_at: datetime | None = None
    india_engineering_locations: tuple[str, ...] = ()
    verification_status: str = "lead"
    india_remote_evidence: bool = False

    def __post_init__(self) -> None:
        if not 0 <= self.discovery_confidence <= 1:
            raise ValueError("Discovery confidence must be between 0 and 1.")
        _normalize_timestamps(self, "added_at", "last_scanned_at", "next_scan_at", "last_closure_at", "last_resolution_at")


@dataclass(frozen=True, slots=True, kw_only=True)
class Job:
    job_id: str
    company_id: str
    company_name: str
    title: str
    description: str
    source_url: str
    first_detected_at: datetime
    official_apply_url: str | None = None
    location: str | None = None
    work_mode: WorkMode = WorkMode.UNKNOWN
    remote_eligibility: RemoteEligibility = RemoteEligibility.UNKNOWN
    minimum_experience: float | None = None
    maximum_experience: float | None = None
    posted_date: date | None = None
    published_at: datetime | None = None
    publication_source: str | None = None
    source_updated_at: datetime | None = None
    added_at: datetime | None = None
    company_added_at: datetime | None = None
    ats_platform: str | None = None
    ats_job_id: str | None = None
    employment_type: str | None = None
    status: JobStatus = JobStatus.UNKNOWN
    last_verified_at: datetime | None = None

    def __post_init__(self) -> None:
        _normalize_timestamps(
            self, "first_detected_at", "published_at", "source_updated_at", "added_at",
            "company_added_at", "last_verified_at",
        )


def _normalize_timestamps(record: Company | Job, *names: str) -> None:
    for name in names:
        value = getattr(record, name)
        if value is not None:
            object.__setattr__(record, name, _as_utc(value))


def _as_utc(value: datetime) -> datetime:
    if value.utcoffset() is None:
        raise ValueError("Expected a timezone-aware timestamp.")
    return value.astimezone(UTC)


def format_timestamp(value: datetime | None) -> str:
    if value is None:
        return "Unknown"
    return _as_utc(value).astimezone(ZoneInfo("Asia/Kolkata")).isoformat(timespec="seconds")
