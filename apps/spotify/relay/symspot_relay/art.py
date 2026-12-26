"""Colours taken from a cover, worked out once on the relay so the N8 only
has to draw a small image or a few hex colours.

Ported from BitChord (GPL-3.0, https://github.com/kushagrasinghx/BitChord):
`ArtworkMeshBackdrop.kt` (`meshOf`, `rotatedBelowSeam`, `resampled`, `lifted`)
and `ArtworkPalette.kt` (`seedOf`, the dark `toPalette`,
`adaptedArtworkSaturation`), and the full-bleed header of `DetailScreen.kt`
with its `FadeCurve.kt` dissolve. See NOTICE.md.
"""

from __future__ import annotations

import colorsys
import hashlib
import io
import math
import random
from collections import OrderedDict

from PIL import Image, ImageFilter

RGB = tuple[int, int, int]

# --- mesh backdrop ------------------------------------------------------------------
# How many cells across the mesh is. Coarse deliberately: enough that a
# cover's layout survives (where the bright part was, how much of the frame it
# took) and few enough that nothing recognisable does.
MESH_GRID = 6
# The cover is read at this size: a multiple of MESH_GRID, so every cell is
# an equal number of source pixels.
MESH_PX = 120
# How far the grid is interpolated before the phone stretches it. Bilinear
# straight off 6x6 is smooth but not soft: the eye finds the crease at every
# cell boundary. Resampled with a curve that flattens at each control point,
# the creases are too small to see once magnified.
MESH_TEX = 32
# Three box passes of radius 1: a Gaussian of about 1.4 texels.
MESH_BLUR_RADIUS = 1
MESH_BLUR_PASSES = 3
# Averaging greys a block of pixels (the mean of a red stripe and the black
# around it is a dull maroon); this puts back roughly what it took. Lightness
# is only floored off pure black. Neither touches the proportions: a sleeve
# that is mostly black stays mostly black.
MESH_VIBRANCE = 1.12
MESH_FLOOR = 0.045
MIN_OUT, MAX_OUT = 8, 720


def _open_rgb(data: bytes, size: int) -> Image.Image:
    with Image.open(io.BytesIO(data)) as img:
        img = img.convert("RGB")
        return img.resize((size, size), Image.Resampling.BILINEAR) if img.size != (size, size) else img.copy()


def seed_of(url: str) -> int:
    """Stable across runs (Python's own hash() is salted per process)."""
    return int.from_bytes(hashlib.sha256(url.encode()).digest()[:8], "big")


def lifted(rgb: RGB) -> RGB:
    h, light, s = colorsys.rgb_to_hls(*(c / 255 for c in rgb))
    s = min(1.0, s * MESH_VIBRANCE)
    light = max(light, MESH_FLOOR)
    return tuple(round(c * 255) for c in colorsys.hls_to_rgb(h, light, s))  # type: ignore[return-value]


def rotated_below_seam(grid: list[RGB], cols: int, rows: int, seed: int) -> list[RGB]:
    """Every row but row 0 (the seam, kept literal) rotated sideways by the
    same random amount, and mirrored left-to-right half the time.

    The flip alone reads as a mirror on a cover with real layout: a face or a
    logo reappears upside down in the same columns. A cyclic shift keeps every
    cell's neighbours (so the gradients between them survive) but moves where
    on screen they sit. Seeded, so the same cover lands the same way each time.
    """
    if rows <= 1:
        return grid
    rnd = random.Random(seed)
    mirror = rnd.random() < 0.5
    shift = rnd.randrange(cols)
    out = list(grid)
    for row in range(1, rows):
        base = row * cols
        for x in range(cols):
            src = cols - 1 - x if mirror else x
            out[base + x] = grid[base + (src + shift) % cols]
    return out


def _smoothstep(t: float) -> float:
    t = min(1.0, max(0.0, t))
    return t * t * (3 - 2 * t)


