"""Public ATS board adapters and employer JSON-LD extraction."""

import hashlib
import json
import re
from typing import Protocol
from dataclasses import replace
from datetime import UTC, date, datetime
from html.parser import HTMLParser
from urllib.parse import parse_qsl, unquote_plus, urlencode, urljoin, urlsplit, urlunsplit
from xml.etree import ElementTree

from jobradar.freshness import parse_publication
from jobradar.http import ResponseParseError, HTTP, SourceError, public_url
from jobradar.models import Company, Job, JobStatus, WorkMode


def identifier(*parts):
    return hashlib.sha256("\0".join(parts).encode()).hexdigest()[:32]


def canonical_url(url):
    parts = public_url(url)
    query = []
    for parameter in parts.query.split("&"):
        key = unquote_plus(parameter.partition("=")[0]).lower()
        if not key.startswith("utm_") and key not in {"fbclid", "gclid"}:
            query.append(parameter)
    return urlunsplit(("https", parts.hostname, parts.path or "/", "&".join(query), parts.fragment))


def optional_url(url):
    try:
        return canonical_url(url) if isinstance(url, str) and url else None
    except SourceError:
        return None


def text(value):
    return value if isinstance(value, str) else ""


def country_label(value):
    value = text(value).strip()
    return {
        "IN": "India", "US": "United States", "GB": "United Kingdom", "CA": "Canada",
        "AU": "Australia", "NZ": "New Zealand", "SG": "Singapore", "DE": "Germany",
        "FR": "France", "JP": "Japan", "CN": "China", "PH": "Philippines",
    }.get(value.upper(), value)


def location_label(value):
    if not isinstance(value, dict):
        return text(value)
    return text(value.get("location_str")) or ", ".join(filter(None, [
        text(value.get("city")), country_label(value.get("country") or value.get("country_name")),
    ]))


class Document(HTMLParser):
    def __init__(self, html):
        super().__init__(convert_charrefs=True)
        self.links, self.structured, self.parts = [], [], []
        self.script = None
        self.anchor = None
        self.anchors = []
        self.job_feeds = []
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if (tag == "link" and attrs.get("href") and attrs.get("type", "").lower()
                in {"application/rss+xml", "application/atom+xml"}
                and "alternate" in attrs.get("rel", "").lower().split()
                and re.search(r"job|career|vacanc|recruit", attrs.get("title", "") + " " + attrs["href"], re.I)):
            self.job_feeds.append(attrs["href"])
        if tag == "a" and attrs.get("href"):
            self.anchor = (attrs["href"], [])
        if tag in {"a", "iframe", "link"}:
            for key in ("href", "src"):
                if attrs.get(key):
                    self.links.append(attrs[key])
        if tag in {"p", "br", "li", "div", "h2", "h3"}:
            self.parts.append("\n")
        if tag == "script":
            self.script = [] if attrs.get("type") == "application/ld+json" else False
        if tag == "style":
            self.script = False

    def handle_data(self, data):
        if isinstance(self.script, list):
            self.script.append(data)
        elif self.script is None:
            self.parts.append(data)
            if self.anchor:
                self.anchor[1].append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self.anchor:
            link, parts = self.anchor
            self.anchors.append((link, "".join(parts)))
            self.anchor = None
        if tag in {"script", "style"}:
            if isinstance(self.script, list):
                try:
                    self.structured.append(json.loads("".join(self.script)))
                except ValueError:
                    pass
            self.script = None

    @property
    def plain(self):
        return "".join(self.parts).strip()


def updated(value):
    try:
        result = datetime.fromisoformat(text(value).replace("Z", "+00:00"))
        return result if result.utcoffset() is not None else None
    except ValueError:
        return None


