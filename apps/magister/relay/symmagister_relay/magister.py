"""Every byte to and from Magister: the HTTP session, the rate-limit governor and the API client.

Nothing else in the relay talks to magister.net, so when Magister changes, this file, auth.py
and normalize.py are where to look.
"""

from __future__ import annotations

import asyncio
import ipaddress
import json
import logging
import re
import time
from contextlib import asynccontextmanager
from urllib.parse import urlsplit

import aiohttp

from . import __version__, normalize
from .config import Config
from .errors import RelayError, not_allowed, not_found, rate_limited, unavailable, upstream_changed

log = logging.getLogger("symmagister.magister")

TIMEOUT = aiohttp.ClientTimeout(total=12, connect=6)            # under the phone's own 15 s
FILE_TIMEOUT = aiohttp.ClientTimeout(total=300, connect=10, sock_read=30)
MAX_JSON = 4 * 1024 * 1024
EXPIRED = b"SecurityToken Expired"
TENANT = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.magister\.net")


def shape(path: str) -> str:
    """A path for the log: no ids, no query."""
    return re.sub(r"\d+", "{n}", path.split("?", 1)[0])


class Http:
    """One aiohttp session. No cookies, no redirects: a bearer token never follows a Location."""

    def __init__(self, config: Config):
        self.config = config
        self._session: aiohttp.ClientSession | None = None

    @property
    def session(self) -> aiohttp.ClientSession:
        if self._session is None:
            self._session = aiohttp.ClientSession(
                cookie_jar=aiohttp.DummyCookieJar(), timeout=TIMEOUT,
                headers={"Accept": "application/json", "User-Agent": f"symmagister-relay/{__version__}"})
        return self._session

    async def close(self) -> None:
        if self._session is not None:
            await self._session.close()
            self._session = None

    async def send(self, method: str, url: str, *, token: str | None = None, **kwargs) -> tuple[int, bytes]:
        headers = {"Authorization": f"Bearer {token}"} if token else None
        try:
            async with self.session.request(method, url, headers=headers, allow_redirects=False, **kwargs) as resp:
                data = bytearray()
                async for chunk in resp.content.iter_chunked(64 * 1024):
                    data += chunk
                    if len(data) > MAX_JSON:
                        log.warning("answer over %d bytes on %s", MAX_JSON, shape(urlsplit(url).path))
                        raise upstream_changed()
                return resp.status, bytes(data)
        except (aiohttp.ClientError, asyncio.TimeoutError, OSError) as e:
            log.warning("no answer from Magister on %s: %s", shape(urlsplit(url).path), type(e).__name__)
            raise unavailable()

    # ---------------------------------------------------------------- where the school's API is
    def api_base(self, address: object) -> str:
        """https://<school>.magister.net/api/ from host-meta's href, with or without /api on it."""
        try:
            parts = urlsplit(str(address))
            origin = f"{parts.scheme}://{parts.netloc}".lower()
        except ValueError:
            raise upstream_changed()
        if self.config.fake_upstream:
            if origin == self.config.fake_upstream.lower():
                return origin + "/api/"
        elif parts.scheme == "https" and TENANT.fullmatch(parts.netloc.lower()):
            return origin + "/api/"
        log.warning("host-meta gave an address that isn't a school")
        raise upstream_changed()

    def file_url(self, address: object) -> str:
        """Where an attachment can be fetched. It's a public name over HTTPS, never something on this network."""
        try:
            parts = urlsplit(str(address))
            host = parts.hostname or ""
        except ValueError:
            raise upstream_changed()
        if self.config.fake_upstream and f"{parts.scheme}://{parts.netloc}" == self.config.fake_upstream:
            return str(address)
        try:
            ipaddress.ip_address(host)
            public = False
        except ValueError:
            public = "." in host and not host.endswith((".local", ".localhost", ".internal", ".lan", ".home.arpa"))
        if parts.scheme != "https" or not public:
            log.warning("refused an attachment address")
            raise upstream_changed()
        return str(address)


def decode(data: bytes):
    if not data.strip():
        return None
    try:
        return json.loads(data)
    except (ValueError, RecursionError):
        raise upstream_changed()


async def load_profile(fetch) -> dict:
    """Who this is, what the school allows, and a parent's children. `fetch(path, params)` gets JSON."""
    profile = normalize.account(await fetch("account", {"noCache": "0"}))
    profile["children"] = []
    if "Read" in profile["permissions"].get("Kinderen", []):
        raw = await fetch(f"personen/{profile['person_id']}/kinderen", {"openData": "''"})
        profile["children"] = normalize.children(raw)
    return profile


def relative(link: str | None, api_base: str) -> str:
    """The part after /api/ of a link Magister sent. A link to anywhere else is refused: it would get the token."""
    path = link or ""
    if path.startswith(api_base):
        path = "/api/" + path[len(api_base):]
    if not path.startswith("/api/") or "\\" in path or ".." in path or path.startswith("/api//"):
        raise upstream_changed()
    return path[len("/api/"):]


