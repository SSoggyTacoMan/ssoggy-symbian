"""Draws the small UI glyphs as PNGs (Nokia Pure has no check marks). Run: python tools/make_icons.py"""
from pathlib import Path
from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parent.parent / "client" / "app" / "images"
S = 4  # supersampling factor


def canvas(w, h):
    im = Image.new("RGBA", (w * S, h * S), (0, 0, 0, 0))
    return im, ImageDraw.Draw(im)


def save(im, name, w, h):
    im.resize((w, h), Image.LANCZOS).save(OUT / name)


def check(d, x, y, color, width):
    d.line([(x + 1 * S, y + 6 * S), (x + 4.5 * S, y + 9.5 * S), (x + 11 * S, y + 2 * S)], fill=color, width=width, joint="curve")


def ticks(name, color, double):
    w, h = (18, 12) if double else (13, 12)
    im, d = canvas(w, h)
    if double:
        check(d, 0, 0, color, int(1.7 * S))
        check(d, 6 * S, 0, color, int(1.7 * S))
    else:
        check(d, 1 * S, 0, color, int(1.8 * S))
    save(im, name, w, h)


OUT.mkdir(parents=True, exist_ok=True)
GREY, BLUE, WHITE = (200, 210, 215, 255), (83, 189, 235, 255), (255, 255, 255, 255)
ticks("tick_sent.png", GREY, False)
ticks("tick_delivered.png", GREY, True)
ticks("tick_read.png", BLUE, True)

im, d = canvas(12, 12)  # pending clock
d.ellipse([1 * S, 1 * S, 11 * S, 11 * S], outline=GREY, width=int(1.4 * S))
d.line([(6 * S, 3.2 * S), (6 * S, 6 * S), (8.4 * S, 7.4 * S)], fill=GREY, width=int(1.3 * S))
save(im, "tick_pending.png", 12, 12)

im, d = canvas(12, 12)  # failed
d.ellipse([0, 0, 12 * S - 1, 12 * S - 1], fill=(230, 70, 70, 255))
d.line([(6 * S, 2.5 * S), (6 * S, 7 * S)], fill=WHITE, width=int(1.6 * S))
d.ellipse([5.1 * S, 8.4 * S, 6.9 * S, 10.2 * S], fill=WHITE)
save(im, "tick_failed.png", 12, 12)

im, d = canvas(28, 28)  # send arrow (paper plane), drawn on a green circle in QML
d.polygon([(4 * S, 4 * S), (25 * S, 14 * S), (4 * S, 24 * S), (7 * S, 14 * S)], fill=WHITE)
d.polygon([(7 * S, 14 * S), (15 * S, 14 * S), (4 * S, 24 * S)], fill=(225, 240, 230, 255))
save(im, "send.png", 28, 28)

im, d = canvas(20, 20)
d.polygon([(5 * S, 3 * S), (17 * S, 10 * S), (5 * S, 17 * S)], fill=WHITE)
save(im, "play.png", 20, 20)

im, d = canvas(20, 20)
d.rectangle([4 * S, 3 * S, 8 * S, 17 * S], fill=WHITE)
d.rectangle([12 * S, 3 * S, 16 * S, 17 * S], fill=WHITE)
save(im, "pause.png", 20, 20)

im, d = canvas(16, 16)  # muted speaker
g = (150, 160, 165, 255)
d.polygon([(2 * S, 6 * S), (5 * S, 6 * S), (9 * S, 2.5 * S), (9 * S, 13.5 * S), (5 * S, 10 * S), (2 * S, 10 * S)], fill=g)
d.line([(11 * S, 5.5 * S), (15 * S, 10.5 * S)], fill=g, width=int(1.5 * S))
d.line([(15 * S, 5.5 * S), (11 * S, 10.5 * S)], fill=g, width=int(1.5 * S))
save(im, "muted.png", 16, 16)

im, d = canvas(24, 24)  # image placeholder
d.rounded_rectangle([2 * S, 4 * S, 22 * S, 20 * S], radius=2 * S, outline=g, width=int(1.5 * S))
d.polygon([(4 * S, 18 * S), (10 * S, 11 * S), (14 * S, 15 * S), (17 * S, 12 * S), (20 * S, 18 * S)], fill=g)
d.ellipse([15 * S, 6.5 * S, 18.5 * S, 10 * S], fill=g)
save(im, "photo.png", 24, 24)
print("icons ->", OUT)
