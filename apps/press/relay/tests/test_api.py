"""The phone API and its events (plan 4.6, items 7 and 8)."""

import asyncio
import json
import re

import pytest
from conftest import pair

from sympress_relay import opml
from sympress_relay.pairing import MAX_TRIES, TTL
from sympress_relay.web import API


async def pair_with(client, code):
    resp = await client.post(API + "/pair", json={"code": code, "name": "N8"})
    data = await resp.json()
    return resp.status, data.get("error", {}).get("code")


async def test_health_is_open_and_the_rest_is_not(client):
    assert await (await client.get(API + "/health")).json() == {"ok": True, "version": "0.1.0", "demo": False, "open": False}
    for path in ("/session", "/feeds", "/entries", "/entries/1", "/entries/1/image", "/entries/1/audio?s=0", "/icons/" + "0" * 64, "/events", "/opml", "/search?q=x"):
        resp = await client.get(API + path)
        assert resp.status == 401 and (await resp.json())["error"]["code"] == "unauthorized", path
    assert (await client.get(API + "/session", headers={"Authorization": "Bearer fout"})).status == 401


async def test_pairing_code_is_single_use_and_expires(client, clock):
    assert await pair_with(client, "123456") == (403, "code_expired")  # none was made yet
    code = client.pairing.new_code()
    assert re.fullmatch(r"\d{6}", code)
    assert (await pair_with(client, code))[0] == 200
    assert await pair_with(client, code) == (403, "code_expired")
    code = client.pairing.new_code()
    clock.now += TTL
    assert await pair_with(client, code) == (403, "code_expired")


async def test_pairing_lockout(client):
    code = client.pairing.new_code()
    wrong = "000000" if code != "000000" else "111111"
    for _ in range(MAX_TRIES - 1):
        assert await pair_with(client, wrong) == (403, "code_invalid")
    assert await pair_with(client, wrong) == (429, "locked")
    assert await pair_with(client, code) == (403, "code_expired")


async def test_revoked_phone(client, phone):
    other = await pair(client, "E7")
    await phone("POST", "/unpair", {})
    await phone.get("/session", status=401)
    await other.get("/session")
    assert [d["name"] for d in client.store.devices()] == ["E7"]
    assert client.store.one("SELECT token_hash FROM devices")["token_hash"] not in str(phone.headers)


async def test_feeds(phone, sites, settle):
    added = await phone("POST", "/feeds", {"url": sites.base + "/rss"})
    assert added["added"] and added["feed"]["title"] == "Testkrant" and added["feed"]["unread"] == 4
    assert not (await phone("POST", "/feeds", {"url": sites.base + "/rss"}))["added"]
    assert not (await phone("POST", "/feeds", {"url": sites.base + "/site"}))["added"]  # the page's feed is the same one
    feed_id = added["feed"]["id"]
    await settle()
    renamed = await phone("PATCH", f"/feeds/{feed_id}", {"custom_title": "Mijn krant"})
    assert renamed["title"] == "Mijn krant"
    assert (await phone.client.get(renamed["icon_url"])).content_type == "image/png"
    assert (await phone("POST", f"/feeds/{feed_id}", {"custom_title": ""}))["title"] == "Testkrant"
    assert not (await phone("PATCH", f"/feeds/{feed_id}", {"enabled": False}))["enabled"]
    await phone("DELETE", f"/feeds/{feed_id}")
    assert await phone.get("/feeds") == []
    await phone("DELETE", f"/feeds/{feed_id}", status=404)


async def test_discovery(phone, sites):
    assert (await phone("POST", "/feeds", {"url": sites.base + "/site"}))["feed"]["url"] == sites.base + "/rss"


@pytest.mark.parametrize(("url", "code"), [("/artikel/pagina", "not_a_feed"), ("/weg", "http")])
async def test_add_feed_errors(phone, sites, url, code):
    error = (await phone("POST", "/feeds", {"url": sites.base + url}, status=400))["error"]
    assert error["code"] == code and error["message"].endswith(".")
    assert await phone.get("/feeds") == []