def _lerp(a: RGB, b: RGB, t: float) -> RGB:
    return tuple(round(x + (y - x) * t) for x, y in zip(a, b, strict=True))  # type: ignore[return-value]


def resampled(grid: list[RGB], cols: int, rows: int, size: int) -> list[RGB]:
    """Smoothly resample a cols x rows grid of control points to size x size."""
    out: list[RGB] = []
    for ty in range(size):
        fy = (ty + 0.5) / size * rows - 0.5
        y0 = min(rows - 1, max(0, math.floor(fy)))
        y1 = min(y0 + 1, rows - 1)
        wy = _smoothstep(fy - y0)
        for tx in range(size):
            fx = (tx + 0.5) / size * cols - 0.5
            x0 = min(cols - 1, max(0, math.floor(fx)))
            x1 = min(x0 + 1, cols - 1)
            wx = _smoothstep(fx - x0)
            top = _lerp(grid[y0 * cols + x0], grid[y0 * cols + x1], wx)
            bottom = _lerp(grid[y1 * cols + x0], grid[y1 * cols + x1], wx)
            out.append(_lerp(top, bottom, wy))
    return out


def mesh_texture(cover: bytes, seed: int) -> Image.Image:
    """The cover averaged into a MESH_GRID square of means, flipped top to
    bottom (row 0 is the sleeve's own bottom edge), rows below the seam
    rotated, lifted, resampled to MESH_TEX and blurred."""
    img = _open_rgb(cover, MESH_PX)
    # A BOX resize to the grid is exactly the mean of each cell.
    cells = img.transpose(Image.Transpose.FLIP_TOP_BOTTOM).resize(
        (MESH_GRID, MESH_GRID), Image.Resampling.BOX
    )
    grid = [lifted(cells.getpixel((x, y))) for y in range(MESH_GRID) for x in range(MESH_GRID)]
    grid = rotated_below_seam(grid, MESH_GRID, MESH_GRID, seed)
    tex = Image.new("RGB", (MESH_TEX, MESH_TEX))
    tex.putdata(resampled(grid, MESH_GRID, MESH_GRID, MESH_TEX))
    for _ in range(MESH_BLUR_PASSES):
        tex = tex.filter(ImageFilter.BoxBlur(MESH_BLUR_RADIUS))
    return tex


def mesh_jpeg(cover: bytes, seed: int, width: int, height: int) -> bytes:
    """The mesh at the size the phone shows it. Stretched here rather than on
    the phone: smooth-scaling a whole screen on every repaint is costly on an
    N8. A baseline JPEG, because a smooth gradient compresses badly as PNG."""
    width = max(MIN_OUT, min(MAX_OUT, width))
    height = max(MIN_OUT, min(MAX_OUT, height))
    out = io.BytesIO()
    big = mesh_texture(cover, seed).resize((width, height), Image.Resampling.BICUBIC)
    big.save(out, "JPEG", quality=92, optimize=True, progressive=False)
    return out.getvalue()


# --- palette ------------------------------------------------------------------
PALETTE_PX = 128
SWATCH_COUNT = 24
# How much of the cover's height the edge colour is read from.
EDGE_BAND = 0.18
# Below this, boosting saturation makes quantisation noise visible as a tint.
CHROMATIC_SATURATION_THRESHOLD = 0.12


def _hls(rgb: RGB) -> tuple[float, float, float]:
    return colorsys.rgb_to_hls(*(c / 255 for c in rgb))


def adapted_saturation(source: float, minimum: float, maximum: float) -> float:
    """Keeps neutral artwork neutral instead of inventing a hue for it: grey is
    hue zero in HSL, and raising it to a floor manufactures red."""
    s = min(1.0, max(0.0, source))
    return s if s < CHROMATIC_SATURATION_THRESHOLD else min(maximum, max(minimum, s))


