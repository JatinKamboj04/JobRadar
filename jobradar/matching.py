"""Independent eligibility rules and deterministic candidate relevance scoring."""

import re
from dataclasses import dataclass, replace

from jobradar.models import RemoteEligibility, WorkMode

ALIASES = {
    "REST APIs": ("rest api", "restful", "rest apis"),
    "Spring Framework": ("spring framework", "spring mvc", "spring"),
    "Spring Boot": ("spring boot", "springboot"),
    "Java": ("java", "jdk", "java ee"),
    "Distributed systems": ("distributed system", "distributed systems"),
    "PostgreSQL": ("postgresql", "postgres"),
    "AWS": ("aws", "amazon web services"),
    "Microservices": ("microservices", "microservice", "micro-services"),
    "CI/CD": ("ci/cd", "continuous integration", "continuous delivery"),
    "Event-driven architecture": ("event-driven", "event driven"),
    "OAuth2": ("oauth2", "oauth 2", "oauth 2.0"),
    "Caching": ("caching", "cache"),
}
ROLE = re.compile(r"backend|back.end|software|\bsde(?:[- ]?[12])?\b|\bjava\b|microservices|platform engineer|member of technical staff|technical staff member", re.I)
EXCLUDED_TITLE = re.compile(r"\b(intern(?:ship)?|fresher|new grad(?:uate)?|principal|director|chief|vice president|vp|manager|graduate trainee|frontend|front.end|staff (?:software |backend |platform |full.?stack |java )?engineer)\b", re.I)
FRONTEND = re.compile(r"\b(frontend|front.end)\b", re.I)
BACKEND = re.compile(r"back.?end|java\b|microservice|distributed systems|platform engineer", re.I)
YEARS = re.compile(r"(?<![\d.])(\d{1,2}(?:\.\d+)?)\s*(?:(?:-|–|—|to)\s*(\d{1,2}(?:\.\d+)?)\s*|(\+)\s*)?\s*(?:years?|yrs?)\b", re.I)
APAC = re.compile(r"\b(?:apac|asia[ -]pacific)\b", re.I)
INDIA = re.compile(r"\b(?:india|pune|bengaluru|bangalore|hyderabad|mumbai|chennai|delhi|gurugram|noida)\b", re.I)
WORLD = re.compile(r"\b(?:worldwide|anywhere in the world|work from anywhere|global remote|remote globally)\b", re.I)
CITY_ALIASES = {
    "pune": ("pimpri-chinchwad", "pimpri chinchwad", "hinjawadi", "hinjewadi", "kharadi"),
    "bengaluru": ("bangalore",),
    "bangalore": ("bengaluru",),
}
REMOTE_ROLE = re.compile(r"\b(?:this (?:role|position|job) is (?:fully |100% )?remote|"
                         r"work (?:fully )?remotely from india|remote (?:role|position) (?:in|within) india)\b", re.I)
KNOWN_RESTRICTION = re.compile(r"\b(?:usa|us|united states|uk|united kingdom|canada|europe|eu|emea|australia|new zealand|germany|france|singapore|japan|china|philippines|south africa|united arab emirates|uae|turkey|spain|italy|ireland|sweden|netherlands|switzerland|poland|portugal|new york|san francisco|london|tokyo|latam|brazil|mexico|north america|latin america)\b", re.I)
EXPLICIT_EXCLUSION = re.compile(r"(?:exclud(?:e[sd]?|ing)|except|outside)\s+(?:candidates (?:in|from)\s+)?india\b|\bindia\s+(?:is\s+)?(?:excluded|ineligible|not eligible)", re.I)
RESTRICTION_LINE = re.compile(r"(?:must|only|limited to|eligible|based in|located in|reside in|work (?:fully )?remotely from|hiring in|candidates (?:in|from)|open to)", re.I)


