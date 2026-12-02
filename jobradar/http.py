"""Bounded HTTPS requests for untrusted public sources."""

import asyncio
import http.client
import ipaddress
import json
import logging
import random
import re
import socket
import ssl
import time
import zlib
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit

AGENT = "JobRadar"
MIB = 1024 * 1024
MAX_BYTES = 8 * MIB
ROBOTS_BYTES = MIB // 2
HARD_MAX_BYTES = 24 * MIB
LOG = logging.getLogger(__name__)
REDIRECTS = {301, 302, 303, 307, 308}


class SourceError(RuntimeError):
    pass


class HTTPStatusError(SourceError):
    def __init__(self, status, message=None):
        self.status = status
        super().__init__(message or f"Public endpoint returned HTTP {status}.")


class ConnectionFailure(SourceError):
    pass


class ResponseTooLarge(SourceError):
    def __init__(self, status, declared, observed, limit, layer):
        self.status = status
        self.sizes = {
            "content_length": declared, "observed_bytes_at_least": observed,
            "size_limit_bytes": limit, "size_layer": layer,
        }
        super().__init__(f"Public endpoint response exceeded size limit ({layer}).")


class DNSFailure(SourceError):
    pass


class SSRFRejected(SourceError):
    pass


class RequestTimeout(SourceError):
    pass


class RobotsRejected(SourceError):
    pass


class RobotsUnavailable(SourceError):
    def __init__(self, status, message):
        self.status = status
        super().__init__(message)


class InvalidRobots(RobotsUnavailable):
    pass


class ResponseParseError(SourceError):
    pass


class BudgetExceeded(SourceError):
    """The current execution should defer this request."""


def _robots_path(value):
    unreserved = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~"
    def normalize(match):
        character = chr(int(match[0][1:], 16))
        return character if character in unreserved else match[0].upper()
    return re.sub(r"%[0-9a-fA-F]{2}", normalize, value)


@dataclass
class Response:
    status: int
    headers: dict[str, str]
    body: bytes
    url: str


def public_url(url):
    try:
        parts = urlsplit(url)
        host = parts.hostname
        if (parts.scheme != "https" or not host or "." not in host or parts.username is not None
                or parts.port not in (443, None) or "\\" in url or any(ord(c) < 33 for c in url)
                or not re.fullmatch(r"[a-z0-9.-]+", host)):
            raise ValueError
        try:
            literal = ipaddress.ip_address(host)
        except ValueError:
            literal = None
        if host.endswith((".local", ".internal", ".localhost")) or literal and (
            not literal.is_global or literal.is_multicast
        ):
            raise ValueError
        return parts
    except (TypeError, ValueError):
        raise SSRFRejected("Rejected non-public HTTPS URL.") from None


def _read_body(response, headers, limit, timeout):
    length = headers.get("content-length", "")
    declared = int(length) if length.isascii() and length.isdecimal() and len(length) <= 20 else None
    if response.status in {204, 304}:
        return b""
    if declared is not None and declared > limit:
        raise ResponseTooLarge(response.status, declared, 0, limit, "wire")
    encoding = headers.get("content-encoding", "identity").strip().lower()
    if encoding not in {"identity", "gzip"}:
        raise ResponseParseError("Public endpoint returned an unsupported content encoding.")
    decoder = zlib.decompressobj(16 + zlib.MAX_WBITS) if encoding == "gzip" else None
    body = bytearray()
    observed = 0
    end = time.monotonic() + timeout
    while True:
        if time.monotonic() > end:
            raise RequestTimeout("Public endpoint response exceeded time limit.")
        chunk = response.read1(min(65536, limit + 1 - observed))
        if not chunk:
            break
        observed += len(chunk)
        if observed > limit:
            raise ResponseTooLarge(response.status, declared, observed, limit, "wire")
        if decoder is None:
            body.extend(chunk)
            continue
        try:
            body.extend(decoder.decompress(chunk, limit + 1 - len(body)))
        except zlib.error:
            raise ResponseParseError("Public endpoint returned invalid gzip data.") from None
        if len(body) > limit:
            raise ResponseTooLarge(response.status, declared, len(body), limit, "decoded")
        if decoder.unused_data:
            raise ResponseParseError("Public endpoint returned unexpected data after its gzip stream.")
    if decoder is not None and not decoder.eof:
        raise ConnectionFailure("Public endpoint gzip response was truncated.")
    if declared is not None and observed != declared and not getattr(response, "chunked", False):
        raise ConnectionFailure("Public endpoint response length did not match Content-Length.")
    return bytes(body)


