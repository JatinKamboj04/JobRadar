"""Read user-labeled Gmail alerts and keep mailbox content out of logs."""

import base64
import binascii
import hashlib
import json
import re
import time
from dataclasses import dataclass
from email import policy
from email.parser import BytesParser
from email.utils import parseaddr
from html.parser import HTMLParser
from urllib.parse import parse_qs, urlsplit, urlunsplit

from jobradar.adapters import optional_url

SCOPE = "https://www.googleapis.com/auth/gmail.readonly"
API = "https://gmail.googleapis.com/gmail/v1/users/me"
TOKEN = "https://oauth2.googleapis.com/token"
MAX_RESPONSE = 2 * 1024 * 1024
MAX_LINKS = 75
ALERT_SENDER_DOMAINS = ("linkedin.com", "naukri.com", "indeed.com", "indeed.co.in", "indeedemail.com",
                        "myworkdayjobs.com", "myworkday.com", "myworkdaysite.com")


class GmailError(RuntimeError):
    """A safe Gmail diagnostic."""


class GmailStatusError(GmailError):
    def __init__(self, status):
        self.status = status
        super().__init__(f"Gmail or OAuth returned HTTP {status}. Check consent, credentials, and API access.")


class MessageTooLarge(GmailError):
    pass


@dataclass(frozen=True)
class Alert:
    url: str
    provider: str
    title: str | None = None
    company: str | None = None
    location: str | None = None
    experience: str | None = None
    reported_date: str | None = None


@dataclass(frozen=True)
class Mail:
    key: str
    alerts: tuple[Alert, ...]
    outcome: str = "processed"


def provider_for(host):
    for domain, name in (("linkedin.com", "LinkedIn"), ("naukri.com", "Naukri"), ("indeed.com", "Indeed"),
                         ("indeed.co.in", "Indeed"), ("indeedemail.com", "Indeed"), ("myworkdayjobs.com", "Workday"),
                         ("myworkdaysite.com", "Workday")):
        if host == domain or host.endswith("." + domain):
            return name
    return "Employer or other alert"


def alert_url(raw):
    url = optional_url(raw.rstrip(".,);"))
    if not url:
        return None
    parts = urlsplit(url)
    provider = provider_for(parts.hostname)
    path = parts.path.rstrip("/")
    query = ""
    if provider == "LinkedIn":
        match = re.fullmatch(r"/(?:comm/)?jobs/view/(?:[\w-]*-)?(\d+)", path)
        if not match:
            return None
        parts = parts._replace(netloc="www.linkedin.com")
        path = f"/jobs/view/{match[1]}"
    elif provider == "Indeed":
        key = parse_qs(parts.query).get("jk", [""])[0]
        if path not in {"/viewjob", "/rc/clk"} or not re.fullmatch(r"[A-Za-z0-9]+", key):
            return None
        path = "/viewjob"
        query = f"jk={key.lower()}"
    elif provider == "Naukri":
        if not path.startswith("/job-listings-"):
            return None
        parts = parts._replace(netloc="www.naukri.com")
    elif not re.search(r"/(?:jobs?|positions?|vacanc(?:y|ies)|openings?|careers|posting)/[^/]+", path, re.I):
        # Lever and Ashby use a board slug followed by a requisition UUID.
        if parts.hostname not in {"jobs.lever.co", "jobs.eu.lever.co", "jobs.ashbyhq.com"}:
            return None
        if not re.fullmatch(r"/[\w-]+/[a-fA-F0-9-]{36}(?:/apply)?", path):
            return None
    return urlunsplit(("https", parts.netloc, path, query, ""))


class AlertHTML(HTMLParser):
    def __init__(self):
        super().__init__()
        self.lines = []
        self.link = None
        self.text = []
        self.hidden = None

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style"}:
            self.hidden = tag
        if self.hidden:
            return
        if tag == "a":
            self.link = dict(attrs).get("href")
            self.text = []
        if tag in {"br", "p", "div", "li", "tr", "td"}:
            self.lines.append("\n")

    def handle_data(self, data):
        if not self.hidden:
            (self.text if self.link else self.lines).append(data)

    def handle_endtag(self, tag):
        if tag == self.hidden:
            self.hidden = None
        if self.hidden:
            return
        if tag == "a" and self.link:
            self.lines.extend(("\n", " ".join(self.text), "\n", self.link, "\n"))
            self.link = None
        if tag in {"p", "div", "li", "tr", "td"}:
            self.lines.append("\n")