@pytest.mark.parametrize("data", [{}, {"url": 5}, {"url": "  "}, [], "x"])
async def test_add_feed_bad_body(phone, data):
    await phone("POST", "/feeds", data, status=400)


async def test_starred_entries_outlive_their_feed(phone, sites):
    feed = (await phone("POST", "/feeds", {"url": sites.base + "/rss"}))["feed"]
    entry = (await phone.get("/entries"))["entries"][0]
    await phone("POST", f"/entries/{entry['id']}/star", {"starred": True})
    counts = (await phone("DELETE", f"/feeds/{feed['id']}"))["counts"]
    assert counts == {"unread": 0, "starred": 1, "feeds": 0}
    [kept] = (await phone.get("/entries?view=starred"))["entries"]
    assert (kept["id"], kept["feed_title"]) == (entry["id"], "Testkrant")
    assert (await phone.get(f"/entries/{entry['id']}"))["markup"]
    assert await phone.get("/feeds") == [] and (await phone.get("/session"))["counts"]["feeds"] == 0


async def test_views_paging_and_counts(phone, sites, clock):
    feed = (await phone("POST", "/feeds", {"url": sites.base + "/rss"}))["feed"]
    await phone("POST", "/feeds", {"url": sites.base + "/atom"})
    first = await phone.get("/entries?limit=2")
    assert first["counts"] == {"unread": 5, "starred": 0, "feeds": 2}
    second = await phone.get(f"/entries?limit=2&cursor={first['next_cursor']}")
    third = await phone.get(f"/entries?limit=2&cursor={second['next_cursor']}")
    rows = first["entries"] + second["entries"] + third["entries"]
    assert len(rows) == 5 and third["next_cursor"] is None and len({r["id"] for r in rows}) == 5
    assert [r["published_at"] for r in rows] == sorted((r["published_at"] for r in rows), reverse=True)
    assert rows[0]["published_at"] == "2026-12-25T09:00:00Z"
    assert [r["title"] for r in (await phone.get("/entries?view=today"))["entries"]] == ["Vol artikel & meer", "Alleen samenvatting"]
    assert len((await phone.get(f"/entries?view=feed&feed={feed['id']}"))["entries"]) == 4
    assert len((await phone.get(f"/entries?view=unread&feed={feed['id']}"))["entries"]) == 4
    for bad in ("view=alles", "view=feed", "limit=x", "cursor=1", "cursor=a_b"):
        await phone.get("/entries?" + bad, status=400)


async def test_read_and_star(phone, sites):
    await phone("POST", "/feeds", {"url": sites.base + "/rss"})
    rows = (await phone.get("/entries"))["entries"]
    a, b = rows[0]["id"], rows[1]["id"]
    assert (await phone.get(f"/entries/{a}"))["read"] is False  # opening doesn't mark it
    assert (await phone("POST", f"/entries/{a}/read", {"read": True}))["counts"]["unread"] == 3
    assert (await phone("POST", f"/entries/{a}/read", {"read": True}))["changed"] == 0
    assert (await phone("POST", f"/entries/{a}/read", {"read": False}))["counts"]["unread"] == 4
    assert (await phone("POST", f"/entries/{b}/star", {"starred": True}))["counts"]["starred"] == 1
    assert (await phone("POST", f"/entries/{b}/star", {"starred": False}))["counts"]["starred"] == 0
    assert (await phone("POST", "/entries/read", {"ids": [a, b, 99999], "read": True}))["changed"] == 2
    await phone("POST", "/entries/99999/read", {}, status=404)
    await phone("POST", "/entries/read", {"ids": ["1"]}, status=400)
    await phone("POST", f"/entries/{a}/read", {"read": "ja"}, status=400)