def board(candidate):
    """Map observed ATS links to documented endpoints."""
    parts = public_url(candidate)
    host = parts.hostname
    segments = [part for part in parts.path.split("/") if part]
    slug = segments[0] if segments else ""
    valid_slug = re.fullmatch(r"[\w-]+", slug, flags=re.ASCII)
    if host in {"boards.greenhouse.io", "job-boards.greenhouse.io", "boards.eu.greenhouse.io", "job-boards.eu.greenhouse.io"}:
        slug = dict(parse_qsl(parts.query)).get("for", slug) if slug == "embed" else slug
        if re.fullmatch(r"[\w-]+", slug, flags=re.ASCII):
            region = "eu." if ".eu." in host else ""
            return "greenhouse", f"https://boards-api.{region}greenhouse.io/v1/boards/{slug}/jobs"
    if valid_slug and host in {"jobs.lever.co", "jobs.eu.lever.co"}:
        region = "eu." if ".eu." in host else ""
        return "lever", f"https://api.{region}lever.co/v0/postings/{slug}?mode=json"
    if valid_slug and host == "jobs.ashbyhq.com":
        return "ashby", f"https://api.ashbyhq.com/posting-api/job-board/{slug}"
    if valid_slug and host in {"careers.smartrecruiters.com", "jobs.smartrecruiters.com"}:
        return "smartrecruiters", f"https://api.smartrecruiters.com/v1/companies/{slug}/postings"
    if re.fullmatch(r"[a-z0-9-]+\.recruitee\.com", host):
        return "recruitee", f"https://{host}/api/offers"
    if re.fullmatch(r"[a-z0-9-]+\.teamtailor\.com", host) and host != "www.teamtailor.com":
        return "teamtailor", f"https://{host}/jobs.rss"
    if re.fullmatch(r"[a-z0-9-]+\.jobs\.personio\.(?:de|com)", host):
        return "personio", f"https://{host}/xml?language=en"
    if valid_slug and host == "apply.workable.com":
        return "workable", f"https://www.workable.com/api/accounts/{slug}?details=true"
    if re.fullmatch(r"[a-z0-9-]+\.workable\.com", host) and host not in {"www.workable.com", "apply.workable.com"}:
        return "workable", f"https://www.workable.com/api/accounts/{host.split('.')[0]}?details=true"
    return None


async def greenhouse_detail(job, company, http, now):
    endpoint = board(company.career_page)
    if endpoint is None or endpoint[0] != "greenhouse" or not re.fullmatch(r"[0-9]+", job.ats_job_id or ""):
        raise ResponseParseError("Invalid Greenhouse detail identity.")
    detail = await http.json(f"{endpoint[1]}/{job.ats_job_id}")
    if not isinstance(detail, dict) or str(detail.get("id")) != job.ats_job_id or not isinstance(detail.get("content"), str):
        raise ResponseParseError("Unexpected Greenhouse job detail response.")
    calendar_date, published_at = parse_publication(detail.get("first_published"))
    if published_at and published_at > now:
        calendar_date, published_at = None, None
    return replace(job, description=Document(detail["content"]).plain[:40000],
                   posted_date=calendar_date or job.posted_date, published_at=published_at or job.published_at,
                   publication_source="Greenhouse detail first_published" if calendar_date else job.publication_source)


class BoardConfigurationError(SourceError):
    pass


class Adapter(Protocol):
    async def fetch(self, company: Company, http: HTTP, now: datetime) -> list[Job]: ...


def _items(data, key):
    value = data.get(key) if isinstance(data, dict) and key else data
    if not isinstance(value, list) or any(not isinstance(item, dict) for item in value):
        raise ResponseParseError("Unexpected job board response schema.")
    return value


def query(url, **values):
    parts = urlsplit(url)
    params = dict(parse_qsl(parts.query))
    params.update(values)
    return urlunsplit(parts._replace(query=urlencode(params)))


def normalized(company, now, raw_id, title, description, location, source, apply=None,
               publication=None, modification=None, employment=None, mode=None):
    if isinstance(raw_id, bool) or not isinstance(raw_id, (int, str)) or not str(raw_id).strip() or not text(title).strip():
        raise ResponseParseError("Job board returned a listing without identity or title.")
    raw_id = str(raw_id)
    source = optional_url(source) or company.career_page or company.official_website
    calendar_date, published_at = parse_publication(publication)
    if published_at and published_at > now:
        calendar_date, published_at = None, None
    publication_sources = {"greenhouse": "Greenhouse inventory first_published",
                           "teamtailor": "Employer JobPosting datePosted",
                           "jsonld": "Employer JobPosting datePosted",
                           "employer_feed": "Employer JobPosting datePosted"}
    return Job(
        job_id=identifier(company.company_id, company.ats_platform or "", raw_id),
        company_id=company.company_id, company_name=company.name, title=title.strip()[:500],
        description=Document(text(description)).plain[:40000], location=text(location).strip()[:500] or None,
        source_url=source, official_apply_url=optional_url(apply), first_detected_at=now,
        company_added_at=company.added_at, ats_platform=company.ats_platform, ats_job_id=raw_id,
        posted_date=calendar_date, published_at=published_at,
        publication_source=publication_sources.get(company.ats_platform) if calendar_date else None,
        source_updated_at=updated(modification),
        employment_type=text(employment) or None, status=JobStatus.OPEN, last_verified_at=now,
        work_mode=mode or WorkMode.UNKNOWN,
    )


