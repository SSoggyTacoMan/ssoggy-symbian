"""Colours from covers (art.py, ported from BitChord): mesh backdrop and palette."""

from __future__ import annotations

import colorsys
import io
import re

import pytest
from PIL import Image, ImageDraw

from symspot_relay import art
from symspot_relay.api import UpstreamError

COVER = "https://i.scdn.co/image/abc"


def jpeg(img: Image.Image) -> bytes:
    out = io.BytesIO()
    img.save(out, "PNG")
    return out.getvalue()


def solid(rgb) -> bytes:
    return jpeg(Image.new("RGB", (300, 300), rgb))


def black_with_red_stripe() -> bytes:
    img = Image.new("RGB", (300, 300), (0, 0, 0))
    ImageDraw.Draw(img).rectangle((0, 0, 299, 29), fill=(220, 20, 30))  # top tenth red
    return jpeg(img)


def lightness(hex_colour: str) -> float:
    r, g, b = (int(hex_colour[i:i + 2], 16) / 255 for i in (1, 3, 5))
    return colorsys.rgb_to_hls(r, g, b)[1]


def saturation(hex_colour: str) -> float:
    r, g, b = (int(hex_colour[i:i + 2], 16) / 255 for i in (1, 3, 5))
    return colorsys.rgb_to_hls(r, g, b)[2]


def hue(hex_colour: str) -> float:
    r, g, b = (int(hex_colour[i:i + 2], 16) / 255 for i in (1, 3, 5))
    return colorsys.rgb_to_hls(r, g, b)[0]


# --- mesh ---------------------------------------------------------------------
def test_mesh_keeps_proportions():
    """A sleeve that is nine-tenths black stays mostly black (not a red screen)."""
    tex = art.mesh_texture(black_with_red_stripe(), seed=1)
    pixels = [tex.getpixel((x, y)) for y in range(tex.height) for x in range(tex.width)]
    dark = sum(1 for p in pixels if max(p) < 40)
    assert dark / len(pixels) > 0.6


def test_mesh_is_flipped_so_the_bottom_edge_comes_first():
    """Row 0 is the cover's bottom edge: the red top of the cover ends up at the bottom."""
    tex = art.mesh_texture(black_with_red_stripe(), seed=1)
    top = tex.crop((0, 0, art.MESH_TEX, 4)).resize((1, 1), Image.Resampling.BOX).getpixel((0, 0))
    bottom = tex.crop((0, art.MESH_TEX - 4, art.MESH_TEX, art.MESH_TEX)).resize((1, 1), Image.Resampling.BOX).getpixel((0, 0))
    assert bottom[0] > top[0] + 40


def test_mesh_rotation_is_seeded():
    grid = [(i, i, i) for i in range(36)]
    a = art.rotated_below_seam(grid, 6, 6, 42)
    assert a == art.rotated_below_seam(grid, 6, 6, 42)
    assert a[:6] == grid[:6]  # the seam row is kept
    assert sorted(a[6:12]) == sorted(grid[6:12])  # rows keep their cells
    assert art.seed_of(COVER) == art.seed_of(COVER)


def test_lifted_floors_black_and_boosts_colour():
    assert art.lifted((0, 0, 0)) != (0, 0, 0)
    r, g, _b = art.lifted((150, 80, 80))
    assert r - g > 70


def test_mesh_jpeg_size_is_clamped():
    data = art.mesh_jpeg(solid((10, 120, 200)), 1, 99999, 2)
    with Image.open(io.BytesIO(data)) as img:
        assert img.size == (art.MAX_OUT, art.MIN_OUT)
        assert img.format == "JPEG"


# --- palette ------------------------------------------------------------------
def test_palette_is_valid_hex():
    pal = art.palette(black_with_red_stripe())
    assert set(pal) == {"bg", "wash", "elevated", "accent", "text", "textDim"}
    for value in pal.values():
        assert re.fullmatch(r"#[0-9a-f]{6}", value)