def with_hsl(rgb: RGB, saturation=lambda s: s, lightness=lambda v: v) -> str:
    h, light, s = _hls(rgb)
    s = min(1.0, max(0.0, saturation(s)))
    light = min(1.0, max(0.0, lightness(light)))
    r, g, b = (round(c * 255) for c in colorsys.hls_to_rgb(h, light, s))
    return f"#{r:02x}{g:02x}{b:02x}"


def swatches(img: Image.Image) -> list[tuple[int, RGB]]:
    """(population, colour) for each of up to SWATCH_COUNT quantised colours."""
    q = img.quantize(colors=SWATCH_COUNT, method=Image.Quantize.MEDIANCUT)
    pal = q.getpalette() or []
    out = []
    for count, index in q.getcolors(SWATCH_COUNT) or []:
        out.append((count, (pal[index * 3], pal[index * 3 + 1], pal[index * 3 + 2])))
    return out


def _is_extreme(rgb: RGB) -> bool:
    # Android Palette's default filter: near-black and near-white are no accent.
    light = _hls(rgb)[1]
    return light <= 0.05 or light >= 0.95


def palette(cover: bytes) -> dict[str, str]:
    img = _open_rgb(cover, PALETTE_PX)
    every = swatches(img)
    if not every:
        every = [(1, (18, 18, 18))]
    dominant = max(every, key=lambda sw: sw[0])[1]
    # The accent has to earn its place twice over: a colour nobody sees enough
    # of reads as arbitrary, and a grey one isn't an accent at all. Scoring on
    # saturation against the *square root* of population is what stops a
    # sleeve that is four-fifths black sky from accenting in black.
    candidates = [sw for sw in every if not _is_extreme(sw[1])] or every
    vibrant = max(candidates, key=lambda sw: _hls(sw[1])[2] * math.sqrt(sw[0]))[1]
    # The flat mean of the bottom band: what a blur wide enough to lose the
    # picture leaves at that edge.
    band = max(1, round(img.height * EDGE_BAND))
    edge = img.crop((0, img.height - band, img.width, img.height)).resize((1, 1), Image.Resampling.BOX)
    edge_rgb: RGB = edge.getpixel((0, 0))  # type: ignore[assignment]
    return {
        # Deep enough that white text clears contrast on any sleeve, not so
        # deep the hue is gone.
        "bg": with_hsl(dominant, lambda s: adapted_saturation(s, 0.20, 0.62), lambda _l: 0.13),
        "wash": with_hsl(edge_rgb, lambda s: adapted_saturation(s, 0.18, 0.58),
                         lambda v: min(0.24, max(0.14, v))),
        "elevated": with_hsl(dominant, lambda s: adapted_saturation(s, 0.20, 0.62), lambda _l: 0.22),
        "accent": with_hsl(vibrant, lambda s: adapted_saturation(s, 0.55, 1.0),
                           lambda v: min(0.78, max(0.62, v))),
        "text": "#ffffff",
        # A pale tint of the page's own hue rather than a translucent white.
        "textDim": with_hsl(dominant, lambda s: adapted_saturation(s, 0.22, 0.50), lambda _l: 0.80),
    }


class Lru:
    """A small in-memory cache: meshes and palettes are tiny and cheap to redo."""

    def __init__(self, size: int = 128) -> None:
        self.size = size
        self.items: OrderedDict[str, object] = OrderedDict()

    def get(self, key: str):
        if key in self.items:
            self.items.move_to_end(key)
            return self.items[key]
        return None

    def put(self, key: str, value) -> None:
        self.items[key] = value
        self.items.move_to_end(key)
        while len(self.items) > self.size:
            self.items.popitem(last=False)


# --- Home's "Top picks" cards ----------------------------------------------------------
# From BitChord's TopPicksShelf.kt: a tall card, the cover on top and its own colours,
# blurred, behind the words at the foot. The phone draws one flat image and two lines.
PICK_DARKEN = 0.45


