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

im, d = canvas(24, 24)  # microphone, on the green circle when the message box is empty
d.rounded_rectangle([8.5 * S, 2 * S, 15.5 * S, 15 * S], radius=3.5 * S, fill=WHITE)
d.arc([5 * S, 6 * S, 19 * S, 18.5 * S], 0, 180, fill=WHITE, width=int(1.8 * S))
d.line([(12 * S, 18.5 * S), (12 * S, 22 * S)], fill=WHITE, width=int(1.8 * S))
d.line([(8.5 * S, 22 * S), (15.5 * S, 22 * S)], fill=WHITE, width=int(1.8 * S))
save(im, "mic.png", 24, 24)

im, d = canvas(24, 24)  # attach a photo: picture frame with a plus
L = (225, 232, 235, 255)
d.rounded_rectangle([2 * S, 5 * S, 19 * S, 19 * S], radius=2 * S, outline=L, width=int(1.6 * S))
d.polygon([(4 * S, 17 * S), (9 * S, 11 * S), (12 * S, 14 * S), (14.5 * S, 12 * S), (17 * S, 17 * S)], fill=L)
d.ellipse([16 * S, 1 * S, 24 * S - 1, 9 * S], fill=(37, 211, 102, 255))
d.line([(20 * S, 2.8 * S), (20 * S, 7.2 * S)], fill=WHITE, width=int(1.4 * S))
d.line([(17.8 * S, 5 * S), (22.2 * S, 5 * S)], fill=WHITE, width=int(1.4 * S))
save(im, "attach.png", 24, 24)

im, d = canvas(20, 20)  # cancel / close
d.line([(4 * S, 4 * S), (16 * S, 16 * S)], fill=L, width=int(2 * S))
d.line([(16 * S, 4 * S), (4 * S, 16 * S)], fill=L, width=int(2 * S))
save(im, "close.png", 20, 20)

im, d = canvas(24, 24)  # reply arrow, shown beside a bubble while it's swiped
d.polygon([(1.5 * S, 9 * S), (9.5 * S, 2.5 * S), (9.5 * S, 15.5 * S)], fill=WHITE)
d.arc([-2 * S, 6.5 * S, 24 * S, 32 * S], 270, 352, fill=WHITE, width=int(3.2 * S))
save(im, "reply.png", 24, 24)

# -- W5 message kinds ---------------------------------------------------------------------------
im, d = canvas(28, 28)  # document: page with a folded corner and lines
d.polygon([(6 * S, 2 * S), (17 * S, 2 * S), (23 * S, 8 * S), (23 * S, 26 * S), (6 * S, 26 * S)], outline=L, width=int(1.6 * S))
d.line([(17 * S, 2 * S), (17 * S, 8 * S), (23 * S, 8 * S)], fill=L, width=int(1.6 * S))
for y in (13, 17, 21):
    d.line([(9.5 * S, y * S), (19.5 * S, y * S)], fill=L, width=int(1.4 * S))
save(im, "doc.png", 28, 28)

im, d = canvas(28, 28)  # map pin
RED = (234, 67, 53, 255)
d.ellipse([7 * S, 2 * S, 21 * S, 16 * S], fill=RED)
d.polygon([(8 * S, 12 * S), (14 * S, 26 * S), (20 * S, 12 * S)], fill=RED)
d.ellipse([11.5 * S, 6.5 * S, 16.5 * S, 11.5 * S], fill=WHITE)
save(im, "pin.png", 28, 28)

im, d = canvas(28, 28)  # contact: head and shoulders in a circle
d.ellipse([1 * S, 1 * S, 27 * S, 27 * S], fill=(110, 125, 135, 255))
d.ellipse([9.5 * S, 6 * S, 18.5 * S, 15 * S], fill=WHITE)
d.chord([5 * S, 16 * S, 23 * S, 34 * S], 180, 360, fill=WHITE)
save(im, "contact.png", 28, 28)

im, d = canvas(20, 20)  # poll: three bars
for i, w in enumerate((14, 9, 11)):
    d.rounded_rectangle([3 * S, (3 + 5 * i) * S, (3 + w) * S, (6.5 + 5 * i) * S], radius=1.5 * S, fill=L)
save(im, "poll.png", 20, 20)

im, d = canvas(12, 12)  # disappearing messages timer: a clock with a gap
d.arc([1 * S, 1 * S, 11 * S, 11 * S], 300, 240, fill=GREY, width=int(1.3 * S))
d.line([(6 * S, 6 * S), (6 * S, 3.4 * S)], fill=GREY, width=int(1.2 * S))
d.line([(6 * S, 6 * S), (8 * S, 7 * S)], fill=GREY, width=int(1.2 * S))
save(im, "timer.png", 12, 12)

im, d = canvas(24, 24)  # view once: a dashed circle with a 1
for a in range(0, 360, 45):
    d.arc([2 * S, 2 * S, 22 * S, 22 * S], a, a + 30, fill=L, width=int(1.8 * S))
d.line([(10 * S, 8.5 * S), (12.5 * S, 7 * S), (12.5 * S, 17 * S)], fill=L, width=int(1.8 * S))
save(im, "viewonce.png", 24, 24)

im, d = canvas(20, 20)  # download: arrow into a tray
d.line([(10 * S, 2 * S), (10 * S, 12.5 * S)], fill=WHITE, width=int(2 * S))
d.polygon([(5 * S, 9 * S), (10 * S, 14.5 * S), (15 * S, 9 * S)], fill=WHITE)
d.line([(3 * S, 15 * S), (3 * S, 18 * S), (17 * S, 18 * S), (17 * S, 15 * S)], fill=WHITE, width=int(1.8 * S))
save(im, "download.png", 20, 20)

# -- W6 ----------------------------------------------------------------------------------------
import math
im, d = canvas(12, 12)  # starred: a five-pointed star in the meta row
pts = []
for k in range(10):
    r = (5.4 if k % 2 == 0 else 2.3) * S
    a = math.radians(-90 + 36 * k)
    pts.append((6 * S + r * math.cos(a), 6.4 * S + r * math.sin(a)))
d.polygon(pts, fill=GREY)
save(im, "star.png", 12, 12)

print("icons ->", OUT)
