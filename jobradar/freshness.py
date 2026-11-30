"""Evaluate original publication evidence independently of match scoring."""

from datetime import UTC, date, datetime, time, timedelta
from enum import StrEnum
from zoneinfo import ZoneInfo


class Freshness(StrEnum):
    FRESH = "Fresh"
    RECENT = "Recent"
    UNKNOWN = "Unknown"
    OLD = "Outside lookback"


def parse_publication(value):
    if not isinstance(value, str):
        return None, None
    try:
        if len(value) == 10:
            return date.fromisoformat(value), None
        instant = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if instant.utcoffset() is not None:
            return instant.date(), instant.astimezone(UTC)
    except (ValueError, OverflowError):
        pass
    return None, None


def freshness(job, now, settings):
    recent_from = now - timedelta(hours=settings.job_lookback_hours)
    fresh_from = now - timedelta(hours=settings.fresh_job_hours)
    when = job.published_at
    if when is not None:
        if when > now:
            return Freshness.UNKNOWN
        if when >= fresh_from:
            return Freshness.FRESH
        return Freshness.RECENT if when >= recent_from else Freshness.OLD
    if job.posted_date is None:
        return Freshness.UNKNOWN

    # A date-only value has no time or offset. Bound the possible instant
    # using civil offsets from UTC+14 through UTC-12.
    day = datetime.combine(job.posted_date, time.min, UTC)
    earliest = day - timedelta(hours=14)
    latest = day + timedelta(hours=36)
    if latest <= recent_from:
        return Freshness.OLD
    if earliest >= fresh_from and latest <= now:
        return Freshness.FRESH
    if earliest >= recent_from and latest <= fresh_from:
        return Freshness.RECENT
    return Freshness.UNKNOWN


def display_publication(job):
    if job.published_at is not None:
        return job.published_at.astimezone(ZoneInfo("Asia/Kolkata")).isoformat(timespec="seconds")
    return job.posted_date.isoformat() if job.posted_date else "Unknown"
