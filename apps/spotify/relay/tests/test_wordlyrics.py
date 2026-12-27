"""Word-timed lyrics: the TTML and LyricsPlus parsers (ported from BitChord), and the three
services against a fake server. The real hosts are never asked."""

from __future__ import annotations

import dataclasses

import pytest
from aiohttp import web

from symspot_relay import lyrics, wordlyrics
from symspot_relay.config import Config
from symspot_relay.lyrics import MIN_GAP_MS, LyricsUnavailable, Query
from symspot_relay.wordlyrics import (
    BetterLyrics,
    BiniLyrics,
    LyricsPlus,
    clock_ms,
    parse_lyricsplus,
    parse_ttml,
    same_recording,
    sides,
    with_breaks,
    words_from,
)

# sp_track(7): "Song 7" by "Artist" on "Album", 200_007 ms.
TRACK7 = "0" * 21 + "7"
SONG = Query("Song 7", "Artist", "Album", 200_007)


def ttml(body: str, head: str = "") -> str:
    return ('<tt xmlns="http://www.w3.org/ns/ttml" xmlns:ttm="http://www.w3.org/ns/ttml#metadata">'
            f"<head><metadata>{head}</metadata></head><body><div>{body}</div></body></tt>")


def span(begin: float, end: float, text: str) -> str:
    return f'<span begin="{begin}" end="{end}">{text}</span>'


ENOUGH = ttml('<p begin="1.000" end="3.0" ttm:agent="v1">'
              + span(1.1, 1.4, "e") + span(1.4, 1.9, "nough") + " " + span(2, 3, "now") + ",</p>")


# --- parsing ---------------------------------------------------------------------------------
@pytest.mark.parametrize(("raw", "ms"), [
    ("27.395", 27_395), ("1:05.20", 65_200), ("1:02:03.4", 3_723_400), ("4.5s", 4_500), ("250ms", 250),
    ("", None), (None, None), ("soon", None), ("1:2:3:4", None), ("nan", None), ("1e999", None),
])
def test_clock_values(raw, ms):
    assert clock_ms(raw) == ms


def test_syllables_without_a_space_are_one_word():
    assert parse_ttml(ENOUGH) == [
        {"t": 1000, "x": "enough now,", "w": [[1100, 1900, "enough"], [2000, 3000, "now,"]]},
    ]


def test_spaces_inside_the_spans_also_end_words():
    assert words_from([("one ", 0, 1), (" two", 1, 2), ("three", 2, 3), (" ", 3, 4), ("four", 4, 5)]) == [
        (0, 1, "one"), (1, 3, "twothree"), (4, 5, "four")]


def test_background_vocals_and_translations_are_kept_out_of_the_line():
    lines = parse_ttml(ttml(
        '<p begin="1" end="4">' + span(1, 2, "Stay") + " "
        + '<span ttm:role="x-bg">' + span(2, 2.5, "(stay") + " " + span(2.5, 4, "here)") + "</span>"
        + '<span ttm:role="x-translation">Blijf</span></p>'))
    assert lines == [{"t": 1000, "x": "Stay", "w": [[1000, 2000, "Stay"]], "bg": "(stay here)"}]


def test_line_timed_documents_have_no_words():
    lines = parse_ttml(ttml('<p begin="1" end="2">One  line</p><p begin="2">and another</p><p>untimed</p>'))
    assert lines == [{"t": 1000, "x": "One line"}, {"t": 2000, "x": "and another"}]


def test_breaks_are_measured_from_when_the_singing_stops():
    lines = parse_ttml(ttml(
        '<p begin="5" end="6">a</p><p begin="9" end="10">b</p><p begin="15" end="16">c</p>'))
    assert [(ln["t"], ln.get("x")) for ln in lines] == [
        (0, None), (5000, "a"), (9000, "b"), (10_000, None), (15_000, "c")]


def test_lines_come_out_in_order():
    lines = parse_ttml(ttml('<p begin="3" end="3.5">second</p><p begin="1" end="1.5">first</p>'))
    assert [ln["x"] for ln in lines] == ["first", "second"]