def _transport(url, timeout, headers, *, size_limit=MAX_BYTES):
    parts = public_url(url)
    try:
        entries = socket.getaddrinfo(parts.hostname, 443, type=socket.SOCK_STREAM)
        addresses = {entry[4][0] for entry in entries}
        if not addresses:
            raise DNSFailure("Public endpoint DNS returned no addresses.")
        if any(
            not ipaddress.ip_address(address).is_global or ipaddress.ip_address(address).is_multicast
            for address in addresses
        ):
            raise SSRFRejected("Rejected non-public DNS address.")
        connection = http.client.HTTPSConnection(parts.hostname, timeout=timeout, context=ssl.create_default_context())
        address = sorted(addresses, key=lambda item: ":" in item)[0]
        # The TLS hostname stays original while the socket uses the vetted IP.
        connection._create_connection = lambda _address, *args: socket.create_connection((address, 443), *args)
        try:
            target = parts.path or "/"
            if parts.query:
                target += "?" + parts.query
            connection.request("GET", target, headers={
                "User-Agent": f"{AGENT}/0.1 (https://github.com/JatinKamboj04/JobRadar)",
                "Accept-Encoding": "gzip", **headers,
            })
            response = connection.getresponse()
            response_headers = {key.lower(): value for key, value in response.getheaders()}
            # Redirect and error bodies are unnecessary and may be arbitrarily large.
            body = _read_body(response, response_headers, size_limit, timeout) if response.status == 200 else b""
            return Response(response.status, response_headers, body, url)
        finally:
            connection.close()
    except socket.gaierror:
        raise DNSFailure("Public endpoint DNS resolution failed.") from None
    except TimeoutError:
        raise RequestTimeout("Public endpoint request timed out.") from None
    except ssl.SSLError:
        raise ConnectionFailure("Public endpoint TLS validation or handshake failed.") from None
    except (OSError, http.client.HTTPException, UnicodeError):
        raise ConnectionFailure("Public endpoint connection or HTTP protocol failed.") from None


def parse_robots(body, path):
    path = _robots_path(path)
    groups = []
    agents, rules = [], []
    has_rule = False
    for raw in body.splitlines():
        key, sep, value = raw.split("#", 1)[0].partition(":")
        key, value = key.strip().lower(), value.strip()
        if not sep:
            continue
        if key == "user-agent":
            if has_rule:
                groups.append((agents, rules))
                agents, rules = [], []
                has_rule = False
            agents.append(value.lower())
        elif agents and key in {"allow", "disallow", "crawl-delay"}:
            rules.append((key, value))
            has_rule |= key in {"allow", "disallow"}
    groups.append((agents, rules))
    selected = [r for a, r in groups if AGENT.lower() in a] or [r for a, r in groups if "*" in a]
    matches, delay = [], 0
    for ruleset in selected:
        for key, value in ruleset:
            if not value:
                continue
            if key == "crawl-delay":
                try:
                    delay = max(delay, float(value))
                except ValueError:
                    pass
                continue
            value = _robots_path(value)
            pattern = re.escape(value.removesuffix("$")).replace(r"\*", ".*")
            if re.match(pattern + ("$" if value.endswith("$") else ""), path):
                matches.append((len(value.replace("*", "").removesuffix("$")), key == "allow"))
    return max(matches, default=(0, True))[1], delay


def diagnostic_url(url):
    """Expose public board routes only. Never log query strings or redirect tokens."""
    try:
        parts = public_url(url)
    except SSRFRejected:
        return None
    path = parts.path
    if not re.fullmatch(
        r"/(?:robots\.txt|sparql|portfolio(?:/[a-z0-9-]+)?|our-companies|companies/[a-z0-9-]+|posting-api/job-board/[\w-]+|v1/boards/[\w-]+/jobs(?:/[0-9]+)?|v0/postings/[\w-]+"
        r"|v1/companies/[\w-]+/postings(?:/[\w-]+)?|api/offers|api/accounts/[\w-]+|jobs\.rss)",
        path, flags=re.ASCII,
    ):
        path = "/[redacted]"
    return f"https://{parts.hostname}{path}"