def test_grey_cover_stays_grey():
    pal = art.palette(solid((128, 128, 128)))
    for key in ("bg", "wash", "elevated", "textDim"):
        assert saturation(pal[key]) < 0.05, key


def test_red_cover_gets_a_red_accent_and_deep_background():
    pal = art.palette(black_with_red_stripe())
    assert hue(pal["accent"]) < 0.05 or hue(pal["accent"]) > 0.95
    assert 0.61 <= lightness(pal["accent"]) <= 0.79  # 8-bit rounding
    assert abs(lightness(pal["bg"]) - 0.13) < 0.01


def test_adapted_saturation():
    assert art.adapted_saturation(0.05, 0.5, 1.0) == 0.05
    assert art.adapted_saturation(0.3, 0.5, 1.0) == 0.5
    assert art.adapted_saturation(0.9, 0.2, 0.6) == 0.6


# --- endpoints ----------------------------------------------------------------
async def test_mesh_endpoint(client, auth_headers, services, fetch_calls):
    resp = await client.get(f"/v1/mesh?u={COVER}&w=90&h=160", headers=auth_headers)
    assert resp.status == 200
    assert resp.content_type == "image/jpeg"
    with Image.open(io.BytesIO(await resp.read())) as img:
        assert img.size == (90, 160)
    await client.get(f"/v1/mesh?u={COVER}&w=90&h=160", headers=auth_headers)
    assert len(fetch_calls) == 1


async def test_palette_endpoint(client, auth_headers):
    resp = await client.get(f"/v1/palette?u={COVER}", headers=auth_headers)
    assert resp.status == 200
    pal = await resp.json()
    assert pal["text"] == "#ffffff"
    # The fixture cover is Spotify green.
    assert 0.3 < hue(pal["accent"]) < 0.45


async def test_art_endpoints_need_pairing_and_spotify_urls(client, auth_headers):
    assert (await client.get(f"/v1/mesh?u={COVER}")).status == 401
    assert (await client.get(f"/v1/palette?u={COVER}")).status == 401
    assert (await client.get("/v1/mesh?u=https://evil.example/x.jpg", headers=auth_headers)).status == 400
    assert (await client.get("/v1/palette?u=http://i.scdn.co/x", headers=auth_headers)).status == 400
    assert (await client.get(f"/v1/mesh?u={COVER}&w=big", headers=auth_headers)).status == 400


def test_art_cache_keeps_recently_read_entries_and_refreshes_replacements():
    cache = art.Lru(size=2)
    cache.put("a", b"old a")
    cache.put("b", b"b")
    assert cache.get("a") == b"old a"
    cache.put("c", b"c")
    assert cache.get("b") is None

    cache.put("a", b"new a")
    cache.put("d", b"d")
    assert cache.get("c") is None
    assert cache.get("a") == b"new a"
    assert cache.get("d") == b"d"


async def test_mesh_sizes_have_separate_results_but_reuse_the_cover(client, auth_headers, fetch_calls):
    for width, height in [(72, 128), (128, 72), (72, 128)]:
        resp = await client.get(f"/v1/mesh?u={COVER}&w={width}&h={height}", headers=auth_headers)
        assert resp.status == 200
        with Image.open(io.BytesIO(await resp.read())) as img:
            assert img.size == (width, height)
    assert fetch_calls == [COVER]


@pytest.mark.parametrize("endpoint", ["mesh", "palette"])
@pytest.mark.parametrize("failure", ["fetch", "decode"])
async def test_art_failures_return_bad_gateway_and_allow_retry(
    client, auth_headers, services, monkeypatch, endpoint, failure
):
    async def broken_cover(url):
        if failure == "fetch":
            raise UpstreamError("cover unavailable")
        return b"not an image"

    with monkeypatch.context() as patch:
        patch.setattr(services, "fetch", broken_cover)
        resp = await client.get(f"/v1/{endpoint}?u={COVER}", headers=auth_headers)
        assert resp.status == 502

    resp = await client.get(f"/v1/{endpoint}?u={COVER}", headers=auth_headers)
    assert resp.status == 200


