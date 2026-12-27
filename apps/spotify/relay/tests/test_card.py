"""Lyrics share cards (F3), Home's top picks (G3) and moving songs in a playlist (U3)."""

from __future__ import annotations

import dataclasses
import io

import pytest
from PIL import Image

from symspot_relay import art, card, webapi
from symspot_relay.app import create_public_app
from symspot_relay.card import CardShelf, NoFont, draw_card, font_for

from .conftest import png_bytes

TRACK7 = "0" * 21 + "7"
LINES = [{"t": 0, "gap": 1}, *({"t": 1000 * n, "x": f"Line {n}"} for n in range(1, 12))]


def striped() -> bytes:
    """Red on top, blue at the bottom."""
    img = Image.new("RGB", (300, 300), (200, 0, 0))
    img.paste((0, 0, 200), (0, 150, 300, 300))
    out = io.BytesIO()
    img.save(out, "PNG")
    return out.getvalue()


# --- the picture -----------------------------------------------------------------------------------
def test_a_card_is_nine_by_sixteen_with_the_cover_on_top():
    with Image.open(io.BytesIO(draw_card(png_bytes(), "https://i.scdn.co/image/a", "Song", "Band", ["Hello", "World"]))) as img:
        assert img.size == (1080, 1920) and img.format == "JPEG"
        r, g, b = img.getpixel((card.MARGIN + 130, card.MARGIN + 130))
        assert abs(r - 29) < 12 and abs(g - 185) < 12 and abs(b - 84) < 12


@pytest.mark.parametrize("lines", [["word " * 60] * 8, ["Donaudampfschifffahrtsgesellschaftskapitän" * 2], ["a"]])
def test_long_lines_stay_inside_the_card(lines, monkeypatch):
    drawn = []
    real = card.ImageDraw.ImageDraw.text
    monkeypatch.setattr(card.ImageDraw.ImageDraw, "text",
                        lambda self, xy, text, font=None, **kw: (drawn.append((xy, text, font)), real(self, xy, text, font=font, **kw))[1])
    draw_card(png_bytes(), "u", "A very long song title that goes on and on", "Band " * 20, lines)
    body = drawn[2:-1]
    assert body and all(y + font.size <= card.HEIGHT - 180 for (_, y), _, font in body)


def test_letters_no_font_has_are_refused_not_drawn_as_boxes(monkeypatch):
    monkeypatch.setattr(card, "FONT_FILES", ())
    assert font_for("Hello, it's me!") is None
    with pytest.raises(NoFont):
        font_for("夜に駆ける")


def test_music_notes_and_emoji_are_left_out_not_refused(monkeypatch):
    monkeypatch.setattr(card, "FONT_FILES", ())
    assert card._plain("♪ Oh  yeah 🎵 ♪") == "Oh yeah"
    draw_card(png_bytes(), "u", "Song", "Band", ["♪ Oh yeah ♪", "🎵"])


def test_cards_expire_and_are_few():
    now = [0.0]
    shelf = CardShelf(lambda: now[0])
    first = shelf.put(b"first")
    assert shelf.get(first) == b"first" and len(first) >= 20
    now[0] += card.KEEP_S
    assert shelf.get(first) is None and shelf.get("nope") is None
    kept = [shelf.put(b"%d" % n) for n in range(card.KEEP_CARDS + 1)]
    assert shelf.get(kept[0]) is None and shelf.get(kept[1]) == b"1"


# --- through the relay ------------------------------------------------------------------------------
@pytest.fixture
def lyrics_ready(services, signed_in):
    services.main.hub.state["track"] = {"id": TRACK7, "name": "Song 7", "artists": "Artist", "album": "Album",
                                        "ms": 200_000, "img": "https://i.scdn.co/image/a"}
    services.lyrics.cache.put(TRACK7, {"id": TRACK7, "source": "lrclib", "synced": True, "instrumental": False, "lines": LINES})


async def make(client, auth_headers, lines):
    return await client.post("/v1/lyrics-card", json={"id": TRACK7, "lines": lines}, headers=auth_headers)


async def test_another_phone_can_open_the_card_without_pairing(client, auth_headers, services, lyrics_ready, monkeypatch):
    seen = {}
    real = card.draw_card
    monkeypatch.setattr(card, "draw_card", lambda *a: (seen.update(lines=a[4], title=a[2]), real(*a))[1])
    resp = await make(client, auth_headers, [3, 2, 3, 0])
    body = await resp.json()
    assert resp.status == 200 and seen == {"lines": ["Line 2", "Line 3"], "title": "Song 7"}
    assert body["url"] == f"http://127.0.0.1:{services.config.port}/card/{body['id']}"
    shown = await client.get("/card/" + body["id"])
    assert shown.content_type == "image/jpeg" and (await shown.read())[:2] == b"\xff\xd8"
    assert (await client.get(f"/v1/lyrics-card/{body['id']}/qr")).status == 401
    qr = await client.get(f"/v1/lyrics-card/{body['id']}/qr", headers=auth_headers)
    assert qr.content_type == "image/png"
    assert (await client.get("/card/guess")).status == 404
    assert (await client.get("/v1/lyrics-card/guess/qr", headers=auth_headers)).status == 404


async def test_the_public_site_serves_cards(aiohttp_client, client, auth_headers, services, lyrics_ready):
    services.config = dataclasses.replace(services.config, public_url="https://symspot.example.com")
    body = await (await make(client, auth_headers, [1])).json()
    assert body["url"] == "https://symspot.example.com/card/" + body["id"]
    site = await aiohttp_client(create_public_app(services))
    assert (await site.get("/card/" + body["id"])).status == 200
    assert (await site.get("/card/guess")).status == 404