def test_a_prefix_nobody_declared_is_still_read():
    lines = parse_ttml('<tt><body><p begin="1" end="2" ttm:agent="v1">a</p><p begin="2" end="3" ttm:agent="v2">b</p></body></tt>')
    assert [ln.get("right") for ln in lines] == [None, 1]


@pytest.mark.parametrize("bad", [
    "", "not xml", "<tt><p>", "{}",
    '<!DOCTYPE tt [<!ENTITY a "boom">]><tt><p begin="1" end="2">&a;</p></tt>',
    '<!DOCTYPE tt SYSTEM "http://127.0.0.1/x"><tt><p begin="1" end="2">a</p></tt>',
])
def test_anything_else_is_no_lyrics(bad):
    assert parse_ttml(bad) == []


# --- duets --------------------------------------------------------------------------------------
@pytest.mark.parametrize(("singers", "types", "right"), [
    (["v1", "v1", "v2", "v1"], {}, [False, False, True, False]),
    # Three voices still alternate; nobody is drawn on top of anybody.
    (["v1", "v2", "v3"], {}, [False, True, False]),
    # Everyone at once doesn't change whose turn it is.
    (["v1", "v1000", "v2", "v1000", "v2"], {}, [False, False, True, False, True]),
    (["v1", "all", "v2"], {"all": "group"}, [False, False, True]),
    # "other" opens on the right; a song that is nearly all right is flipped.
    (["v2000", "v1"], {}, [True, False]),
    (["v2000"] * 9 + ["v1000"], {}, [False] * 9 + [True]),
    (["", ""], {}, [False, False]),
])
def test_sides(singers, types, right):
    assert sides(singers, types) == right


# --- LyricsPlus ---------------------------------------------------------------------------------
def test_lyricsplus_words_and_voices():
    body = {
        "metadata": {"agents": {"a": {"type": "person", "alias": "v1"}, "b": {"type": "person", "alias": "v2"}}},
        "lyrics": [
            {"time": 1000, "duration": 900, "text": "enough now", "element": {"singer": "v1"}, "syllabus": [
                {"time": 1000, "duration": 200, "text": "e"}, {"time": 1200, "duration": 300, "text": "nough "},
                {"time": 1600, "duration": 300, "text": "now"}]},
            {"time": 7000, "duration": 500, "text": " only a line ", "element": {"singer": "v2"}},
        ],
    }
    assert parse_lyricsplus(body) == [
        {"t": 1000, "x": "enough now", "w": [[1000, 1500, "enough"], [1600, 1900, "now"]]},
        {"t": 1900, "gap": 1},
        {"t": 7000, "x": "only a line", "right": 1},
    ]


def test_lyricsplus_older_shape_marks_the_side_itself():
    body = {"lyrics": [{"time": 1000, "text": "me", "element": []}, {"time": 2000, "text": "you", "element": ["opposite"]}]}
    assert [ln.get("right") for ln in parse_lyricsplus(body)] == [None, 1]


@pytest.mark.parametrize("bad", [
    None, [], {}, {"lyrics": None}, {"lyrics": ["x", {"text": "no time"}, {"time": "1", "text": "a"}]},
    {"lyrics": [{"time": 1, "text": None, "syllabus": [None, {"text": "x"}]}], "metadata": {"agents": [1]}},
])
def test_lyricsplus_garbage_is_no_lyrics(bad):
    assert parse_lyricsplus(bad) == []


# --- matching ------------------------------------------------------------------------------------
@pytest.mark.parametrize(("change", "matches"), [
    ({}, True),
    ({"track_name": "SÓNG 7 (Remastered 2011)"}, True),
    ({"artist_name": "Somebody & Artist"}, True),
    ({"track_name": "Song 7 (Live)"}, False),
    ({"track_name": "Song 8"}, False),
    ({"artist_name": "Cover Band"}, False),
    ({"duration": 204}, False),
    ({"duration": None}, True),
])
def test_only_the_same_recording_matches(change, matches):
    hit = {"track_name": "Song 7", "artist_name": "Artist", "duration": 200, **change}
    assert same_recording([None, hit], SONG) == (hit if matches else None)


