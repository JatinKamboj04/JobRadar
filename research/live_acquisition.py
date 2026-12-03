"""One-shot public vacancy sample. Uses Python's standard library and curl."""
import argparse
from collections import Counter, defaultdict
import csv
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import html
from itertools import combinations
import json
from pathlib import Path
import re
import subprocess
import tempfile
import time
from urllib.parse import urlencode, urlsplit, urlunsplit
from xml.etree import ElementTree

AGENT = "JobRadarResearch"
IST = timezone(timedelta(hours=5, minutes=30))
UTC = timezone.utc
MAX_BYTES = 6 * 1024 * 1024


@dataclass(frozen=True)
class Source:
    name: str
    kind: str
    url: str
    company: str = ""
    interval: int = 2


SOURCES = (
    Source("Himalayas India", "himalayas", "https://himalayas.app/jobs/api/search?" +
           urlencode({"country": "IN", "q": "software engineer", "sort": "recent", "ai_training": "hide"}), interval=5),
    Source("Remote OK", "remoteok", "https://remoteok.com/api"),
    Source("We Work Remotely Backend", "rss",
           "https://weworkremotely.com/categories/remote-back-end-programming-jobs.rss"),
    Source("We Work Remotely Full Stack", "rss",
           "https://weworkremotely.com/categories/remote-full-stack-programming-jobs.rss"),
    Source("Greenhouse Razorpay", "greenhouse",
           "https://boards-api.greenhouse.io/v1/boards/razorpaysoftwareprivatelimited/jobs?content=true", "Razorpay"),
    Source("Greenhouse Postman", "greenhouse",
           "https://boards-api.greenhouse.io/v1/boards/postman/jobs?content=true", "Postman"),
    Source("Lever Hevo Data", "lever", "https://api.lever.co/v0/postings/hevodata?mode=json&limit=25", "Hevo Data"),
    Source("Lever Aera Technology", "lever", "https://api.lever.co/v0/postings/aeratechnology?mode=json&limit=25",
           "Aera Technology"),
    Source("Ashby Parspec", "ashby", "https://api.ashbyhq.com/posting-api/job-board/parspec", "Parspec"),
)


def fetch(url, max_bytes):
    """Only called with checked-in URLs and their same-origin robots paths."""
    started = time.monotonic()
    with tempfile.TemporaryDirectory() as tmp:
        body = Path(tmp) / "body"
        result = subprocess.run([
            "curl", "--disable", "--silent", "--show-error", "--globoff", "--proxy", "",
            "--proto", "=https", "--connect-timeout", "6", "--max-time", "15",
            "--max-filesize", str(max_bytes), "--user-agent", AGENT,
            "--header", "Accept-Encoding: identity", "--output", str(body),
            "--write-out", "%{json}\n%header{retry-after}\n%header{content-encoding}", url,
        ], capture_output=True, text=True, timeout=17, check=False)
        meta, _, headers = result.stdout.partition("\n")
        retry_after, _, encoding = headers.partition("\n")
        data = json.loads(meta) if meta else {}
        status = data.get("http_code", 0)
        error = {
            6: "dns_failure", 7: "connection_failure", 28: "timeout", 63: "response_too_large",
        }.get(result.returncode, "transport_error" if result.returncode else "")
        row = dict(url=url, dns_resolution="resolved" if data.get("remote_ip") or status else
                   ("failed" if result.returncode == 6 else "unconfirmed"),
                   connection_success=bool(data.get("time_connect") or status),
                   http_status=status or "", content_type=data.get("content_type") or "",
                   response_bytes=data.get("size_download", 0), seconds=round(time.monotonic()-started, 3),
                   retry_after=retry_after, rate_limited=status == 429, outcome=error or (
                       "authentication_or_forbidden" if status in (401, 403) else
                       "rate_limited" if status == 429 else
                       "redirect_not_followed" if 300 <= status < 400 else
                       "http_error" if status != 200 else
                       "unsupported_encoding" if encoding.lower() not in ("", "identity") else "ok"))
        return row, body.read_bytes() if row["outcome"] == "ok" else b""