REQUIRED = re.compile(r"\b(required|requirements|qualifications|must have|essential|minimum)\b", re.I)
PREFERRED = re.compile(r"\b(preferred|nice to have|bonus|desirable|a plus|good to have)\b", re.I)
HARD_LOCATION = re.compile(r"\b(?:only|must (?:be|live|reside|work)|limited to|restricted to|must currently be)\b", re.I)
GEO_PREFIX = re.compile(r"\b(?:candidates|applicants|eligible|hiring|resid(?:e|ency)|work (?:fully )?remotely|remote (?:only )?(?:from|within|in)|based|located|based applicants)\b", re.I)
OTHER_ROLES = re.compile(
    r"\b(?:sdet|test automation|quality assurance|software (?:test engineer|engineer in test)|"
    r"qa engineer|solutions architect|sales engineer|account executive|account manager|"
    r"technical support|embedded|firmware|mobile (?:software )?(?:engineer|developer)|"
    r"(?:android|ios|react native|flutter) (?:engineer|developer)|"
    r"devops|site reliability|sre|data engineer(?:ing)?|data scientist)\b", re.I
)
APPLICATION_WORK = re.compile(
    r"\b(?:backend|back[- ]end|spring boot|application (?:development|services)|"
    r"(?:build|develop|design|implement|own)\w* (?:[\w-]+ ){0,4}(?:apis|microservices|backend services))\b", re.I
)
MANDATORY_STACK = re.compile(
    r"\b(?:must (?:have|know|be proficient in)|mandatory|requires? (?:strong |proven )?experience (?:with|in))"
    r"[^.!;\n]{0,85}\b(?:golang|go|python|rust|ruby|php|node\.js|c#|c\+\+)\b", re.I
)
JAVA_STACK = re.compile(r"\b(?:java|spring(?: boot| framework)?|jdk)\b", re.I)



def experience(description):
    matches = []
    preferred = False
    for line in re.split(r"\n|(?<=[.!?;])\s+", description):
        header = line.strip().rstrip(":")
        if len(header) < 45 and not YEARS.search(header):
            if PREFERRED.search(header):
                preferred = True
            elif REQUIRED.search(header):
                preferred = False
        for match in YEARS.finditer(line):
            before = line[max(0, match.start() - 55):match.start()]
            after = line[match.end():match.end() + 90]
            vicinity = before + " " + after
            if not re.search(r"experience|professional|engineering|development|working|expertise|proficiency", vicinity, re.I):
                continue
            if re.search(r"founded|company history|parental leave|vesting|anniversary", vicinity, re.I):
                continue
            if (preferred or PREFERRED.search(line)) and not REQUIRED.search(line):
                continue
            lower, upper, _ = match.groups()
            minimum, maximum = float(lower), float(upper) if upper else None
            if maximum is not None and maximum < minimum:
                continue
            if re.search(r"\b(?:maximum|up to|at most)\s*$", before, re.I):
                minimum, maximum = None, minimum
            explicit_total = re.search(r"\b(?:overall|total|professional|industry)\b", vicinity, re.I)
            generic = re.match(r"\s+(?:of\s+)?(?:relevant\s+)?(?:experience|software engineering experience|software development experience)\b",
                               after, re.I)
            matches.append((2 if explicit_total else 1 if generic else 0, minimum, maximum))
    if not matches:
        return None, None
    strength = max(item[0] for item in matches)
    options = [(lower, upper) for rank, lower, upper in matches if rank == strength]
    return min(options, key=lambda pair: (pair[0] is None, pair[0] or 0))


