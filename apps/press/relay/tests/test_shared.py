"""On the public relay many accounts follow the same feeds: the site is asked once, not once per phone."""

import asyncio
from types import SimpleNamespace

import pytest

from sympress_relay.fetcher import Fetcher

LIMIT = 100_000


class Site:
    def __init__(self, fetcher, monkeypatch, status=200):
        self.asked: list[dict] = []
        self.status = status
        monkeypatch.setattr(fetcher, "get", self.get)

    async def get(self, url, max_bytes, headers=None, robots=False):
        from sympress_relay.fetcher import Response
        self.asked.append(dict(headers or {}))
        await asyncio.sleep(0.01)
        if (headers or {}).get("If-None-Match") == '"v1"':
            return Response(304, url, b"", {"ETag": '"v1"'})
        return Response(self.status, url, b"<rss/>", {"ETag": '"v1"'})


async def test_followers_share_one_download(monkeypatch):
    fetcher = Fetcher(allow_private=True)
    site = Site(fetcher, monkeypatch)
    got = await asyncio.gather(*(fetcher.feed("https://x.example/f", LIMIT, {"Accept": "a"}) for _ in range(20)))
    assert len(site.asked) == 1 and {r.body for r in got} == {b"<rss/>"}
    assert (await fetcher.feed("https://x.example/f", LIMIT, {})).body == b"<rss/>"
    assert len(site.asked) == 1


async def test_a_follower_that_has_this_version_hears_not_modified(monkeypatch):
    fetcher = Fetcher(allow_private=True)
    Site(fetcher, monkeypatch)
    await fetcher.feed("https://x.example/f", LIMIT, {})
    assert (await fetcher.feed("https://x.example/f", LIMIT, {"If-None-Match": '"v1"'})).status == 304
    assert (await fetcher.feed("https://x.example/f", LIMIT, {"If-None-Match": '"old"'})).status == 200


async def test_after_a_minute_the_site_is_asked_with_the_kept_validator(monkeypatch):
    from sympress_relay import fetcher as module
    now = [1000.0]
    monkeypatch.setattr(module, "time", SimpleNamespace(monotonic=lambda: now[0]))    # asyncio keeps the real one
    fetcher = Fetcher(allow_private=True)
    site = Site(fetcher, monkeypatch)
    await fetcher.feed("https://x.example/f", LIMIT, {})
    now[0] += 61
    got = await fetcher.feed("https://x.example/f", LIMIT, {})
    assert got.status == 200 and got.body == b"<rss/>"      # 304 from the site, the kept text for the caller
    assert site.asked[1]["If-None-Match"] == '"v1"'


async def test_errors_are_not_kept_and_memory_is_bounded(monkeypatch):
    from sympress_relay import fetcher as module
    fetcher = Fetcher(allow_private=True)
    site = Site(fetcher, monkeypatch, status=500)
    for _ in range(2):
        assert (await fetcher.feed("https://x.example/f", LIMIT, {})).status == 500
    assert len(site.asked) == 2
    site.status = 200
    monkeypatch.setattr(module, "MAX_SHARED_BYTES", 30)
    for n in range(20):
        await fetcher.feed(f"https://x.example/{n}", LIMIT, {})
    assert sum(len(kept.body) for _, kept in fetcher._shared.values()) <= 30


async def test_a_changed_etag_beats_an_unchanged_date(monkeypatch):
    from sympress_relay.fetcher import Response
    fetcher = Fetcher(allow_private=True)

    async def get(url, max_bytes, headers=None, robots=False):
        return Response(200, url, b"<rss/>", {"ETag": '"v2"', "Last-Modified": "Sat, 26 Dec 2026 10:00:00 GMT"})

    monkeypatch.setattr(fetcher, "get", get)
    stale = {"If-None-Match": '"v1"', "If-Modified-Since": "Sat, 26 Dec 2026 10:00:00 GMT"}
    assert (await fetcher.feed("https://x.example/f", LIMIT, stale)).status == 200
    assert (await fetcher.feed("https://x.example/f", LIMIT, {"If-Modified-Since": "Sat, 26 Dec 2026 10:00:00 GMT"})).status == 304


@pytest.mark.parametrize("rule", ["private, max-age=60", "no-store"])
async def test_an_answer_not_meant_for_sharing_is_not_shared(monkeypatch, rule):
    from sympress_relay.fetcher import Response
    fetcher = Fetcher(allow_private=True)
    asked = []

    async def get(url, max_bytes, headers=None, robots=False):
        asked.append(1)
        return Response(200, url, b"<rss/>", {"Cache-Control": rule})

    monkeypatch.setattr(fetcher, "get", get)
    for _ in range(2):
        await fetcher.feed("https://x.example/f", LIMIT, {})
    assert len(asked) == 2 and not fetcher._shared


async def test_empty_answers_are_bounded_too(monkeypatch):
    from sympress_relay import fetcher as module
    from sympress_relay.fetcher import Response
    fetcher = Fetcher(allow_private=True)

    async def get(url, max_bytes, headers=None, robots=False):
        return Response(200, url, b"")

    monkeypatch.setattr(fetcher, "get", get)
    monkeypatch.setattr(module, "MAX_SHARED_FEEDS", 10)
    for n in range(40):
        await fetcher.feed(f"https://x.example/{n}", LIMIT, {})
    assert len(fetcher._shared) == 10