class HTTP:
    def __init__(self, concurrency, timeout, interval, transport=_transport, *, budget=300, deadline=420,
                 clock=time.monotonic, sleep=asyncio.sleep, observe=None, response_mib=8, ats_response_mib=16):
        self.limit = asyncio.Semaphore(concurrency)
        self.timeout = timeout
        self.interval = interval
        if not 1 <= response_mib <= ats_response_mib <= HARD_MAX_BYTES // MIB:
            raise ValueError("Response limits must be ordered and between 1 and 24 MiB.")
        self.response_limit = response_mib * MIB
        self.ats_response_limit = ats_response_mib * MIB
        self.transport = transport
        self.clock = clock
        self.sleep = sleep
        self.observe = observe
        self.locks = {}
        self.robots_locks = {}
        self.last = {}
        self.robots = {}
        self.robots_expire = {}
        self.robots_errors = {}
        self.throttled_hosts = set()
        self.ashby_robots_401 = False
        self.remaining = budget
        self.deadline = self.clock() + deadline
        self.cache = {}

    def check_budget(self):
        if self.remaining <= 0 or self.clock() >= self.deadline:
            raise BudgetExceeded("Public request budget exhausted for this execution.")

    async def _pause(self, seconds):
        if self.clock() + seconds >= self.deadline:
            raise BudgetExceeded("Public request deadline would be exceeded.")
        await self.sleep(seconds)

    def report(self, url, *, stage, status=None, error=None):
        if self.observe is None and not isinstance(error, ResponseTooLarge):
            return
        event = {
            "event": "http_attempt", "stage": stage, "url": diagnostic_url(url),
            "http_status": getattr(error, "status", status),
            "exception_type": type(error).__name__ if error else None,
            "message": str(error) if error else None,
        }
        if isinstance(error, ResponseTooLarge):
            event.update(error.sizes)
        if self.observe is not None:
            self.observe(event)
        else:
            LOG.warning("%s", json.dumps(event))

    async def _request(self, url, headers=None, delay=0, *, stage="endpoint"):
        host = public_url(url).hostname
        lock = self.locks.setdefault(host, asyncio.Lock())
        async with lock:
            attempts = 1 if host == "remotive.com" else 3
            for attempt in range(attempts):
                if host in self.throttled_hosts:
                    raise HTTPStatusError(429, "Wikidata rate limited this execution.")
                self.check_budget()
                previous_start = self.last.get(host)
                if previous_start is not None:
                    pause = previous_start + max(self.interval, delay) - self.clock()
                    if pause > 0:
                        await self._pause(pause)
                try:
                    async with self.limit:
                        self.check_budget()
                        self.remaining -= 1
                        self.last[host] = self.clock()
                        timeout = min(self.timeout, max(.1, self.deadline - self.clock()))
                        options = {}
                        if self.transport is _transport:
                            limit = self.ats_response_limit if host in {
                                "boards-api.greenhouse.io", "boards-api.eu.greenhouse.io", "api.ashbyhq.com"
                            } else self.response_limit
                            options["size_limit"] = ROBOTS_BYTES if stage == "robots" else limit
                        response = await asyncio.to_thread(self.transport, url, timeout, headers or {}, **options)
                except (BudgetExceeded, SSRFRejected, ResponseTooLarge, ResponseParseError) as error:
                    self.report(url, stage=stage, error=error)
                    raise
                except SourceError as error:
                    self.report(url, stage=stage, error=error)
                    if attempt == attempts - 1:
                        raise
                else:
                    self.report(url, stage=stage, status=response.status)
                    if response.headers.get("cf-mitigated", "").lower() == "challenge":
                        if stage == "robots":
                            return response
                        raise HTTPStatusError(response.status, "Cloudflare challenge blocked the public endpoint.")
                    if host == "query.wikidata.org" and response.status == 429:
                        self.throttled_hosts.add(host)
                        raise HTTPStatusError(429, "Wikidata rate limited this execution.")
                    if response.status not in {408, 429, 500, 502, 503, 504} or attempt == attempts - 1:
                        return response
                    retry = response.headers.get("retry-after", "")
                    if response.status == 429 and not retry:
                        raise HTTPStatusError(response.status, "Public endpoint rate limited the request.")
                    if retry.isdecimal():
                        if int(retry) > 30:
                            raise HTTPStatusError(response.status)
                        await self._pause(int(retry))
                    elif retry:
                        raise HTTPStatusError(response.status)
                await self._pause(2 ** attempt + random.random())
        raise AssertionError("unreachable")

    async def _robots_response(self, url):
        # RFC 9309 requires following robots redirects. The original host
        # owns the policy, while every redirect target passes SSRF checks.
        for hop in range(6):
            try:
                response = await self._request(url, stage="robots")
            except SSRFRejected as error:
                self.report(url, stage="robots_policy", error=error)
                raise
            if response.status not in REDIRECTS or not response.headers.get("location"):
                return response
            if hop < 5:
                url = urljoin(url, response.headers["location"])
        raise RobotsUnavailable(response.status, "robots.txt exceeded its redirect limit.")

    async def get(self, url, *, same_origin=False):
        origin = public_url(url).hostname
        for _ in range(6):
            parts = public_url(url)
            host = parts.hostname
            if same_origin and host != origin:
                raise SSRFRejected("Source redirected outside its verified API host.")
            lock = self.robots_locks.setdefault(host, asyncio.Lock())
            async with lock:
                if host not in self.robots or self.clock() >= self.robots_expire.get(host, float("inf")):
                    robots_url = f"https://{host}/robots.txt"
                    rules = await self._robots_response(robots_url)
                    self.robots_errors.pop(host, None)
                    if host == "api.ashbyhq.com":
                        self.ashby_robots_401 = rules.status == 401 and rules.url == robots_url
                    if rules.status == 200:
                        policy = rules.body.decode("utf-8-sig", "replace")
                        directives = [line.partition("#")[0].strip() for line in policy.splitlines()]
                        substantive = any(directives)
                        parseable = any(re.match(r"^(?:user-agent|allow|disallow|sitemap|crawl-delay)\s*:",
                                                 line, re.ASCII | re.I) for line in directives)
                        if policy.lstrip().startswith(("<", "{", "[")) or substantive and not parseable:
                            self.robots_errors[host] = InvalidRobots(200, "robots.txt did not contain a valid policy document.")
                        self.robots[host] = policy
                    elif rules.status in {404, 410}:
                        self.robots[host] = ""
                    elif rules.status in {408, 429} or rules.status >= 500:
                        raise HTTPStatusError(rules.status, f"robots.txt temporarily unavailable (HTTP {rules.status}).")
                    else:
                        self.robots[host] = ""
                        self.robots_errors[host] = RobotsUnavailable(
                            rules.status, f"robots.txt unavailable (HTTP {rules.status}).")
                    self.robots_expire[host] = self.clock() + 86400
                if host in self.robots_errors:
                    # RFC 9309 permits access when the policy resource returns
                    # a 4xx. Narrow that discretion to Ashby's documented
                    # public GET route and a direct robots.txt 401 only.
                    if not (
                        host == "api.ashbyhq.com" and self.ashby_robots_401 and not parts.query
                        and re.fullmatch(r"/posting-api/job-board/[A-Za-z0-9_-]+", parts.path)
                    ):
                        error = self.robots_errors[host]
                        raise type(error)(error.status, str(error))
                    if self.observe is not None:
                        self.observe({
                            "event": "robots_policy", "stage": "robots_policy", "url": diagnostic_url(url),
                            "http_status": 401, "exception_type": None,
                            "message": "Ashby public board GET permitted after direct robots.txt 401.",
                        })
            allowed, delay = parse_robots(self.robots[host], (parts.path or "/") + ("?" + parts.query if parts.query else ""))
            if not allowed or delay > 60:
                raise RobotsRejected("Endpoint excluded by robots.txt policy.")
            cached = self.cache.get(url)
            headers = {}
            if host == "query.wikidata.org" and parts.path == "/sparql":
                headers["Accept"] = "application/sparql-results+json"
            if cached:
                if tag := cached.headers.get("etag"):
                    headers["If-None-Match"] = tag
                if modified := cached.headers.get("last-modified"):
                    headers["If-Modified-Since"] = modified
            response = await self._request(url, headers, delay)
            if response.status == 304 and cached:
                return cached
            if response.status in REDIRECTS and "location" in response.headers:
                url = urljoin(url, response.headers["location"])
                continue
            if response.status != 200:
                raise HTTPStatusError(response.status)
            if len(response.body) < 500_000 and len(self.cache) < 100:
                self.cache[url] = response
            return response
        raise SourceError("Public endpoint redirected too many times.")

    async def json(self, url):
        response = await self.get(url, same_origin=True)
        try:
            return json.loads(response.body)
        except (ValueError, UnicodeError):
            raise ResponseParseError("Public endpoint returned malformed JSON.") from None
