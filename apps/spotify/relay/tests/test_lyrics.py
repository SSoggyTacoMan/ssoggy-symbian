"""Lyrics: the LRC parser (ported from BitChord) and /v1/lyrics against a fake LRCLIB."""

from __future__ import annotations

import asyncio
import dataclasses
import os

import pytest
from aiohttp import web

from symspot_relay import lyrics, shapes
from symspot_relay.lyrics import (
    MIN_GAP_MS,
    best_hit,
    clean_title,
    parse_lrc,
    parse_plain,
)

# sp_track(7): "Song 7" by "Artist" on "Album", 200_007 ms.
TRACK7 = "0" * 21 + "7"


# --- parser ---------------------------------------------------------------------
def test_parses_centiseconds_and_milliseconds():
    lines = parse_lrc("[00:01.50]one\n[00:02.250]two\n[00:03:10]three\n[00:04]four")
    assert lines == [
        {"t": 1500, "x": "one"},
        {"t": 2250, "x": "two"},
        {"t": 3100, "x": "three"},
        {"t": 4000, "x": "four"},
    ]


def test_metadata_tags_fall_out():
    assert parse_lrc("[ar:Someone]\n[ti:Song]\n[length: 03:20]\n[00:01.00]hi") == [{"t": 1000, "x": "hi"}]


def test_multi_stamp_line_is_sung_at_each_stamp():
    lines = parse_lrc("[00:01.00][00:03.00] [00:02.00]Chorus\n[00:01.50]verse")
    assert [(ln["t"], ln["x"]) for ln in lines] == [
        (1000, "Chorus"), (1500, "verse"), (2000, "Chorus"), (3000, "Chorus"),
    ]


def test_word_stamps_are_stripped_but_spacing_kept():
    lines = parse_lrc("[00:01.00]<00:01.00>Hello, <00:01.40>world<00:02.00>")
    assert lines == [{"t": 1000, "x": "Hello, world"}]


def test_short_breaks_dropped_long_breaks_kept():
    lrc = "[00:01.00]a\n[00:02.00]\n[00:03.00]b\n[00:04.00]\n[00:20.00]c\n[00:25.00]"
    lines = parse_lrc(lrc)
    assert lines == [
        {"t": 1000, "x": "a"},
        {"t": 3000, "x": "b"},
        {"t": 4000, "gap": 1},
        {"t": 20000, "x": "c"},
        {"t": 25000, "gap": 1},  # the outro always survives
    ]


def test_intro_gets_its_own_break():
    assert parse_lrc(f"[00:{MIN_GAP_MS // 1000:02d}.00]late")[0] == {"t": 0, "gap": 1}
    assert parse_lrc("[00:03.99]early")[0] == {"t": 3990, "x": "early"}


def test_plain_lyrics_drop_headers_and_extra_blanks():
    rows = parse_plain("[Verse 1]\nOne\n\n\n\nTwo\n[Chorus: Someone]\nThree\n\n")
    assert rows == [{"x": "One"}, {"x": ""}, {"x": "Two"}, {"x": "Three"}]


@pytest.mark.parametrize(
    ("raw", "clean"),
    [
        ("Song (feat. Someone)", "Song"),
        ("Song - Remastered 2011", "Song"),
        ("Song - 2011 Remaster", "Song"),
        ("Song - Radio Edit", "Song"),
        ("Song [with Someone]", "Song"),
        ("Song - Live", "Song - Live"),  # a different recording: keep
        ("(feat. X)", "(feat. X)"),      # never clean down to nothing
    ],
)
def test_clean_title(raw, clean):
    assert clean_title(raw) == clean


def test_best_hit_prefers_synced_then_closest_length():
    hits = [
        {"duration": 200, "plainLyrics": "plain"},
        {"duration": 215, "syncedLyrics": "[00:01.00]far"},
        {"duration": 203, "syncedLyrics": "[00:01.00]near"},
        {"duration": 199, "syncedLyrics": "[00:01.00]nearest"},
    ]
    assert best_hit(hits, 200)["syncedLyrics"].endswith("nearest")
    # Over 10 s off is another recording.
    assert best_hit([{"duration": 260, "syncedLyrics": "x"}], 200) is None