async def test_mark_all_read(phone, sites):
    feed = (await phone("POST", "/feeds", {"url": sites.base + "/rss"}))["feed"]
    await phone("POST", "/feeds", {"url": sites.base + "/atom"})
    rows = (await phone.get("/entries"))["entries"]
    # Only what the phone had on screen: anything newer than its first row stays unread.
    done = await phone("POST", "/entries/read", {"view": "unread", "before": rows[1]["published_at"], "read": True})
    assert done["counts"]["unread"] == 1
    await phone("POST", "/entries/read", {"view": "unread", "read": True})
    assert (await phone("POST", "/entries/read", {"view": "feed", "feed": feed["id"], "read": False}))["counts"]["unread"] == 4
    assert (await phone("POST", "/entries/read", {"view": "today"}))["counts"]["unread"] == 2
    for bad in ({"view": "starred"}, {"view": "feed"}, {}, {"view": "unread", "before": "gisteren"}):
        await phone("POST", "/entries/read", bad, status=400)


async def test_entry_detail_and_pictures(phone, sites):
    await phone("POST", "/feeds", {"url": sites.base + "/rss"})
    row = next(e for e in (await phone.get("/entries"))["entries"] if e["title"] == "Alleen samenvatting")
    assert not row["has_full"]
    d = await phone.get(f"/entries/{row['id']}")
    assert (d["source"], d["partial"], d["pending"], d["reason"]) == ("page", False, False, None)
    assert "[[img:1]]" in d["markup"] and len(d["images"]) == 1 and d["feed"] == "Testkrant"
    for url in (d["image_url"], d["images"][0]):
        resp = await phone.client.get(url)  # no token: the signature is enough
        assert resp.status == 200 and resp.content_type == "image/jpeg" and "max-age" in resp.headers["Cache-Control"]
        assert (await phone.client.get(re.sub("s=.", "s=x", url))).status == 401
    other = re.sub(r"entries/\d+", "entries/1", d["image_url"])
    assert (await phone.client.get(other)).status == 401  # a signature is good for one entry
    assert (await phone.raw("GET", f"/entries/{row['id']}/image?w=500")).status == 400
    assert (await phone.raw("GET", f"/entries/{row['id']}/image?w=720&n=9")).status == 404
    await phone.get("/entries/99999", status=404)


async def test_slow_page_gives_the_summary_first(phone, sites, monkeypatch, settle):
    monkeypatch.setattr("sympress_relay.web.ARTICLE_WAIT", 0.05)
    await phone("POST", "/feeds", {"url": sites.base + "/rss"})
    row = next(e for e in (await phone.get("/entries"))["entries"] if e["title"] == "Alleen samenvatting")
    get = phone.client.relay.fetcher.get

    async def slow(*args, **kw):
        await asyncio.sleep(0.2)
        return await get(*args, **kw)

    monkeypatch.setattr(phone.client.relay.fetcher, "get", slow)
    d = await phone.get(f"/entries/{row['id']}")
    assert d["pending"] and d["markup"] == "Een <b>korte</b> samenvatting."
    await asyncio.sleep(0.4)
    d = await phone.get(f"/entries/{row['id']}")
    assert not d["pending"] and d["source"] == "page"


async def test_audio(phone, sites):
    await phone("POST", "/feeds", {"url": sites.base + "/rss"})
    row = next(e for e in (await phone.get("/entries"))["entries"] if e["audio"])
    assert row["audio"]["type"] == "audio/mpeg" and row["audio"]["bytes"] == 20000
    resp = await phone.client.get(row["audio"]["url"])
    data = await resp.read()
    assert (resp.status, resp.content_type, len(data)) == (200, "audio/mpeg", 20000)
    resp = await phone.client.get(row["audio"]["url"], headers={"Range": "bytes=100-199"})
    assert resp.status == 206 and await resp.read() == data[100:200] and resp.headers["Content-Range"] == "bytes 100-199/20000"
    assert (await phone.client.get(row["audio"]["url"][:-1])).status == 401
    sites.status["/audio.mp3"] = 404
    assert (await phone.client.get(row["audio"]["url"])).status == 502


async def test_preset_install_is_idempotent(phone, monkeypatch):
    asked = []
    monkeypatch.setattr(phone.client.relay, "start_refresh", lambda ids=None, due_only=False: asked.append(ids) or 0)
    [preset] = (await phone.get("/session"))["presets"]
    assert preset["missing"] == preset["count"] >= 8
    first = await phone("POST", f"/presets/{preset['id']}/install", {})
    assert first["added"] == preset["count"] and first["ids"] == asked[0]
    assert await phone("POST", f"/presets/{preset['id']}/install", {}) == {"added": 0, "skipped": preset["count"], "ids": []}
    assert (await phone.get("/session"))["presets"][0]["missing"] == 0
    assert "NOS Nieuws" in [f["title"] for f in await phone.get("/feeds")]
    await phone("POST", "/presets/niets/install", {}, status=404)