def robots_policy(row, body):
    if row["http_status"] in (404, 410):
        return "no_robots", None
    if row["outcome"] != "ok":
        return "robots_" + row["outcome"], None
    try:
        rules = body.decode("utf-8-sig").splitlines()
    except UnicodeError:
        return "robots_invalid", None
    if any(line.lstrip().startswith("<") for line in rules):
        return "robots_invalid", None
    if any(re.match(r"\s*(allow|disallow)\s*:", line, re.I) for line in rules) and not any(
        re.match(r"\s*user-agent\s*:", line, re.I) for line in rules
    ):
        return "robots_invalid", None
    groups = []
    agents, directives = [], []
    for line in rules:
        key, sep, value = line.split("#", 1)[0].partition(":")
        if not sep:
            continue
        key, value = key.strip().lower(), value.strip()
        if key == "user-agent":
            if directives:
                groups.append((agents, directives))
                agents, directives = [], []
            agents.append(value.lower())
        elif agents and key in ("allow", "disallow", "crawl-delay", "request-rate"):
            directives.append((key, value))
    groups.append((agents, directives))
    specific = [group for agents, group in groups if AGENT.lower() in agents]
    selected = specific or [group for agents, group in groups if "*" in agents]
    return "robots_available", [rule for group in selected for rule in group]


def robots_access(rules, url):
    parsed = urlsplit(url)
    path = parsed.path + ("?" + parsed.query if parsed.query else "")
    matches = []
    delays = [0.0]
    for key, value in rules or ():
        if key in ("allow", "disallow") and value:
            # All experiment routes are ASCII. Decode percent-encoded ASCII unreserved
            # bytes for comparison without changing literal path or query delimiters.
            normalized = re.sub(r"%([0-9a-fA-F]{2})", lambda token: (
                chr(int(token[1], 16)) if re.fullmatch(r"[A-Za-z0-9._~-]", chr(int(token[1], 16)))
                else token[0].upper()
            ), value)
            anchored = normalized.endswith("$")
            pattern = normalized.removesuffix("$")
            regex = ".*".join(re.escape(part) for part in pattern.split("*"))
            if re.match(regex + ("$" if anchored else ""), path):
                matches.append((len(pattern.replace("*", "")), key == "allow"))
        elif key in ("crawl-delay", "request-rate"):
            try:
                if key == "request-rate":
                    requests, seconds = value.split("/")
                    delays.append(float(seconds) / int(requests))
                else:
                    delays.append(float(value))
            except (ValueError, ZeroDivisionError):
                continue
    return max(matches, default=(0, True))[1], max(delays)


def plain(value):
    return " ".join(html.unescape(re.sub(r"<[^>]*>", " ", str(value or ""))).split())


def link(value):
    if not isinstance(value, str) or any(c.isspace() for c in value):
        return ""
    try:
        parsed = urlsplit(value)
        if parsed.scheme == "https" and parsed.hostname and not parsed.username and not parsed.password:
            return value
    except ValueError:
        pass
    return ""


def date(value):
    try:
        parsed = (datetime.fromtimestamp(value, UTC) if isinstance(value, (int, float)) and not isinstance(value, bool)
                  else datetime.fromisoformat(value.replace("Z", "+00:00")))
        return parsed.astimezone(UTC) if parsed.tzinfo else None
    except (AttributeError, ValueError, TypeError, OverflowError, OSError):
        return None


def payload(source, body):
    if source.kind == "rss":
        if re.search(rb"<!\s*(DOCTYPE|ENTITY)", body, re.I):
            raise ValueError("RSS declarations forbidden")
        root = ElementTree.fromstring(body)
        channel = root.find("channel")
        if root.tag != "rss" or channel is None:
            raise ValueError("Expected RSS channel")
        return [{child.tag.split("}")[-1]: child.text for child in item}
                for item in channel.findall("item")], "rolling feed sample"
    data = json.loads(body)
    if source.kind in ("lever", "remoteok"):
        if not isinstance(data, list):
            raise ValueError("Expected JSON array")
        if source.kind == "remoteok":
            data = [row for row in data if not (isinstance(row, dict) and "legal" in row and "id" not in row)]
        return data, "page limited" if source.kind == "lever" and len(data) >= 25 else (
            "rolling feed sample" if source.kind == "remoteok" else "board response")
    if not isinstance(data, dict) or not isinstance(data.get("jobs"), list):
        raise ValueError("Expected jobs list")
    if source.kind == "himalayas":
        return data["jobs"], "one search page" if data["jobs"] else "valid empty search page"
    if source.kind == "greenhouse" and isinstance(data.get("meta"), dict):
        total = data["meta"].get("total")
        if isinstance(total, int) and total > len(data["jobs"]):
            return data["jobs"], "partial, provider total exceeds response"
    return data["jobs"], "board response"