class Governor:
    """Keeps the relay a polite client: a token bucket, a pause after 429 and a growing one after errors.

    One request per kind of data runs at a time (`lane`), so a slow list can't pile up.
    """

    def __init__(self, burst: int = 20, per_minute: float = 10.0, clock=time.monotonic):
        self.burst = float(burst)
        self.rate = per_minute / 60
        self.clock = clock
        self.tokens = self.burst
        self.updated = clock()
        self.blocked_until = 0.0
        self.limited = False            # why it is blocked: Magister's 429, or errors
        self.failures = 0
        self._lanes: dict[str, asyncio.Lock] = {}

    def lane(self, kind: str) -> asyncio.Lock:
        return self._lanes.setdefault(kind, asyncio.Lock())

    def _refill(self) -> None:
        now = self.clock()
        self.tokens = min(self.burst, self.tokens + (now - self.updated) * self.rate)
        self.updated = now

    def admit(self) -> None:
        """Take a token, or say how long to wait."""
        left = self.blocked_until - self.clock()
        if left > 0:
            raise rate_limited(left) if self.limited else unavailable(left)
        self._refill()
        if self.tokens < 1:
            raise rate_limited((1 - self.tokens) / self.rate)
        self.tokens -= 1

    async def spare(self, reserve: int = 8) -> None:
        """Wait until there is room for background work that leaves `reserve` calls for the phone."""
        while True:
            self._refill()
            wait = max(self.blocked_until - self.clock(), (reserve + 1 - self.tokens) / self.rate)
            if wait <= 0:
                return
            await asyncio.sleep(min(wait, 30))

    def ok(self) -> None:
        self.failures = 0

    def slow_down(self, seconds: float) -> None:
        self.limited = True
        self.blocked_until = self.clock() + seconds

    def failed(self) -> None:
        self.failures += 1
        self.limited = False
        self.blocked_until = self.clock() + min(30, 2 ** (self.failures - 1))


class Magister:
    """The school's API as the signed-in account."""

    def __init__(self, http: Http, auth, governor: Governor | None = None):
        self.http = http
        self.auth = auth
        self.governor = governor or Governor()

    async def close(self) -> None:
        await self.auth.close()
        await self.http.close()

    async def get(self, lane: str, path: str, params: dict | None = None):
        return await self._call("GET", lane, path, params=params)

    async def patch(self, lane: str, path: str, body: dict) -> None:
        await self._call("PATCH", lane, path, json=body)

    async def post(self, lane: str, path: str, body: dict) -> None:
        await self._call("POST", lane, path, json=body)

    async def delete(self, lane: str, path: str) -> None:
        await self._call("DELETE", lane, path)

    async def spare(self) -> None:
        """Wait for room for background work."""
        await self.governor.spare()

    async def follow(self, lane: str, link: str | None, params: dict | None = None):
        """GET a link that Magister itself put in an earlier answer."""
        return await self.get(lane, relative(link, self.auth.api_base()), params)

    async def _call(self, method: str, lane: str, path: str, **kwargs):
        async with self.governor.lane(lane):
            token = await self.auth.access_token()
            url = self.auth.api_base() + path
            for last in (False, True):
                self.governor.admit()
                try:
                    status, data = await self.http.send(method, url, token=token, **kwargs)
                except RelayError as e:
                    if e.code == "upstream_unavailable":
                        self.governor.failed()
                    e.maybe_done = method != "GET"
                    raise
                if last or not (status == 401 or (status >= 400 and EXPIRED in data[:200])):
                    try:            # a write's answer isn't needed, so it can't fail on what it says
                        return self._judge(status, data if method == "GET" else b"", path)
                    except RelayError as e:
                        e.maybe_done = method != "GET" and status >= 500
                        raise
                token = await self.auth.refresh(token)      # expired early: once, then give up

    def _judge(self, status: int, data: bytes, path: str):
        if 200 <= status < 300:
            self.governor.ok()
            return decode(data)
        log.warning("Magister answered %d on %s", status, shape(path))
        if status == 429:
            seconds = _seconds_left(data)
            self.governor.slow_down(seconds + 1)
            raise rate_limited(seconds + 1)
        if status == 403:
            raise not_allowed()
        if status == 404:
            raise not_found("Dit staat niet (meer) in Magister.")
        if status >= 500:
            self.governor.failed()
            raise unavailable()
        if status == 401:
            raise RelayError(502, "upstream_refused", "Magister weigert de toegang. Log opnieuw in op de relay.",
                             stale_ok=True)
        raise upstream_changed()

    @asynccontextmanager
    async def download(self, lane: str, link: str | None):
        """An open attachment. Magister answers with a short-lived address elsewhere, which gets no token."""
        target = await self.follow(lane, link, {"redirect_type": "body"})
        url = self.http.file_url(target.get("location") if isinstance(target, dict) else None)
        try:
            async with self.http.session.get(url, timeout=FILE_TIMEOUT, allow_redirects=False,
                                             headers={"Accept": "*/*", "Accept-Encoding": "identity"}) as resp:
                if resp.status != 200:
                    log.warning("attachment download answered %d", resp.status)
                    raise unavailable()
                length = None if "Content-Encoding" in resp.headers else resp.content_length
                yield length, resp.content.iter_chunked(32 * 1024)
        except (aiohttp.ClientError, asyncio.TimeoutError) as e:
            log.warning("attachment download failed: %s", type(e).__name__)
            raise unavailable()


def _seconds_left(data: bytes) -> int:
    try:
        return max(1, min(3600, int(json.loads(data)["secondsLeft"])))
    except (ValueError, KeyError, TypeError, OverflowError):
        return 30