def test_the_closest_length_wins():
    hits = [{"track_name": "Song 7", "artist_name": "Artist", "duration": d} for d in (202, 200, 198)]
    assert same_recording(hits, SONG)["duration"] == 200


# --- the services ----------------------------------------------------------------------------------
@dataclasses.dataclass
class FakeHosts:
    """BetterLyrics at /better, BiniLyrics at /bini, two LyricsPlus mirrors at /plus1 and /plus2,
    and LRCLIB at /lrclib. Each answer is a body, or an int for that HTTP status."""

    better: object = 404
    bini: object = 404
    document: object = 404
    plus1: object = 404
    plus2: object = 404
    lrclib: object = 404
    calls: list = dataclasses.field(default_factory=list)

    def app(self) -> web.Application:
        app = web.Application()
        for path, name in (("/better/getLyrics", "better"), ("/bini/", "bini"), ("/doc.ttml", "document"),
                           ("/plus1/v2/lyrics/get", "plus1"), ("/plus2/v2/lyrics/get", "plus2"),
                           ("/lrclib/get", "lrclib"), ("/lrclib/search", "lrclib")):
            app.router.add_get(path, self.handler(name))
        return app

    def handler(self, name):
        async def handle(request: web.Request) -> web.Response:
            self.calls.append((name, dict(request.query)))
            answer = getattr(self, name)
            if isinstance(answer, int):
                return web.Response(status=answer)
            if isinstance(answer, str):
                return web.Response(text=answer)
            return web.json_response([] if request.path.endswith("/search") else answer)
        return handle

    def asked(self) -> set[str]:
        return {name for name, _ in self.calls}


@pytest.fixture
async def hosts(aiohttp_server):
    fake = FakeHosts()
    server = await aiohttp_server(fake.app())
    fake.base = str(server.make_url("/")).rstrip("/")
    return fake


@pytest.fixture
async def session(aiohttp_client):
    from aiohttp import ClientSession

    async with ClientSession() as s:
        yield lambda: s


WORDS = {"lyrics": [{"time": 1000, "syllabus": [{"time": 1000, "duration": 500, "text": "plus"}]}]}
LINES = {"lyrics": [{"time": 1000, "text": "only lines"}]}


async def test_betterlyrics(hosts, session):
    source = BetterLyrics(hosts.base + "/better", session)
    hosts.better = {"ttml": ENOUGH}
    assert (await source.find(SONG)).word_timed
    assert hosts.calls == [("better", {"s": "Song 7", "a": "Artist", "d": "200", "al": "Album"})]
    hosts.better = ENOUGH
    assert (await source.find(SONG)).synced[0]["x"] == "enough now,"
    for nothing in (404, {"error": "none"}, "", {"ttml": 5}):
        hosts.better = nothing
        assert await source.find(SONG) is None
    hosts.better = 503
    with pytest.raises(LyricsUnavailable):
        await source.find(SONG)


async def test_binilyrics_fetches_the_document_it_matched(hosts, session):
    source = BiniLyrics(hosts.base + "/bini", session)
    hit = {"track_name": "Song 7", "artist_name": "Artist", "duration": 200, "lyricsUrl": hosts.base + "/doc.ttml"}
    hosts.bini = {"results": [{**hit, "track_name": "Song 7 (Live)", "lyricsUrl": hosts.base + "/wrong"}, hit]}
    hosts.document = ENOUGH
    assert (await source.find(SONG)).source == "binilyrics"
    hosts.document = 404
    assert await source.find(SONG) is None


@pytest.mark.parametrize("url", [
    "http://127.0.0.1:1/x.ttml", "https://evil.example/x.ttml", "http://lrc.red/s/x.ttml",
    "https://lrc.red@evil.example/x", "https://lrc.red.evil.example/x", "file:///etc/passwd", None, 7,
])
async def test_binilyrics_cannot_send_the_relay_elsewhere(hosts, session, url):
    source = BiniLyrics(hosts.base + "/bini", session)
    assert not source._may_fetch(url)
    hosts.bini = {"results": [{"track_name": "Song 7", "artist_name": "Artist", "duration": 200, "lyricsUrl": url}]}
    assert await source.find(SONG) is None
    assert hosts.asked() == {"bini"}


