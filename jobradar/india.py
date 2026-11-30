"""India-focused employer leads from the open Wikidata Query Service."""

import re

from jobradar.adapters import optional_url, query
from jobradar.discovery import company_candidate
from jobradar.http import BudgetExceeded, SourceError

SERVICE = "https://query.wikidata.org/sparql"
CITIES = {"Pune": "Q1538", "Bengaluru": "Q1355"}
PAGE_SIZE = 60


async def city_employers(http, now, city, offset=0):
    city_id = CITIES[city]
    offset = max(0, int(offset))
    sparql = f"""
SELECT ?company ?name (MIN(STR(?website)) AS ?site) WHERE {{
  ?company wdt:P159 wd:{city_id}; wdt:P856 ?website; wdt:P31 ?type; rdfs:label ?name .
  VALUES ?type {{ wd:Q4830453 wd:Q783794 wd:Q891723 wd:Q6881511 wd:Q18388277 }}
  FILTER(LANG(?name) = "en")
  FILTER(STRSTARTS(STR(?website), "https://"))
}}
GROUP BY ?company ?name
ORDER BY ?company ?name
LIMIT {PAGE_SIZE}
OFFSET {offset}
"""
    data = await http.json(query(SERVICE, query=sparql, format="json"))
    rows = data.get("results", {}).get("bindings") if isinstance(data, dict) else None
    if not isinstance(rows, list) or len(rows) > PAGE_SIZE:
        raise SourceError("Unexpected Wikidata employer query response.")
    companies = []
    for row in rows:
        if not isinstance(row, dict):
            raise SourceError("Unexpected Wikidata employer record.")
        try:
            item, name, website = (row[key]["value"] for key in ("company", "name", "site"))
        except (KeyError, TypeError):
            raise SourceError("Incomplete Wikidata employer record.") from None
        item_id = item.rsplit("/", 1)[-1] if isinstance(item, str) else ""
        if not re.fullmatch(r"Q[1-9]\d*", item_id) or not isinstance(name, str) or not name.strip() or not optional_url(website):
            continue
        companies.append(company_candidate(name, website, "Wikidata", now, confidence=.65,
                                           geography=f"{city}, India",
                                           evidence=f"https://www.wikidata.org/wiki/{item_id}"))
    return companies, offset + PAGE_SIZE if len(rows) == PAGE_SIZE else 0


ELEVATION = "https://www.elevationcapital.com/portfolio"


async def elevation_employers(http, now, offset=0):
    """Rotate through published portfolio profiles and retain only employer leads."""
    from urllib.parse import urljoin, urlsplit

    from jobradar.adapters import Document

    index = await http.get(ELEVATION)
    links = sorted({
        link for href in Document(index.body.decode("utf-8", "replace")).links
        if (link := optional_url(urljoin(index.url, href)))
        and urlsplit(link).hostname == "www.elevationcapital.com"
        and re.fullmatch(r"/portfolio/[a-z0-9-]+/?", urlsplit(link).path)
    })
    if not links:
        raise SourceError("Elevation portfolio index did not contain employer profiles.")
    offset = max(0, int(offset))
    if offset >= len(links):
        offset = 0
    companies = []
    scanned = 0
    for profile in links[offset:offset + 4]:
        try:
            response = await http.get(profile)
        except BudgetExceeded:
            if scanned == 0:
                raise
            break
        except SourceError:
            scanned += 1
            continue
        scanned += 1
        if urlsplit(response.url).hostname != "www.elevationcapital.com":
            continue
        document = Document(response.body.decode("utf-8", "replace"))
        for href, label in document.anchors:
            visit = re.fullmatch(r"Visit (.+?) website", " ".join(label.split()), re.I)
            website = optional_url(href)
            if not visit or not website or urlsplit(website).hostname.endswith("elevationcapital.com"):
                continue
            # The portfolio supplies funding evidence. The employer site supplies careers evidence.
            companies.append(company_candidate(visit[1], website, "Elevation Capital", now,
                                               category="startup", confidence=.8, geography="Unknown",
                                               evidence=profile))
            break
    next_offset = offset + scanned
    return companies, next_offset if next_offset < len(links) else 0