def normalize(source, raw):
    if not isinstance(raw, dict):
        raise ValueError("Expected vacancy record")
    kind = source.kind
    title = plain(raw.get("title"))
    company = source.company
    location = plain(raw.get("location"))
    mode = ""
    employment = plain(raw.get("employmentType"))
    description = plain(raw.get("description"))
    posted = None
    evidence = ""
    source_date = ""
    salary = ""
    jd = apply = ""
    if kind == "himalayas":
        company = plain(raw.get("companyName"))
        location = "India permitted by country=IN search; verify JD restrictions"
        restrictions = raw.get("locationRestrictions")
        if isinstance(restrictions, list) and restrictions:
            location += " | " + ", ".join(map(str, restrictions))
        mode = "Remote"
        description = description or plain(raw.get("excerpt"))
        jd = link(raw.get("guid"))
        apply = link(raw.get("applicationLink"))
        source_date = raw.get("pubDate")
        evidence = "Himalayas pubDate (last updated); original publication unverified"
        salary = plain(raw.get("salary"))
        if not salary and (raw.get("minSalary") or raw.get("maxSalary")):
            period = raw.get("salaryPeriod") or "annual"
            salary = f"{raw.get('currency') or ''} {raw.get('minSalary') or '?'}–{raw.get('maxSalary') or '?'} ({period})"
            if raw.get("currency") == "INR" and period == "annual" and isinstance(raw.get("maxSalary"), (int, float)):
                salary = f"INR {(raw.get('minSalary') or 0)/100000:g}–{raw['maxSalary']/100000:g} LPA"
    elif kind == "remoteok":
        company, title = plain(raw.get("company")), plain(raw.get("position"))
        mode, jd, apply = "Remote", link(raw.get("url")), link(raw.get("apply_url"))
        source_date, evidence = raw.get("date"), "Remote OK feed date; original publication unverified"
        if raw.get("salary_min") or raw.get("salary_max"):
            salary = f"{raw.get('salary_min') or '?'}–{raw.get('salary_max') or '?'} (currency unverified)"
    elif kind == "rss":
        company = plain(raw.get("company"))
        if not company and ": " in title:
            company, title = title.split(": ", 1)
        mode, jd = "Remote", link(raw.get("link"))
        employment = plain(raw.get("type"))
        location = plain(raw.get("region")) or location
        source_date, evidence = raw.get("pubDate"), "RSS pubDate; original publication unverified"
    elif kind == "greenhouse":
        location = plain(raw["location"].get("name")) if isinstance(raw.get("location"), dict) else ""
        jd, description = link(raw.get("absolute_url")), plain(raw.get("content"))
        # Do not promote an update or a newly indexed timestamp to publication.
        source_date = raw.get("first_published")
        posted = date(source_date)
        evidence = "Greenhouse first_published" if posted else ""
    elif kind == "lever":
        categories = raw.get("categories") or {}
        if not isinstance(categories, dict):
            raise ValueError("Expected Lever categories")
        company, title = source.company, plain(raw.get("text"))
        locations = categories.get("allLocations") or [categories.get("location")]
        location = "; ".join(plain(item) for item in locations if item)
        employment = plain(categories.get("commitment"))
        mode = plain(raw.get("workplaceType"))
        sections = raw.get("lists") or []
        description = plain(raw.get("descriptionPlain") or raw.get("description")) + " " + " ".join(
            plain(section.get("content")) for section in sections if isinstance(section, dict))
        jd, apply = link(raw.get("hostedUrl")), link(raw.get("applyUrl"))
        salary = plain(raw.get("salaryDescriptionPlain"))
    elif kind == "ashby":
        secondary = raw.get("secondaryLocations") or []
        location = "; ".join(filter(None, [location] + [
            plain(item.get("location")) for item in secondary if isinstance(item, dict)]))
        mode = plain(raw.get("workplaceType")) or ("Remote" if raw.get("isRemote") is True else "")
        description = plain(raw.get("descriptionPlain") or raw.get("descriptionHtml"))
        jd, apply = link(raw.get("jobUrl")), link(raw.get("applyUrl"))
        source_date, evidence = raw.get("publishedAt"), "Ashby last publishedAt; original publication unverified"
    if not title or not company:
        raise ValueError("Missing title or company")
    return dict(company=company, job_title=title, location=location, work_mode=mode,
                employment_type=employment, salary=salary, jd_url=jd, application_url=apply, source=source.name,
                source_url=jd or source.url, source_date=source_date or "", publication_evidence=evidence,
                publication_date=posted, description=description, expires=date(raw.get("expiryDate")))


