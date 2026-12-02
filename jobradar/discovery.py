"""Independent company discovery and attributed remote listings."""

import io
import re
import zipfile
from dataclasses import replace
from urllib.parse import urljoin, urlsplit

from jobradar.adapters import (
    PUBLIC_ADAPTER, STRUCTURED_ADAPTER, Document, board, identifier, normalized, optional_url, query, text,
)
from jobradar.feeds import EMPLOYER_FEED
from jobradar.http import BudgetExceeded, SourceError
from jobradar.matching import ROLE, remote_eligibility
from jobradar.models import Company, RemoteEligibility, WorkMode

DIRECTORY = "https://codeload.github.com/remoteintech/remote-jobs/zip/refs/heads/main"
DIRECTORY_SOURCE = "https://github.com/remoteintech/remote-jobs"
REMOTIVE = "https://remotive.com/api/remote-jobs?category=software-dev"
HIMALAYAS = "https://himalayas.app/jobs/api"
SEEDS = (
    ("Linear", "https://linear.app", "https://jobs.ashbyhq.com/linear", "saas"),
    ("Cloudflare", "https://www.cloudflare.com", "https://job-boards.greenhouse.io/cloudflare", "technology"),
)


def domain(url):
    valid = optional_url(url)
    return urlsplit(valid).hostname.removeprefix("www.") if valid else ""


def employer_name(name):
    name = re.sub(r"\b(?:pvt\.? ltd|private limited|inc|llc|ltd|limited|corporation|corp|gmbh)\b\.?$", "", name.casefold().strip())
    return "".join(character for character in name if character.isalnum())


def company_candidate(name, website, source, now, career=None, category=None, confidence=.65,
                      geography="Unknown", evidence=None):
    website = optional_url(website) or ""
    name = " ".join(name.split())[:200]
    identity = domain(website) or employer_name(name)
    if not name or not identity:
        raise SourceError("Company candidate is missing a name or identity.")
    return Company(company_id=identifier("employer", identity), name=name, official_website=website,
                   career_page=optional_url(career), company_type=category or "unknown",
                   discovery_source=source, discovery_confidence=confidence, added_at=now,
                   geography=geography, discovery_evidence=optional_url(evidence),
                   classification_confidence=.55 if category and category != "unknown" else None)


def classify(document, existing=None):
    if existing and existing not in {"unknown", "startup"}:
        return existing
    for category, pattern in (
        ("staffing", r"staffing agency|recruitment agency|staff augmentation|recruitment consultancy"),
        ("outsourcing", r"outsourcing (?:company|services|partner)|offshore outsourcing|it services and consulting"),
        ("fintech", r"fintech|payment processing|digital banking"),
        ("saas", r"software as a service|\bsaas\b"),
        ("gcc", r"\b(?:our|its|operates a|established a) global capabilit(?:y|ies) cent(?:er|re)\b"),
    ):
        if re.search(pattern, document[:14000], re.I):
            return category
    return existing or "unknown"


async def directory(http, now):
    response = await http.get(DIRECTORY)
    companies = [
        company_candidate(values["title"], values["website"], DIRECTORY_SOURCE, now,
                          values.get("careers_url"), classify(description))
        for values, description in archive_profiles(
            response.body, r"[^/]+/src/companies/[^/]+\.md", "title|website|careers_url"
        )
        if values.get("title") and optional_url(values.get("website"))
    ]
    if not companies:
        raise SourceError("Employer directory did not contain company candidates.")
    return companies


def archive_profiles(body, pattern, fields):
    """Read bounded Markdown records as data without extracting files."""
    try:
        with zipfile.ZipFile(io.BytesIO(body)) as archive:
            total = 0
            for entry in archive.infolist():
                if not re.fullmatch(pattern, entry.filename) or entry.file_size > 64000:
                    continue
                total += entry.file_size
                if total > 24 * 1024 * 1024:
                    raise SourceError("Directory exceeds its decompression budget.")
                raw = archive.read(entry).decode("utf-8", "replace")
                front = raw.split("---", 2)
                if len(front) != 3 or front[0].strip():
                    continue
                values = {
                    match[1]: match[2].strip().strip("'\042")
                    for match in re.finditer(rf"^({fields}):[ \t]*(.+)$", front[1], re.M)
                }
                yield values, front[2]
    except (zipfile.BadZipFile, OSError, RuntimeError, NotImplementedError):
        raise SourceError("Unable to read the employer directory archive.") from None