def inline_text(part):
    if part.get_filename() or part.get_content_disposition() == "attachment" or part.get_content_maintype() == "message":
        return
    if part.is_multipart():
        # Prefer HTML for anchor text, with plaintext retained for missing links.
        children = sorted(part.iter_parts(), key=lambda child: child.get_content_type() != "text/html")
        for child in children:
            yield from inline_text(child)
    elif part.get_content_type() in {"text/plain", "text/html"}:
        value = part.get_content()
        if part.get_content_type() == "text/html":
            parser = AlertHTML()
            parser.feed(value)
            value = "".join(parser.lines)
        yield value


def parse_alerts(raw):
    message = BytesParser(policy=policy.default).parsebytes(raw)
    sender = parseaddr(str(message.get("From", "")))[1].rpartition("@")[2].lower()
    provider = provider_for(sender)
    results = {}
    labels = {"title": "title", "company": "company", "location": "location", "experience": "experience",
              "published": "reported_date", "posted": "reported_date"}
    for body in inline_text(message):
        lines = [line.strip() for line in body.splitlines() if line.strip()]
        fields = {}
        for index, line in enumerate(lines):
            match = re.fullmatch(r"(title|company|location|experience|published|posted):\s*(.+)", line, re.I)
            if match:
                fields[labels[match[1].lower()]] = match[2][:180]
            links = [url for item in re.findall(r"https://[^\s<>\x22']+", line) if (url := alert_url(item))]
            if not links:
                continue
            if len(links) == 1 and "title" not in fields and index:
                prior = lines[index - 1]
                if len(prior) <= 120 and not re.search(r"https?://|:|^(?:view|apply|see|read|unsubscribe)\b", prior, re.I):
                    fields["title"] = prior
            for url in links:
                if len(results) == MAX_LINKS and url not in results:
                    raise MessageTooLarge("The email contains too many alert links.")
                name = provider if provider != "Employer or other alert" else provider_for(urlsplit(url).hostname)
                results.setdefault(url, Alert(url, name, **(fields if len(links) == 1 else {})))
            fields = {}
    return tuple(results.values())


