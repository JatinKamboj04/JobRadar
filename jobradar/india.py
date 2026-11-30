"""India-focused employer leads from the open Wikidata Query Service."""

import re

from jobradar.adapters import optional_url, query
from jobradar.discovery import archive_profiles, classify, company_candidate
from jobradar.http import BudgetExceeded, ResponseParseError, SourceError

SERVICE = "https://query.wikidata.org/sparql"
CITIES = {"Pune": "Q1538", "Bengaluru": "Q1355"}
INDIA_TECH = "India technology"
PAGE_SIZE = 60


async def city_employers(http, now, city, offset=0):
    india_tech = city == INDIA_TECH
    place = "wdt:P17 wd:Q668" if india_tech else f"wdt:P159 wd:{CITIES[city]}"
    types = "wd:Q18388277" if india_tech else "wd:Q4830453 wd:Q783794 wd:Q891723 wd:Q6881511 wd:Q18388277"
    offset = max(0, int(offset))
    sparql = f"""
SELECT DISTINCT ?company ?name ?site WHERE {{
  ?company {place}; wdt:P856 ?site; wdt:P31 ?type; rdfs:label ?name .
  VALUES ?type {{ {types} }}
  FILTER(LANG(?name) = "en")
  FILTER(STRSTARTS(STR(?site), "https://"))
}}
ORDER BY ?company ?name ?site
LIMIT {PAGE_SIZE}
OFFSET {offset}
"""
    data = await http.json(query(SERVICE, query=sparql, format="json"))
    rows = data.get("results") if isinstance(data, dict) else None
    rows = rows.get("bindings") if isinstance(rows, dict) else None
    if not isinstance(rows, list) or len(rows) > PAGE_SIZE:
        raise ResponseParseError("Unexpected Wikidata employer query response.")
    companies = []
    for row in rows:
        if not isinstance(row, dict):
            raise ResponseParseError("Unexpected Wikidata employer record.")
        try:
            item, name, website = (row[key]["value"] for key in ("company", "name", "site"))
        except (KeyError, TypeError):
            raise ResponseParseError("Incomplete Wikidata employer record.") from None
        item_id = item.rsplit("/", 1)[-1] if isinstance(item, str) else ""
        if not re.fullmatch(r"Q[1-9]\d*", item_id) or not isinstance(name, str) or not name.strip() or not optional_url(website):
            continue
        companies.append(company_candidate(name, website, "Wikidata", now, confidence=.65,
                                           geography="India" if india_tech else f"{city}, India",
                                           category="technology" if india_tech else None,
                                           evidence=f"https://www.wikidata.org/wiki/{item_id}"))
    return companies, offset + PAGE_SIZE if len(rows) == PAGE_SIZE else 0


ELEVATION = "https://www.elevationcapital.com/portfolio"
PORTFOLIO_BATCH = 4


async def elevation_employers(http, now, offset=0, *, metrics=None):
    """Rotate through observed profile links, retaining explicit employer websites."""
    from html import unescape
    from urllib.parse import urljoin, urlsplit

    from jobradar.adapters import Document

    host = urlsplit(ELEVATION).hostname
    index = await http.get(ELEVATION)
    if urlsplit(index.url).hostname != host:
        raise ResponseParseError("Portfolio index redirected outside its verified host.")
    links = sorted({
        link.split("?", 1)[0].rstrip("/") for href in Document(index.body.decode("utf-8", "replace")).links
        if (link := optional_url(urljoin(index.url, href)))
        and urlsplit(link).hostname == host
        and re.fullmatch(r"/portfolio/[a-z0-9-]+/?", urlsplit(link).path)
    })
    if not links:
        raise ResponseParseError("Portfolio index did not contain employer profiles.")
    offset = max(0, int(offset))
    if offset >= len(links):
        offset = 0
    stats = {"profiles_available": len(links), "profiles_attempted": 0,
             "profiles_without_website": 0, "profile_request_failures": {}}
    companies = []
    most_recent_error = None
    for profile in links[offset:offset + PORTFOLIO_BATCH]:
        try:
            response = await http.get(profile)
        except BudgetExceeded:
            if stats["profiles_attempted"] == 0:
                raise
            break
        except SourceError as error:
            most_recent_error = error
            stats["profiles_attempted"] += 1
            failures = stats["profile_request_failures"]
            name = type(error).__name__
            failures[name] = failures.get(name, 0) + 1
            continue
        stats["profiles_attempted"] += 1
        if urlsplit(response.url).hostname != host:
            stats["profiles_without_website"] += 1
            continue
        html = response.body.decode("utf-8", "replace")
        page = Document(html)
        heading = re.search(r"<title[^>]*>([^<]+)</title>", html, re.I)
        title = re.split(r"\s+[|–—]\s+", unescape(heading[1]).strip())[0] if heading else ""
        for href, label in page.anchors:
            label = " ".join(label.split())
            visit = re.fullmatch(r"Visit (.+?) website", label, re.I)
            website = optional_url(href)
            if not website or urlsplit(website).hostname == host:
                continue
            explicit_link = optional_url(label) == website
            if not visit and not (title and (explicit_link or label.casefold() in {"visit website", "company website"})):
                continue
            region = "India" if re.search(r"\bregion\s+india\b", page.plain, re.I) else "Unknown"
            companies.append(company_candidate(visit[1] if visit else title, website, "Elevation Capital", now,
                                               category=classify(page.plain, "startup"), confidence=.8,
                                               geography=region, evidence=profile))
            break
        else:
            stats["profiles_without_website"] += 1
    next_offset = offset + stats["profiles_attempted"]
    if metrics is not None:
        metrics.update(stats)
    if most_recent_error and stats["profiles_attempted"] == sum(stats["profile_request_failures"].values()):
        raise most_recent_error
    return companies, next_offset if next_offset < len(links) else 0


APPSUTRA = "https://codeload.github.com/SalesUpLabs/appsutra/zip/refs/heads/main"
APPSUTRA_SOURCE = "https://github.com/SalesUpLabs/appsutra"


async def appsutra_employers(http, now, offset=0):
    """Read vendor-submitted SaaS employer names and websites from the public archive."""
    response = await http.get(APPSUTRA)
    companies = []
    for values, _ in archive_profiles(response.body, r"[^/]+/listings/[^/]+/[^/]+\.md",
                                      "company|website|category"):
        if not values.get("company") or not optional_url(values.get("website")):
            continue
        category = "fintech" if values.get("category", "").casefold() in {"fintech", "payments"} else "saas"
        companies.append(company_candidate(values["company"], values["website"], APPSUTRA_SOURCE, now,
                                           category=category, confidence=.6, evidence=APPSUTRA_SOURCE))
    if not companies:
        raise ResponseParseError("AppSutra archive did not contain usable employer records.")
    return companies, 0