def lever_fields(item):
    categories = item.get("categories") or {}
    if not isinstance(categories, dict):
        raise ResponseParseError("Unexpected Lever categories.")
    locations = categories.get("allLocations") or []
    if not isinstance(locations, list):
        raise ResponseParseError("Unexpected Lever location list.")
    sections = item.get("lists") or []
    if not isinstance(sections, list):
        raise ResponseParseError("Unexpected Lever description sections.")
    description = "\n".join(filter(None, [
        text(item.get("descriptionPlain") or item.get("description")),
        *(text(section.get("content")) for section in sections if isinstance(section, dict)),
        text(item.get("additionalPlain") or item.get("additional")),
    ]))
    location = ", ".join(dict.fromkeys(filter(None, [text(categories.get("location")), *map(text, locations)])))
    return (item.get("id"), item.get("text"), description, location, item.get("hostedUrl"),
            item.get("applyUrl"), None, None, categories.get("commitment"), mode_of(item.get("workplaceType")))


class PublicBoard:
    async def fetch(self, company, http, now):
        platform, endpoint = company.ats_platform, company.ats_endpoint
        if not endpoint or not company.career_page:
            raise BoardConfigurationError("Board has no validated source.")
        expected = board(company.career_page)
        if expected is None or expected[0] != platform or endpoint not in {
            expected[1], expected[1] + "?content=true" if platform == "greenhouse" else expected[1],
        }:
            raise BoardConfigurationError("Board endpoint does not match its career link.")
        endpoint = expected[1]
        if platform == "personio":
            from jobradar.feeds import personio_jobs

            return await personio_jobs(company, http, now)
        if platform == "teamtailor":
            return await rss_jobs(company, http, now)
        if platform == "lever":
            rows = []
            for skip in range(0, 20000, 100):
                page = _items(await http.json(query(endpoint, skip=skip, limit=100)), None)
                rows.extend(page)
                if len(page) < 100:
                    break
            else:
                raise SourceError("Lever pagination did not terminate.")
        elif platform == "smartrecruiters":
            rows = []
            for offset in range(0, 20000, 100):
                response = await http.json(query(endpoint, offset=offset, limit=100))
                page = _items(response, "content")
                total = response.get("totalFound")
                if not isinstance(total, int) or not page and offset < total:
                    raise ResponseParseError("Incomplete SmartRecruiters pagination.")
                rows.extend(page)
                if len(rows) >= total:
                    break
                if len(page) != 100:
                    raise ResponseParseError("Incomplete SmartRecruiters page.")
            else:
                raise SourceError("SmartRecruiters pagination did not terminate.")
        else:
            data = await http.json(endpoint)
            rows = _items(data, "offers" if platform == "recruitee" else "jobs")
            if platform == "greenhouse":
                metadata = data.get("meta")
                total = metadata.get("total") if isinstance(metadata, dict) else None
                if type(total) is not int or total != len(rows):
                    raise ResponseParseError("Greenhouse job inventory is incomplete.")

        result = []
        for item in rows:
            if platform == "greenhouse":
                link = item.get("absolute_url")
                fields = (item.get("id"), item.get("title"), item.get("content"),
                          (item.get("location") or {}).get("name"), link, link,
                          item.get("first_published"), item.get("updated_at"))
            elif platform == "lever":
                fields = lever_fields(item)
            elif platform == "ashby":
                if item.get("isListed") is False:
                    continue
                fields = (item.get("id") or item.get("jobUrl"), item.get("title"), item.get("descriptionPlain") or item.get("descriptionHtml"),
                          ", ".join(dict.fromkeys(filter(None, [text(item.get("location")), *(text(entry.get("location")) for entry in item.get("secondaryLocations", []) if isinstance(entry, dict))]))), item.get("jobUrl"), item.get("applyUrl"), None,
                          None, item.get("employmentType"), mode_of(item.get("workplaceType"))
                          or (WorkMode.REMOTE if item.get("isRemote") else None))
            elif platform == "recruitee":
                link = item.get("careers_url")
                fields = (item.get("id"), item.get("title"), item.get("description"),
                          item.get("location") or item.get("city"), link, item.get("careers_apply_url") or link,
                          None, None, item.get("employment_type"), mode_of(item.get("workplace_type")))
            elif platform == "workable":
                link = item.get("url")
                location = item.get("location") or {}
                fields = (item.get("shortcode") or item.get("id"), item.get("title"),
                          item.get("description") or item.get("full_description"),
                          ", ".join(dict.fromkeys(filter(None, [
                              location_label(location), *(location_label(item_location)
                              for item_location in item.get("locations", []) if isinstance(item_location, dict)),
                          ]))),
                          link, item.get("application_url") or link, None, None, None,
                          mode_of(location.get("workplace_type")) if isinstance(location, dict) else None)
            else:
                raw_id = item.get("id")
                if not re.fullmatch(r"[a-zA-Z0-9_-]+", str(raw_id) if raw_id is not None else ""):
                    raise SourceError("Invalid SmartRecruiters job ID.")
                detail = await http.json(f"{endpoint}/{raw_id}")
                sections = (detail.get("jobAd") or {}).get("sections") or {}
                description = "\n".join(text(section.get("text")) for section in sections.values() if isinstance(section, dict))
                location = detail.get("location") or item.get("location") or {}
                link = detail.get("postingUrl") or detail.get("applyUrl")
                fields = (raw_id, detail.get("name") or item.get("name"), description,
                          ", ".join(filter(None, [text(location.get("city")), country_label(location.get("country"))])),
                          link, detail.get("applyUrl") or link, None,
                          None, (detail.get("typeOfEmployment") or item.get("typeOfEmployment") or {}).get("label"),
                          WorkMode.REMOTE if location.get("remote") else None)
            result.append(normalized(company, now, *fields))
        if len({job.job_id for job in result}) != len(result):
            raise ResponseParseError("Board returned duplicate identities across pages.")
        return result


