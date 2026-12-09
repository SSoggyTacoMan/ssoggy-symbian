"""W5 link previews: SSRF guards, caps, budget, and the card reaching the phone. No real network."""

from __future__ import annotations

import asyncio
import dataclasses
import io
import time

import httpx
import pytest
from PIL import Image

from belle_relay import preview
from belle_relay.app import create_app

from .conftest import wa_msg

ALICE = "31600000001@c.us"
PUBLIC = "93.184.216.34"
PAGE = (b"<html><head><title>Fallback</title><meta property='og:title' content='Example &amp; Co'>"
        b"<meta property='og:description' content='  A   page  '><meta property='og:image' content='/pic.png'>"
        b"</head><body>hi</body></html>")


def png() -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (400, 300), "blue").save(out, "PNG")
    return out.getvalue()


class Net:
    """Fake DNS and web: records where each request really went."""

    def __init__(self, dns=None, pages=None):
        self.dns = dns or {"example.com": [PUBLIC]}
        self.pages = pages or {}
        self.seen: list[tuple[str, str, str]] = []

    async def resolve(self, host, port):
        if host not in self.dns:
            raise OSError("nxdomain")
        return self.dns[host]

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.seen.append((request.url.host, request.headers.get("host", ""), request.url.path))
        key = (request.headers.get("host"), request.url.path)
        if key not in self.pages:
            return httpx.Response(404)
        return self.pages[key]()

    def fetcher(self, **kw) -> preview.Fetcher:
        return preview.Fetcher(resolve=self.resolve, transport=httpx.MockTransport(self.handler), **kw)


def html(body=PAGE, ctype="text/html; charset=utf-8"):
    return lambda: httpx.Response(200, content=body, headers={"content-type": ctype})


# -- unit: what may be fetched -------------------------------------------------------------------
@pytest.mark.parametrize("ip", ["127.0.0.1", "10.0.0.5", "172.16.1.1", "192.168.1.1", "169.254.169.254",
                                "100.64.0.1", "0.0.0.0", "::1", "fc00::1", "fe80::1", "::ffff:127.0.0.1",
                                "2002:7f00:1::", "224.0.0.1", "not-an-ip", "64:ff9b::7f00:1", "64:ff9b::a9fe:a9fe",
                                "64:ff9b:1::a00:1", "64:ff9b:1:5db8:d822::", "2001:0:4136:e378:8000:63bf:3fff:fdd2"])
def test_non_public_addresses_are_refused(ip):
    assert not preview.address_ok(ip)


def test_public_addresses_pass():
    assert preview.address_ok(PUBLIC) and preview.address_ok("2606:2800:220:1:248:1893:25c8:1946")
    assert preview.address_ok("64:ff9b::5db8:d822")  # NAT64 of a public address is still public


async def test_preview_finishing_after_delete_keeps_nothing(env):
    gate = asyncio.Event()

    class Slow(preview.Fetcher):
        async def page(self, url):
            await gate.wait()
            return preview.Page(url=url, title="T", image="https://example.com/p.png")

        async def image(self, url):
            return b"\xff\xd8jpeg"

    env.app = create_app(env.settings, wa=env.wa, db=env.db, previewer=Slow())
    env.http = httpx.AsyncClient(transport=httpx.ASGITransport(app=env.app), base_url="http://relay")
    a = env.user("ann")
    await a.link()
    await a.hook("message.received", wa_msg("T1", ALICE, "https://example.com/a", int(time.time())))
    assert (await a.delete("/messages/T1")).status_code == 200
    gate.set()
    await asyncio.sleep(0.1)
    row = env.db.one("SELECT preview FROM messages WHERE user_id=? AND id=?", (a.id, "T1"))
    assert row["preview"] == ""
    assert not [p for p in env.settings.media_dir.rglob("*.jpg")]


@pytest.mark.parametrize("url", [
    "ftp://example.com/x", "file:///etc/passwd", "http://user:pw@example.com/", "http://example.com:8080/",
    "http://127.0.0.1/", "http://[::1]/", "http://localhost/", "http://intranet/", "gopher://example.com/",
    "http://example.com:22/",
])
async def test_urls_that_are_never_fetched(url):
    net = Net(dns={"example.com": [PUBLIC], "localhost": ["127.0.0.1"], "intranet": ["10.0.0.1"]})
    f = net.fetcher()
    with pytest.raises(preview.Refused):
        await f.check(url)
    assert net.seen == []
    await f.close()


async def test_name_with_any_private_address_is_refused():
    net = Net(dns={"rebind.example": [PUBLIC, "10.0.0.1"], "meta.example": ["169.254.169.254"]})
    f = net.fetcher()
    for host in ("rebind.example", "meta.example"):
        assert await f.page(f"http://{host}/") is None
    assert net.seen == []
    await f.close()


async def test_connects_to_the_checked_address_with_host_and_parses():
    net = Net(pages={("example.com", "/a"): html()})
    f = net.fetcher()
    page = await f.page("https://example.com/a")
    assert page.title == "Example & Co" and page.desc == "A page"
    assert page.image == "https://example.com/pic.png"
    assert net.seen == [(PUBLIC, "example.com", "/a")]
    await f.close()