TARGET_ROLE = re.compile(r"software (?:development |applications? )?(?:engineer|developer)|sde\b|"
                         r"back[ -]?end|full[ -]?stack|java (?:engineer|developer)|node\.?js (?:engineer|developer)|"
                         r"member of technical staff|platform engineer|distributed systems", re.I)
OFF_ROLE = re.compile(r"\b(?:qa|sdet|test engineer|quality assurance|front[ -]?end|mobile|embedded|"
                      r"site reliability|sre|data engineer|technical support|engineering manager|director|"
                      r"principal|staff software engineer)\b", re.I)
OFF_STACK = r"(?:\.net|c#|c\+\+|python|ruby|golang|go)"
EXPERIENCE = re.compile(r"\b(\d{1,2}(?:\.\d+)?)\s*(?:[-–—]|to)?\s*(?:\d{1,2}(?:\.\d+)?)?\s*\+?\s*years?"
                        r"\s+(?:of\s+)?(?:[\w-]+\s+){0,4}?experience\b", re.I)
TECH = r"java|spring boot|node\.?js|typescript|javascript|react|microservices|distributed systems|kotlin|postgresql|aws"
TARGET_CITY = r"\b(?:pune|pimpri|chinchwad|hinj[ae]wadi|bengaluru|bangalore|whitefield)\b"
FOREIGN = r"\b(?:us|usa|united states|canada|uk|united kingdom|europe|germany|australia|singapore|"
FOREIGN += r"mexico|brazil|philippines|france|spain|emea|latam|north america)\b"


