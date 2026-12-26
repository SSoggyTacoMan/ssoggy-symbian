"""Draw the few icons Belle's toolbar set lacks (shuffle, repeat, heart, ...).

Run from the repo root (Pillow comes with the relay's dependencies):

    cd relay && uv run --python 3.13 python ../phone/tools/make_icons.py

Writes PNGs into phone/qml/images/. Shapes are drawn 8x larger and scaled
down, which gives clean anti-aliased edges at phone size.
"""

from __future__ import annotations

import math
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw

OUT = Path(__file__).resolve().parent.parent / "qml" / "images"
SS = 8  # supersampling factor

WHITE = (255, 255, 255)
GREEN = (29, 185, 84)
GREY = (179, 179, 179)
BLACK = (0, 0, 0)


def canvas(size: int) -> tuple[Image.Image, ImageDraw.ImageDraw, float]:
    mask = Image.new("L", (size * SS, size * SS), 0)
    return mask, ImageDraw.Draw(mask), size * SS / 100.0  # draw in 0..100 units


def finish(mask: Image.Image, size: int, color, name: str) -> None:
    small = mask.resize((size, size), Image.LANCZOS)
    img = Image.new("RGBA", (size, size), color + (0,))
    img.putalpha(small)
    solid = Image.new("RGBA", (size, size), color + (255,))
    solid.putalpha(small)
    solid.save(OUT / f"{name}.png", optimize=True)


def P(u: float, *pts: float) -> list[tuple[float, float]]:
    return [(pts[i] * u, pts[i + 1] * u) for i in range(0, len(pts), 2)]


def line(d: ImageDraw.ImageDraw, u: float, pts: list[float], width: float) -> None:
    xy = P(u, *pts)
    d.line(xy, fill=255, width=int(width * u), joint="curve")
    r = width * u / 2
    for x, y in (xy[0], xy[-1]):
        d.ellipse((x - r, y - r, x + r, y + r), fill=255)


def arrow_head(d, u, tip, angle_deg, size=16) -> None:
    a = math.radians(angle_deg)
    tx, ty = tip
    back = (tx - size * math.cos(a), ty - size * math.sin(a))
    left = (back[0] + size * 0.6 * math.sin(a), back[1] - size * 0.6 * math.cos(a))
    right = (back[0] - size * 0.6 * math.sin(a), back[1] + size * 0.6 * math.cos(a))
    d.polygon(P(u, tx, ty, *left, *right), fill=255)


# --- shapes ----------------------------------------------------------------
def play(d, u, inset=0):
    d.polygon(P(u, 30 + inset, 20 + inset, 30 + inset, 80 - inset, 82 - inset, 50), fill=255)


def pause(d, u):
    d.rounded_rectangle(P(u, 26, 20, 42, 80), radius=4 * u, fill=255)
    d.rounded_rectangle(P(u, 58, 20, 74, 80), radius=4 * u, fill=255)


def next_(d, u):
    d.polygon(P(u, 22, 20, 22, 80, 66, 50), fill=255)
    d.rounded_rectangle(P(u, 68, 20, 80, 80), radius=3 * u, fill=255)


def shuffle(d, u):
    line(d, u, [12, 72, 30, 72, 62, 28, 76, 28], 8)
    line(d, u, [12, 28, 30, 28, 40, 42], 8)
    line(d, u, [52, 58, 62, 72, 76, 72], 8)
    arrow_head(d, u, (92, 28), 0, 20)
    arrow_head(d, u, (92, 72), 0, 20)


def repeat(d, u, one=False):
    d.rounded_rectangle(P(u, 12, 26, 88, 76), radius=16 * u, outline=255, width=int(8 * u))
    # gaps for the arrow heads
    d.rectangle(P(u, 56, 18, 74, 34), fill=0)
    d.rectangle(P(u, 26, 68, 44, 84), fill=0)
    arrow_head(d, u, (72, 30), 0, 20)
    arrow_head(d, u, (28, 72), 180, 20)
    if one:
        d.rectangle(P(u, 46, 38, 54, 64), fill=255)
        d.polygon(P(u, 46, 38, 54, 38, 54, 46, 38, 48), fill=255)


