"""Import user-selected official vacancy links from local files."""

import csv
from dataclasses import replace
from email import policy
from email.parser import BytesParser
from html.parser import HTMLParser
from io import StringIO
import re
from urllib.parse import urlsplit

from jobradar.adapters import Document, board, document_jobs, lever_fields, normalized, optional_url, text
from jobradar.http import ResponseParseError


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.urls = []

    def handle_starttag(self, tag, attrs):
        if tag == "a" and (href := dict(attrs).get("href")):
            self.urls.append(href)


def read_leads(path):
    with path.open("rb") as file:
        raw = file.read(1_048_577)
    if len(raw) > 1_048_576:
        raise ValueError("Lead files must be at most 1 MiB.")
    if path.suffix.lower() == ".eml":
        message = BytesParser(policy=policy.default).parsebytes(raw)
        links = Links()
        def inline_parts(part):
            if part.get_content_disposition() == "attachment" or part.get_content_maintype() == "message":
                return
            if part.is_multipart():
                for child in part.iter_parts():
                    yield from inline_parts(child)
            else:
                yield part

        for part in inline_parts(message):
            if part.get_content_type() == "text/html":
                links.feed(part.get_content())
            if part.get_content_type() == "text/plain":
                links.urls.extend(re.findall(r"https://[^\s<>\x22]+", part.get_content()))
        candidates = links.urls
    else:
        reader = csv.DictReader(StringIO(raw.decode("utf-8-sig")))
        if "official_url" not in (reader.fieldnames or ()):
            raise ValueError("Lead CSV requires an official_url column.")
        candidates = [row["official_url"] for row in reader]
    urls = list(dict.fromkeys(url for raw in candidates if raw and (url := optional_url(raw))))
    if len(urls) > 75:
        raise ValueError("Lead files may contain at most 75 distinct public links.")
    return urls


def owner(url, companies):
    target = urlsplit(url)
    if not target.path.strip("/"):
        return None
    detected = board(url)
    candidates = []
    for company in companies:
        if company.monitoring_status == "excluded":
            continue
        career = optional_url(company.career_page)
        website = optional_url(company.official_website)
        if detected and career and board(career) == detected and company.ats_endpoint in {
            detected[1], detected[1] + "?content=true" if detected[0] == "greenhouse" else detected[1],
        }:
            candidates.append(company)
        elif not detected and website and target.hostname == urlsplit(website).hostname:
            candidates.append(company)
        elif not detected and website and career and target.hostname == urlsplit(career).hostname:
            official_host = urlsplit(website).hostname.removeprefix("www.")
            if target.hostname == official_host or target.hostname.endswith("." + official_host):
                candidates.append(company)
    return candidates[0] if len(candidates) == 1 else None


async def fetch_lead(company, http, now, url):
    target = board(url)
    if target and target[0] == "greenhouse" and company.ats_platform == "greenhouse":
        path = urlsplit(url).path.strip("/").split("/")
        if len(path) != 3 or path[1] != "jobs" or not re.fullmatch(r"[0-9]+", path[2]):
            raise ResponseParseError("Alert does not identify a specific Greenhouse posting.")
        job_id = path[2]
        result = await http.json(f"{target[1]}/{job_id}")
        if not isinstance(result, dict) or str(result.get("id")) != job_id or not isinstance(result.get("content"), str):
            raise ResponseParseError("Unexpected Greenhouse alert detail identity.")
        location = result.get("location")
        apply = optional_url(result.get("absolute_url"))
        if apply:
            host = urlsplit(apply).hostname
            employer = urlsplit(company.official_website).hostname
            if board(apply) != target and not (employer and (
                host.removeprefix("www.") == employer.removeprefix("www.")
                or host.endswith("." + employer.removeprefix("www."))
            )):
                apply = None
        return [normalized(company, now, job_id, result.get("title"), result["content"],
                           text(location.get("name")) if isinstance(location, dict) else None,
                           url, apply or url, result.get("first_published"), result.get("updated_at"))]
    if target and target == ("lever", company.ats_endpoint):
        path = urlsplit(url).path.strip("/").split("/")
        job_id = path[1] if len(path) >= 2 else ""
        if not re.fullmatch(r"[a-fA-F0-9-]{36}", job_id):
            raise ResponseParseError("Alert does not identify a specific Lever posting.")
        result = await http.json(target[1].split("?")[0] + "/" + job_id)
        if not isinstance(result, dict) or result.get("id") != job_id:
            raise ResponseParseError("Unexpected Lever alert detail identity.")
        job = normalized(company, now, *lever_fields(result))
        if not job.official_apply_url or board(job.official_apply_url) != target:
            raise ResponseParseError("Lever application URL does not match the verified board.")
        return [job]
    response = await http.get(url, same_origin=True)
    page = Document(response.body.decode("utf-8", "replace"))
    jobs = list(document_jobs(replace(company, ats_platform="jsonld"), now, response.url, page))
    if len(jobs) != 1:
        raise ResponseParseError("Alert link did not expose a single JobPosting record.")
    job = jobs[0]
    if not job.official_apply_url or urlsplit(job.official_apply_url).hostname != urlsplit(response.url).hostname:
        raise ResponseParseError("Alert detail application host did not match the approved link.")
    return jobs
