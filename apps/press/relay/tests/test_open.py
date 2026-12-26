"""The public relay (SYMPRESS_OPEN): no code or password, and every phone has its own private account."""

import asyncio

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
from conftest import Phone

from sympress_relay import presets
from sympress_relay.config import Config
from sympress_relay.fetcher import Fetcher
from sympress_relay.web import ACCOUNTS, API, make_app


@pytest.fixture
def open_config(tmp_path):
    return Config(data_dir=tmp_path, allow_private=True, open=True, default_preset="", max_accounts=3,
                  register_per_day=4, max_feeds=2)


@pytest.fixture
async def relay(open_config, clock):
    app = make_app(open_config, fetcher=Fetcher(allow_private=True), background=False, clock=clock)
    async with TestClient(TestServer(app)) as c:
        c.accounts = c.app[ACCOUNTS]
        yield c


async def register(client, name="N8", **headers) -> Phone:
    resp = await client.post(API + "/register", json={"name": name}, headers=headers)
    assert resp.status == 200, await resp.text()
    return Phone(client, (await resp.json())["device_token"])


async def refused(client, **headers):
    resp = await client.post(API + "/register", json={"name": "N8"}, headers=headers)
    return resp.status, (await resp.json())["error"]["code"]


async def done(relay_):
    for _ in range(500):
        if not relay_._tasks and not relay_._running:
            return
        await asyncio.sleep(0.01)
    raise AssertionError("background work did not finish")


async def test_health_says_it_is_open(relay):
    assert (await (await relay.get(API + "/health")).json())["open"] is True


async def test_register_needs_no_code_and_pairing_is_off(relay):
    phone = await register(relay)
    assert (await phone.get("/session"))["counts"]["feeds"] == 0
    assert (await relay.post(API + "/pair", json={"code": "123456"})).status == 404
    assert (await relay.get("/")).status == 404


async def test_phones_see_nothing_of_each_other(relay, sites):
    one, two = await register(relay), await register(relay)
    feed = (await one("POST", "/feeds", {"url": sites.base + "/rss"}))["feed"]
    entry = (await one.get("/entries"))["entries"][0]
    assert (await two.get("/feeds")) == []
    assert (await two.get("/entries"))["entries"] == []
    await two("GET", f"/entries/{entry['id']}", status=404)
    await two("DELETE", f"/feeds/{feed['id']}", status=404)
    assert (await one.get("/session"))["counts"]["feeds"] == 1


async def test_signed_addresses_only_open_their_own_account(relay, sites):
    one, two = await register(relay), await register(relay)
    await one("POST", "/feeds", {"url": sites.base + "/rss"})
    await two("POST", "/feeds", {"url": sites.base + "/rss"})
    url = next(e["image_url"] for e in (await one.get("/entries"))["entries"] if e["image_url"])
    assert "a=" in url
    assert (await relay.get(url)).status == 200
    other = two.headers["Authorization"].split()[1].split(".")[0]
    mine = one.headers["Authorization"].split()[1].split(".")[0]
    assert (await relay.get(url.replace(mine, other))).status == 401
    assert (await relay.get(url.replace(mine, "../x"))).status == 401


@pytest.mark.parametrize("token", ["", "nope", "0123456789abcdef.guess", "../../etc/passwd.x", ".x"])
async def test_made_up_tokens_are_refused(relay, token):
    resp = await relay.get(API + "/session", headers={"Authorization": f"Bearer {token}"})
    assert resp.status == 401


async def test_a_new_account_starts_with_the_bundle(open_config, sites, clock, monkeypatch):
    feeds = ({"name": "Een", "url": sites.base + "/rss"},)
    monkeypatch.setattr(presets, "load", lambda folder=None: {"nl-news": presets.Preset("nl-news", "NL", feeds)})
    open_config.default_preset = "nl-news"
    app = make_app(open_config, fetcher=Fetcher(allow_private=True), background=False, clock=clock)
    async with TestClient(TestServer(app)) as c:
        phone = await register(c)
        await done(c.app[ACCOUNTS].get(phone.headers["Authorization"].split()[1].split(".")[0]))
        assert (await phone.get("/session"))["counts"] == {"unread": 4, "starred": 0, "feeds": 1}


async def test_registrations_are_limited_per_address_and_in_total(relay):
    for _ in range(3):
        await register(relay, **{"X-Real-IP": "203.0.113.1"})
    assert await refused(relay, **{"X-Real-IP": "203.0.113.2"}) == (403, "full")