async def test_lyricsplus_takes_the_first_mirror_that_has_it(hosts, session):
    source = LyricsPlus([hosts.base + "/plus1", hosts.base + "/plus2/"], session)
    hosts.plus1, hosts.plus2 = 500, WORDS
    assert (await source.find(SONG)).synced[0]["x"] == "plus"
    hosts.plus2 = 404
    assert await source.find(SONG) is None
    hosts.plus2 = 502
    with pytest.raises(LyricsUnavailable):
        await source.find(SONG)


async def test_an_endless_answer_is_cut_off(hosts, session, monkeypatch):
    monkeypatch.setattr(wordlyrics, "MAX_BYTES", 100)
    hosts.better = "x" * 101
    with pytest.raises(LyricsUnavailable):
        await BetterLyrics(hosts.base + "/better", session).find(SONG)


# --- through the relay ------------------------------------------------------------------------------
@pytest.fixture
def config(config, hosts, request):
    return dataclasses.replace(
        config, lrclib_base=hosts.base + "/lrclib", word_lyrics=getattr(request, "param", True),
        betterlyrics_base=hosts.base + "/better", binilyrics_base=hosts.base + "/bini",
        lyricsplus_mirrors=(hosts.base + "/plus1",))


async def ask(client, auth_headers):
    resp = await client.get(f"/v1/lyrics/{TRACK7}", headers=auth_headers)
    assert resp.status == 200
    return await resp.json()


def test_the_switch_is_off_unless_it_says_1(monkeypatch):
    monkeypatch.delenv("SYMSPOT_WORD_LYRICS", raising=False)
    assert Config.from_env().word_lyrics is False
    monkeypatch.setenv("SYMSPOT_WORD_LYRICS", "0")
    assert Config.from_env().word_lyrics is False
    monkeypatch.setenv("SYMSPOT_WORD_LYRICS", "1")
    assert Config.from_env().word_lyrics is True


@pytest.mark.parametrize("config", [False], indirect=True)
async def test_nobody_unofficial_is_asked_by_default(client, auth_headers, signed_in, hosts):
    hosts.better, hosts.lrclib = {"ttml": ENOUGH}, {"syncedLyrics": "[00:01.00]line"}
    body = await ask(client, auth_headers)
    assert body["source"] == "lrclib" and "w" not in body["lines"][0]
    assert hosts.asked() == {"lrclib"}
    listed = await (await client.get("/v1/lyrics-sources", headers=auth_headers)).json()
    assert [s["name"] for s in listed["sources"]] == ["lrclib"]


async def test_words_beat_lines_from_a_source_ahead(client, auth_headers, signed_in, hosts):
    hosts.better = {"ttml": ttml('<p begin="1" end="2">line</p>')}
    hosts.plus1, hosts.lrclib = WORDS, {"syncedLyrics": "[00:01.00]line"}
    answer = await ask(client, auth_headers)
    assert answer["source"] == "lyricsplus" and all("w" not in line for line in answer["lines"])
    timed = await (await client.get(f"/v1/lyrics/{TRACK7}?words=1", headers=auth_headers)).json()
    assert any("w" in line for line in timed["lines"])


async def test_lines_from_the_first_source_when_nobody_has_words(client, auth_headers, signed_in, hosts):
    hosts.better, hosts.plus1 = {"ttml": ttml('<p begin="1" end="2">better</p>')}, LINES
    assert (await ask(client, auth_headers))["lines"] == [{"t": 1000, "x": "better"}]


async def test_a_dead_mirror_costs_nothing_but_the_words(client, auth_headers, signed_in, hosts):
    hosts.better = hosts.bini = hosts.plus1 = 503
    hosts.lrclib = {"syncedLyrics": "[00:01.00]line"}
    assert (await ask(client, auth_headers))["source"] == "lrclib"


