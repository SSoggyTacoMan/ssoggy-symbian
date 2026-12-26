"""Draws the app's glyphs as PNGs in qml/images. Never edit those by hand; change this and run it again.

    apps/press/relay/.venv/bin/python apps/press/phone/tools/make_icons.py
"""

from __future__ import annotations

import math
from pathlib import Path

from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parent.parent / "qml" / "images"
SIZE, S = 28, 8         # drawn 8 times as large and scaled down, so edges are smooth
TEXT, DIM, ACCENT, STAR, RED = "#F2F3F4", "#A9B0B7", "#F58A3C", "#FFC83D", "#FF7A70"


class Glyph:
    def __init__(self):
        self.image = Image.new("RGBA", (SIZE * S, SIZE * S), (0, 0, 0, 0))
        self.draw = ImageDraw.Draw(self.image)

    def line(self, *points, fill=TEXT, width=2.2):
        xy = [(x * S, y * S) for x, y in points]
        self.draw.line(xy, fill=fill, width=int(width * S), joint="curve")
        r = width * S / 2
        for x, y in (xy[0], xy[-1]):
            self.draw.ellipse((x - r, y - r, x + r, y + r), fill=fill)

    def arc(self, box, start, end, fill=TEXT, width=2.2):
        self.draw.arc([v * S for v in box], start, end, fill=fill, width=int(width * S))

    def dot(self, x, y, r, fill=TEXT):
        self.draw.ellipse([(x - r) * S, (y - r) * S, (x + r) * S, (y + r) * S], fill=fill)

    def box(self, box, radius, fill=None, outline=None, width=2.2):
        self.draw.rounded_rectangle([v * S for v in box], radius * S, fill=fill, outline=outline, width=int(width * S))

    def polygon(self, points, fill):
        self.draw.polygon([(x * S, y * S) for x, y in points], fill=fill)

    def save(self, name):
        self.image.resize((SIZE, SIZE), Image.Resampling.LANCZOS).save(OUT / name, optimize=True)


def star_points(cx, cy, outer, inner):
    return [(cx + (outer if i % 2 == 0 else inner) * math.sin(i * math.pi / 5),
             cy - (outer if i % 2 == 0 else inner) * math.cos(i * math.pi / 5)) for i in range(10)]


def star(name, fill, solid):
    g = Glyph()
    if solid:
        g.polygon(star_points(14, 14.8, 12, 5), fill)
    else:
        points = star_points(14, 14.8, 11, 4.8)
        g.line(*points, points[0], fill=fill, width=1.9)
    g.save(name)


def tabs():
    for suffix, colour in (("", DIM), ("-on", ACCENT)):
        g = Glyph()             # a newspaper
        g.box((3, 5, 25, 23), 2, outline=colour)
        g.box((7, 9, 14, 15), 0.5, fill=colour)
        for y, x in ((10, 17), (14, 17), (19, 7)):
            g.line((x, y), (21, y), fill=colour, width=1.8)
        g.save(f"tab-today{suffix}.png")
        g = Glyph()             # the feed symbol
        g.dot(7, 21, 2.6, colour)
        g.arc((-7, 11, 17, 35), 270, 360, colour, 2.8)
        g.arc((-13, 5, 23, 41), 270, 360, colour, 2.8)
        g.save(f"tab-feeds{suffix}.png")
        star(f"tab-starred{suffix}.png", colour, suffix != "")
        g = Glyph()
        for y in (8, 14, 20):
            g.line((6, y), (22, y), fill=colour)
        g.save(f"tab-more{suffix}.png")


def letter_a(name, size, sign):
    g = Glyph()
    half, top, foot = size * 0.42, 23 - size, 23
    cx = 11
    g.line((cx - half, foot), (cx, top), (cx + half, foot))
    g.line((cx - half * 0.6, foot - size * 0.32), (cx + half * 0.6, foot - size * 0.32), width=1.9)
    g.line((20, 9), (26, 9), width=1.9)
    if sign == "+":
        g.line((23, 6), (23, 12), width=1.9)
    g.save(name)


def rest():
    g = Glyph()
    g.arc((5, 5, 23, 23), 300, 220)
    g.polygon([(16.5, 1.5), (24, 6.5), (16.5, 11)], TEXT)
    g.save("refresh.png")
    g = Glyph()                 # two ticks
    g.line((3, 15), (8, 20), (18, 8))
    g.line((14, 19), (15.5, 20.5), (25.5, 8.5))
    g.save("all-read.png")
    g = Glyph()
    g.line((14, 5), (14, 23))
    g.line((5, 14), (23, 14))
    g.save("add.png")
    g = Glyph()
    g.line((14, 4), (25, 23), (3, 23), (14, 4), fill=RED)
    g.line((14, 11), (14, 16), fill=RED)
    g.dot(14, 19.6, 1.3, RED)
    g.save("warning.png")


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    tabs()
    star("star.png", DIM, False)
    star("star-on.png", STAR, True)
    letter_a("text-smaller.png", 11, "-")
    letter_a("text-larger.png", 17, "+")
    rest()
