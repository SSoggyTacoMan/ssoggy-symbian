"""Colours from covers (art.py, ported from BitChord): mesh backdrop and palette."""

from __future__ import annotations

import colorsys
import io
import re

from PIL import Image, ImageDraw
from symspot_relay import art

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
