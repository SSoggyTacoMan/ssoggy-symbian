"""Link previews (W5): the relay reads the first link of a message so the phone never has to.

Reading a URL someone else typed is a server-side request forgery risk, so every fetch here:
- takes http(s) on ports 80/443 only, no user:password@ and no IP-literal tricks;
- resolves the name itself and refuses it when ANY address is not globally routable (loopback, private,
  link-local and cloud metadata, CGNAT, multicast, reserved, IPv4-mapped forms of those);
- then connects to the address it checked (no second lookup an attacker could answer differently),
  sending the name as Host and TLS SNI so certificates are still verified against it;
- follows at most MAX_REDIRECTS redirects, checking each target the same way;
- reads at most MAX_HTML bytes of text/html, or MAX_IMAGE bytes of an image, within TIMEOUT seconds.

Nothing about a link (URL, title, page) is logged: links in private chats are private."""

from __future__ import annotations

import asyncio
import io
import ipaddress
import re
import socket
import time
from collections import OrderedDict
from dataclasses import dataclass
from html import unescape
from html.parser import HTMLParser
from typing import Awaitable, Callable
from urllib.parse import urljoin, urlsplit

import httpx
from PIL import Image

MAX_REDIRECTS = 3
MAX_HTML = 512 * 1024
MAX_IMAGE = 1024 * 1024
TIMEOUT = 6.0             # seconds for one whole fetch, redirects included
SLOTS = 2                 # previews fetched at once for the whole relay
PER_USER_HOUR = 30        # previews one account may cause per hour (a busy group must not make us a crawler)
CACHE_SIZE = 256          # recent URLs and their result, so a link pasted in five groups is read once
CACHE_TTL = 3600.0
THUMB = 160
URL_RE = re.compile(r"https?://[^\s<>\"'`]+", re.I)
TRAILING = ".,;:!?)]}'\""

NAT64_WKP = ipaddress.ip_network("64:ff9b::/96")         # well-known prefix: IPv4 in the last 32 bits
NAT64_LOCAL = ipaddress.ip_network("64:ff9b:1::/48")     # local use: any RFC 6052 prefix length, never trusted

Resolver = Callable[[str, int], Awaitable[list[str]]]


class Refused(Exception):
    """The link may not or could not be read; the message simply has no preview."""


@dataclass
class Page:
    url: str
    title: str
    desc: str = ""
    image: str = ""


def first_url(text: str) -> str:
    m = URL_RE.search(text or "")
    if not m:
        return ""
    url = m.group(0).rstrip(TRAILING)
    return url if len(url) <= 2000 else ""


def address_ok(ip: str) -> bool:
    try:
        a = ipaddress.ip_address(ip)
    except ValueError:
        return False
    if isinstance(a, ipaddress.IPv6Address):
        if a.teredo:                       # 2001::/32 tunnels to an IPv4 client: never
            return False
        if a.ipv4_mapped:                  # ::ffff:a.b.c.d
            a = a.ipv4_mapped
        elif a.sixtofour:                  # 2002::/16 wraps an IPv4 address
            a = a.sixtofour
        elif a in NAT64_LOCAL:
            return False
        elif a in NAT64_WKP:               # a NAT64 gateway would forward to the embedded IPv4 address
            a = ipaddress.IPv4Address(int(a) & 0xFFFFFFFF)
    return a.is_global and not a.is_multicast


def host_allowed(host: str, allow: tuple[str, ...]) -> bool:
    if not allow:
        return True
    return any(host == h or host.endswith("." + h) for h in allow)


async def system_resolve(host: str, port: int) -> list[str]:
    infos = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
    return [i[4][0] for i in infos]