async def test_one_address_cannot_register_for_ever(relay, open_config, clock):
    open_config.max_accounts = 100
    who = {"X-Real-IP": "203.0.113.1"}
    for _ in range(4):
        await register(relay, **who)
    assert await refused(relay, **who) == (429, "too_many")
    await register(relay, **{"X-Real-IP": "203.0.113.2"})
    clock.now += 86401
    await register(relay, **who)


async def test_feeds_are_limited(relay, sites):
    phone = await register(relay)
    await phone("POST", "/feeds", {"url": sites.base + "/rss"})
    await phone("POST", "/feeds", {"url": sites.base + "/atom"})
    body = await phone("POST", "/feeds", {"url": sites.base + "/rdf"}, status=400)
    assert body["error"]["code"] == "too_many"
    opml = f'<opml><body><outline xmlUrl="{sites.base}/een"/></body></opml>'
    resp = await phone.raw("POST", "/opml", data=opml.encode())
    assert (await resp.json())["added"] == 0


async def test_unpair_removes_the_account_and_its_files(relay, open_config):
    phone = await register(relay)
    assert list((open_config.data_dir / "accounts").glob("*.db"))
    await phone("POST", "/unpair", {})
    assert not list((open_config.data_dir / "accounts").iterdir())
    await phone("GET", "/session", status=401)


async def test_accounts_survive_a_restart(open_config, clock):
    async with TestClient(TestServer(make_app(open_config, fetcher=Fetcher(), background=False, clock=clock))) as c:
        token = (await register(c)).headers["Authorization"]
    async with TestClient(TestServer(make_app(open_config, fetcher=Fetcher(), background=False, clock=clock))) as c:
        assert (await c.get(API + "/session", headers={"Authorization": token})).status == 200


async def test_unused_and_idle_accounts_are_removed(relay, open_config, clock):
    silent, used = await register(relay), await register(relay)
    await used.get("/session")
    clock.now += 2 * 86400
    await relay.accounts.expire()
    await silent("GET", "/session", status=401)
    await used.get("/session")
    clock.now += 91 * 86400
    await relay.accounts.expire()
    await used("GET", "/session", status=401)


async def test_a_deleted_account_cannot_be_reopened_while_it_goes(relay):
    phone = await register(relay)
    account = phone.headers["Authorization"].split()[1].split(".")[0]
    running = relay.accounts.get(account)
    release = asyncio.Event()

    async def slow_to_stop():
        try:
            await asyncio.sleep(60)
        finally:
            await release.wait()

    running.spawn(slow_to_stop())
    await asyncio.sleep(0)
    deleting = asyncio.ensure_future(relay.accounts.delete(account))
    await asyncio.sleep(0.05)
    assert relay.accounts.get(account) is None
    await phone("GET", "/session", status=401)
    release.set()
    await deleting
    assert account not in relay.accounts.loaded


async def test_a_waiting_long_poll_ends_cleanly_when_the_account_goes(relay):
    phone = await register(relay)
    poll = asyncio.ensure_future(phone.raw("GET", "/events?timeout=20"))
    await asyncio.sleep(0.1)
    await phone("POST", "/unpair", {})
    resp = await asyncio.wait_for(poll, 5)
    assert resp.status == 204, await resp.text()


async def test_podcasts_leave_room_for_everything_else():
    async def handler(request):
        if request.path == "/feed":
            return web.Response(body=b"news")
        out = web.StreamResponse()
        await out.prepare(request)
        await out.write(b"sound")
        await asyncio.sleep(30)
        return out

    server = web.Application()
    server.router.add_get("/{name}", handler)
    async with TestServer(server, handler_cancellation=True) as site:
        fetcher = Fetcher(allow_private=True)
        url = str(site.make_url("/"))
        async with fetcher.stream(url + "one"), fetcher.stream(url + "two"):
            got = await asyncio.wait_for(fetcher.get(url + "feed", 100), 3)
        await fetcher.close()
    assert got.body == b"news"


async def test_one_account_plays_two_podcasts_at_most(relay, sites):
    phone = await register(relay)
    account = phone.headers["Authorization"].split()[1].split(".")[0]
    await phone("POST", "/feeds", {"url": sites.base + "/rss"})
    url = next((e["audio"]["url"] for e in (await phone.get("/entries"))["entries"] if e["audio"]), None)
    assert url, "the test feed needs an enclosure"
    relay.accounts.get(account).streams = 2
    assert (await relay.get(url)).status == 429
