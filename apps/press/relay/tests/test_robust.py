"""Hostile input, full disks and broken files: one bad thing must not take the relay, or the server, with it."""

import asyncio
import os
import time

import pytest
from aiohttp import ClientPayloadError
from aiohttp.test_utils import TestClient, TestServer
from conftest import Phone

from sympress_relay import feeds, images
from sympress_relay.config import Config
from sympress_relay.fetcher import Fetcher, Response
from sympress_relay.sanitize import sanitize
from sympress_relay.store import Store
from sympress_relay.web import ACCOUNTS, API, make_app


def test_a_huge_numbered_list_is_read_quickly():
    start = time.process_time()
    assert sanitize("<ol>" + "<li></li>" * 20_000 + "</ol>").markup == ""
    assert time.process_time() - start < 10     # seconds; numbering by counting siblings took minutes
    assert sanitize("<ol><li>a</li><li hidden>x</li><li>b</li></ol><ol><li>c</li></ol>").markup == "1. a\n\n2. b\n\n1. c"


def test_only_the_entries_that_are_kept_are_read(monkeypatch):
    read = []
    real = feeds._entry
    monkeypatch.setattr(feeds, "_entry", lambda *a: read.append(1) or real(*a))
    items = "".join(f"<item><guid>{i}</guid><title>t{i}</title><pubDate>Thu, {1 + i % 28:02d} Jan 2026 10:00:00 GMT</pubDate></item>"
                    for i in range(400))
    parsed = feeds.parse(f"<rss version='2.0'><channel><title>x</title>{items}</channel></rss>".encode(),
                         "https://krant.example/f")
    assert len(parsed.entries) == feeds.MAX_ENTRIES and len(read) == feeds.MAX_ENTRIES
    assert parsed.entries[0].published_at >= parsed.entries[-1].published_at
    assert parsed.entries[0].published_at == max(e.published_at for e in parsed.entries)


@pytest.fixture
def config(tmp_path):
    return Config(data_dir=tmp_path, allow_private=True, open=True, default_preset="", max_accounts=2, register_per_day=20)


@pytest.fixture
async def relay(config, clock):
    async with TestClient(TestServer(make_app(config, fetcher=Fetcher(allow_private=True), background=False, clock=clock))) as c:
        c.accounts = c.app[ACCOUNTS]
        yield c


async def register(client) -> Phone:
    resp = await client.post(API + "/register", json={"name": "N8"})
    assert resp.status == 200, await resp.text()
    return Phone(client, (await resp.json())["device_token"])


def account_of(phone: Phone) -> str:
    return phone.headers["Authorization"].split()[1].split(".")[0]


async def test_a_broken_database_does_not_stop_the_cleanup(relay, config, clock):
    (config.data_dir / "accounts" / "0000000000000000.db").write_bytes(b"not a database" * 100)
    phone = await register(relay)
    clock.now += 2 * 86400
    assert await relay.accounts.expire() == 1
    await phone("GET", "/session", status=401)


async def test_a_full_relay_makes_room_from_accounts_nobody_used(relay, clock):
    used, silent = await register(relay), await register(relay)
    await used.get("/session")
    resp = await relay.post(API + "/register", json={"name": "N8"})
    assert resp.status == 403           # both are new: a phone gets a few minutes to say something
    clock.now += 11 * 60
    third = await register(relay)
    await silent("GET", "/session", status=401)
    await used.get("/session")
    await third.get("/session")


async def test_no_new_accounts_on_a_nearly_full_disk(relay, config):
    config.min_free_mb = 10**12
    resp = await relay.post(API + "/register", json={"name": "N8"})
    assert (resp.status, (await resp.json())["error"]["code"]) == (403, "full")


def test_pictures_have_a_ceiling_and_can_be_fetched_again(tmp_path):
    now = [1000]
    store = Store(tmp_path / "a.db", lambda: now[0], max_picture_bytes=250)
    icon = images.Picture(b"i" * 100, "image/png", 48, 48)
    store.put_image("icon", images.ICON, icon)
    for name in ("old", "mid", "new"):
        now[0] += 1
        store.put_image(name, images.ORIGINAL, images.Picture(name.encode()[:1] * 100, "image/jpeg", 1, 1))
        store.set_image_hash(f"https://x.example/{name}.jpg", name)
    assert store.image("old", images.ORIGINAL) is None
    assert store.image_hash("https://x.example/old.jpg") is None       # so it is fetched again when asked
    assert store.image("mid", images.ORIGINAL) and store.image("new", images.ORIGINAL)
    assert store.image("icon", images.ICON)
    store.close()