async def test_refresh(phone, sites, clock, settle):
    feed = (await phone("POST", "/feeds", {"url": sites.base + "/rss"}))["feed"]
    assert (await phone("POST", "/feeds/refresh"))["started"] == 0
    clock.now += 61
    assert (await phone("POST", "/feeds/refresh", {"ids": [feed["id"]]}))["started"] == 1
    await settle()
    assert sites.hits["/rss"] == 2
    await phone("POST", "/feeds/refresh", {"ids": "alles"}, status=400)


async def test_opml_round_trip(phone, sites, settle):
    await phone("POST", "/feeds", {"url": sites.base + "/rss"})
    data = await (await phone.raw("GET", "/opml")).read()
    [feed] = opml.read(data)
    assert feed["url"] == sites.base + "/rss" and feed["title"] == "Testkrant"
    await phone("DELETE", f"/feeds/{(await phone.get('/feeds'))[0]['id']}")
    resp = await phone.raw("POST", "/opml", data=data)
    assert await resp.json() == {"added": 1, "skipped": 0}
    await settle()
    assert (await phone.get("/feeds"))[0]["unread"] == 4
    assert (await (await phone.raw("POST", "/opml", data=data)).json())["skipped"] == 1


def test_opml_reading():
    nested = b'<opml version="1.0"><body><outline text="Map"><outline text="A" xmlUrl="https://a.example/f"/><outline xmlUrl="javascript:x"/></outline></body></opml>'
    assert opml.read(nested) == [{"url": "https://a.example/f", "title": "A", "site": None, "category": None}]
    bomb = b'<!DOCTYPE x [<!ENTITY a "aaaa"><!ENTITY b "&a;&a;">]><opml><body><outline text="&b;"/></body></opml>'
    for bad in (b"", b"<html/>", b"geen xml", bomb):
        with pytest.raises(ValueError):
            opml.read(bad)


async def test_search(phone, sites):
    await phone("POST", "/feeds", {"url": sites.base + "/rss"})
    assert [e["title"] for e in (await phone.get("/search?q=samenv"))["entries"]] == ["Alleen samenvatting"]
    assert [e["title"] for e in (await phone.get("/search?q=bewoners+gemeente"))["entries"]] == ["Vol artikel & meer"]
    assert (await phone.get('/search?q="NEAR(x*'))["entries"] == []
    await phone.get("/search?q=%20", status=400)
    await phone("DELETE", f"/feeds/{(await phone.get('/feeds'))[0]['id']}")
    assert (await phone.get("/search?q=samenv"))["entries"] == []


# ---- events
async def test_long_poll_wakes_on_new_entries(phone, sites):
    hub = phone.client.relay.events
    since = (await phone.get("/session"))["last_event_id"]
    waiting = asyncio.create_task(phone.get(f"/events?since={since}&timeout=5"))
    while not hub.waiting:
        await asyncio.sleep(0.01)
    await phone("POST", "/feeds", {"url": sites.base + "/rss"})
    got = await waiting
    assert got["events"][0]["type"] == "entries.new" and got["events"][0]["count"] == 4 and len(got["events"][0]["ids"]) == 4
    assert hub.waiting == 0
    rest = await phone.get(f"/events?since={got['last_id']}&timeout=0") if got["last_id"] == 1 else got
    assert rest["events"][-1]["counts"]["unread"] == 4


async def test_long_poll_timeout_and_cleanup(phone):
    assert (await phone.raw("GET", "/events?timeout=0")).status == 204
    hub = phone.client.relay.events
    waiting = asyncio.create_task(phone.raw("GET", "/events?timeout=20"))
    while not hub.waiting:
        await asyncio.sleep(0.01)
    waiting.cancel()
    phone.client.relay.events.add("x")
    await asyncio.sleep(0.05)
    assert hub.waiting == 0


