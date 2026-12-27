"""Outgoing HTTP: size and time caps, at most 5 redirects, and no private addresses.

Feed URLs come from the phone, so every host is checked where the connection is made
(GuardedResolver), which also covers redirects and a DNS answer that changes between two lookups.
"""

from __future__ import annotations

import asyncio
import ipaddress
import socket
import time
from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from urllib.parse import urljoin, urlsplit

import aiohttp
from aiohttp.abc import AbstractResolver
from aiohttp.resolver import DefaultResolver
from multidict import CIMultiDict
from yarl import URL

USER_AGENT = "SympressRelay/1.0 (+personal reader)"
MAX_REDIRECTS = 5
CONNECT_TIMEOUT = 10
TOTAL_TIMEOUT = 20
IDLE_TIMEOUT = 30     # a long download ends when nothing arrives for this long
MAX_ROBOTS_BYTES = 500_000
ROBOTS_TTL = 24 * 3600
MAX_ROBOTS_SITES = 500
SHARED_SECONDS = 60             # a feed several accounts follow is asked for this often at most
MAX_SHARED_BYTES = 30_000_000
MAX_SHARED_FEEDS = 300          # empty answers weigh nothing, but their addresses do
VALIDATORS = (("ETag", "If-None-Match"), ("Last-Modified", "If-Modified-Since"))
NAT64 = ipaddress.ip_network("64:ff9b::/96")


class FetchError(Exception):
    """A fetch that failed. `code` is stable, the text is for the owner (Dutch)."""

    def __init__(self, code: str, message: str, url: str = ""):
        super().__init__(message)
        self.code, self.url = code, url


@dataclass
class Response:
    status: int
    url: str
    body: bytes = b""
    headers: Mapping = field(default_factory=dict)

    def __post_init__(self):
        self.headers = CIMultiDict(self.headers)  # servers write ETag, Etag and etag

    @property
    def content_type(self) -> str:
        return self.headers.get("Content-Type", "").split(";")[0].strip().lower()


def address_allowed(address: str) -> bool:
    """Only addresses on the public internet: no loopback, LAN, link-local or cloud metadata."""
    ip = ipaddress.ip_address(address.split("%")[0])
    if isinstance(ip, ipaddress.IPv6Address):
        inner = ip.ipv4_mapped or ip.sixtofour or (ip.teredo[1] if ip.teredo else None)
        if ip in NAT64:
            inner = ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF)
        if inner is not None:
            return address_allowed(str(inner))
    return ip.is_global and not ip.is_multicast


class GuardedResolver(AbstractResolver):
    def __init__(self):
        self._inner = DefaultResolver()

    async def resolve(self, host, port=0, family=socket.AF_INET):
        found = [a for a in await self._inner.resolve(host, port, family) if address_allowed(a["host"])]
        if not found:
            raise FetchError("blocked", "Dit adres ligt op een privénetwerk en is niet toegestaan.")
        return found

    async def close(self):
        await self._inner.close()


def _path_matches(pattern: str, path: str) -> bool:
    """robots.txt matching without regular expressions, which a hostile pattern could make slow."""
    first, *rest = pattern.removesuffix("$").split("*")
    if not path.startswith(first):
        return False
    at = len(first)
    if pattern.endswith("$"):
        if not rest:
            return at == len(path)
        tail = rest.pop()
        if len(path) - len(tail) < at or not path.endswith(tail):
            return False
        path = path[:len(path) - len(tail)]
    for piece in rest:
        found = path.find(piece, at)
        if found < 0:
            return False
        at = found + len(piece)
    return True


