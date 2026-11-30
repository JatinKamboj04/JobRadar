"""Curated employer evidence, independent from the dynamically discovered registry."""

import json
from dataclasses import replace
from importlib.resources import files

from jobradar.adapters import board, optional_url
from jobradar.discovery import company_candidate, domain, observed_unsupported


def india_bootstrap(now):
    rows = json.loads(files("jobradar").joinpath("data/india_employers.json").read_text(encoding="utf-8"))
    seen = set()
    for row in rows:
        website, career, evidence = (optional_url(row[key]) for key in ("website", "career", "evidence"))
        host = domain(website)
        locations = tuple(row["locations"])
        if not (website and career and evidence and locations and set(locations) <= {"Pune", "Bengaluru"}
                and host not in seen):
            raise ValueError("Invalid or duplicate curated employer evidence.")
        seen.add(host)
        configured = board(career)
        candidate = company_candidate(row["name"], website, "India verified bootstrap", now,
                                      career=career, category=row["type"], confidence=.95,
                                      geography=", ".join((*locations, "India")), evidence=evidence)
        yield replace(candidate, india_engineering_locations=locations,
                      verification_status="official engineering evidence",
                      classification_confidence=.85,
                      ats_platform=configured[0] if configured else observed_unsupported(career))