def mode_of(value):
    value = text(value).lower().replace("-", "").replace("_", "")
    return {"remote": WorkMode.REMOTE, "hybrid": WorkMode.HYBRID, "onsite": WorkMode.ONSITE}.get(value)


def xml_document(body):
    if b"\x00" in body or re.search(rb"<!\s*(?:doctype|entity)", body, re.I):
        raise SourceError("XML feeds must omit DTDs and use a supported encoding.")
    try:
        return ElementTree.fromstring(body)
    except (ElementTree.ParseError, ValueError):
        raise ResponseParseError("Invalid public XML response.") from None


async def rss_jobs(company, http, now):
    response = await http.get(company.ats_endpoint)
    root = xml_document(response.body)
    channel = root.find("channel") if root.tag == "rss" else None
    if channel is None:
        raise ResponseParseError("Unexpected Teamtailor RSS response.")
    jobs = []
    for item in channel.findall("item"):
        link = optional_url(item.findtext("link"))
        if not link or urlsplit(link).hostname != urlsplit(response.url).hostname:
            raise SourceError("Teamtailor RSS item lacks a same-site job link.")
        job_response = await http.get(link)
        data = Document(job_response.body.decode("utf-8", "replace"))
        posting = next((entry for value in data.structured for entry in structured_jobs(value)), {})
        date_posted = posting.get("datePosted")
        # An RSS pubDate can mean feed publication. Store only the date on the job detail.
        description = posting.get("description") or item.findtext("description")
        location = posting.get("jobLocation")
        address = location.get("address") if isinstance(location, dict) else {}
        city = address.get("addressLocality") if isinstance(address, dict) else None
        country = address.get("addressCountry") if isinstance(address, dict) else None
        jobs.append(normalized(
            company, now, item.findtext("guid") or link, posting.get("title") or item.findtext("title"),
            description, ", ".join(filter(None, (text(city), text(country)))), link, link,
            date_posted, employment=posting.get("employmentType"),
            mode=WorkMode.REMOTE if posting.get("jobLocationType") == "TELECOMMUTE" else None,
        ))
    if len({job.job_id for job in jobs}) != len(jobs):
        raise SourceError("Teamtailor RSS returned duplicate identities.")
    return jobs


def structured_jobs(value):
    if isinstance(value, list):
        for entry in value:
            yield from structured_jobs(entry)
    elif isinstance(value, dict):
        kinds = value.get("@type", [])
        if kinds == "JobPosting" or isinstance(kinds, list) and "JobPosting" in kinds:
            yield value
        yield from structured_jobs(value.get("@graph"))