def heart_shape(d, u, shrink=0.0, fill=255):
    s = shrink
    r = 22 - s
    d.ellipse(P(u, 30 - r, 36 - r, 30 + r, 36 + r), fill=fill)
    d.ellipse(P(u, 70 - r, 36 - r, 70 + r, 36 + r), fill=fill)
    d.polygon(P(u, 10 + s * 1.05, 44 - s * 0.2, 90 - s * 1.05, 44 - s * 0.2, 50, 86 - s * 1.5), fill=fill)


def heart(d, u, filled):
    heart_shape(d, u)
    if not filled:
        heart_shape(d, u, shrink=8, fill=0)


def devices(d, u):
    d.rounded_rectangle(P(u, 26, 8, 74, 92), radius=8 * u, outline=255, width=int(7 * u))
    d.ellipse(P(u, 36, 44, 64, 72), outline=255, width=int(7 * u))
    d.ellipse(P(u, 45, 20, 55, 30), fill=255)


def queue(d, u):
    for y in (24, 46):
        line(d, u, [10, y, 70, y], 8)
    line(d, u, [10, 68, 46, 68], 8)
    d.polygon(P(u, 60, 56, 60, 88, 90, 72), fill=255)


def note(d, u):
    d.ellipse(P(u, 22, 62, 50, 86), fill=255)
    d.rectangle(P(u, 42, 16, 50, 74), fill=255)
    d.polygon(P(u, 42, 16, 78, 8, 78, 22, 50, 30), fill=255)


def lyrics(d, u):
    """A speech bubble with two lines of text in it."""
    d.rounded_rectangle(P(u, 8, 12, 92, 72), radius=14 * u, outline=255, width=int(7 * u))
    d.polygon(P(u, 22, 66, 22, 92, 46, 68), fill=255)
    line(d, u, [26, 34, 74, 34], 7)
    line(d, u, [26, 50, 58, 50], 7)


def plus(d, u):
    line(d, u, [50, 16, 50, 84], 9)
    line(d, u, [16, 50, 84, 50], 9)


def check(d, u):
    line(d, u, [16, 52, 40, 76, 84, 26], 9)


def clock(d, u):
    """A clock face with its hands at ten past: recent searches."""
    d.ellipse(P(u, 8, 8, 92, 92), outline=255, width=int(8 * u))
    line(d, u, [50, 26, 50, 52, 68, 62], 8)


def bars(d, u):
    """Three rising bars on a baseline: Replay (your listening, counted)."""
    for x0, top in ((12, 56), (40, 32), (68, 10)):
        d.rounded_rectangle(P(u, x0, top, x0 + 20, 82), radius=int(4 * u), fill=255)
    line(d, u, [8, 92, 92, 92], 6)


def mic(d, u):
    """A microphone on a stand: Podcasts."""
    d.rounded_rectangle(P(u, 34, 6, 66, 60), radius=int(16 * u), fill=255)
    d.arc(P(u, 20, 26, 80, 76), start=0, end=180, fill=255, width=int(7 * u))
    line(d, u, [50, 76, 50, 92], 7)
    line(d, u, [32, 93, 68, 93], 7)


def speaker(d, u, waves=0):
    d.polygon(P(u, 8, 38, 26, 38, 50, 16, 50, 84, 26, 62, 8, 62), fill=255)
    for i in range(waves):
        r = 18 + 16 * i
        d.arc(P(u, 50 - r, 50 - r, 50 + r, 50 + r), start=-50, end=50, fill=255, width=int(7 * u))


def circled(size: int, inner, name: str) -> None:
    """A white disc with a black glyph cut out (the big Now Playing button)."""
    mask, d, u = canvas(size)
    d.ellipse(P(u, 1, 1, 99, 99), fill=255)
    glyph, gd, _ = canvas(size)
    inner(gd, u)
    # shrink the glyph to ~45% around the centre
    small = glyph.resize((int(size * SS * 0.62),) * 2, Image.LANCZOS)
    hole = Image.new("L", mask.size, 0)
    off = (mask.size[0] - small.size[0]) // 2
    hole.paste(small, (off + (int(size * SS * 0.02) if inner is play else 0), off))
    mask = ImageChops.subtract(mask, hole)
    finish(mask, size, WHITE, name)


