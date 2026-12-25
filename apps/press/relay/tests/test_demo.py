"""Demo mode answers the whole phone API without a network (plan 4.6, item 9)."""

import pytest
from aiohttp.test_utils import TestClient, TestServer
from conftest import Phone

from sympress_relay import demo, feeds
from sympress_relay.__main__ import build
from sympress_relay.config import Config
from sympress_relay.store import day_start
from sympress_relay.web import API, RELAY


@pytest.fixture
async def phone():
    async with TestClient(TestServer(build(Config(demo=True, demo_event_seconds=0)))) as c:
        for _ in range(2):  # the demo code keeps working
            resp = await c.post(API + "/pair", json={"code": "123456", "name": "N8"})
        c.relay = c.app[RELAY]
        yield Phone(c, (await resp.json())["device_token"])
        assert c.relay.fetcher._session is None  # never opened a real connection


async def test_everything_answers(phone):
    session = await phone.get("/session")
    assert session["demo"] and session["counts"]["feeds"] == 5 and session["counts"]["starred"] > 0
    assert 20 < session["counts"]["unread"] < 40
    feeds = await phone.get("/feeds")
    entries = (await phone.get("/entries?view=today"))["entries"]
    everything = [e for f in feeds for e in (await phone.get(f"/entries?view=feed&feed={f['id']}&limit=100"))["entries"]]
    assert len(everything) == 40 and entries
    assert sum(bool(e["image_url"]) for e in everything) >= 8 and sum(bool(e["audio"]) for e in everything) == 1
    pictures = [f["icon_url"] for f in feeds]
    for e in everything:
        d = await phone.get(f"/entries/{e['id']}")
        assert d["markup"]
        pictures += [url for url in [d["image_url"], *d["images"]] if url]
    for url in pictures:
        assert (await phone.client.get(url)).status == 200, url
    audio = next(e["audio"] for e in everything if e["audio"])
    assert (await (await phone.client.get(audio["url"])).read())[:4] == b"RIFF"
    assert (await phone.client.get(audio["url"], headers={"Range": "bytes=0-9"})).status == 206
    assert (await phone.get("/search?q=nokia"))["entries"]


async def test_new_article_event(phone):
    since = (await phone.get("/session"))["last_event_id"]
    phone.client.relay.fetcher.add_item()
    await phone.client.relay.refresh_feed(phone.client.relay.store.feed_by_url(demo.NOS)["id"])
    assert (await phone.get(f"/events?since={since}&timeout=0"))["events"][0]["type"] == "entries.new"


async def test_presets_and_adding(phone):
    assert (await phone("POST", "/presets/nl-news/install", {}))["added"] == 7
    assert (await phone("POST", "/feeds", {"url": "voorbeeld.example/feed"}))["feed"]["title"] == "voorbeeld.example"
    assert (await phone("POST", "/feeds", {"url": "https://geen-feed.example"}, status=400))["error"]["code"] == "not_a_feed"


def test_demo_has_news_today_just_after_midnight():
    now = 1798239660  # Saturday 26 December 2026, 00:01 in Amsterdam
    fetcher = demo.DemoFetcher(clock=lambda: now)
    for url in demo.ITEMS:
        newest = feeds.parse(fetcher.rss(url), url, now=now).entries[0]
        assert day_start(now) <= newest.published_at <= now, url