def pick_jpeg(cover: bytes, width: int, height: int) -> bytes:
    """The cover at full width; under it, the cover's bottom mirrored, blurred and darkened."""
    width = max(MIN_OUT, min(MAX_OUT, width))
    height = max(width, min(MAX_OUT, height))
    top = _open_rgb(cover, width)
    img = Image.new("RGB", (width, height))
    img.paste(top, (0, 0))
    img.paste(top.transpose(Image.Transpose.FLIP_TOP_BOTTOM), (0, width))
    soft = img.filter(ImageFilter.GaussianBlur(max(1, width / 12)))
    soft = Image.blend(soft, Image.new("RGB", soft.size), PICK_DARKEN)
    # Sharp down to three quarters of the cover, all blur from its bottom edge on.
    start, span = width * 0.75, max(1.0, width * 0.25)
    column = Image.new("L", (1, height))
    for y in range(height):
        column.putpixel((0, y), round(255 * smoother_step((y - start) / span)))
    out = io.BytesIO()
    Image.composite(soft, img, column.resize((width, height))).save(out, "JPEG", quality=88, optimize=True, progressive=False)
    return out.getvalue()


# --- header: the cover dissolving into the page --------------------------------
# A release or artist page opens on the picture at the page's full width,
# its foot dissolving into the page's own colour (BitChord's full-bleed
# sleeve in DetailScreen.kt). Done here once, so the N8 draws one flat image
# and no gradient over it.
#
# How much of the header's height the dissolve takes: BitChord's
# FULL_BLEED_FADE_FRACTION.
HEADER_FADE = 0.42
# The cover is read at this size; big enough for a 360-px-wide N8 page at
# any height up to MAX_OUT.
HEADER_PX = 640


def smoother_step(t: float) -> float:
    """6t^5 - 15t^4 + 10t^3 (BitChord's FadeCurve.kt): flat at both ends, so a
    fade along it has no visible line where it starts or where it finishes."""
    x = min(1.0, max(0.0, t))
    return x * x * x * (x * (x * 6 - 15) + 10)


def hex_rgb(value: str) -> RGB:
    value = value.lstrip("#")
    return (int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16))


def header_jpeg(cover: bytes, width: int, height: int, bg: str, fade: float = HEADER_FADE) -> bytes:
    """The cover cropped to width x height (centred), its bottom `fade` of the
    height running into `bg` (the palette's page colour) along smoother_step.
    The last row is exactly `bg`, so the page below continues it seamlessly."""
    width = max(MIN_OUT, min(MAX_OUT, width))
    height = max(MIN_OUT, min(MAX_OUT, height))
    fade = max(0.0, min(1.0, fade))
    with Image.open(io.BytesIO(cover)) as src:
        img = src.convert("RGB")
    # Crop the (square) cover to the header's shape, keeping the middle.
    sw, sh = img.size
    if width * sh > height * sw:   # wider than the cover: lose top and bottom
        keep = round(sw * height / width)
        top = (sh - keep) // 2
        img = img.crop((0, top, sw, top + keep))
    else:                           # taller: lose the sides
        keep = round(sh * width / height)
        left = (sw - keep) // 2
        img = img.crop((left, 0, left + keep, sh))
    img = img.resize((width, height), Image.Resampling.LANCZOS)

    start = height * (1 - fade)
    span = max(1.0, height - 1 - start)
    column = Image.new("L", (1, height), 0)
    for y in range(height):
        if y >= start:
            column.putpixel((0, y), round(255 * smoother_step((y - start) / span)))
    mask = column.resize((width, height), Image.Resampling.NEAREST)
    out_img = Image.composite(Image.new("RGB", (width, height), hex_rgb(bg)), img, mask)
    out = io.BytesIO()
    # No chroma subsampling: the flat foot must come out as the page colour,
    # not a level or two off it.
    out_img.save(out, "JPEG", quality=90, optimize=True, progressive=False, subsampling=0)
    return out.getvalue()