class _Meta(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.meta: dict[str, str] = {}
        self.title = ""
        self._in_title = False

    def handle_starttag(self, tag, attrs):
        a = {k.lower(): (v or "") for k, v in attrs}
        if tag == "meta":
            key = (a.get("property") or a.get("name") or "").lower()
            if key in ("og:title", "og:description", "og:image", "twitter:title", "twitter:description",
                       "twitter:image", "description") and key not in self.meta:
                self.meta[key] = a.get("content", "")
        elif tag == "title" and not self.title:
            self._in_title = True

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False

    def handle_data(self, data):
        if self._in_title:
            self.title += data


def _clean(s: str, n: int) -> str:
    return " ".join(unescape(s).split())[:n]


def parse(html: str, base: str) -> Page | None:
    p = _Meta()
    try:
        p.feed(html)
    except Exception:  # broken markup: whatever was read so far
        pass
    m = p.meta
    title = _clean(m.get("og:title") or m.get("twitter:title") or p.title, 200)
    if not title:
        return None
    desc = _clean(m.get("og:description") or m.get("twitter:description") or m.get("description") or "", 300)
    image = (m.get("og:image") or m.get("twitter:image") or "").strip()
    image = urljoin(base, image) if image else ""
    return Page(url=base, title=title, desc=desc, image=image if image.startswith(("http://", "https://")) else "")


def thumb(raw: bytes) -> bytes:
    Image.MAX_IMAGE_PIXELS = 40_000_000
    im = Image.open(io.BytesIO(raw))
    im.seek(0)
    im = im.convert("RGB")
    im.thumbnail((THUMB, THUMB), Image.LANCZOS)
    out = io.BytesIO()
    im.save(out, "JPEG", quality=75)
    return out.getvalue()


class Fetcher:
    def __init__(self, *, resolve: Resolver = system_resolve, transport: httpx.AsyncBaseTransport | None = None,
                 allow_hosts: tuple[str, ...] = (), clock: Callable[[], float] = time.monotonic) -> None:
        self.resolve = resolve
        self.allow = tuple(h.lower().strip(".") for h in allow_hosts if h.strip())
        self.clock = clock
        self.client = httpx.AsyncClient(transport=transport, follow_redirects=False, trust_env=False,
                                        timeout=httpx.Timeout(TIMEOUT, connect=3.0),
                                        headers={"User-Agent": "Symchat-relay link preview",
                                                 "Accept": "text/html,image/*;q=0.8"})
        self.cache: OrderedDict[str, tuple[float, Page | None]] = OrderedDict()
        self.budget: dict[int, list[float]] = {}
        self._slots: dict = {}

    async def close(self) -> None:
        await self.client.aclose()

    def _slot(self) -> asyncio.Semaphore:
        loop = asyncio.get_running_loop()
        if loop not in self._slots:
            self._slots.clear()
            self._slots[loop] = asyncio.Semaphore(SLOTS)
        return self._slots[loop]

    def charge(self, uid: int) -> bool:
        """One preview for UID, if this hour still has room."""
        now = self.clock()
        recent = [t for t in self.budget.get(uid, []) if now - t < 3600]
        if len(recent) >= PER_USER_HOUR:
            self.budget[uid] = recent
            return False
        recent.append(now)
        self.budget[uid] = recent
        return True

    async def check(self, url: str) -> tuple[str, str, int, str]:
        """(scheme, host, port, pinned address) for URL, or Refused."""
        try:
            parts = urlsplit(url)
            port = parts.port
        except ValueError:
            raise Refused("bad url")
        if parts.scheme not in ("http", "https") or not parts.hostname or parts.username or parts.password:
            raise Refused("scheme")
        port = port or (443 if parts.scheme == "https" else 80)
        if port not in (80, 443):
            raise Refused("port")
        try:
            host = parts.hostname.rstrip(".").encode("idna").decode("ascii").lower()
        except UnicodeError:
            raise Refused("host")
        try:
            ipaddress.ip_address(host)
            literal = True
        except ValueError:
            literal = False
        if literal or not re.fullmatch(r"[a-z0-9.-]+", host) or "." not in host:
            raise Refused("host")  # links to bare addresses or intranet names are not previewed
        if not host_allowed(host, self.allow):
            raise Refused("not allowed")
        try:
            addrs = await self.resolve(host, port)
        except (OSError, UnicodeError):
            raise Refused("dns")
        if not addrs or not all(address_ok(a) for a in addrs):
            raise Refused("address")
        return parts.scheme, host, port, addrs[0]

    async def _get(self, url: str, accept: tuple[str, ...], cap: int) -> tuple[str, str, bytes]:
        """(final url, content type, body ≤ cap) following checked redirects."""
        for _ in range(MAX_REDIRECTS + 1):
            scheme, host, port, ip = await self.check(url)
            parts = urlsplit(url)
            netloc = f"[{ip}]" if ":" in ip else ip
            default = (scheme == "https" and port == 443) or (scheme == "http" and port == 80)
            target = f"{scheme}://{netloc}{'' if default else f':{port}'}{parts.path or '/'}"
            if parts.query:
                target += "?" + parts.query
            req = self.client.build_request("GET", target, headers={"Host": host},
                                            extensions={"sni_hostname": host})
            resp = await self.client.send(req, stream=True)
            try:
                if resp.status_code in (301, 302, 303, 307, 308):
                    loc = resp.headers.get("location", "")
                    if not loc:
                        raise Refused("redirect")
                    url = urljoin(url, loc)
                    continue
                if resp.status_code != 200:
                    raise Refused("status")
                ctype = resp.headers.get("content-type", "").split(";", 1)[0].strip().lower()
                if not ctype.startswith(accept):
                    raise Refused("type")
                body = bytearray()
                async for chunk in resp.aiter_bytes():
                    body += chunk
                    if len(body) >= cap:
                        if accept != ("text/html",):
                            raise Refused("too big")  # half an image is no image
                        break
                return url, ctype, bytes(body[:cap])
            finally:
                await resp.aclose()
        raise Refused("redirects")

    async def page(self, url: str) -> Page | None:
        now = self.clock()
        hit = self.cache.get(url)
        if hit and now - hit[0] < CACHE_TTL:
            self.cache.move_to_end(url)
            return hit[1]
        result: Page | None = None
        try:
            async with self._slot():
                final, _, body = await asyncio.wait_for(self._get(url, ("text/html",), MAX_HTML), TIMEOUT)
            result = parse(body.decode("utf-8", errors="replace"), final)
            if result:
                result.url = url
        except (Refused, httpx.HTTPError, asyncio.TimeoutError):
            result = None
        self.cache[url] = (now, result)
        while len(self.cache) > CACHE_SIZE:
            self.cache.popitem(last=False)
        return result

    async def image(self, url: str) -> bytes | None:
        """A THUMB-wide JPEG of the page's picture, or None."""
        try:
            async with self._slot():
                _, _, raw = await asyncio.wait_for(self._get(url, ("image/",), MAX_IMAGE), TIMEOUT)
            return await asyncio.to_thread(thumb, raw)
        except Exception:  # Refused, network, or Pillow: no picture, the card still shows
            return None