async def test_robots_memory_is_bounded(monkeypatch):
    fetcher = Fetcher(allow_private=True)

    async def get(url, max_bytes, headers=None, robots=False):
        return Response(404, url)

    monkeypatch.setattr(fetcher, "get", get)
    for n in range(700):
        assert await fetcher.robots_allow(f"https://site{n}.example/a")
    assert len(fetcher._robots) <= 500
    await fetcher.close()


@pytest.mark.parametrize("path, body", [
    ("/entries/read", {"view": "feed", "feed": 2**80}),
    ("/feeds", {"url": "https://x.example/" + "a" * 3000}),
])
async def test_silly_numbers_and_addresses_are_refused_not_crashed_on(relay, path, body):
    phone = await register(relay)
    await phone("POST", path, body, status=400)


async def test_a_failed_shared_job_does_not_log_what_it_was_about(relay, caplog):
    phone = await register(relay)
    one = relay.accounts.get(account_of(phone))
    release = asyncio.Event()

    async def work():
        await release.wait()
        raise RuntimeError("https://private.example/secret-title")

    waiter = asyncio.ensure_future(one._once(("x",), work))
    await asyncio.sleep(0.01)
    waiter.cancel()                     # the phone hung up
    release.set()
    await asyncio.sleep(0.05)
    import gc
    gc.collect()
    text = "\n".join(r.getMessage() + str(r.exc_info or "") for r in caplog.records)
    assert "secret-title" not in text and "RuntimeError" in text


async def test_an_endless_podcast_is_ended(relay, config, monkeypatch):
    from contextlib import asynccontextmanager

    from sympress_relay import web as sympress_web

    class Endless:
        status, headers = 200, {"Content-Type": "audio/mpeg", "Content-Length": "1000000"}
        content = None

        async def iter_chunked(self, size):
            while True:
                yield b"la"
                await asyncio.sleep(0.01)

    @asynccontextmanager
    async def stream(url, headers=None):
        source = Endless()
        source.content = source
        yield source

    phone = await register(relay)
    one = relay.accounts.get(account_of(phone))
    feed = one.store.add_feed("https://pod.example/f", "Pod")
    item = feeds.parse(b"<rss version='2.0'><channel><title>p</title><item><guid>1</guid><title>a</title>"
                       b"<enclosure url='https://pod.example/a.mp3' type='audio/mpeg'/></item></channel></rss>",
                       "https://pod.example/f")
    one.store.upsert_entries(feed, item.entries)
    monkeypatch.setattr(one.fetcher, "stream", stream)
    monkeypatch.setattr(sympress_web, "MAX_EPISODE_SECONDS", 0.2)
    url = (await phone.get("/entries"))["entries"][0]["audio"]["url"]
    resp = await asyncio.wait_for(relay.get(url), 5)
    with pytest.raises(ClientPayloadError):     # cut off and closed, not left waiting for the rest
        await asyncio.wait_for(resp.read(), 5)
    assert one.streams == 0


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads everything")
async def test_an_unreadable_file_does_not_stop_the_cleanup(relay, config, clock):
    locked = config.data_dir / "accounts" / "0000000000000000.db"
    locked.write_bytes(b"x")
    locked.chmod(0)
    phone = await register(relay)
    clock.now += 2 * 86400
    try:
        assert await relay.accounts.expire() == 1
    finally:
        locked.chmod(0o600)
    await phone("GET", "/session", status=401)


async def test_the_daily_limit_holds_while_room_is_being_made(relay, config, monkeypatch):
    config.register_per_day = 1
    make_room = relay.accounts._make_room

    freed = []

    async def slow():
        await asyncio.sleep(0.05)
        await make_room()
        freed.append(True)

    monkeypatch.setattr(relay.accounts, "_count", lambda: 0 if freed else config.max_accounts)
    monkeypatch.setattr(relay.accounts, "_make_room", slow)
    first = asyncio.ensure_future(relay.post(API + "/register", json={"name": "N8"}))
    await asyncio.sleep(0.01)
    second = asyncio.ensure_future(relay.post(API + "/register", json={"name": "N8"}))
    codes = sorted([(await first).status, (await second).status])
    assert codes != [200, 200], codes
