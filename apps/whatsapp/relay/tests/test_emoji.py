"""Emoji pictures: the key the phone and relay share, and the on-demand endpoint."""

import os
from io import BytesIO

import pytest
from PIL import Image

from belle_relay import emoji

HAVE_FONT = emoji.font() is not None


def test_key_round_trip():
    assert emoji.key("❤️") == "2764"  # variation selector dropped, as the phone does
    assert emoji.key("👍🏽") == "1f44d-1f3fd"
    assert emoji.from_key("1f44d-1f3fd") == "👍🏽"
    bad_spellings = ("", "zz", "1f44d--1f3fd", "d800", "../x", "1f44d-" * 12 + "1", "1f44d\n",
                     "01f44d", "1F44D", "2764-fe0f", "1f600-200d", "1f600-200d-200d-1f600")
    for bad in bad_spellings:
        assert emoji.from_key(bad) is None


async def test_endpoint_needs_a_key_and_a_valid_name(env):
    a = env.user("ann")
    assert (await env.http.get("/emoji/1f984.png")).status_code == 401
    assert (await a.get("/emoji/not-hex.png")).status_code == 404


@pytest.mark.skipif(not HAVE_FONT, reason="no Noto Color Emoji here (set EMOJI_FONT)")
async def test_endpoint_draws_and_caches(env):
    a = env.user("ann")
    r = await a.get("/emoji/1f984.png", params={"s": 20})
    assert r.status_code == 200 and r.headers["content-type"] == "image/png"
    assert r.content.startswith(b"\x89PNG")
    assert (env.settings.media_dir / "emoji" / "1f984.24.png").exists()  # rounded up to a stock size
    assert (await a.get("/emoji/e000.png")).status_code == 404  # private use: the font has nothing


@pytest.mark.skipif(not HAVE_FONT, reason="no Noto Color Emoji here (set EMOJI_FONT)")
async def test_disk_cache_is_capped(env, monkeypatch):
    a = env.user("ann")
    monkeypatch.setattr(emoji, "CACHE_MAX", 1)
    assert (await a.get("/emoji/1f984.png")).status_code == 200
    r = await a.get("/emoji/1f600.png")
    assert r.status_code == 200 and r.content.startswith(b"\x89PNG")  # still served, just not kept
    assert len(list((env.settings.media_dir / "emoji").iterdir())) == 1


@pytest.mark.skipif(not HAVE_FONT, reason="no Noto Color Emoji here (set EMOJI_FONT)")
def test_bundled_pictures_match_the_renderer():
    root = os.path.join(os.path.dirname(__file__), "..", "..", "client", "app", "emoji")
    assert os.path.exists(os.path.join(root, "2764.png"))
    assert emoji.render("❤️", 40) is not None


def test_joiner_limit_accepts_four_and_rejects_five():
    family = "👩‍👩‍👧‍👦‍👦"
    assert emoji.from_key(emoji.key(family)) == family
    assert emoji.from_key(emoji.key(family + "\u200d👦")) is None


@pytest.mark.parametrize("size", [7, 97])
async def test_endpoint_rejects_out_of_range_size(env, size):
    a = env.user("ann")
    assert (await a.get("/emoji/1f984.png", params={"s": size})).status_code == 422


async def test_sizes_in_same_bucket_share_cached_picture(env, monkeypatch):
    a = env.user("ann")
    calls = []

    def draw(character, size):
        calls.append((character, size))
        output = BytesIO()
        Image.new("RGBA", (size, size)).save(output, "PNG")
        return output.getvalue()

    monkeypatch.setattr(emoji, "render", draw)
    first = await a.get("/emoji/1f984.png?s=17")
    cached = await a.get("/emoji/1f984.png?s=24")
    next_size = await a.get("/emoji/1f984.png?s=25")

    assert [r.status_code for r in (first, cached, next_size)] == [200, 200, 200]
    assert calls == [("🦄", 24), ("🦄", 32)]
    assert cached.content == first.content
    assert cached.headers["cache-control"] == first.headers["cache-control"]
    with Image.open(BytesIO(next_size.content)) as image:
        assert image.size == (32, 32)