# --- header (DetailScreen.kt's full-bleed sleeve, FadeCurve.kt) -------------------
def test_smoother_step_is_flat_at_both_ends():
    assert art.smoother_step(0) == 0
    assert art.smoother_step(1) == 1
    assert art.smoother_step(0.5) == 0.5
    assert art.smoother_step(-3) == 0 and art.smoother_step(7) == 1
    # Flat ends: barely moves over the first and last 5 %.
    assert art.smoother_step(0.05) < 0.002
    assert art.smoother_step(0.95) > 0.998


def test_header_keeps_the_top_and_ends_in_the_page_colour():
    data = art.header_jpeg(solid((200, 30, 30)), 120, 120, "#102030")
    with Image.open(io.BytesIO(data)) as img:
        assert img.size == (120, 120)
        top = img.getpixel((60, 5))
        foot = img.getpixel((60, 119))
    assert top[0] > 180 and top[1] < 60  # still the red cover
    assert all(abs(a - b) <= 3 for a, b in zip(foot, (0x10, 0x20, 0x30), strict=True))


def test_header_crops_to_its_shape():
    # Left half black, right half white: a tall header keeps the middle.
    img = Image.new("RGB", (100, 100), (0, 0, 0))
    ImageDraw.Draw(img).rectangle((50, 0, 99, 99), fill=(255, 255, 255))
    data = art.header_jpeg(jpeg(img), 50, 100, "#000000", fade=0)
    with Image.open(io.BytesIO(data)) as out:
        assert out.size == (50, 100)
        assert max(out.getpixel((2, 50))) < 40      # left edge from the black half
        assert min(out.getpixel((47, 50))) > 215    # right edge from the white half


def test_header_size_is_clamped():
    data = art.header_jpeg(solid((10, 120, 200)), 99999, 1, "#000000")
    with Image.open(io.BytesIO(data)) as img:
        assert img.size == (art.MAX_OUT, art.MIN_OUT)


async def test_header_endpoint_matches_the_palette(client, auth_headers, fetch_calls):
    pal = await (await client.get(f"/v1/palette?u={COVER}", headers=auth_headers)).json()
    resp = await client.get(f"/v1/header?u={COVER}&w=90&h=99", headers=auth_headers)
    assert resp.status == 200 and resp.content_type == "image/jpeg"
    with Image.open(io.BytesIO(await resp.read())) as img:
        assert img.size == (90, 99)
        foot = img.getpixel((45, 98))
    bg = art.hex_rgb(pal["bg"])
    assert all(abs(a - b) <= 3 for a, b in zip(foot, bg, strict=True))
    calls = len(fetch_calls)
    await client.get(f"/v1/header?u={COVER}&w=90&h=99", headers=auth_headers)
    assert len(fetch_calls) == calls  # cached


async def test_header_endpoint_dissolves_into_a_given_colour(client, auth_headers):
    dark = await (await client.get(f"/v1/header?u={COVER}&w=90&h=99", headers=auth_headers)).read()
    resp = await client.get(f"/v1/header?u={COVER}&w=90&h=99&bg=F1F1F1", headers=auth_headers)
    assert resp.status == 200
    light = await resp.read()
    assert light != dark  # its own cache entry, not the tinted one
    with Image.open(io.BytesIO(light)) as img:
        assert all(abs(c - 0xF1) <= 3 for c in img.getpixel((45, 98)))


async def test_header_endpoint_checks_its_input(client, auth_headers):
    assert (await client.get(f"/v1/header?u={COVER}&bg=red", headers=auth_headers)).status == 400
    assert (await client.get(f"/v1/header?u={COVER}")).status == 401
    assert (await client.get("/v1/header?u=https://evil.example/x.jpg", headers=auth_headers)).status == 400
    assert (await client.get(f"/v1/header?u={COVER}&w=wide", headers=auth_headers)).status == 400
