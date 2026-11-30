"""Documented employer feed acquisition, under the shared HTTP policy."""

from urllib.parse import urljoin, urlsplit

from jobradar.adapters import Document, document_jobs, normalized, optional_url, xml_document
from jobradar.http import BudgetExceeded, ResponseParseError, SourceError


async def personio_jobs(company, http, now):
    response = await http.get(company.ats_endpoint, same_origin=True)
    root = xml_document(response.body)
    if root.tag != "workzag-jobs":
        raise ResponseParseError("Unexpected Personio recruiting XML root.")
    jobs = []
    for position in root.findall("position"):
        key = position.findtext("id", "").strip()
        if not key.isascii() or not key.isdecimal():
            raise ResponseParseError("Invalid Personio vacancy identity.")
        descriptions = []
        for section in position.findall("./jobDescriptions/jobDescription"):
            descriptions.extend(filter(None, [section.findtext("name"), section.findtext("value")]))
        locations = [position.findtext("office"), *(node.text for node in position.findall("./additionalOffices/office"))]
        url = urljoin(response.url, f"/job/{key}")
        # Personio createdAt describes record creation. The feed cannot establish first publication.
        jobs.append(normalized(company, now, key, position.findtext("name"), "\n".join(descriptions),
                               ", ".join(dict.fromkeys(filter(None, locations))), url, url,
                               employment=position.findtext("employmentType")))
    if len({job.job_id for job in jobs}) != len(jobs):
        raise ResponseParseError("Personio inventory contains duplicate vacancy IDs.")
    return jobs


class EmployerFeed:
    async def fetch(self, company, http, now):
        endpoint = optional_url(company.ats_endpoint)
        career = optional_url(company.career_page)
        if not endpoint or not career or urlsplit(endpoint).hostname != urlsplit(career).hostname:
            raise SourceError("Employer feed lacks a verified same-host career page.")
        response = await http.get(endpoint, same_origin=True)
        root = xml_document(response.body)
        tag = root.tag.rsplit("}", 1)[-1]
        if tag == "rss":
            channel = root.find("channel")
            if channel is None:
                raise ResponseParseError("Employer RSS feed lacks a channel.")
            raw_links = (item.findtext("link") for item in channel.findall("item"))
        elif tag == "feed":
            raw_links = (link.get("href") for entry in root.findall("{*}entry")
                         for link in entry.findall("{*}link") if link.get("rel", "alternate") == "alternate")
        else:
            raise ResponseParseError("Employer jobs feed is neither RSS nor Atom.")
        host = urlsplit(response.url).hostname
        links = dict.fromkeys(
            url for raw in raw_links if raw and (url := optional_url(urljoin(response.url, raw)))
            and urlsplit(url).hostname == host
        )
        jobs = {}
        error = None
        for link in list(links)[:12]:
            try:
                detail = await http.get(link, same_origin=True)
            except BudgetExceeded:
                if not jobs:
                    raise
                break
            except SourceError as exc:
                error = exc
                continue
            page = Document(detail.body.decode("utf-8", "replace"))
            for job in document_jobs(company, now, detail.url, page):
                jobs[job.job_id] = job
        if not jobs and links:
            raise error or ResponseParseError("Employer feed links did not expose JobPosting records.")
        return list(jobs.values())


EMPLOYER_FEED = EmployerFeed()