def screen(job, now):
    title = job["job_title"].lower()
    description = job["description"]
    employment = job["employment_type"].lower()
    place = job["location"].lower()
    target_city = re.search(TARGET_CITY, place)
    remote = "remote" in job["work_mode"].lower() or "remote" in place
    india_remote = remote and re.search(r"\b(?:india|worldwide|anywhere in the world|global)\b", place)
    qualifications = re.split(r"\b(?:nice to have|preferred qualifications|bonus points)\b", description, maxsplit=1, flags=re.I)[0]
    experience = list(EXPERIENCE.finditer(qualifications))
    skills = sorted({match.lower() for match in re.findall(rf"\b(?:{TECH})\b", qualifications, re.I)})
    concerns, reasons = [], []
    if not TARGET_ROLE.search(title) or (OFF_ROLE.search(title) and not re.search(r"full[ -]?stack|back[ -]?end", title)):
        reasons.append("role outside target")
    if re.search(r"\b(?:intern(?:ship)?|apprentice(?:ship)?|freelance|contractor|contract|temporary|part[ -]?time)\b",
                 f"{title} {employment}"):
        reasons.append("explicit non-full-time or non-permanent employment")
    elif re.search(r"\b(?:this (?:role|position) is (?:a )?|employment type:\s*)(?:fixed.term|contract|temporary|freelance)\b",
                   description, re.I):
        reasons.append("explicit non-permanent employment in JD")
    elif not employment:
        concerns.append("employment type not mentioned")
    if re.search(r"\b(?:staffing agency|recruitment agency|it outsourcing|it services company)\b",
                 job["company"], re.I) or re.search(
        r"\b(?:we are|is) an? (?:global )?(?:staffing|recruitment|outsourcing|it services) (?:company|agency|firm)\b",
        description, re.I
    ):
        reasons.append("explicitly excluded employer type")
    if re.search(rf"(?<![\w.]){OFF_STACK}(?=\s|$|[),/:-])", title):
        reasons.append("title centers on an excluded stack")
    elif re.search(rf"\b(?:required|must have)[: ]+{OFF_STACK}(?!\w)", qualifications, re.I) and not skills:
        reasons.append("JD centers on an excluded stack")
    if not target_city and not india_remote:
        if remote and not re.search(FOREIGN, place):
            concerns.append("India remote eligibility unverified")
        elif place:
            reasons.append("location outside target markets")
        else:
            concerns.append("location not mentioned")
    if remote and re.search(r"\b(?:excluding|except)\s+india\b|\bindia\s+(?:excluded|ineligible)\b",
                            place + " " + description, re.I) and not target_city:
        reasons.append("India explicitly excluded")
    if re.search(r"\b(?:only (?:in|within)|must (?:be based|reside) in) (?:the )?" + FOREIGN, description, re.I):
        concerns.append("JD contains a foreign residency restriction; review scope") if target_city else reasons.append(
            "explicit foreign residency restriction")
    if not experience:
        concerns.append("experience not mentioned or unparsed")
    elif all(float(item.group(1)) >= 5 for item in experience):
        reasons.append("minimum experience appears to be 5+ years")
    elif any(float(item.group(1)) >= 5 for item in experience):
        concerns.append("mixed experience requirements; review mandatory minimum")
    if any(float(item.group(1)) >= 3 for item in experience):
        concerns.append("confirm internship counts toward qualifying experience")
    amount = re.search(r"(?:₹|INR\s*)\s*(\d+(?:\.\d+)?)(?:\s*(?:[-–—]|to)\s*(?:₹|INR\s*)?\s*(\d+(?:\.\d+)?))?\s*(?:lpa|lakhs? per annum)\b",
                       job["salary"], re.I)
    if amount and float(amount.group(2) or amount.group(1)) < 18:
        reasons.append("advertised INR ceiling below 18 LPA")
    elif not job["salary"]:
        concerns.append("salary not disclosed or unparsed")
    if not job["jd_url"]:
        concerns.append("working JD link not established")
    if not description:
        concerns.append("description missing")
    if not job["work_mode"]:
        job["work_mode"] = "Remote" if remote else "Not mentioned"
    if job["expires"] and job["expires"] <= now:
        reasons.append("provider listing expired")
    posted = job["publication_date"]
    if posted and posted > now:
        posted = None
        concerns.append("future publication timestamp")
    if posted and now - posted > timedelta(hours=48):
        reasons.append("original publication older than 48 hours")
    return job | dict(experience="; ".join(dict.fromkeys(item.group() for item in experience)),
                      required_technologies=", ".join(skills), publication_date=posted,
                      decision="explicitly ineligible" if reasons else
                      "potentially eligible" if concerns or not posted else "confirmed eligible",
                      eligibility_concerns="; ".join(concerns), rejection_reason="; ".join(reasons),
                      freshness=("Date not mentioned" if not posted else "Fresh" if now-posted <= timedelta(hours=24)
                                 else "Recent" if now-posted <= timedelta(hours=48) else "Older than 48 hours"))


def identity(job):
    # Exact URL equivalence only. Retain tracking/query arguments which could identify the requisition.
    value = job["jd_url"] or job["application_url"]
    if not value:
        return None
    url = urlsplit(value)
    return urlunsplit((url.scheme, url.netloc.lower(), url.path.rstrip("/"), url.query, ""))


def write_csv(folder, name, fields, rows):
    with (folder / name).open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fields.split(), extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            safe = {}
            for key, value in row.items():
                if isinstance(value, datetime):
                    value = value.astimezone(IST).isoformat()
                if isinstance(value, str) and (value.startswith(("\t", "\r")) or value.lstrip().startswith(("=", "+", "-", "@"))):
                    value = "'" + value
                safe[key] = value
            writer.writerow(safe)