def test_best_hit_takes_instrumental_last():
    instrumental = {"duration": 200, "instrumental": True, "syncedLyrics": None, "plainLyrics": None}
    plain = {"duration": 205, "plainLyrics": "words"}
    assert best_hit([instrumental], 200) is instrumental
    assert best_hit([instrumental, plain], 200) is plain
    assert best_hit([{**instrumental, "duration": 260}], 200) is None


def test_break_at_four_seconds_is_kept_but_consecutive_breaks_merge():
    lines = parse_lrc("[00:01.2]one\n[00:02]\n[00:06]\n[00:10]two")
    assert lines == [{"t": 1200, "x": "one"}, {"t": 2000, "gap": 1}, {"t": 10000, "x": "two"}]


def test_best_hit_enforces_duration_boundary_before_ranking():
    just_outside = {"duration": 210.01, "syncedLyrics": "different edit"}
    malformed = {"duration": "unknown", "syncedLyrics": "unverifiable edit"}
    at_limit = {"duration": 210, "syncedLyrics": "matching edit"}
    closer_plain = {"duration": 200, "plainLyrics": "matching words"}
    assert best_hit([just_outside, malformed, None, closer_plain, at_limit], 200) is at_limit
    assert best_hit([just_outside, malformed, None, closer_plain], 200) is closer_plain


def test_gap_only_synced_lyrics_fall_back_to_plain_words():
    found = lyrics.found_from("test", {"syncedLyrics": "[00:00]", "plainLyrics": "Words"})
    assert lyrics.shape(TRACK7, found) == {
        "id": TRACK7, "source": "test", "synced": False, "instrumental": False,
        "lines": [{"x": "Words"}],
    }


# --- source selection and disk cache ----------------------------------------------
async def test_source_priority_is_preserved_when_lower_priority_finishes_first():
    lower_finished = asyncio.Event()
    preferred = lyrics.Found("preferred", synced=[{"t": 1000, "x": "preferred"}])
    fallback = lyrics.Found("fallback", synced=[{"t": 1000, "x": "fallback"}])

    class Preferred:
        async def find(self, query):
            await lower_finished.wait()
            return preferred

    class Fallback:
        async def find(self, query):
            lower_finished.set()
            return fallback

    query = lyrics.Query("Song", "Artist", "", 200_000)
    result = await asyncio.wait_for(lyrics.ask_all([Preferred(), Fallback()], query), timeout=2)
    assert result is preferred


@pytest.mark.parametrize("fallback", [None, lyrics.Found("fallback", plain=[{"x": "Words"}])])
async def test_source_failure_does_not_hide_available_lyrics(fallback):
    @dataclasses.dataclass
    class Source:
        name: str
        result: lyrics.Found | None = None

        async def find(self, query):
            if self.name == "unavailable":
                raise TimeoutError
            return self.result

    query = lyrics.Query("Song", "Artist", "", 200_000)
    sources = [Source("unavailable"), Source("fallback", fallback)]
    if fallback is None:
        with pytest.raises(lyrics.LyricsUnavailable):
            await lyrics.ask_all(sources, query)
    else:
        assert await lyrics.ask_all(sources, query) is fallback


@pytest.mark.parametrize("contents", ["{truncated", "[]", '{"body": []}'])
def test_disk_cache_ignores_corrupt_entries_and_can_replace_them(tmp_path, contents):
    (tmp_path / f"{TRACK7}.json").write_text(contents)
    cache = lyrics.LyricsCache(tmp_path)
    assert cache.get(TRACK7) is None
    body = lyrics.shape(TRACK7, lyrics.Found("test", plain=[{"x": "Café"}]))
    cache.put(TRACK7, body)
    assert lyrics.LyricsCache(tmp_path).get(TRACK7) == body


def test_instrumental_cache_entry_does_not_expire_like_a_miss(tmp_path, monkeypatch):
    now = 100_000
    monkeypatch.setattr(lyrics.time, "time", lambda: now)
    cache = lyrics.LyricsCache(tmp_path)
    body = lyrics.shape(TRACK7, lyrics.Found("test", instrumental=True))
    cache.put(TRACK7, body)

    now += lyrics.MISS_TTL_S + 1
    assert lyrics.LyricsCache(tmp_path).get(TRACK7) == body


