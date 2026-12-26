"""Feed parsing and conditional fetching (plan 4.6, items 1 and 2)."""

import pytest
from fixtures.fake_feeds import ATOM, MALFORMED, RDF, RSS

from sympress_relay import feeds
from sympress_relay.service import BACKOFF

NOW = 1798196400
BASE = "https://krant.example"


def parse(text):
    return feeds.parse(text.replace("{base}", BASE).encode(), BASE + "/rss", now=NOW)


def test_rss():
    feed = parse(RSS)
    assert (feed.title, feed.site_url) == ("Testkrant", BASE + "/")
    full, short, podcast, bare = feed.entries
    assert (full.title, full.guid, full.full) == ("Vol artikel & meer", BASE + "/g1", True)
    assert full.summary == "Korte tekst"
    assert full.published_at == 1798189200  # 10:00 +0100
    assert full.image_url == BASE + "/plaatje.jpg"
    assert "[[img" not in full.content.markup and not full.content.markup.startswith("<b>Vol artikel")
    assert not short.full and short.url == BASE + "/artikel/pagina"
    assert short.content.markup == "Een <b>korte</b> samenvatting." and short.image_url == BASE + "/lead.png"
    assert (podcast.enclosure_url, podcast.enclosure_type, podcast.enclosure_len) == (BASE + "/audio.mp3", "audio/mpeg", 20000)
    assert len(bare.guid) == 64 and bare.url is None


def test_atom_rdf_and_malformed():
    atom = parse(ATOM).entries[0]
    assert (atom.title, atom.author, atom.guid, atom.content.markup) == ("Eerste post", "An", "tag:a1", "Hallo")
    rdf = parse(RDF).entries[0]
    assert rdf.title == "Bericht" and rdf.published_at == 1797663600
    assert parse(MALFORMED).entries[0].title == "Toch gelezen"


def test_not_a_feed():
    for text in ("<html><body>hoi</body></html>", "", "/etc/passwd", "geen xml"):
        with pytest.raises(feeds.NotAFeed):
            parse(text)


def test_future_dates_and_double_guids():
    item = "<item><title>%s</title><guid>x</guid><pubDate>Fri, 25 Dec 2099 10:00:00 GMT</pubDate></item>"
    entries = parse("<rss version='2.0'><channel>" + item % "a" + item % "b" + "</channel></rss>").entries
    assert [e.title for e in entries] == ["a"] and entries[0].published_at == NOW


