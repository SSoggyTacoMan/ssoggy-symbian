"""S7: word-timed TTML lyrics (E1), duet sides and background vocals (E3).

The fixture words are made up for these tests."""

from __future__ import annotations

import dataclasses
import json

import pytest
from aiohttp import web

from symspot_relay import ttml
from symspot_relay.config import Config

TRACK7 = f"{7:022d}"

DUET = """<?xml version="1.0" encoding="UTF-8"?>
<tt xmlns="http://www.w3.org/ns/ttml" xmlns:ttm="http://www.w3.org/ns/ttml#metadata"
    xmlns:itunes="http://music.apple.com/lyric-ttml-internal" xml:lang="en">
 <head><metadata>
  <ttm:agent type="person" xml:id="v1"/>
  <ttm:agent type="person" xml:id="v2"/>
 </metadata></head>
 <body>
  <div>
   <p begin="5.900" end="8.000" ttm:agent="v1"><span begin="6.000" end="6.400">Ra</span><span begin="6.400" end="6.900">dio</span> <span begin="7.000" end="7.500">waves,</span> <span begin="7.500" end="8.000">hum</span><span ttm:role="x-bg" begin="7.600" end="9.000"><span begin="7.600" end="8.200">(hum</span> <span begin="8.200" end="9.000">along)</span></span><span ttm:role="x-translation">Radiowellen</span></p>
   <p begin="9.000" end="10.500" ttm:agent="v2"><span begin="9.000" end="9.700">Ovi</span> <span begin="9.700" end="10.500">calling</span></p>
   <p begin="20.000" end="21.000" ttm:agent="v1"><span begin="20.000" end="21.000">Again</span></p>
  </div>
 </body>
</tt>"""


def test_syllables_join_into_words_with_their_times():
    lines = ttml.parse(DUET)
    sung = [line for line in lines if "x" in line]
    first = sung[0]
    assert first["x"] == "Radio waves, hum"
    assert first["w"] == [[6000, 6900, "Radio"], [7000, 7500, "waves,"], [7500, 8000, "hum"]]
    # The paragraph's own stamp leads in a hair before the first syllable.
    assert first["t"] == 5900


def test_background_vocal_and_translation():
    first = ttml.parse(DUET)[1]
    assert first["bg"] == "(hum along)"
    assert "Radiowellen" not in first["x"]


def test_duet_sides_and_gaps():
    lines = ttml.parse(DUET)
    assert lines[0] == {"t": 0, "gap": 1}  # 5.9 s intro
    sung = [line for line in lines if "x" in line]
    assert [line.get("side", "start") for line in sung] == ["start", "end", "start"]
    # 10.5 s to 20 s with no singing is a break.
    assert {"t": 10500, "gap": 1} in lines


def test_line_synced_ttml_without_spans():
    doc = '<tt xmlns="http://www.w3.org/ns/ttml"><body><div><p begin="00:01.5" end="00:03">Plain  line</p></div></body></tt>'
    assert ttml.parse(doc) == [{"t": 1500, "x": "Plain line"}]


@pytest.mark.parametrize(("raw", "ms"), [("27.395", 27395), ("1:05.20", 65200), ("1:02:03.4", 3723400),
                                         ("12.5s", 12500), ("250ms", 250), ("", None), ("x", None)])
def test_clock_values(raw, ms):
    assert ttml.time_ms(raw) == ms


def test_documents_with_a_dtd_are_refused():
    bomb = ('<?xml version="1.0"?><!DOCTYPE tt [<!ENTITY a "aaaaaaaaaa"><!ENTITY b "&a;&a;&a;&a;&a;">]>'
            '<tt><body><p begin="1" end="2"><span begin="1" end="2">&b;</span></p></body></tt>')
    assert ttml.parse(bomb) == []
    xxe = '<!DOCTYPE tt [<!ENTITY x SYSTEM "file:///etc/passwd">]><tt><body><p begin="1">&x;</p></body></tt>'
    assert ttml.parse(xxe) == []


def test_broken_or_huge_documents_give_nothing():
    assert ttml.parse("<tt><p begin=") == []
    assert ttml.parse("<tt>" + "x" * (ttml.MAX_BYTES + 1) + "</tt>") == []


@pytest.mark.parametrize("wrap", [
    lambda d: d,
    lambda d: json.dumps({"ttml": d}),
    lambda d: json.dumps({"data": json.dumps({"lyrics": d})}),
    lambda d: json.dumps({"ttml": d.replace("<", "&lt;").replace(">", "&gt;")}),
])
def test_unwrap_envelopes(wrap):
    assert ttml.looks_like_ttml(ttml.unwrap(wrap(DUET)))


def test_unwrap_error_envelope():
    assert ttml.unwrap(json.dumps({"error": "not found", "ttml": "<tt/>"})) is None


def test_duet_flips_when_nearly_all_right():
    sides = ttml.line_sides(["v2000"] * 9 + ["v1000"], {})
    assert sides.count("start") >= 9


def test_group_line_keeps_whose_turn_it_is():
    assert ttml.line_sides(["v1", "v1000", "v2", "v1"], {"v1000": "group"}) == ["start", "start", "end", "start"]


def test_word_lyrics_are_off_by_default():
    assert Config().word_lyrics is False


def test_without_words():
    body = {"lines": [{"t": 1, "x": "a", "w": [[1, 2, "a"]], "side": "end"}, {"t": 0, "gap": 1}]}
    assert ttml.without_words(body)["lines"] == [{"t": 1, "x": "a", "side": "end"}, {"t": 0, "gap": 1}]


# --- through the relay -------------------------------------------------------------------
@dataclasses.dataclass
class FakeMirror:
    answer: str = ""
    calls: list = dataclasses.field(default_factory=list)

    def app(self) -> web.Application:
        app = web.Application()
        app.router.add_get("/getLyrics", self.handle)
        return app

    async def handle(self, request: web.Request) -> web.Response:
        self.calls.append(dict(request.query))
        if not self.answer:
            return web.json_response({"error": "not found"}, status=404)
        return web.json_response({"ttml": self.answer})


@pytest.fixture
async def mirror(aiohttp_server):
    fake = FakeMirror()
    server = await aiohttp_server(fake.app())
    fake.base = str(server.make_url(""))
    return fake


@pytest.fixture
def config(config, mirror):
    return dataclasses.replace(config, word_lyrics=True, word_lyrics_base=mirror.base,
                               lrclib_base="http://127.0.0.1:9/api")


async def test_word_timed_lyrics_through_the_relay(client, auth_headers, signed_in, mirror):
    mirror.answer = DUET
    body = await (await client.get(f"/v1/lyrics/{TRACK7}", headers=auth_headers)).json()
    assert body["source"] == "betterlyrics" and body["synced"] is True
    assert all("w" not in line for line in body["lines"])  # not asked for
    sung = [line for line in body["lines"] if "x" in line]
    assert sung[1]["side"] == "end" and sung[0]["bg"] == "(hum along)"
    assert mirror.calls[0] == {"s": "Song 7", "a": "Artist", "d": "200", "al": "Album"}
    words = await (await client.get(f"/v1/lyrics/{TRACK7}?words=1", headers=auth_headers)).json()
    assert next(line for line in words["lines"] if "x" in line)["w"][0] == [6000, 6900, "Radio"]