def collect(folder, request=fetch, now=None):
    start = time.monotonic()
    now = now or datetime.now(UTC)
    folder.mkdir(parents=True, exist_ok=True)
    network, stats, observations = [], [], []
    last_request, policies = {}, {}
    throttled = set()

    def get(source, url, stage, limit, interval):
        host = urlsplit(url).netloc
        wait = last_request.get(host, 0) + interval - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        try:
            row, body = request(url, limit)
        except (subprocess.TimeoutExpired, OSError, ValueError) as exc:
            row = dict(url=url, outcome=type(exc).__name__, http_status="", dns_resolution="unconfirmed")
            body = b""
        last_request[host] = time.monotonic()
        if row.get("rate_limited"):
            throttled.add(host)
        network.append(row | dict(source=source.name, stage=stage, usable_vacancy_payload=False))
        return network[-1], body

    for source in SOURCES:
        beginning = len(network)
        started = time.monotonic()
        url = urlsplit(source.url)
        stat = dict(source=source.name, endpoint=source.url, retrieved=0, normalized=0, malformed=0,
                    confirmed_eligible=0, potentially_eligible=0, verified_48h=0, undated=0,
                    rejected=0, withheld=0, jd_links=0, apply_links=0, accessed=False, usable_payload=False)
        stats.append(stat)
        if url.netloc not in policies:
            robot_url = f"https://{url.netloc}/robots.txt"
            row, body = get(source, robot_url, "robots", 512 * 1024, source.interval)
            policies[url.netloc] = robots_policy(row, body)
        status, rules = policies[url.netloc]
        stat["policy"] = status
        stat["outcome"] = status
        try:
            if url.netloc in throttled:
                stat["outcome"] = "host_rate_limited"
                continue
            if status not in ("robots_available", "no_robots"):
                continue
            allowed, delay = robots_access(rules, source.url)
            if not allowed:
                stat["policy"] = stat["outcome"] = "robots_disallowed"
                continue
            interval = max(source.interval, delay)
            if interval > 30:
                stat["outcome"] = "crawl_delay_exceeds_experiment_budget"
                continue
            row, body = get(source, source.url, "inventory", MAX_BYTES, interval)
            stat["outcome"] = row["outcome"]
            if row["outcome"] != "ok":
                continue
            stat["accessed"] = True
            try:
                records, stat["scope"] = payload(source, body)
            except (ValueError, ElementTree.ParseError):
                stat["outcome"] = row["outcome"] = "payload_parse_failure"
                continue
            stat["retrieved"] = len(records)
            for record in records:
                if source.kind == "ashby" and isinstance(record, dict) and record.get("isListed") is False:
                    stat["withheld"] += 1
                    continue
                try:
                    job = screen(normalize(source, record), now)
                except (TypeError, ValueError, AttributeError):
                    stat["malformed"] += 1
                    continue
                stat["normalized"] += 1
                stat["jd_links"] += bool(job["jd_url"])
                stat["apply_links"] += bool(job["application_url"])
                key = job["decision"].replace(" ", "_") if not job["rejection_reason"] else "rejected"
                stat[key] += 1
                if key != "rejected":
                    stat["verified_48h" if job["publication_date"] else "undated"] += 1
                # Expiry and redistribution constraints: retain only aggregate yield from Himalayas.
                if source.kind == "himalayas":
                    stat["withheld"] += 1
                observations.append((job, source.kind != "himalayas"))
            stat["usable_payload"] = row["usable_vacancy_payload"] = not records or stat["normalized"] > 0
            matches = stat["confirmed_eligible"] + stat["potentially_eligible"]
            stat["outcome"] = ("record_parse_failure" if records and not stat["normalized"] and stat["malformed"]
                               else "valid_empty" if not records else
                               "partial_record_parse" if stat["malformed"] else
                               "matches_found" if matches else "no_matching_jobs_in_sample")
            row["outcome"] = stat["outcome"]
        finally:
            stat["requests"] = len(network) - beginning
            stat["seconds"] = round(time.monotonic() - started, 3)

    groups = defaultdict(list)
    for index, (job, export) in enumerate(observations):
        groups[identity(job) or ("no_url", index)].append((job, export))
    overlaps = Counter()
    counts = Counter()
    output = defaultdict(list)
    for group in groups.values():
        matches = [(job, export) for job, export in group if not job["rejection_reason"]]
        for pair in combinations(sorted({job["source"] for job, _ in group}), 2):
            overlaps[pair] += 1
        pool = matches or group
        ranked = sorted(pool, key=lambda item: (bool(item[0]["publication_date"]), item[0]["decision"] ==
                                                "confirmed eligible", bool(item[0]["application_url"])), reverse=True)
        job = ranked[0][0]
        bucket = "rejected" if not matches else "eligible" if job["publication_date"] else "undated"
        counts[bucket] += 1
        if matches:
            counts[job["decision"]] += 1
        # Export only records whose own source supports the bucket, without borrowing restricted fields.
        for candidate, export in ranked:
            if export and (bucket != "eligible" or candidate["publication_date"]):
                output[bucket].append(candidate | dict(publication_date=candidate["publication_date"] or "Date not mentioned",
                                                        observed_at_ist=now))
                break
    fields = ("company job_title location work_mode experience employment_type required_technologies salary publication_date "
              "freshness source_date publication_evidence jd_url application_url source source_url decision eligibility_concerns "
              "rejection_reason observed_at_ist")
    for bucket in ("eligible", "undated", "rejected"):
        write_csv(folder, f"{bucket}_vacancies.csv", fields, output[bucket])
    write_csv(folder, "networking_results.csv", "source stage url dns_resolution connection_success http_status content_type "
              "response_bytes seconds retry_after rate_limited usable_vacancy_payload outcome", network)
    write_csv(folder, "source_acquisition_results.csv", "source endpoint policy outcome scope accessed usable_payload retrieved "
              "normalized malformed confirmed_eligible potentially_eligible verified_48h undated rejected withheld jd_links apply_links requests seconds", stats)
    write_csv(folder, "source_overlap.csv", "source_a source_b shared_exact_urls", [
        dict(source_a=a, source_b=b, shared_exact_urls=n) for (a, b), n in overlaps.items()])
    reasons = Counter(reason for job, _ in observations for reason in job["rejection_reason"].split("; ") if reason)
    accessed = sum(row["accessed"] for row in stats)
    usable = sum(row["usable_payload"] for row in stats)
    retrieved = sum(row["retrieved"] for row in stats)
    lines = [
        "# JobRadar research acquisition", "", f"Observed at {now.astimezone(IST).isoformat()}.",
        "", f"- Source routes attempted: {len(stats)}", f"- Inventories successfully accessed: {accessed}",
        f"- Usable inventory payloads (includes valid empty): {usable}", f"- Vacancy records retrieved: {retrieved}",
        f"- Unique normalized vacancies: {len(groups)}",
        f"- Unique confirmed eligible: {counts['confirmed eligible']}",
        f"- Unique potentially eligible: {counts['potentially eligible']}",
        f"- Unique matching with verified original publication within 48 hours: {counts['eligible']}",
        f"- Unique matching with missing or uncertain original publication: {counts['undated']}",
        f"- Unique rejected: {counts['rejected']}",
        f"- Requests (including robots): {len(network)}", f"- Elapsed: {time.monotonic()-start:.2f}s",
        "", "## Source outcomes", "",
    ]
    lines += [f"- {s['source']}: {s['outcome']}; retrieved {s['retrieved']}; "
              f"matching {s['confirmed_eligible'] + s['potentially_eligible']}; withheld {s['withheld']}" for s in stats]
    lines += ["", "## Rejection reasons (source observations, multiple reasons possible)", ""]
    lines += [f"- {reason}: {count}" for reason, count in reasons.most_common()] or ["- None observed."]
    lines += ["", "Himalayas findings are aggregate only. Counts can exceed exported row totals.",
              "Verified dates are provider original-publication fields. Link destinations and eligibility require manual review.",
              "Source attribution: [Himalayas](https://himalayas.app/), [Remote OK](https://remoteok.com/), "
              "[We Work Remotely](https://weworkremotely.com/)."]
    (folder / "execution_summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return usable


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = collect(args.output)
    print(f"Usable vacancy payloads: {result}. See {args.output / 'execution_summary.md'}.")
    raise SystemExit(0 if result else 1)