def remote_eligibility(location, description, countries=None):
    content = location + "\n" + description
    if EXPLICIT_EXCLUSION.search(content):
        return RemoteEligibility.RESTRICTED
    lines = re.split(r"\n|(?<=[.;])\s+", description)
    relevant = [line for line in lines if RESTRICTION_LINE.search(line) and GEO_PREFIX.search(line)]
    restrictions = [line for line in relevant if HARD_LOCATION.search(line) and KNOWN_RESTRICTION.search(line)]
    hard_location = HARD_LOCATION.search(location) and KNOWN_RESTRICTION.search(location)
    if (hard_location and not INDIA.search(location) or restrictions
            and not any(INDIA.search(line) for line in restrictions)
            and not any(INDIA.search(line) for line in relevant if line not in restrictions)):
        return RemoteEligibility.RESTRICTED
    if countries:
        codes = {value.upper() for value in countries if isinstance(value, str) and value}
        if codes and not codes & {"IN", "IND", "INDIA"}:
            return RemoteEligibility.RESTRICTED
        if codes & {"IN", "IND", "INDIA"}:
            return RemoteEligibility.APAC_INDIA if APAC.search(location) else RemoteEligibility.INDIA
    geo_text = "\n".join(relevant)[:12000]
    geo_text = re.sub(r"\b(?:teams? (?:in|based in) india|india (?:sales|customers?|market))\b", "", geo_text, flags=re.I)
    if INDIA.search(location) or INDIA.search(geo_text):
        return RemoteEligibility.APAC_INDIA if APAC.search(location + " " + geo_text) else RemoteEligibility.INDIA
    if KNOWN_RESTRICTION.search(location) and not WORLD.search(location):
        return RemoteEligibility.RESTRICTED
    if WORLD.search(location) or WORLD.search(geo_text) or WORLD.search(description):
        return RemoteEligibility.WORLDWIDE
    if any(KNOWN_RESTRICTION.search(line) and re.search(r"candidates|applicants|resid|hiring", line, re.I)
           for line in relevant):
        return RemoteEligibility.RESTRICTED
    return RemoteEligibility.UNKNOWN


def enrich(job):
    location = job.location or ""
    mode = job.work_mode
    if mode == WorkMode.UNKNOWN:
        if re.search(r"\bhybrid\b", location, re.I):
            mode = WorkMode.HYBRID
        elif re.search(r"\bremote\b|worldwide", location, re.I):
            mode = WorkMode.REMOTE
        elif re.search(r"\bon.?site\b", location, re.I):
            mode = WorkMode.ONSITE
        elif REMOTE_ROLE.search(job.description):
            mode = WorkMode.REMOTE
    eligibility = job.remote_eligibility
    if mode == WorkMode.REMOTE and eligibility == RemoteEligibility.UNKNOWN:
        eligibility = remote_eligibility(location, job.description)
    minimum, maximum = experience(job.description)
    return replace(job, work_mode=mode, remote_eligibility=eligibility,
                   minimum_experience=job.minimum_experience if job.minimum_experience is not None else minimum,
                   maximum_experience=job.maximum_experience if job.maximum_experience is not None else maximum)


def _word(term, text):
    return re.search(r"(?<![\w])" + re.escape(term) + r"(?![\w])", text, re.I) is not None


def _role_spelling(title):
    title = re.sub(r"\bsde[ -]?(?:ii|2)\b", "SDE-2", title, flags=re.I)
    return re.sub(r"\bsoftware engineer[ -]+2\b", "Software Engineer II", title, flags=re.I)


def _city(city, location):
    return any(_word(name, location) for name in (city, *CITY_ALIASES.get(city.casefold(), ())))


def exclusions(job, company, profile, *, preliminary=False):
    reasons = []
    title = job.title
    excluded = EXCLUDED_TITLE.search(title)
    custom_roles = set(profile.excluded_roles) - {
        "Intern", "Fresher", "Frontend-only", "Non-engineering", "Staff Engineer", "Principal Engineer", "Director",
    }
    if (not ROLE.search(title) and not any(_word(role, title) for role in profile.target_roles)
            or OTHER_ROLES.search(title)
            or any(_word(role, title) for role in custom_roles)
            or excluded and not (FRONTEND.fullmatch(excluded.group()) and BACKEND.search(title))):
        reasons.append("Role outside target engineering scope")
    if not preliminary and not reasons:
        if re.search(r"\bplatform engineer", title, re.I) and not re.search(r"\b(?:back[- ]?end|java)\b", title, re.I) \
                and not APPLICATION_WORK.search(job.description):
            reasons.append("Platform role lacks backend application responsibilities")
        elif MANDATORY_STACK.search(job.description) and not JAVA_STACK.search(title + "\n" + job.description):
            reasons.append("Mandatory stack does not include Java")
    if re.search(r"\bintern(?:ship)?\b", job.employment_type or "", re.I):
        reasons.append("Internship")
    if company.company_type in profile.excluded_company_types:
        reasons.append("Excluded company type")
    if job.work_mode == WorkMode.REMOTE:
        if job.remote_eligibility == RemoteEligibility.RESTRICTED or job.remote_eligibility.value not in profile.remote_eligibility:
            reasons.append("Remote eligibility outside preferences")
    elif (job.location and not any(_city(city, job.location) for city in profile.cities)
            and (job.work_mode in {WorkMode.ONSITE, WorkMode.HYBRID}
                 or INDIA.search(job.location) or KNOWN_RESTRICTION.search(job.location))):
        reasons.append("Outside preferred cities")
    lower, upper = profile.extended_experience
    if (job.minimum_experience is not None and job.minimum_experience > upper
            or job.maximum_experience is not None and job.maximum_experience < lower):
        reasons.append("Experience outside extended range")
    return reasons