# --- endpoint ---------------------------------------------------------------------
@dataclasses.dataclass
class FakeLrcLib:
    get_answer: dict | None = None
    search_answer: list = dataclasses.field(default_factory=list)
    status: int = 200
    calls: list = dataclasses.field(default_factory=list)

    def app(self) -> web.Application:
        app = web.Application()
        app.router.add_get("/api/get", self.handle)
        app.router.add_get("/api/search", self.handle)
        return app

    async def handle(self, request: web.Request) -> web.Response:
        self.calls.append((request.path, dict(request.query), request.headers.get("User-Agent")))
        if self.status != 200:
            return web.Response(status=self.status)
        if request.path.endswith("/get"):
            if self.get_answer is None:
                return web.json_response({"code": 404, "name": "TrackNotFound"}, status=404)
            return web.json_response(self.get_answer)
        return web.json_response(self.search_answer)


@pytest.fixture
async def lrclib(aiohttp_server):
    fake = FakeLrcLib()
    server = await aiohttp_server(fake.app())
    fake.base = str(server.make_url("/api"))
    return fake


@pytest.fixture
def config(config, lrclib):
    return dataclasses.replace(config, lrclib_base=lrclib.base)


async def test_lyrics_need_pairing(client):
    assert (await client.get(f"/v1/lyrics/{TRACK7}")).status == 401


async def test_lyrics_reject_bad_id(client, auth_headers):
    assert (await client.get("/v1/lyrics/nope", headers=auth_headers)).status == 400


async def test_exact_hit_is_synced_and_cached(client, auth_headers, signed_in, lrclib, spotify):
    lrclib.get_answer = {"duration": 200, "syncedLyrics": "[00:01.00]Hello\n[00:02.00]World"}
    resp = await client.get(f"/v1/lyrics/{TRACK7}", headers=auth_headers)
    assert resp.status == 200
    body = await resp.json()
    assert body == {
        "id": TRACK7, "source": "lrclib", "synced": True, "instrumental": False,
        "lines": [{"t": 1000, "x": "Hello"}, {"t": 2000, "x": "World"}],
    }
    path, query, agent = lrclib.calls[0]
    assert path == "/api/get"
    assert query == {"track_name": "Song 7", "artist_name": "Artist",
                     "album_name": "Album", "duration": "200"}
    assert agent == lyrics.USER_AGENT
    # Second time: from disk, no LRCLIB or Spotify call.
    spotify_calls = len(spotify.calls)
    again = await (await client.get(f"/v1/lyrics/{TRACK7}", headers=auth_headers)).json()
    assert again == body
    assert len(lrclib.calls) == 1
    assert len(spotify.calls) == spotify_calls


async def test_current_track_skips_web_api(client, auth_headers, signed_in, services, lrclib, spotify):
    services.main.hub.state["track"] = {"id": TRACK7, "name": "Now", "artists": "Band, Guest",
                                        "album": "", "ms": 61_000}
    lrclib.get_answer = {"syncedLyrics": "[00:01.00]x"}
    await client.get(f"/v1/lyrics/{TRACK7}", headers=auth_headers)
    assert not any(path.startswith("/tracks") for _, path, _ in spotify.calls)
    assert lrclib.calls[0][1] == {"track_name": "Now", "artist_name": "Band", "duration": "61"}


async def test_an_artist_with_a_comma_in_the_name_stays_whole(client, auth_headers, signed_in, services, lrclib):
    named = {"id": TRACK7, "uri": "spotify:track:x", "name": "Now", "duration_ms": 61_000,
             "artists": [{"name": "Tyler, The Creator"}, {"name": "Guest"}]}
    services.main.hub.state["track"] = shapes.track(named)
    await client.get(f"/v1/lyrics/{TRACK7}", headers=auth_headers)
    assert {c[1]["artist_name"] for c in lrclib.calls} == {"Tyler, The Creator"}
    # Everyone else costs the phone no extra field.
    assert "artist" not in shapes.track({**named, "artists": [{"name": "Band"}, {"name": "Guest"}]})


async def test_search_fallback_picks_closest(client, auth_headers, signed_in, lrclib):
    lrclib.search_answer = [
        {"duration": 230, "syncedLyrics": "[00:01.00]wrong edit"},
        {"duration": 201, "syncedLyrics": "[00:01.00]right edit"},
    ]
    body = await (await client.get(f"/v1/lyrics/{TRACK7}", headers=auth_headers)).json()
    assert body["lines"] == [{"t": 1000, "x": "right edit"}]
    assert [c[0] for c in lrclib.calls] == ["/api/get", "/api/search"]


