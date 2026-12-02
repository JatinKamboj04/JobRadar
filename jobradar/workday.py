"""Workday tenant evidence and a read-only robots policy diagnostic."""

from collections import Counter
import json
import re
from datetime import UTC, datetime
from urllib.parse import urlsplit

from jobradar.bootstrap import india_bootstrap
from jobradar.sheets import SheetsError
from jobradar.http import BudgetExceeded, HTTP, SourceError, diagnostic_url, parse_robots, public_url


def tenant_site(url):
    try:
        parts = public_url(url)
    except SourceError:
        return None
    host = parts.hostname or ""
    segments = parts.path.strip("/").split("/")
    locale = re.fullmatch(r"[a-z]{2}(?:-[a-z]{2})?", segments[0], re.I)
    if host.endswith(".myworkdayjobs.com"):
        match = re.fullmatch(r"([a-z0-9-]+)\.(wd\d+)\.myworkdayjobs\.com", host)
        if not match or len(segments) <= bool(locale):
            return None
        tenant, region = match.groups()
        site = segments[int(bool(locale))]
    elif (match := re.fullmatch(r"(wd\d+)\.myworkdaysite\.com", host)) and segments[:1] == ["recruiting"] and len(segments) >= 3:
        region = match[1]
        tenant, site = segments[1:3]
    else:
        return None
    if site.casefold() in {"job", "login", "apply", "candidatehome", "wday"}:
        return None
    if not all(re.fullmatch(r"[\w-]+", value, re.ASCII) for value in (tenant, site)):
        return None
    return host, region, tenant, site


def production_boards(store):
    response = store.request("GET", "/values:batchGet", params={"ranges": "'Company Registry'"})
    grids = response.get("valueRanges", [])
    values = grids[0].get("values", []) if grids else []
    required = {"Company Name", "Career Page", "ATS Platform"}
    if not values or not required <= set(values[0]):
        raise SheetsError("Company Registry is missing Workday inventory headers.")
    return workday_roster(dict(zip(values[0], row)) for row in values[1:])


def workday_roster(rows):
    boards = []
    for row in rows:
        url = row.get("Career Page") or ""
        if str(row.get("ATS Platform", "")).strip().casefold() == "workday" or tenant_site(url):
            boards.append((str(row.get("Company Name") or "Unnamed employer"), url))
    return sorted(boards, key=lambda value: (value[0].casefold(), value[1]))


def policy_result(response, career_path, cxs_path):
    status = response.status
    result = {"http_status": status}
    if response.headers.get("cf-mitigated", "").lower() == "challenge":
        return result | {"outcome": "cloudflare_challenge"}
    if status != 200:
        outcome = {401: "access_restricted", 403: "access_restricted", 404: "robots_missing",
                   410: "robots_missing", 429: "rate_limited"}.get(status, "robots_unavailable")
        return result | {"outcome": outcome}
    policy = response.body.decode("utf-8-sig", "replace")
    lines = [line.partition("#")[0].strip() for line in policy.splitlines()]
    if policy.lstrip().startswith(("<", "{", "[")) or any(lines) and not any(
        re.match(r"^(?:user-agent|allow|disallow|sitemap|crawl-delay)\s*:", line, re.I) for line in lines
    ):
        return result | {"outcome": "invalid_robots"}
    career_allowed, _ = parse_robots(policy, career_path)
    inventory_allowed, delay = parse_robots(policy, cxs_path)
    return result | {
        "outcome": "robots_restricted" if not inventory_allowed or delay > 60 else "authorization_unverified",
        "robots_disallows_career_path": not career_allowed,
        "robots_disallows_inventory_path": not inventory_allowed,
        "crawl_delay_seconds": delay,
    }


async def probe_workday(settings, boards=None, offset=0, limit=15, http=None):
    polling = settings.polling
    http = http or HTTP(1, polling.request_timeout_seconds, polling.per_domain_interval_seconds,
                        budget=80, deadline=180)
    if boards is None:
        boards = workday_roster({"Company Name": c.name, "Career Page": c.career_page,
                               "ATS Platform": c.ats_platform or ""}
                              for c in india_bootstrap(datetime.now(UTC)))
    if not boards or offset >= len(boards):
        print(json.dumps({"event": "workday_probe_summary", "outcome": "no_rows_at_offset",
                          "registered_workday": len(boards), "offset": offset}))
        return 2
    outcomes = Counter()
    policies = {}
    batch = boards[offset:offset + limit]
    processed = 0
    for company, career in batch:
        diagnostic = {"event": "workday_policy_probe", "company": company,
                      "vacancy_retrieval": "requires_verified_permission"}
        identity = tenant_site(career)
        if not identity:
            diagnostic.update(outcome="invalid_or_unsupported_career_url", http_status=None)
        else:
            host, region, tenant, site = identity
            parts = urlsplit(career)
            url = f"https://{host}/robots.txt"
            diagnostic.update(host=host, region=region, tenant=tenant, site=site,
                              career_url=parts._replace(query="", fragment="").geturl(),
                              robots_url=diagnostic_url(url))
            if host not in policies:
                try:
                    policies[host] = await http._robots_response(url)
                except BudgetExceeded:
                    outcomes["deferred"] += 1
                    break
                except SourceError as error:
                    policies[host] = error
            response = policies[host]
            if isinstance(response, SourceError):
                status = getattr(response, "status", None)
                diagnostic.update(outcome="rate_limited" if status == 429 else type(response).__name__,
                                  http_status=status)
            else:
                diagnostic.update(policy_result(response, parts.path, f"/wday/cxs/{tenant}/{site}/jobs"))
        outcomes[diagnostic["outcome"]] += 1
        processed += 1
        print(json.dumps(diagnostic), flush=True)
    resume = offset + processed
    print(json.dumps({"event": "workday_probe_summary", "registered_workday": len(boards),
                      "processed": processed, "outcomes": outcomes, "vacancy_requests": 0,
                      "next_offset": resume if resume < len(boards) else None,
                      "inventory_support": "permission_unverified"}), flush=True)
    return 0 if processed == len(batch) else 1


def alert_vacancies(urls, companies):
    """Identify direct requisition links in user-supplied alerts without network access."""
    owners = {}
    for company in companies:
        identity = tenant_site(company.career_page)
        if identity and company.monitoring_status != "excluded":
            owners.setdefault(identity, set()).add(company.name)
    results = {}
    for url in urls:
        identity = tenant_site(url)
        employers = owners.get(identity, set())
        if len(employers) != 1:
            continue
        parts = urlsplit(url)
        prefix, marker, posting = parts.path.partition("/job/")
        posting = posting.rstrip("/")
        if not marker or not posting or posting.endswith("/apply"):
            continue
        results.setdefault((identity, posting), {
            "company": next(iter(employers)),
            "official_url": parts._replace(path=f"{prefix}/job/{posting}", query="", fragment="").geturl(),
            "availability": "unverified", "publication_date": None,
        })
    return list(results.values())