def test_entry_cap_keeps_the_newest():
    item = "<item><guid>%d</guid><title>t</title><pubDate>Fri, 25 Dec 2026 0%d:%02d:00 GMT</pubDate></item>"
    items = "".join(item % (i, i // 60, i % 60) for i in range(150))
    entries = parse(f"<rss version='2.0'><channel>{items}</channel></rss>").entries
    assert len(entries) == feeds.MAX_ENTRIES and entries[0].guid.endswith("/149")


def test_discover():
    page = b'<html><head><link rel="alternate" type="application/rss+xml" href="/comments/feed"><link rel="alternate" type="application/atom+xml" href="/atom"></head></html>'
    assert feeds.discover(page, BASE) == BASE + "/atom"
    assert feeds.discover(b"<html></html>", BASE) is None


async def test_etag_304_and_dedupe(client, sites, clock):
    relay, store = client.relay, client.store
    feed_id, new = await relay.add_feed(sites.base + "/rss")
    assert new and store.counts()["unread"] == 4
    store.set_read([store.entries("unread")[0]["id"]], True)
    clock.now += 100
    assert await relay.refresh_feed(feed_id) == 0
    assert sites.seen_headers["/rss"]["If-None-Match"] == '"v0"'
    row = store.feed(feed_id)
    assert row["last_ok_at"] == clock.now and row["last_error"] is None
    assert store.counts()["unread"] == 3  # a 304 keeps everything, read state too

    sites.items = "<item><title>Nieuw</title><guid>g9</guid><description>Net binnen</description></item>"
    assert await relay.refresh_feed(feed_id) == 1
    assert store.counts()["unread"] == 4 and store.entries("feed", feed_id)[0]["title"] == "Nieuw"


async def test_changed_entry_keeps_read_state(client, sites):
    sites.items = "<item><title>Eerst</title><guid>g9</guid></item>"
    feed_id, _ = await client.relay.add_feed(sites.base + "/rss")
    entry = client.store.entries("feed", feed_id)[0]
    client.store.set_read([entry["id"]], True)
    sites.items = "<item><title>Verbeterde kop</title><guid>g9</guid></item>"
    assert await client.relay.refresh_feed(feed_id) == 0
    entry = client.store.entry(entry["id"])
    assert entry["title"] == "Verbeterde kop" and entry["read"]


async def test_backoff_and_recovery(client, sites, clock):
    relay, store = client.relay, client.store
    feed_id, _ = await relay.add_feed(sites.base + "/rss")
    sites.status["/rss"] = 500
    for n, pause in enumerate([*BACKOFF, BACKOFF[-1]], 1):
        await relay.refresh_feed(feed_id)
        row = store.feed(feed_id)
        assert row["error_count"] == n and row["next_fetch_after"] == clock.now + pause
        assert row["last_error"] == "De site gaf een fout (500)."
    assert [e["type"] for e in relay.events.after(0, 0)][-1] == "feed.error"
    clock.now += 120
    assert relay.start_refresh() == 0             # "refresh all" respects the pause
    assert relay.start_refresh([feed_id]) == 1    # asking for this feed doesn't
    del sites.status["/rss"]
    await relay.refresh_feed(feed_id)
    row = store.feed(feed_id)
    assert row["error_count"] == 0 and row["last_error"] is None


async def test_minimum_interval(client, sites, clock, settle):
    feed_id, _ = await client.relay.add_feed(sites.base + "/rss")
    assert client.relay.start_refresh([feed_id]) == 0
    clock.now += 60
    assert client.relay.start_refresh([feed_id]) == 1
    await settle()
    assert client.relay.start_refresh() == 0


async def test_background_only_while_a_phone_is_active(client, sites, clock, settle):
    from conftest import pair
    await client.relay.add_feed(sites.base + "/rss")
    await settle()
    clock.now += 3600
    client.relay.tick()
    assert sites.hits["/rss"] == 1
    phone = await pair(client)
    await phone.get("/session")
    client.relay.tick()
    await settle()
    assert sites.hits["/rss"] == 2
    clock.now += 16 * 60
    client.relay.tick()
    await settle()
    assert sites.hits["/rss"] == 2


async def test_retention(client, sites, clock):
    store = client.store
    sites.items = "".join(f"<item><title>Oud {i}</title><guid>o{i}</guid><pubDate>Mon, 21 Dec 2026 10:00:00 GMT</pubDate></item>" for i in range(3))
    feed_id, _ = await client.relay.add_feed(sites.base + "/rss")
    old = {e["title"]: e["id"] for e in store.entries("feed", feed_id)}
    store.set_starred(old["Oud 0"], True)
    clock.now += 90 * 86400
    await client.relay.refresh_feed(feed_id)      # 304: the feed still lists them all
    assert store.prune(60, 300) == 0
    sites.items = ""
    await client.relay.refresh_feed(feed_id)
    assert store.prune(60, 300) == 2
    left = {e["title"] for e in store.entries("feed", feed_id)}
    assert "Oud 0" in left and "Oud 1" not in left and len(left) == 5


async def test_a_removed_feeds_number_is_not_used_again(client, sites):
    first, _ = await client.relay.add_feed(sites.base + "/rss")
    client.store.delete_feed(first)
    second, _ = await client.relay.add_feed(sites.base + "/atom")
    assert second > first