async def test_plain_fallback(client, auth_headers, signed_in, lrclib):
    lrclib.get_answer = {"plainLyrics": "One\nTwo", "syncedLyrics": None}
    body = await (await client.get(f"/v1/lyrics/{TRACK7}", headers=auth_headers)).json()
    assert body["synced"] is False
    assert body["lines"] == [{"x": "One"}, {"x": "Two"}]


async def test_instrumental(client, auth_headers, signed_in, lrclib):
    lrclib.get_answer = {"instrumental": True, "plainLyrics": None, "syncedLyrics": None}
    body = await (await client.get(f"/v1/lyrics/{TRACK7}", headers=auth_headers)).json()
    assert body["instrumental"] is True and body["lines"] == []


async def test_miss_is_cached(client, auth_headers, signed_in, lrclib):
    body = await (await client.get(f"/v1/lyrics/{TRACK7}", headers=auth_headers)).json()
    assert body["lines"] == [] and body["instrumental"] is False
    calls = len(lrclib.calls)
    await client.get(f"/v1/lyrics/{TRACK7}", headers=auth_headers)
    assert len(lrclib.calls) == calls


async def test_old_miss_is_asked_again(client, auth_headers, signed_in, lrclib, services, monkeypatch):
    await client.get(f"/v1/lyrics/{TRACK7}", headers=auth_headers)
    calls = len(lrclib.calls)
    real = lyrics.time.time
    monkeypatch.setattr(lyrics.time, "time", lambda: real() + lyrics.MISS_TTL_S + 1)
    lrclib.get_answer = {"syncedLyrics": "[00:01.00]found later"}
    body = await (await client.get(f"/v1/lyrics/{TRACK7}", headers=auth_headers)).json()
    assert len(lrclib.calls) > calls
    assert body["lines"] == [{"t": 1000, "x": "found later"}]


async def test_upstream_error_is_502_and_not_cached(client, auth_headers, signed_in, lrclib):
    lrclib.status = 500
    resp = await client.get(f"/v1/lyrics/{TRACK7}", headers=auth_headers)
    assert resp.status == 502
    assert (await resp.json())["error"] == "lyrics_unavailable"
    lrclib.status = 200
    lrclib.get_answer = {"syncedLyrics": "[00:01.00]back"}
    body = await (await client.get(f"/v1/lyrics/{TRACK7}", headers=auth_headers)).json()
    assert body["lines"] == [{"t": 1000, "x": "back"}]


async def test_unknown_track_is_404(client, auth_headers, signed_in, lrclib):
    resp = await client.get(f"/v1/lyrics/{'z' * 22}", headers=auth_headers)
    assert resp.status == 404
    assert lrclib.calls == []


async def test_same_track_shares_one_lookup(services, lrclib, monkeypatch):
    lrclib.get_answer = {"syncedLyrics": "[00:01.00]once"}
    asked = 0

    async def query():
        nonlocal asked
        asked += 1
        await asyncio.sleep(0.05)
        return lyrics.Query("Song", "Artist", "", 200_000)

    a, b = await asyncio.gather(services.lyrics.get(TRACK7, query), services.lyrics.get(TRACK7, query))
    assert a == b and asked == 1


def test_lyrics_cache_is_bounded(tmp_path, monkeypatch):
    """Past MAX_FILES the oldest entries are trimmed, so the cache cannot grow forever."""
    cache = lyrics.LyricsCache(tmp_path)
    monkeypatch.setattr(lyrics.LyricsCache, "MAX_FILES", 10)
    monkeypatch.setattr(lyrics.LyricsCache, "TRIM_EVERY", 1)  # trim on every put
    body = {"lines": [{"t": 0, "text": "x"}]}
    for i in range(25):
        cache.put(f"track{i:03d}", body)
        # keep mtimes distinct and increasing
        p = tmp_path / f"track{i:03d}.json"
        os.utime(p, (1000 + i, 1000 + i))
    remaining = sorted(p.name for p in tmp_path.glob("*.json"))
    assert len(remaining) == 10
    assert "track000.json" not in remaining and "track024.json" in remaining


def test_lyrics_cache_root_is_created_0700(tmp_path):
    import os
    import stat

    cache = lyrics.LyricsCache(tmp_path / "lyr")
    cache.put("t1", {"lines": []})
    mode = stat.S_IMODE(os.stat(tmp_path / "lyr").st_mode)
    assert mode == 0o700, oct(mode)