@pytest.mark.parametrize("lines", [None, [], "1", [1.5], [True], list(range(9)), [0], [500], [-1]])
async def test_bad_line_numbers(client, auth_headers, lyrics_ready, lines):
    assert (await make(client, auth_headers, lines)).status == 400


async def test_a_card_needs_a_real_song(client, auth_headers, lyrics_ready):
    for track in (None, "x", 7):
        assert (await client.post("/v1/lyrics-card", json={"id": track, "lines": [1]}, headers=auth_headers)).status == 400
    assert (await client.post("/v1/lyrics-card", data="x", headers=auth_headers)).status == 400
    assert (await client.post("/v1/lyrics-card", json={"id": TRACK7, "lines": [1]})).status == 401


async def test_no_font_is_said_plainly(client, auth_headers, services, lyrics_ready, monkeypatch):
    monkeypatch.setattr(card, "FONT_FILES", ())
    services.lyrics.cache.put(TRACK7, {"id": TRACK7, "source": "lrclib", "synced": False, "instrumental": False,
                                       "lines": [{"x": "Hello"}, {"x": "夜に駆ける"}]})
    resp = await make(client, auth_headers, [1])
    assert resp.status == 422 and (await resp.json())["error"] == "no_font"


# --- top picks ----------------------------------------------------------------------------------------
def test_a_pick_keeps_the_cover_and_blurs_into_its_foot():
    with Image.open(io.BytesIO(art.pick_jpeg(striped(), 200, 268))) as img:
        assert img.size == (200, 268)
        r, _, b = img.getpixel((100, 20))
        assert r > 180 and b < 30
        r, _, b = img.getpixel((100, 250))
        assert b > r and b < 130, "the cover's own bottom colour, darkened for white text"


def item(kind, n, img="https://i.scdn.co/image/a"):
    return {"kind": kind, "uri": f"spotify:{kind}:{n}", "name": f"{kind} {n}", "img": img}


def test_picks_are_one_of_each_kind_and_never_twice():
    sections = [
        {"id": "recent", "items": [item("album", 1)]},
        {"id": "artists", "items": [item("artist", 1), item("artist", 2)]},
        {"id": "albums", "items": [item("album", 1), item("album", 2, img=""), item("album", 3)]},
        {"id": "playlists", "items": []},
    ]
    picks = webapi._top_picks(sections)
    assert [(p["uri"], p["why"]) for p in picks] == [
        ("spotify:album:1", "Jump back in"), ("spotify:artist:1", "Your top artist"),
        ("spotify:album:3", "Saved lately"), ("spotify:artist:2", "You play them a lot")]
    assert webapi._top_picks(sections[:1]) == [], "one card is no shelf"
    assert webapi._top_picks([]) == []


async def test_pick_route(client, auth_headers):
    url = "/v1/pick?u=https://i.scdn.co/image/a&w=200&h=268"
    resp = await client.get(url, headers=auth_headers)
    assert resp.status == 200 and resp.content_type == "image/jpeg"
    assert (await client.get("/v1/pick?u=https://evil.example/a", headers=auth_headers)).status == 400
    assert (await client.get("/v1/pick?u=https://i.scdn.co/image/a&w=x", headers=auth_headers)).status == 400
    assert (await client.get(url)).status == 401


# --- moving songs ---------------------------------------------------------------------------------------
@pytest.mark.parametrize(("start", "to", "before"), [(5, 2, 2), (2, 5, 6), (0, 1, 2), (1, 0, 0)])
async def test_a_move_in_spotifys_terms(client, auth_headers, signed_in, spotify, start, to, before, monkeypatch):
    asked = []

    async def request(method, path, params=None, body=None, **kw):
        asked.append((method, path, body))

    monkeypatch.setattr(signed_in.api, "request", request)
    resp = await client.post("/v1/cmd", headers=auth_headers,
                             json={"op": "playlist_move", "playlist": "p" * 22, "from": start, "to": to})
    assert resp.status == 200
    assert asked == [("PUT", f"/playlists/{'p' * 22}/items",
                      {"range_start": start, "range_length": 1, "insert_before": before})]


async def test_moving_nowhere_asks_nothing(client, auth_headers, signed_in, monkeypatch):
    async def request(*_a, **_kw):
        raise AssertionError("no call expected")

    monkeypatch.setattr(signed_in.api, "request", request)
    ok = await client.post("/v1/cmd", headers=auth_headers, json={"op": "playlist_move", "playlist": "p" * 22, "from": 3, "to": 3})
    assert ok.status == 200
    bad = await client.post("/v1/cmd", headers=auth_headers, json={"op": "playlist_move", "playlist": "nope", "from": 0, "to": 1})
    assert bad.status == 400


async def test_rows_carry_their_place_even_past_a_hole(signed_in, monkeypatch):
    from .conftest import sp_track

    async def get(path, **params):
        if path.endswith("/items"):
            return {"total": 53, "items": [{"item": sp_track(1)}, {"item": None}, {"item": sp_track(2)}]}
        return {"id": "p" * 22, "name": "Mine", "owner": {"id": "me"}}

    monkeypatch.setattr(signed_in.api, "get", get)
    body = await signed_in.api.playlist("p" * 22, offset=50)
    assert [(r["name"], r["pos"]) for r in body["items"]] == [("Song 1", 50), ("Song 2", 52)]