async def sitemap_jobs(http, host):
    """Read only same-site sitemaps explicitly advertised in robots.txt."""
    rules = getattr(http, "robots", {}).get(host, "")
    advertised = []
    for line in rules.splitlines():
        key, sep, location = line.partition(":")
        if sep and key.strip().lower() == "sitemap":
            link = optional_url(location.strip())
            if link and urlsplit(link).hostname == host:
                advertised.append(link)
    links, visited = set(), set()
    while advertised and len(visited) < 5:
        sitemap = advertised.pop(0)
        if sitemap in visited:
            continue
        visited.add(sitemap)
        root = xml_document((await http.get(sitemap)).body)
        kind = root.tag.rsplit("}", 1)[-1]
        if kind not in {"urlset", "sitemapindex"}:
            raise SourceError("Unexpected sitemap format.")
        for loc in root.findall("./{*}*/{*}loc"):
            link = optional_url(loc.text)
            if not link or urlsplit(link).hostname != host:
                continue
            if kind == "sitemapindex":
                if re.search(r"job|career|position|vacanc", urlsplit(link).path, re.I):
                    advertised.append(link)
            elif re.search(r"/(?:jobs?|positions?|vacanc(?:y|ies)|openings?|careers)/[^/]+", urlsplit(link).path, re.I):
                links.add(link)
                if len(links) > 100:
                    return links
    return links


def document_jobs(company, now, url, page):
    host = urlsplit(url).hostname
    for item in structured_jobs(page.structured):
        _, expiration = parse_publication(item.get("validThrough"))
        if expiration and expiration <= now:
            continue
        location = item.get("jobLocation")
        locations = location if isinstance(location, list) else [location]
        cities = []
        for entry in locations:
            address = entry.get("address") if isinstance(entry, dict) else None
            if isinstance(address, dict):
                cities.extend(text(address.get(key)) for key in ("addressLocality", "addressRegion"))
                cities.append(country_label(address.get("addressCountry")))
        requirements = item.get("applicantLocationRequirements")
        requirements = requirements if isinstance(requirements, list) else [requirements]
        cities.extend(text(entry.get("name")) for entry in requirements if isinstance(entry, dict))
        identity = item.get("identifier")
        identity = identity.get("value") if isinstance(identity, dict) else identity
        target = optional_url(urljoin(url, text(item.get("url")))) or url
        if urlsplit(target).hostname != host:
            target = url
        job = normalized(company, now, identity or target, item.get("title"), item.get("description"),
                         ", ".join(dict.fromkeys(filter(None, cities))), target, target,
                         item.get("datePosted"), item.get("dateModified"), item.get("employmentType"),
                         WorkMode.REMOTE if item.get("jobLocationType") == "TELECOMMUTE" else None)
        yield job


class StructuredBoard:
    async def fetch(self, company, http, now):
        root = await http.get(company.career_page)
        document = Document(root.body.decode("utf-8", "replace"))
        host = urlsplit(root.url).hostname
        initial_host = urlsplit(company.career_page).hostname
        if host.removeprefix("www.") != initial_host.removeprefix("www."):
            raise SourceError("Career page redirected to a different employer host.")
        links = {
            link for raw in document.links if (link := optional_url(urljoin(root.url, raw)))
            and urlsplit(link).hostname == host and link != root.url
            and re.search(r"/(?:jobs?|positions?|vacanc(?:y|ies)|openings?|careers)/[^/]+", urlsplit(link).path, re.I)
        }
        if not links and not any(next(structured_jobs(value), None) for value in document.structured):
            links.update(await sitemap_jobs(http, host))
        if len(links) > 100:
            raise SourceError("Structured career page exceeds the per-scan crawl budget.")
        jobs = {}
        pages = [(root.url, document)]
        for link in sorted(links):
            response = await http.get(link)
            if urlsplit(response.url).hostname != host:
                raise SourceError("Job detail redirected outside the employer host.")
            pages.append((response.url, Document(response.body.decode("utf-8", "replace"))))
        for url, page in pages:
            for job in document_jobs(company, now, url, page):
                jobs[job.job_id] = job
        if not jobs:
            raise SourceError("No JobPosting records found on the structured career page.")
        return list(jobs.values())


PUBLIC_ADAPTER = PublicBoard()
STRUCTURED_ADAPTER = StructuredBoard()