async def test_redirect_to_private_address_is_refused():
    net = Net(dns={"example.com": [PUBLIC], "evil.example": ["192.168.0.1"]},
              pages={("example.com", "/r"): lambda: httpx.Response(302, headers={"location": "http://evil.example/admin"})})
    f = net.fetcher()
    assert await f.page("http://example.com/r") is None
    assert [s[0] for s in net.seen] == [PUBLIC]  # never went to 192.168.0.1
    await f.close()


async def test_redirect_loop_stops():
    net = Net(pages={("example.com", "/loop"): lambda: httpx.Response(301, headers={"location": "/loop"})})
    f = net.fetcher()
    assert await f.page("http://example.com/loop") is None
    assert len(net.seen) == preview.MAX_REDIRECTS + 1
    await f.close()


async def test_non_html_and_oversized_bodies():
    big = b"<title>Big</title>" + b"x" * (preview.MAX_HTML * 3)
    net = Net(pages={("example.com", "/pdf"): html(b"%PDF", "application/pdf"),
                     ("example.com", "/big"): html(big),
                     ("example.com", "/pic.png"): lambda: httpx.Response(200, content=b"\x89PNG" + b"0" * (preview.MAX_IMAGE + 10),
                                                                        headers={"content-type": "image/png"})})
    f = net.fetcher()
    assert await f.page("http://example.com/pdf") is None
    assert (await f.page("http://example.com/big")).title == "Big"  # read the head, stopped at the cap
    assert await f.image("http://example.com/pic.png") is None     # half an image is no image
    await f.close()


async def test_slow_site_times_out(monkeypatch):
    monkeypatch.setattr(preview, "TIMEOUT", 0.2)

    async def slow(host, port):
        await asyncio.sleep(5)
        return [PUBLIC]

    f = preview.Fetcher(resolve=slow, transport=httpx.MockTransport(lambda r: httpx.Response(200)))
    t = time.monotonic()
    assert await f.page("http://example.com/") is None
    assert time.monotonic() - t < 2
    await f.close()


async def test_allow_list_and_budget():
    net = Net(dns={"example.com": [PUBLIC], "news.example.org": [PUBLIC]},
              pages={("news.example.org", "/"): html()})
    f = net.fetcher(allow_hosts=("example.org",))
    assert await f.page("http://example.com/") is None
    assert (await f.page("http://news.example.org/")).title
    assert all(f.charge(1) for _ in range(preview.PER_USER_HOUR))
    assert not f.charge(1) and f.charge(2)
    await f.close()


def test_first_url_trims_punctuation():
    assert preview.first_url("see (https://example.com/a?b=1).") == "https://example.com/a?b=1"
    assert preview.first_url("no link here") == ""


# -- through the relay ---------------------------------------------------------------------------
async def wait_for(cond, timeout=3.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if await cond():
            return True
        await asyncio.sleep(0.02)
    return False


async def test_card_reaches_the_phone_with_thumb(env):
    net = Net(pages={("example.com", "/a"): html(), ("example.com", "/pic.png"): lambda: httpx.Response(
        200, content=png(), headers={"content-type": "image/png"})})
    env.app = create_app(env.settings, wa=env.wa, db=env.db, previewer=net.fetcher())
    env.http = httpx.AsyncClient(transport=httpx.ASGITransport(app=env.app), base_url="http://relay")
    a = env.user("ann")
    await a.link()
    now = int(time.time())
    await a.hook("message.received", wa_msg("T1", ALICE, "look https://example.com/a", now))
    await a.hook("message.received", wa_msg("T0", ALICE, "old https://example.com/a", now - 3 * 86400))

    async def ready():
        r = (await a.get("/messages", params={"chat": ALICE})).json()["messages"]
        return any(m.get("preview") for m in r)
    assert await wait_for(ready)
    got = {m["id"]: m for m in (await a.get("/messages", params={"chat": ALICE})).json()["messages"]}
    assert got["T1"]["preview"] == {"url": "https://example.com/a", "title": "Example & Co", "desc": "A page", "thumb": True}
    assert "preview" not in got["T0"]  # history is never crawled
    r = await a.get("/media/T1/preview")
    assert r.status_code == 200 and r.content[:2] == b"\xff\xd8"
    assert (await env.user("bob").get("/media/T1/preview")).status_code in (401, 404)


async def test_previews_off(env):
    net = Net(pages={("example.com", "/a"): html()})
    env.settings = dataclasses.replace(env.settings, previews=False)
    env.app = create_app(env.settings, wa=env.wa, db=env.db, previewer=net.fetcher())
    env.http = httpx.AsyncClient(transport=httpx.ASGITransport(app=env.app), base_url="http://relay")
    a = env.user("ann")
    await a.link()
    await a.hook("message.received", wa_msg("T1", ALICE, "https://example.com/a", int(time.time())))
    await asyncio.sleep(0.2)
    assert net.seen == []