@dataclass(frozen=True)
class Match:
    score: int
    priority: str
    matched: tuple[str, ...]
    missing: tuple[str, ...]
    explanation: str


def priority(score):
    return "High Priority" if score >= 90 else "Priority" if score >= 80 else "Listed"


def score(job, company, settings):
    profile, weights = settings.profile, settings.scoring
    professional = (*profile.primary_skills, *profile.additional_skills)
    adjacent = profile.adjacent_knowledge
    usage = {}
    missing_usage = {}
    outside = ("Python", "Golang", "Ruby", "Rust", "PHP", "C++", "C#", ".NET", "Node.js", "Kubernetes", "Azure", "GCP")
    importance = 1
    for line in job.description.splitlines():
        if PREFERRED.search(line):
            importance = .55
        elif REQUIRED.search(line):
            importance = 1
        for skill in (*professional, *adjacent):
            if any(_word(alias, line) for alias in ALIASES.get(skill, (skill,))):
                usage[skill] = max(usage.get(skill, 0), importance)
        for skill in outside:
            if _word(skill, line):
                missing_usage[skill] = max(missing_usage.get(skill, 0), importance)
    missing = tuple(skill for skill in outside if skill in missing_usage)
    evidence = sum(usage.get(skill, 0) for skill in profile.primary_skills)
    evidence += .45 * sum(usage.get(skill, 0) for skill in profile.additional_skills)
    evidence += .2 * sum(usage.get(skill, 0) for skill in adjacent)
    tech = min(1, evidence / 5) * (1 - min(.35, sum(missing_usage.values()) * .08)) if usage or missing else None
    role = 1 if any(_word(_role_spelling(title), _role_spelling(job.title)) for title in profile.target_roles) else .88 if BACKEND.search(job.title) else .78 if BACKEND.search(job.description) else .55
    low, high = profile.preferred_experience
    exp = None
    if job.minimum_experience is not None or job.maximum_experience is not None:
        job_low = job.minimum_experience or 0
        job_high = job.maximum_experience if job.maximum_experience is not None else float("inf")
        exp = 1 if job_low <= profile.experience_years <= job_high and job_low >= low and job_low <= high else .7 if job_low <= high and job_high >= low else .4
    location = None
    if job.work_mode == WorkMode.REMOTE:
        if job.remote_eligibility != RemoteEligibility.UNKNOWN:
            location = 0 if job.remote_eligibility == RemoteEligibility.RESTRICTED else 1
    elif job.location:
        location = 1 if any(_city(city, job.location) for city in profile.cities) else .5
    domain = None if not company.company_type or company.company_type == "unknown" else (
        1 if company.company_type in profile.preferred_company_types else .5
    )
    components = ((weights.skills, tech, "skills"), (weights.role, role, "role"),
                  (weights.experience, exp, "experience"), (weights.location, location, "location"),
                  (weights.domain, domain, "company domain"))
    total = min(100, max(0, round(sum(weight * (value if value is not None else .5)
                                     for weight, value, _ in components))))
    explanation = "; ".join(
        f"{label}: {weight * value:.1f}/{weight}" if value is not None else f"{label}: unknown ({weight * .5:.1f}/{weight} neutral)"
        for weight, value, label in components
    )
    adjacent_hits = [skill for skill in adjacent if skill in usage]
    if adjacent_hits:
        explanation += "; adjacent knowledge: " + ", ".join(adjacent_hits)
    if job.work_mode == WorkMode.REMOTE and job.remote_eligibility == RemoteEligibility.UNKNOWN:
        explanation += "; verify India eligibility"
    return Match(total, priority(total), tuple(skill for skill in professional if skill in usage), missing, explanation)