class Gmail:
    def __init__(self, session, label, token, senders=()):
        self.session = session
        self.label = label
        self.token = token
        self.senders = tuple(sender.strip().casefold() for sender in senders if sender.strip())

    @classmethod
    def connect(cls, environment):
        import requests

        try:
            credentials = json.loads(environment.get("GMAIL_OAUTH_JSON", ""))
            values = {key: credentials[key] for key in ("client_id", "client_secret", "refresh_token")}
            label = environment.get("GMAIL_ALERT_LABEL", "").strip()
            if not label or not all(isinstance(value, str) and value for value in values.values()):
                raise ValueError
        except (TypeError, KeyError, ValueError):
            raise GmailError("Configure GMAIL_OAUTH_JSON and GMAIL_ALERT_LABEL.") from None
        session = requests.Session()
        result = _request(session, "POST", TOKEN, data=values | {"grant_type": "refresh_token"})
        token = result.get("access_token")
        scopes = result.get("scope", credentials.get("scope", ""))
        if not isinstance(token, str) or not token or not isinstance(scopes, str) or set(scopes.split()) != {SCOPE}:
            raise GmailError("Gmail OAuth must report the Gmail read-only scope exclusively.")
        return cls(session, label, token, environment.get("GMAIL_ALERT_SENDERS", "").split(","))

    def get(self, path, **params):
        return _request(self.session, "GET", API + path, params=params,
                        headers={"Authorization": f"Bearer {self.token}"})

    def label_id(self):
        matches = [item["id"] for item in self.get("/labels").get("labels", [])
                   if item.get("name") == self.label and item.get("type") == "user"
                   and re.fullmatch(r"Label_\d+", item.get("id", ""))]
        if len(matches) != 1:
            raise GmailError("The dedicated Gmail user label was not found.")
        return matches[0]

    def allowed_sender(self, value):
        address = parseaddr(value)[1].casefold()
        domain = address.rpartition("@")[2]
        return bool(domain and (address in self.senders or domain in self.senders or any(
            domain == allowed or domain.endswith("." + allowed) for allowed in ALERT_SENDER_DOMAINS
        )))

    def batch(self, completed, maximum=15):
        label = self.label_id()
        selected = []
        links_selected = 0
        page_token = None
        visited = set()
        page_tokens = set()
        stats = {"messages_read": 0, "previously_processed": 0, "mail_scope_skipped": 0, "page_limit_reached": 0}
        for _ in range(20):
            params = {"labelIds": label, "includeSpamTrash": "false", "maxResults": 100, "q": "newer_than:30d"}
            if page_token:
                params["pageToken"] = page_token
            page = self.get("/messages", **params)
            for row in page.get("messages", []):
                message_id = row.get("id", "")
                if not re.fullmatch(r"[a-fA-F0-9]+", message_id) or message_id in visited:
                    continue
                visited.add(message_id)
                key = hashlib.sha256(f"{label}:{message_id}".encode()).hexdigest()
                if key in completed:
                    stats["previously_processed"] += 1
                    continue
                try:
                    metadata = self.get(f"/messages/{message_id}", format="metadata", metadataHeaders="From",
                                        fields="id,labelIds,payload(headers)")
                    sender = next((header.get("value", "") for header in metadata.get("payload", {}).get("headers", [])
                                   if header.get("name", "").casefold() == "from"), "")
                    if label not in metadata.get("labelIds", []) or not self.allowed_sender(sender):
                        stats["mail_scope_skipped"] += 1
                        continue
                    data = self.get(f"/messages/{message_id}", format="raw", fields="id,labelIds,raw")
                    if label not in data.get("labelIds", []):
                        stats["mail_scope_skipped"] += 1
                        continue
                    stats["messages_read"] += 1
                    content = data["raw"]
                    raw = base64.b64decode(content + "=" * (-len(content) % 4), altchars=b"-_", validate=True)
                    alerts = parse_alerts(raw)
                    mail = Mail(key, alerts, "processed" if alerts else "no_alert_links")
                except GmailStatusError as error:
                    if error.status != 404:
                        raise
                    stats["mail_scope_skipped"] += 1
                    continue
                except MessageTooLarge:
                    mail = Mail(key, (), "size_limit")
                except (UnicodeError, LookupError, ValueError, TypeError, KeyError, binascii.Error):
                    mail = Mail(key, (), "malformed_message")
                if links_selected + len(mail.alerts) > 150:
                    return selected, stats
                selected.append(mail)
                links_selected += len(mail.alerts)
                if len(selected) >= maximum:
                    return selected, stats
            token = page.get("nextPageToken")
            if not token:
                return selected, stats
            if token in page_tokens:
                raise GmailError("Gmail returned a repeated pagination token.")
            page_tokens.add(token)
            page_token = token
        stats["page_limit_reached"] = 1
        return selected, stats


def _request(session, method, url, **kwargs):
    from requests import RequestException

    for attempt in range(3):
        try:
            with session.request(method, url, timeout=(5, 15), allow_redirects=False, stream=True, **kwargs) as response:
                status = response.status_code
                if status == 200:
                    body = bytearray()
                    for chunk in response.iter_content(16_384):
                        body.extend(chunk)
                        if len(body) > MAX_RESPONSE:
                            raise MessageTooLarge("Gmail response exceeded the size limit.")
                    result = json.loads(body)
                    if not isinstance(result, dict):
                        raise ValueError
                    return result
                if status not in {429, 500, 502, 503, 504} or attempt == 2:
                    raise GmailStatusError(status)
                retry = response.headers.get("Retry-After", "")
                if retry and (not retry.isdecimal() or int(retry) > 15):
                    raise GmailError("Gmail requests are deferred by provider rate limits.")
        except RequestException:
            if attempt == 2:
                raise GmailError("Gmail or OAuth network request failed.") from None
            retry = ""
        except ValueError:
            raise GmailError("Gmail returned an invalid JSON response.") from None
        time.sleep(max(2 ** attempt, int(retry) if retry else 0))