class Robots:
    """The rules one robots.txt has for us (RFC 9309: longest match wins, `*` and `$` allowed)."""

    def __init__(self, text: str, agent: str = "sympressrelay"):
        groups: list[tuple[set[str], list[tuple[bool, str]]]] = []
        fresh = False
        for line in text.splitlines():
            key, _, value = line.split("#", 1)[0].partition(":")
            key, value = key.strip().lower(), value.strip()
            if key == "user-agent":
                if not fresh:
                    groups.append((set(), []))
                groups[-1][0].add(value.lower())
                fresh = True
            elif key in ("allow", "disallow") and groups:
                fresh = False
                if value:
                    groups[-1][1].append((key == "allow", value))
        named = [rules for agents, rules in groups if agent in agents]
        star = [rules for agents, rules in groups if "*" in agents]
        self.rules = [rule for rules in (named or star) for rule in rules]

    def allows(self, url: str) -> bool:
        parts = urlsplit(url)
        path = (parts.path or "/") + ("?" + parts.query if parts.query else "")
        best, allowed = -1, True
        for allow, pattern in self.rules:
            if _path_matches(pattern, path) and (len(pattern) > best or (len(pattern) == best and allow)):
                best, allowed = len(pattern), allow
        return allowed


class Fetcher:
    def __init__(self, allow_private: bool = False, total_timeout: float = TOTAL_TIMEOUT,
                 idle_timeout: float = IDLE_TIMEOUT):
        self.allow_private = allow_private
        self.total_timeout, self.idle_timeout = total_timeout, idle_timeout
        self._session: aiohttp.ClientSession | None = None
        self._streaming: aiohttp.ClientSession | None = None    # podcasts have connections of their own
        self._robots: dict[str, tuple[float, Robots | None]] = {}
        self._shared: dict[str, tuple[float, Response]] = {}     # feed address -> (when, the last good answer)
        self._sharing: dict[str, asyncio.Task] = {}

    def _new_session(self) -> aiohttp.ClientSession:
        resolver = None if self.allow_private else GuardedResolver()
        return aiohttp.ClientSession(
            connector=aiohttp.TCPConnector(resolver=resolver, limit=8, limit_per_host=2),
            cookie_jar=aiohttp.DummyCookieJar(), headers={"User-Agent": USER_AGENT},
            timeout=aiohttp.ClientTimeout(total=None, connect=CONNECT_TIMEOUT))

    def session(self, streaming: bool = False) -> aiohttp.ClientSession:
        """An episode can play for an hour: it must not take the connections the news comes over."""
        if streaming:
            self._streaming = self._streaming or self._new_session()
            return self._streaming
        self._session = self._session or self._new_session()
        return self._session

    async def close(self) -> None:
        for session in (self._session, self._streaming):
            if session is not None:
                await session.close()

    def check_url(self, url: str) -> str:
        """The URL itself: http(s) with a host, no user:password, and no private IP written out."""
        try:
            # yarl, because that is what aiohttp connects with: it turns "①②⑦.0.0.1" into 127.0.0.1.
            parts = URL(url)
            host = parts.host
        except ValueError:
            host, parts = None, None
        if not host or parts.scheme not in ("http", "https") or parts.user is not None:
            raise FetchError("bad_url", "Dit is geen geldig webadres (http of https).")
        if not self.allow_private:
            try:
                literal_ok = address_allowed(host)
            except ValueError:
                literal_ok = host != "localhost" and not host.endswith(".localhost")
            if not literal_ok:
                raise FetchError("blocked", "Dit adres ligt op een privénetwerk en is niet toegestaan.")
        return url

    @asynccontextmanager
    async def _open(self, url: str, headers: dict | None, robots: bool, streaming: bool = False, **options) -> AsyncIterator[aiohttp.ClientResponse]:
        for _ in range(MAX_REDIRECTS + 1):
            self.check_url(url)
            if robots and not await self.robots_allow(url):
                raise FetchError("robots", "De site staat ophalen van deze pagina niet toe (robots.txt).", url)
            async with self.session(streaming).get(url, headers=headers, allow_redirects=False, **options) as resp:
                if resp.status in (301, 302, 303, 307, 308) and "Location" in resp.headers:
                    url = urljoin(url, resp.headers["Location"])
                    continue
                yield resp
                return
        raise FetchError("redirects", "Te veel doorverwijzingen.")

    @asynccontextmanager
    async def _errors(self) -> AsyncIterator[None]:
        try:
            yield
        except TimeoutError:
            raise FetchError("timeout", "De site reageert niet (time-out).") from None
        except aiohttp.InvalidURL:
            raise FetchError("bad_url", "Dit is geen geldig webadres (http of https).") from None
        except aiohttp.ClientError as e:
            inner = e.__cause__ or getattr(e, "os_error", None)
            if isinstance(inner, FetchError):
                raise inner from None
            raise FetchError("network", "De site is niet bereikbaar.") from None

    async def get(self, url: str, max_bytes: int, headers: dict | None = None, robots: bool = False) -> Response:
        async with self._errors(), asyncio.timeout(self.total_timeout), self._open(url, headers, robots) as resp:
            body = bytearray()
            async for chunk in resp.content.iter_chunked(65536):  # decompressed, so a gzip bomb hits the cap too
                body += chunk
                if len(body) > max_bytes:
                    raise FetchError("too_big", "Het bestand is te groot.")
            return Response(resp.status, str(resp.url), bytes(body), resp.headers)

    async def feed(self, url: str, max_bytes: int, headers: dict) -> Response:
        """Like get, for a feed: accounts that follow the same address share its download.

        The caller's validators are answered from what is kept, so each account still hears 304
        when it has the newest version; the site is asked with the relay's own.
        """
        when, kept = self._shared.get(url, (0.0, None))
        if kept is None or when <= time.monotonic() - SHARED_SECONDS:
            task = self._sharing.get(url)
            if task is None:
                task = self._sharing[url] = asyncio.ensure_future(self._download_feed(url, max_bytes, headers, kept))
                task.add_done_callback(lambda done: (self._sharing.pop(url, None), done.cancelled() or done.exception()))
            kept = await asyncio.shield(task)
        if kept.status != 200:
            return kept
        # RFC 9110 13.2.2: a caller with an ETag is judged by it alone, whatever the date says.
        for name, asked in VALIDATORS:
            if asked in headers:
                return Response(304, kept.url, b"", kept.headers) if headers[asked] == kept.headers.get(name) else kept
        return kept

    async def _download_feed(self, url: str, max_bytes: int, headers: dict, kept: Response | None) -> Response:
        ask = {k: v for k, v in headers.items() if k not in ("If-None-Match", "If-Modified-Since")}
        if kept is not None:
            ask |= {asked: kept.headers[name] for name, asked in VALIDATORS if kept.headers.get(name)}
        resp = await self.get(url, max_bytes, ask)
        if resp.status == 304 and kept is not None:
            resp = kept
        self._shared.pop(url, None)
        rule = resp.headers.get("Cache-Control", "").lower()
        if resp.status == 200 and "private" not in rule and "no-store" not in rule:    # else it is not ours to hand on
            self._shared[url] = (time.monotonic(), resp)
            while len(self._shared) > MAX_SHARED_FEEDS or sum(len(r.body) for _, r in self._shared.values()) > MAX_SHARED_BYTES:
                self._shared.pop(next(iter(self._shared)))
        return resp

    @asynccontextmanager
    async def stream(self, url: str, headers: dict | None = None) -> AsyncIterator[aiohttp.ClientResponse]:
        """An open response for a long body (podcast audio): no total timeout, 30 s without data ends it."""
        timeout = aiohttp.ClientTimeout(total=None, connect=CONNECT_TIMEOUT, sock_read=self.idle_timeout)
        async with self._errors(), self._open(url, headers, robots=False, streaming=True, timeout=timeout) as resp:
            yield resp

    async def robots_allow(self, url: str) -> bool:
        parts = urlsplit(url)
        site = f"{parts.scheme}://{parts.netloc}"
        until, rules = self._robots.get(site, (0.0, None))
        if until < time.monotonic():
            ttl = ROBOTS_TTL
            try:
                resp = await self.get(site + "/robots.txt", MAX_ROBOTS_BYTES)
                # 4xx means there are no rules; a broken server means "not now" (RFC 9309, 2.3.1).
                rules = Robots(resp.body.decode("utf-8", "replace") if resp.status < 300 else "") if resp.status < 500 else None
            except FetchError as e:
                if e.code == "blocked":
                    raise
                rules = None
            if rules is None:
                ttl = 600
            if len(self._robots) >= MAX_ROBOTS_SITES:
                self._robots.pop(next(iter(self._robots)))
            self._robots[site] = (time.monotonic() + ttl, rules)
        return rules is not None and rules.allows(url)
