"""Bounded HTTPS requests for untrusted public sources."""

import asyncio
import http.client
import ipaddress
import json
import random
import re
import socket
import ssl
import time
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit

AGENT = "JobRadar"
MAX_BYTES = 8 * 1024 * 1024


class SourceError(RuntimeError):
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
        raise SourceError("Rejected non-public HTTPS URL.") from None


def _transport(url, timeout, headers):
    parts = public_url(url)
    try:
        entries = socket.getaddrinfo(parts.hostname, 443, type=socket.SOCK_STREAM)
        addresses = {entry[4][0] for entry in entries}
        if not addresses or any(
            not ipaddress.ip_address(address).is_global or ipaddress.ip_address(address).is_multicast
            for address in addresses
        ):
            raise SourceError("Rejected non-public DNS address.")
        connection = http.client.HTTPSConnection(parts.hostname, timeout=timeout, context=ssl.create_default_context())
        address = sorted(addresses, key=lambda item: ":" in item)[0]
        # The TLS hostname stays original while the socket uses the vetted IP.
        connection._create_connection = lambda _address, *args: socket.create_connection((address, 443), *args)
        try:
            target = parts.path or "/"
            if parts.query:
                target += "?" + parts.query
            connection.request("GET", target, headers={"User-Agent": f"{AGENT}/0.1 (https://github.com/JatinKamboj04/JobRadar)", **headers})
            response = connection.getresponse()
            end = time.monotonic() + timeout
            chunks = bytearray()
            while len(chunks) <= MAX_BYTES:
                if time.monotonic() > end:
                    raise SourceError("Public endpoint response exceeded time limit.")
                chunk = response.read1(min(65536, MAX_BYTES + 1 - len(chunks)))
                if not chunk:
                    break
                chunks.extend(chunk)
            body = bytes(chunks)
            if len(body) > MAX_BYTES:
                raise SourceError("Public endpoint response exceeded size limit.")
            return Response(response.status, {k.lower(): v for k, v in response.getheaders()}, body, url)
        finally:
            connection.close()
    except (OSError, http.client.HTTPException, UnicodeError):
        raise SourceError("Public endpoint connection failed or timed out.") from None


def parse_robots(body, path):
    path = _robots_path(path)
    groups = []
    agents, rules = [], []
    for raw in body.splitlines():
        key, sep, value = raw.split("#", 1)[0].partition(":")
        key, value = key.strip().lower(), value.strip()
        if not sep:
            continue
        if key == "user-agent":
            if rules:
                groups.append((agents, rules))
                agents, rules = [], []
            agents.append(value.lower())
        elif agents and key in {"allow", "disallow", "crawl-delay"}:
            rules.append((key, value))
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


class HTTP:
    def __init__(self, concurrency, timeout, interval, transport=_transport, *, budget=300, deadline=420,
                 clock=time.monotonic, sleep=asyncio.sleep):
        self.limit = asyncio.Semaphore(concurrency)
        self.timeout = timeout
        self.interval = interval
        self.transport = transport
        self.clock = clock
        self.sleep = sleep
        self.locks = {}
        self.robots_locks = {}
        self.last = {}
        self.robots = {}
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

    async def _request(self, url, headers=None, delay=0):
        host = public_url(url).hostname
        lock = self.locks.setdefault(host, asyncio.Lock())
        async with lock:
            attempts = 1 if host == "remotive.com" else 3
            for attempt in range(attempts):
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
                        response = await asyncio.to_thread(self.transport, url, min(self.timeout, max(.1, self.deadline - self.clock())), headers or {})
                except BudgetExceeded:
                    raise
                except SourceError:
                    if attempt == attempts - 1:
                        raise
                else:
                    if response.status not in {408, 429, 500, 502, 503, 504} or attempt == attempts - 1:
                        return response
                    retry = response.headers.get("retry-after", "")
                    if response.status == 429 and not retry:
                        raise SourceError("Public endpoint rate limited the request.")
                    if retry.isdecimal():
                        if int(retry) > 30:
                            raise SourceError("Public endpoint requested a longer retry delay.")
                        await self._pause(int(retry))
                    elif retry:
                        raise SourceError("Public endpoint requested a later retry.")
                await self._pause(2 ** attempt + random.random())
        raise AssertionError("unreachable")

    async def get(self, url, *, same_origin=False):
        origin = public_url(url).hostname
        for _ in range(6):
            parts = public_url(url)
            host = parts.hostname
            if same_origin and host != origin:
                raise SourceError("Source redirected outside its verified API host.")
            lock = self.robots_locks.setdefault(host, asyncio.Lock())
            async with lock:
                if host not in self.robots:
                    rules = await self._request(f"https://{host}/robots.txt")
                    if rules.status == 200:
                        self.robots[host] = rules.body.decode("utf-8", "replace")
                    elif rules.status in {404, 410}:
                        self.robots[host] = ""
                    else:
                        self.robots[host] = None
                if self.robots[host] is None:
                    raise SourceError("Unable to establish robots.txt permission.")
            allowed, delay = parse_robots(self.robots[host], (parts.path or "/") + ("?" + parts.query if parts.query else ""))
            if not allowed or delay > 60:
                raise SourceError("Endpoint excluded by robots.txt policy.")
            cached = self.cache.get(url)
            headers = {}
            if cached:
                if tag := cached.headers.get("etag"):
                    headers["If-None-Match"] = tag
                if modified := cached.headers.get("last-modified"):
                    headers["If-Modified-Since"] = modified
            response = await self._request(url, headers, delay)
            if response.status == 304 and cached:
                return cached
            if response.status in {301, 302, 303, 307, 308} and "location" in response.headers:
                url = urljoin(url, response.headers["location"])
                continue
            if response.status != 200:
                raise SourceError(f"Public endpoint returned HTTP {response.status}.")
            if len(response.body) < 500_000 and len(self.cache) < 100:
                self.cache[url] = response
            return response
        raise SourceError("Public endpoint redirected too many times.")

    async def json(self, url):
        response = await self.get(url, same_origin=True)
        try:
            return json.loads(response.body)
        except (ValueError, UnicodeError):
            raise SourceError("Public endpoint returned malformed JSON.") from None
