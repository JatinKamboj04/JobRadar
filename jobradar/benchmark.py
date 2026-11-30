"""Offline comparison against a manually verified market sample."""

import csv
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from statistics import median
from urllib.parse import urlsplit

from jobradar.adapters import board, optional_url

MAX_CSV_BYTES = 5 * 1024 * 1024


def load_csv(path):
    if path.stat().st_size > MAX_CSV_BYTES:
        raise ValueError("Benchmark CSV exceeds the 5 MiB input limit.")
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def job_identity(value):
    url = optional_url(value)
    if not url:
        return None
    parts = urlsplit(url)
    provider = board(url)
    segments = parts.path.strip("/").split("/")
    if provider:
        platform, endpoint = provider
        if platform == "greenhouse" and len(segments) >= 3 and segments[1] == "jobs":
            return platform, endpoint, segments[2]
        if platform in {"lever", "ashby"} and len(segments) >= 2:
            return platform, endpoint, segments[1]
    return "url", url
    return "url", url


def _time(value):
    try:
        stamp = datetime.fromisoformat((value or "").replace("Z", "+00:00"))
        return stamp.astimezone(UTC) if stamp.utcoffset() is not None else None
    except ValueError:
        return None


def compare(references, results):
    review = {}
    for row in references:
        url = row.get("official_url")
        key = job_identity(url)
        label = (row.get("relevant") or "").strip().casefold()
        if not key or label not in {"yes", "no"}:
            raise ValueError("Reference rows require an official HTTPS URL and a yes/no relevance label.")
        if key in review:
            raise ValueError("Reference contains duplicate job identities.")
        review[key] = row | {"relevant": label == "yes"}

    found = {}
    for row in results:
        key = job_identity(row.get("official_url") or row.get("Official Apply Link"))
        if key:
            found.setdefault(key, row)
    relevant = {key for key, row in review.items() if row["relevant"]}
    retrieved = relevant & found.keys()
    reviewed_results = found.keys() & review.keys()
    false_positives = reviewed_results - relevant
    missing = relevant - found.keys()
    latency = []
    for key in retrieved:
        published = _time(review[key].get("published_at"))
        detected = _time(found[key].get("detected_at") or found[key].get("Job First Detected"))
        if published and detected and detected >= published:
            latency.append((detected - published).total_seconds() / 3600)

    def companies(keys):
        return {review[key]["company"].strip().casefold() for key in keys if review[key].get("company")}

    def evidence(keys):
        return [
            {field: review[key].get(field) for field in ("company", "title", "official_url", "channel", "ats", "diagnosis")}
            for key in sorted(keys)
        ]

    return {
        "recall": len(retrieved) / len(relevant) if relevant else None,
        "precision_reviewed": len(retrieved) / len(reviewed_results) if reviewed_results else None,
        "reference_relevant": len(relevant), "reference_matches": len(retrieved),
        "unique_results": len(found), "reviewed_results": len(reviewed_results),
        "unreviewed_results": len(found) - len(reviewed_results),
        "results_without_identity": sum(not job_identity(row.get("official_url") or row.get("Official Apply Link"))
                                        for row in results),
        "reference_employers": len(companies(relevant)), "matched_employers": len(companies(retrieved)),
        "missing_by_channel": dict(Counter(review[key].get("channel") or "unknown" for key in missing)),
        "missing_by_ats": dict(Counter(review[key].get("ats") or "unknown" for key in missing)),
        "missing": evidence(missing), "false_positives": evidence(false_positives),
        "median_detection_hours": round(median(latency), 3) if latency else None,
        "latency_sample": len(latency),
    }


def report(reference: Path, results: Path):
    return compare(load_csv(reference), load_csv(results))