def icon(size, draw, name, colors) -> None:
    for suffix, color in colors.items():
        mask, d, u = canvas(size)
        draw(d, u)
        finish(mask, size, color, name + suffix)


def grip(d, u):
    """Three lines: hold here to move this row."""
    for y in (28, 50, 72):
        line(d, u, [16, y, 84, y], 8)


def cover_empty(size: int = 128) -> None:
    """What a cover looks like before it arrives, or when there is none: a soft diagonal
    gradient with a note (BitChord's CoverPlaceholder.kt). One flat picture for the N8."""
    base, tint = (40, 40, 40), (179, 179, 179)
    lit = tuple(round(b + (t - b) * 0.16) for b, t in zip(base, tint))
    ramp = Image.linear_gradient("L").resize((size, size))
    diagonal = Image.blend(ramp, ramp.transpose(Image.ROTATE_90), 0.5)
    img = Image.composite(Image.new("RGB", (size, size), base), Image.new("RGB", (size, size), lit), diagonal)
    mask, d, u = canvas(size)
    note(d, u)
    glyph = mask.resize((round(size * 0.42),) * 2, Image.LANCZOS).point(lambda v: round(v * 0.6))
    img.paste(tint, ((size - glyph.width) // 2,) * 2, glyph)
    img.save(OUT / "cover_empty.png", optimize=True)


def welcome_mesh(width: int = 360, height: int = 640) -> None:
    """The colour mesh behind the welcome and pairing screens, which show before there is
    a relay to ask for one: the relay's own mesh (art.py), of a picture made up here."""
    import io
    import sys

    sys.path.insert(0, str(OUT.parents[2] / "relay"))
    from symspot_relay import art

    picture = Image.new("RGB", (120, 120), (12, 26, 20))
    d = ImageDraw.Draw(picture)
    d.rectangle((0, 70, 120, 120), fill=(18, 92, 50))
    d.ellipse((50, 40, 120, 110), fill=(24, 60, 92))
    d.ellipse((-20, 80, 50, 140), fill=(29, 140, 70))
    png = io.BytesIO()
    picture.save(png, "PNG")
    (OUT / "welcome_mesh.jpg").write_bytes(art.mesh_jpeg(png.getvalue(), 7, width, height))


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    plain = {"": WHITE}
    toggles = {"": GREY, "_on": GREEN}
    icon(32, play, "play", plain)
    icon(32, pause, "pause", plain)
    icon(40, next_, "next", plain)
    icon(40, lambda d, u: next_(d, u), "prev_src", plain)
    # prev is next mirrored
    Image.open(OUT / "prev_src.png").transpose(Image.FLIP_LEFT_RIGHT).save(OUT / "prev.png", optimize=True)
    (OUT / "prev_src.png").unlink()
    icon(32, shuffle, "shuffle", toggles)
    icon(32, repeat, "repeat", toggles)
    icon(32, lambda d, u: repeat(d, u, one=True), "repeat_one", {"": GREEN})
    icon(32, lambda d, u: heart(d, u, False), "heart", {"": GREY})
    icon(32, lambda d, u: heart(d, u, True), "heart_on", {"": GREEN})
    icon(32, devices, "devices", toggles)
    icon(32, queue, "queue", {"": GREY})
    icon(32, lyrics, "lyrics", toggles)
    icon(24, clock, "recent", {"": GREY})
    icon(24, bars, "replay", {"": GREY})
    icon(24, mic, "podcast", {"": GREY})
    # The white Play pill on album, playlist and artist pages, and its
    # round Save button (BitChord's DetailScreen action row).
    icon(24, play, "play_dark", {"": BLACK})
    icon(24, pause, "pause_dark", {"": BLACK})
    icon(24, plus, "add", {"": WHITE})
    icon(24, check, "added", {"": GREEN})
    icon(48, note, "note", {"": (110, 110, 110)})
    icon(24, speaker, "volume_low", {"": GREY})
    icon(24, lambda d, u: speaker(d, u, 2), "volume_high", {"": GREY})
    icon(24, grip, "grip", {"": GREY})
    cover_empty()
    welcome_mesh()
    circled(72, play, "big_play")
    circled(72, pause, "big_pause")
    print("icons written to", OUT)


if __name__ == "__main__":
    main()