# --- which sources, in which order --------------------------------------------------------------------
async def test_a_source_switched_off_is_not_asked_and_the_answer_changes(client, auth_headers, signed_in, hosts):
    hosts.better, hosts.lrclib = {"ttml": ENOUGH}, {"syncedLyrics": "[00:01.00]line"}
    assert (await ask(client, auth_headers))["source"] == "betterlyrics"
    listed = await (await client.get("/v1/lyrics-sources", headers=auth_headers)).json()
    assert [(s["name"], s["on"], s["words"]) for s in listed["sources"]] == [
        ("binilyrics", True, True), ("betterlyrics", True, True), ("lyricsplus", True, True), ("lrclib", True, False)]
    order = [{"name": "lrclib", "on": True}] + [
        {"name": n, "on": False} for n in ("binilyrics", "betterlyrics", "lyricsplus")]
    hosts.calls.clear()
    saved = await client.post("/v1/lyrics-sources", headers=auth_headers, json={"sources": order})
    assert [(s["name"], s["on"]) for s in (await saved.json())["sources"]][:2] == [("lrclib", True), ("binilyrics", False)]
    # The cached answer was for another choice.
    assert (await ask(client, auth_headers))["source"] == "lrclib"
    assert hosts.asked() == {"lrclib"}


async def test_every_source_off_is_no_lyrics_and_no_requests(client, auth_headers, signed_in, hosts):
    rows = [{"name": n, "on": False} for n in ("binilyrics", "betterlyrics", "lyricsplus", "lrclib")]
    await client.post("/v1/lyrics-sources", headers=auth_headers, json={"sources": rows})
    assert (await ask(client, auth_headers))["lines"] == []
    assert hosts.calls == []


@pytest.mark.parametrize("body", [
    None, [], {}, {"sources": "lrclib"}, {"sources": [{"name": "lrclib", "on": True}]},
    {"sources": [{"name": n, "on": 1} for n in ("binilyrics", "betterlyrics", "lyricsplus", "lrclib")]},
    {"sources": [{"name": "lrclib", "on": True}] * 4},
])
async def test_a_choice_must_name_every_source_once(client, auth_headers, signed_in, body):
    assert (await client.post("/v1/lyrics-sources", headers=auth_headers, json=body)).status == 400


async def test_the_choice_needs_pairing(client):
    assert (await client.get("/v1/lyrics-sources")).status == 401
    assert (await client.post("/v1/lyrics-sources", json={})).status == 401


def test_a_source_the_relay_gains_later_lands_behind_its_neighbour(tmp_path):
    from symspot_relay.store import JsonStore

    def source(name):
        s = wordlyrics.BetterLyrics("http://x", lambda: None)
        s.name = name
        return s

    choice = lyrics.LyricsChoice(JsonStore(tmp_path / "lyrics.json"))
    choice.save(["c", "a", "gone"], ["c"])
    assert [(s.name, on) for s, on in choice.ordered([source(n) for n in "abc"])] == [
        ("c", False), ("a", True), ("b", True)]


# --- review fixes -------------------------------------------------------------------------------
def test_translations_are_left_out_of_every_kind_of_line():
    plain = parse_ttml(ttml('<p begin="1s">Hello <span role="x-translation">Hola</span></p>'))
    timed = parse_ttml(ttml('<p begin="1s" end="2s"><span begin="1s" end="2s">Hi<span role="x-roman">hai</span></span></p>'))
    assert [line["x"] for line in plain + timed] == ["Hello", "Hi"]


def test_no_break_while_someone_is_still_singing():
    g = MIN_GAP_MS
    lines = [({"t": 0, "x": "a"}, 4 * g), ({"t": g, "x": "b"}, 2 * g), ({"t": 3 * g, "x": "c"}, 3 * g + 1),
             ({"t": 10 * g, "x": "d"}, None)]
    assert [line["t"] for line in with_breaks(lines) if "gap" in line] == [4 * g]