class CareerEvidenceUnavailable(SourceError):
    resolution_stage = "career_link_discovery"


class UnsupportedPlatform(SourceError):
    resolution_stage = "unsupported_provider"
    def __init__(self, platform):
        self.platform = platform
        super().__init__("Observed ATS has no validated public adapter.")


def observed_unsupported(url):
    host = urlsplit(url).hostname or ""
    if host.endswith(".myworkdayjobs.com") or host.endswith(".myworkdaysite.com"):
        return "workday"
    if host.endswith(".oraclecloud.com") and "/CandidateExperience/" in urlsplit(url).path:
        return "oracle"
    if host.endswith(".icims.com"):
        return "icims"
    if host.endswith(".darwinbox.com"):
        return "darwinbox"
    if host.endswith(".zohorecruit.com") or host.endswith(".zohorecruit.in"):
        return "zoho"
    if host.endswith(".keka.com"):
        return "keka"
    if host.endswith(".successfactors.com") or host.endswith(".successfactors.eu"):
        return "successfactors"
    return None


async def resolve(company, http, now):
    candidates = [company.career_page] if company.career_page else []
    category = company.company_type
    website = company.official_website
    root = domain(website)

    def first_party(url):
        host = domain(url)
        return bool(root and (host == root or host.endswith("." + root)))

    last_error = None
    if website and not candidates:
        try:
            response = await http.get(website)
        except SourceError as error:
            error.resolution_stage = "employer_homepage"
            raise
        if not first_party(response.url):
            raise SourceError("Employer homepage redirected outside its known domain.")
        homepage = Document(response.body.decode("utf-8", "replace"))
        category = classify(homepage.plain, category)
        candidates.extend(
            link for href in homepage.links
            if (link := optional_url(urljoin(response.url, href)))
            and (board(link) or observed_unsupported(link) or first_party(link) and re.search(
                r"career|(?:^|/)jobs|join-us|work-with-us", urlsplit(link).path, re.I
            ))
        )
    unsupported = None
    candidates = sorted(dict.fromkeys(candidates), key=lambda link: not bool(board(link)))
    for candidate in candidates[:4]:
        unsupported = unsupported or observed_unsupported(candidate)
        detected = board(candidate)
        response = None
        if not detected and first_party(candidate):
            try:
                response = await http.get(candidate)
            except BudgetExceeded:
                raise
            except SourceError as error:
                error.resolution_stage = "career_page"
                last_error = error
                continue
            candidate = response.url
            unsupported = unsupported or observed_unsupported(candidate)
            detected = board(candidate)
        if not detected and response and first_party(candidate):
            page = Document(response.body.decode("utf-8", "replace"))
            for href in page.links:
                link = optional_url(urljoin(candidate, href))
                if link:
                    unsupported = unsupported or observed_unsupported(link)
                if link and (detected := board(link)):
                    candidate = link
                    break
        if detected:
            platform, endpoint = detected
            resolved = replace(company, career_page=candidate, ats_platform=platform, ats_endpoint=endpoint,
                               company_type=category or "unknown", discovery_confidence=max(.8, company.discovery_confidence),
                               classification_confidence=company.classification_confidence or (.6 if category and category != "unknown" else None))
            try:
                jobs = await PUBLIC_ADAPTER.fetch(resolved, http, now)
            except BudgetExceeded:
                raise
            except SourceError as error:
                error.resolution_candidate = replace(company, career_page=candidate, company_type=category,
                                                     classification_confidence=resolved.classification_confidence)
                last_error = error
                continue
            return replace(resolved, monitoring_status="active"), jobs
        if response and first_party(candidate):
            for href in page.job_feeds[:2]:
                endpoint = optional_url(urljoin(candidate, href))
                if not endpoint or urlsplit(endpoint).hostname != urlsplit(candidate).hostname:
                    continue
                resolved = replace(company, career_page=candidate, ats_platform="employer_feed",
                                   ats_endpoint=endpoint, company_type=category or "unknown")
                try:
                    jobs = await EMPLOYER_FEED.fetch(resolved, http, now)
                except BudgetExceeded:
                    raise
                except SourceError as error:
                    last_error = error
                    continue
                return replace(resolved, monitoring_status="active"), jobs
            resolved = replace(company, career_page=candidate, ats_platform="jsonld", ats_endpoint=candidate,
                               company_type=category or "unknown")
            try:
                jobs = await STRUCTURED_ADAPTER.fetch(resolved, http, now)
            except BudgetExceeded:
                raise
            except SourceError as error:
                last_error = error
                continue
            return replace(resolved, monitoring_status="active"), jobs
    if last_error:
        error = last_error
    elif unsupported:
        error = UnsupportedPlatform(unsupported)
    else:
        error = CareerEvidenceUnavailable("No supported career endpoint was validated from observed links.")
    if not hasattr(error, "resolution_candidate"):
        error.resolution_candidate = replace(
            company, company_type=category, classification_confidence=company.classification_confidence
            or (.6 if category and category != "unknown" else None),
        )
    raise error