async def test_stopping_the_relay_ends_the_long_polls(phone):
    hub = phone.client.relay.events
    waiting = asyncio.create_task(phone.raw("GET", "/events?timeout=20"))
    while not hub.waiting:
        await asyncio.sleep(0.01)
    hub.close()
    assert (await asyncio.wait_for(waiting, 5)).status == 204


async def test_own_changes_are_not_echoed(client, phone, sites):
    other = await pair(client, "E7")
    await phone("POST", "/feeds", {"url": sites.base + "/rss"})
    since = (await phone.get("/session"))["last_event_id"]
    entry = (await phone.get("/entries"))["entries"][0]["id"]
    await phone("POST", f"/entries/{entry}/read", {"read": True})
    assert (await phone.raw("GET", f"/events?since={since}&timeout=0")).status == 204
    [event] = (await other.get(f"/events?since={since}&timeout=0"))["events"]
    assert event["type"] == "counts.changed" and event["counts"]["unread"] == 3 and "by" not in event


async def test_events_after_a_new_database(phone):
    assert (await phone.get("/events?since=500&timeout=0"))["reset"] is True


# ---- the relay's page
async def test_admin_page(client, phone, sites, settle):
    await phone("PATCH", f"/feeds/{(await phone('POST', '/feeds', {'url': sites.base + '/rss'}))['feed']['id']}", {"custom_title": "<b>x</b>"})
    text = await (await client.get("/")).text()
    assert "&lt;b&gt;x&lt;/b&gt;" in text and "<b>x" not in text
    csrf = re.search(r'name="csrf" value="([^"]+)"', text)[1]
    assert (await client.post("/admin/code", data={"csrf": "fout"})).status == 403
    text = await (await client.post("/admin/code", data={"csrf": csrf})).text()
    assert client.pairing.current() in text
    data = await (await client.get("/admin/opml")).read()
    text = await (await client.post("/admin/opml", data={"csrf": csrf, "file": data.decode()})).text()
    assert "geen geldig OPML" in text  # a text field is not a file
    await client.post("/admin/revoke", data={"csrf": csrf, "id": "1"})
    await phone.get("/session", status=401)


async def test_admin_key(config, clock):
    from aiohttp import BasicAuth
    from aiohttp.test_utils import TestClient, TestServer

    from sympress_relay.store import Store
    from sympress_relay.web import make_app
    config.relay_key = "geheime-sleutel"
    async with TestClient(TestServer(make_app(config, Store(":memory:", clock), background=False))) as c:
        assert (await c.get("/")).status == 401
        assert (await c.get("/admin/opml", auth=BasicAuth("x", "fout"))).status == 401
        assert (await c.get("/", auth=BasicAuth("x", "geheime-sleutel"))).status == 200
        assert (await c.get(API + "/health")).status == 200


async def test_unknown_paths_answer_json(phone):
    assert (await phone.get("/niets", status=404))["error"]["code"] == "not_found"
    assert json.loads(await (await phone.raw("PUT", "/feeds")).text())["error"]["code"] == "not_found"


def test_database_is_private(tmp_path):
    from sympress_relay.store import Store
    Store(tmp_path / "d" / "s.db").close()
    assert (tmp_path / "d" / "s.db").stat().st_mode & 0o777 == 0o600


@pytest.mark.parametrize(("host", "status"), [
    ("192.168.1.10:8790", 200), ("[fd00::2]:8790", 200), ("localhost:8790", 200), ("nas:8790", 200), ("nas.local", 200),
    ("nas.home.arpa", 200), ("evil.example", 403), ("192.168.1.10.evil.example:8790", 403)])
async def test_admin_page_refuses_foreign_host_names(client, host, status):
    """Without a relay key, a web page that points its own name at the relay (DNS rebinding) must not read the code."""
    client.pairing.new_code()
    resp = await client.get("/", headers={"Host": host})
    assert resp.status == status
    assert (client.pairing.current() in await resp.text()) is (status == 200)
    assert (await client.post("/admin/code", headers={"Host": host}, data={"csrf": "x"})).status == 403