def adapter_for(company):
    if company.ats_platform == "employer_feed":
        return EMPLOYER_FEED
    return STRUCTURED_ADAPTER if company.ats_platform == "jsonld" else PUBLIC_ADAPTER


def verified_description_link(company, description):
    if not company.ats_platform or not company.ats_endpoint:
        return None
    matches = set()
    for raw in Document(description).links:
        link = optional_url(raw)
        if not link or board(link) != (company.ats_platform, company.ats_endpoint):
            continue
        parts = urlsplit(link)
        segments = parts.path.strip("/").split("/")
        detail = (company.ats_platform == "greenhouse" and len(segments) >= 3 and segments[1] == "jobs"
                  or company.ats_platform in {"ashby", "lever"} and len(segments) >= 2
                  and re.fullmatch(r"[0-9a-fA-F-]{32,36}", segments[1]))
        if detail:
            matches.add(link)
    return next(iter(matches)) if len(matches) == 1 else None


async def remote_feed(provider, http, now, find_company):
    if provider == "Remotive":
        data = await http.json(REMOTIVE)
        rows = data.get("jobs") if isinstance(data, dict) else None
        if not isinstance(rows, list):
            raise SourceError("Unexpected Remotive response schema.")
    else:
        rows = []
        # Inspect the latest listings within the unauthenticated rate budget.
        cursor = None
        cursors = set()
        for _ in range(5):
            url = query(HIMALAYAS, limit=20, cursor=cursor) if cursor else query(HIMALAYAS, limit=20)
            data = await http.json(url)
            if not isinstance(data, dict) or not isinstance(data.get("jobs"), list):
                raise SourceError("Unexpected Himalayas response schema.")
            page = data["jobs"]
            rows.extend(page)
            cursor = data.get("nextCursor")
            if not cursor:
                break
            if not isinstance(cursor, str) or cursor in cursors:
                raise SourceError("Invalid or repeated Himalayas pagination cursor.")
            cursors.add(cursor)

    result = []
    for row in rows:
        if not isinstance(row, dict):
            raise SourceError("Remote listing has unexpected schema.")
        title = text(row.get("title"))
        if not ROLE.search(title):
            continue
        if provider == "Remotive":
            name = text(row.get("company_name"))
            source = optional_url(row.get("url"))
            if not source or domain(source) != "remotive.com":
                continue
            raw_id, location, official = row.get("id"), text(row.get("candidate_required_location")), None
            description, employment, codes = text(row.get("description")), row.get("job_type"), []
        else:
            name = text(row.get("companyName"))
            raw_id = row.get("guid")
            source = optional_url(raw_id)
            if not source or domain(source) != "himalayas.app":
                source = "https://himalayas.app/jobs"
            official = optional_url(row.get("applicationLink"))
            restrictions = row.get("locationRestrictions")
            if not isinstance(restrictions, list):
                restrictions = []
            codes = [item.get("alpha2") if isinstance(item, dict) else item for item in restrictions]
            location = ", ".join(
                text(item.get("name")) if isinstance(item, dict) else text(item) for item in restrictions
            ).strip(", ")
            description, employment = text(row.get("description")), row.get("employmentType")
        if not name or not raw_id:
            continue
        company = find_company(name, official, provider)
        if provider == "Remotive":
            official = verified_description_link(company, description)
        career_board = board(official) if official else None
        if official and not (
            career_board or (company.official_website and domain(official) == domain(company.official_website))
        ):
            official = None
        feed_company = replace(company, ats_platform=provider)
        job = normalized(feed_company, now, raw_id, title, description, location or "Remote",
                         source, official, employment=employment, mode=WorkMode.REMOTE)
        eligibility = remote_eligibility(location, job.description, codes)
        if provider == "Himalayas" and eligibility == RemoteEligibility.UNKNOWN and row.get("locationRestrictions") == []:
            eligibility = RemoteEligibility.WORLDWIDE
        result.append(replace(job, remote_eligibility=eligibility))
    return result
