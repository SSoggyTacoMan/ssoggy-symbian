"""Draws Symbslack's UI glyphs as PNGs (Nokia Sans has no icon font). Never hand-edit the output.

    relay/.venv/bin/python phone/tools/make_icons.py

Every glyph is drawn at 4x and downsampled, so strokes stay smooth on the N8's 360x640 screen.
Tab icons come in two states: `-on` (white, the open tab) and plain (grey).
"""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parent.parent / "qml" / "images"
S = 4

WHITE = (255, 255, 255, 255)
GREY = (139, 141, 144, 255)        # theme.js textTertiary-ish, readable on black
DIM = (154, 156, 158, 255)         # list glyphs (# / lock), theme.js textSecondary
GREEN = (0, 122, 90, 255)
BLUE = (29, 155, 209, 255)
INK = (29, 28, 29, 255)            # theme.js light text, for the light theme's glyphs


def canvas(w, h=None):
    h = h or w
    im = Image.new("RGBA", (w * S, h * S), (0, 0, 0, 0))
    return im, ImageDraw.Draw(im)


def save(im, name, w, h=None):
    h = h or w
    im.resize((w, h), Image.LANCZOS).save(OUT / name)


def p(*xy):
    """Scale grid points to the supersampled canvas."""
    return [(x * S, y * S) for x, y in zip(xy[0::2], xy[1::2])]


def line(d, pts, color, w):
    d.line(pts, fill=color, width=int(w * S), joint="curve")
    r = w * S / 2
    for x, y in (pts[0], pts[-1]):          # round caps
        d.ellipse([x - r, y - r, x + r, y + r], fill=color)


# ------------------------------------------------------------------ tab bar (40 px)

def tab_home(c):
    im, d = canvas(40)
    line(d, p(8, 19, 20, 9, 32, 19), c, 2.6)
    line(d, p(11, 17, 11, 31, 29, 31, 29, 17), c, 2.6)
    d.rounded_rectangle([17 * S, 23 * S, 23 * S, 31 * S], radius=1 * S, fill=c)
    return im


def tab_dms(c):
    im, d = canvas(40)
    # back bubble
    d.rounded_rectangle([14 * S, 8 * S, 34 * S, 23 * S], radius=6 * S, outline=c, width=int(2.4 * S))
    # front bubble, filled black under the outline so the back one tucks behind it
    d.rounded_rectangle([6 * S, 15 * S, 26 * S, 30 * S], radius=6 * S, fill=(0, 0, 0, 0), outline=c, width=int(2.4 * S))
    d.polygon(p(10, 29, 9, 35, 16, 29), fill=c)
    return im


def tab_activity(c):
    im, d = canvas(40)
    # bell
    d.pieslice([10 * S, 8 * S, 30 * S, 28 * S], 180, 360, fill=c)
    d.rectangle([10 * S, 18 * S, 30 * S, 27 * S], fill=c)
    d.polygon(p(10, 26, 6, 30, 34, 30, 30, 26), fill=c)
    d.ellipse([16.5 * S, 30 * S, 23.5 * S, 35 * S], fill=c)
    d.ellipse([18 * S, 5 * S, 22 * S, 9 * S], fill=c)
    # hollow it out so it reads as an outline glyph at 40 px
    d.pieslice([13 * S, 11 * S, 27 * S, 25 * S], 180, 360, fill=(0, 0, 0, 0))
    d.rectangle([13 * S, 18 * S, 27 * S, 26 * S], fill=(0, 0, 0, 0))
    return im


def tab_you(c):
    im, d = canvas(40)
    d.ellipse([13 * S, 6 * S, 27 * S, 20 * S], outline=c, width=int(2.6 * S))
    d.arc([6 * S, 22 * S, 34 * S, 46 * S], 180, 360, fill=c, width=int(2.6 * S))
    line(d, p(7.4, 33.5, 32.6, 33.5), c, 2.6)
    return im


def tab_search(c):
    im, d = canvas(40)
    d.ellipse([7 * S, 7 * S, 27 * S, 27 * S], outline=c, width=int(2.8 * S))
    line(d, p(25, 25, 33, 33), c, 3.2)
    return im


# ------------------------------------------------------------------ small glyphs

def hash_glyph(c, n=22):
    im, d = canvas(n)
    k = n / 22
    w = 2.2 * k
    line(d, p(9 * k, 4 * k, 7 * k, 18 * k), c, w)
    line(d, p(15 * k, 4 * k, 13 * k, 18 * k), c, w)
    line(d, p(4 * k, 8.5 * k, 18 * k, 8.5 * k), c, w)
    line(d, p(3.5 * k, 13.5 * k, 17.5 * k, 13.5 * k), c, w)
    return im


def lock_glyph(c, n=22):
    im, d = canvas(n)
    k = n / 22
    d.rounded_rectangle([4.5 * k * S, 10 * k * S, 17.5 * k * S, 19 * k * S], radius=2 * k * S, fill=c)
    d.arc([7 * k * S, 3.5 * k * S, 15 * k * S, 14 * k * S], 180, 360, fill=c, width=int(2.2 * k * S))
    line(d, p(7 * k + 1.1 * k, 9 * k, 7 * k + 1.1 * k, 11 * k), c, 2.2 * k)
    line(d, p(15 * k - 1.1 * k, 9 * k, 15 * k - 1.1 * k, 11 * k), c, 2.2 * k)
    return im


def thread_glyph(c, n=22):
    im, d = canvas(n)
    k = n / 22
    d.rounded_rectangle([3 * k * S, 4 * k * S, 19 * k * S, 15 * k * S], radius=4 * k * S, outline=c, width=int(2 * k * S))
    d.polygon(p(6 * k, 14 * k, 5 * k, 19.5 * k, 11 * k, 14 * k), fill=c)
    line(d, p(7 * k, 8.4 * k, 15 * k, 8.4 * k), c, 1.6 * k)
    line(d, p(7 * k, 11.2 * k, 12.5 * k, 11.2 * k), c, 1.6 * k)
    return im


def reply_glyph(c, n=22):
    """Quick reply: an arrow pointing left whose tail bends down (the usual reply mark)."""
    im, d = canvas(n)
    k = n / 22
    d.polygon(p(2 * k, 8 * k, 9 * k, 2.5 * k, 9 * k, 13.5 * k), fill=c)
    line(d, p(8 * k, 8 * k, 12 * k, 8 * k), c, 2.4 * k)
    d.arc([5 * k * S, 6.8 * k * S, 19.4 * k * S, 21 * k * S], start=270, end=360, fill=c, width=int(2.4 * k * S))
    line(d, p(18.2 * k, 14 * k, 18.2 * k, 19.5 * k), c, 2.4 * k)
    return im


def chevron(c, n, down):
    im, d = canvas(n)
    k = n / 16
    if down:
        line(d, p(4 * k, 6 * k, 8 * k, 10 * k, 12 * k, 6 * k), c, 2 * k)
    else:
        line(d, p(6 * k, 4 * k, 10 * k, 8 * k, 6 * k, 12 * k), c, 2 * k)
    return im


def plus(c, n=28, w=2.6):
    im, d = canvas(n)
    m = n / 2
    line(d, p(m, n * 0.22, m, n * 0.78), c, w)
    line(d, p(n * 0.22, m, n * 0.78, m), c, w)
    return im


def send(c, n=26):
    im, d = canvas(n)
    k = n / 26
    d.polygon(p(4 * k, 4.5 * k, 23 * k, 13 * k, 4 * k, 21.5 * k, 7 * k, 13 * k), fill=c)
    return im


def smile_plus(c, n=20):
    """'Add reaction': a smiley with a small plus, as Slack's chip."""
    im, d = canvas(n)
    k = n / 20
    d.ellipse([1.5 * k * S, 3 * k * S, 15.5 * k * S, 17 * k * S], outline=c, width=int(1.7 * k * S))
    d.ellipse([5.4 * k * S, 7.6 * k * S, 7.2 * k * S, 9.4 * k * S], fill=c)
    d.ellipse([9.8 * k * S, 7.6 * k * S, 11.6 * k * S, 9.4 * k * S], fill=c)
    d.arc([5 * k * S, 7.5 * k * S, 12 * k * S, 14 * k * S], 30, 150, fill=c, width=int(1.6 * k * S))
    line(d, p(16.5 * k, 1.5 * k, 16.5 * k, 6.5 * k), c, 1.6 * k)
    line(d, p(14 * k, 4 * k, 19 * k, 4 * k), c, 1.6 * k)
    return im


def at_glyph(c, n=22):
    im, d = canvas(n)
    k = n / 22
    d.ellipse([7.5 * k * S, 7.5 * k * S, 14.5 * k * S, 14.5 * k * S], outline=c, width=int(2 * k * S))
    d.arc([2.5 * k * S, 2.5 * k * S, 19.5 * k * S, 19.5 * k * S], 40, 360, fill=c, width=int(2 * k * S))
    line(d, p(14.5 * k, 8 * k, 14.5 * k, 13.2 * k, 16 * k, 15 * k, 18 * k, 14.5 * k), c, 2 * k)
    return im


def moon(c, n=22):
    im, d = canvas(n)
    k = n / 22
    d.ellipse([3 * k * S, 3 * k * S, 19 * k * S, 19 * k * S], fill=c)
    d.ellipse([8 * k * S, 0.5 * k * S, 22 * k * S, 14.5 * k * S], fill=(0, 0, 0, 0))
    return im


def check(c, n=22, w=2.4):
    im, d = canvas(n)
    k = n / 22
    line(d, p(4.5 * k, 11.5 * k, 9 * k, 16 * k, 17.5 * k, 6 * k), c, w * k)
    return im


def close(c, n=20):
    im, d = canvas(n)
    k = n / 20
    line(d, p(5 * k, 5 * k, 15 * k, 15 * k), c, 2 * k)
    line(d, p(15 * k, 5 * k, 5 * k, 15 * k), c, 2 * k)
    return im


def clock(c, n=14):
    im, d = canvas(n)
    k = n / 14
    d.ellipse([1 * k * S, 1 * k * S, 13 * k * S, 13 * k * S], outline=c, width=int(1.4 * k * S))
    line(d, p(7 * k, 3.6 * k, 7 * k, 7 * k, 9.4 * k, 8.4 * k), c, 1.3 * k)
    return im


def failed(n=14):
    im, d = canvas(n)
    k = n / 14
    d.ellipse([0, 0, n * S - 1, n * S - 1], fill=(224, 30, 90, 255))
    line(d, p(7 * k, 3.3 * k, 7 * k, 8 * k), WHITE, 1.7 * k)
    d.ellipse([6 * k * S, 9.4 * k * S, 8 * k * S, 11.4 * k * S], fill=WHITE)
    return im


def ring(color, n=18, inner=True, cut=(0, 0, 0, 255)):
    """Presence: green dot (active) or hollow ring (away), on a disc of the page colour (`cut`)
    so it 'cuts' the avatar."""
    im, d = canvas(n)
    d.ellipse([0, 0, n * S - 1, n * S - 1], fill=cut)
    pad = 3 * S
    if inner:
        d.ellipse([pad, pad, n * S - 1 - pad, n * S - 1 - pad], fill=color)
    else:
        d.ellipse([pad, pad, n * S - 1 - pad, n * S - 1 - pad], outline=color, width=int(2 * S))
    return im


def corner_mask(rgb, n=64):
    """A square of a background colour with a transparent disc: laid over a relay avatar
    (round, corners baked black) it hides the black corners on tinted rows."""
    im, d = canvas(n)
    d.rectangle([0, 0, n * S - 1, n * S - 1], fill=rgb + (255,))
    d.ellipse([0, 0, n * S - 1, n * S - 1], fill=(0, 0, 0, 0))
    return im


# ------------------------------------------------------------------ sheet actions (22 px)
# The message long-press sheet gives every action a glyph, as Slack's own does.

def copy_glyph(c, n=22):
    """Copy: two overlapping pages."""
    im, d = canvas(n)
    k = n / 22
    d.rounded_rectangle([7.5 * k * S, 7.5 * k * S, 18.5 * k * S, 19.5 * k * S], radius=2.2 * k * S, outline=c, width=int(1.9 * k * S))
    line(d, p(4 * k, 14 * k, 4 * k, 5.5 * k, 5.5 * k, 3.5 * k, 13 * k, 3.5 * k), c, 1.9 * k)
    return im


def link_glyph(c, n=22):
    """Link: two chain links on a diagonal."""
    im, d = canvas(n)
    k = n / 22
    w = int(2 * k * S)

    def link_at(cx, cy):
        # a rounded slot along the 45 degree diagonal: two arcs joined by straight sides
        r = 3.6 * k
        dx = 2.5 * k
        a = (cx - dx, cy + dx)
        b = (cx + dx, cy - dx)
        d.arc([(a[0] - r) * S, (a[1] - r) * S, (a[0] + r) * S, (a[1] + r) * S], 45, 225, fill=c, width=w)
        d.arc([(b[0] - r) * S, (b[1] - r) * S, (b[0] + r) * S, (b[1] + r) * S], 225, 405, fill=c, width=w)
        o = r * 0.7071
        line(d, p(a[0] + o, a[1] + o, b[0] + o, b[1] + o), c, 2 * k)
        line(d, p(a[0] - o, a[1] - o, b[0] - o, b[1] - o), c, 2 * k)

    link_at(8.2 * k, 13.8 * k)
    link_at(13.8 * k, 8.2 * k)
    # clear the middle where the links cross, then redraw a short bar so they read as joined
    return im


def pencil_glyph(c, n=22):
    """Edit: a pencil on a diagonal."""
    im, d = canvas(n)
    k = n / 22
    d.polygon(p(14.5 * k, 3.5 * k, 18.5 * k, 7.5 * k, 8 * k, 18 * k, 4 * k, 14 * k), outline=c, width=int(1.9 * k * S))
    d.polygon(p(4 * k, 14 * k, 8 * k, 18 * k, 3 * k, 19 * k), fill=c)
    line(d, p(12.3 * k, 5.7 * k, 16.3 * k, 9.7 * k), c, 1.6 * k)
    return im


def trash_glyph(c, n=22):
    """Delete: a bin with a lid."""
    im, d = canvas(n)
    k = n / 22
    line(d, p(3.5 * k, 6 * k, 18.5 * k, 6 * k), c, 2 * k)
    line(d, p(8.5 * k, 5.5 * k, 8.5 * k, 3.2 * k, 13.5 * k, 3.2 * k, 13.5 * k, 5.5 * k), c, 1.8 * k)
    line(d, p(5.5 * k, 7 * k, 6.5 * k, 18.5 * k, 15.5 * k, 18.5 * k, 16.5 * k, 7 * k), c, 2 * k)
    line(d, p(9.3 * k, 10 * k, 9.5 * k, 15.5 * k), c, 1.5 * k)
    line(d, p(12.7 * k, 10 * k, 12.5 * k, 15.5 * k), c, 1.5 * k)
    return im


def unread_glyph(c, n=22):
    """Mark unread: a speech bubble with a filled dot at its corner."""
    im, d = canvas(n)
    k = n / 22
    d.rounded_rectangle([3 * k * S, 5 * k * S, 17 * k * S, 16 * k * S], radius=4 * k * S, outline=c, width=int(1.9 * k * S))
    d.polygon(p(6 * k, 15 * k, 5 * k, 20 * k, 10.5 * k, 15 * k), fill=c)
    d.ellipse([13.5 * k * S, 1.5 * k * S, 20.5 * k * S, 8.5 * k * S], fill=(0, 0, 0, 0))
    d.ellipse([14.5 * k * S, 2.5 * k * S, 19.5 * k * S, 7.5 * k * S], fill=(224, 30, 90, 255))
    return im


def retry_glyph(c, n=22):
    """Retry: a circular arrow."""
    im, d = canvas(n)
    k = n / 22
    d.arc([3.5 * k * S, 3.5 * k * S, 18.5 * k * S, 18.5 * k * S], 300, 210 + 360 - 360, fill=c, width=int(2 * k * S))
    d.polygon(p(15.5 * k, 2 * k, 19.5 * k, 7.5 * k, 13 * k, 8.5 * k), fill=c)
    return im


def link_open_glyph(c, n=22):
    """Open link: a box with an arrow leaving its corner."""
    im, d = canvas(n)
    k = n / 22
    line(d, p(10 * k, 4 * k, 5 * k, 4 * k, 4 * k, 5 * k, 4 * k, 17 * k, 5 * k, 18 * k, 17 * k, 18 * k, 18 * k, 17 * k, 18 * k, 12 * k), c, 1.9 * k)
    line(d, p(10 * k, 12 * k, 18 * k, 4 * k), c, 1.9 * k)
    line(d, p(13 * k, 4 * k, 18 * k, 4 * k, 18 * k, 9 * k), c, 1.9 * k)
    return im



def bell_glyph(c, n=22, slash=False):
    """Mute / unmute: an outline bell, struck through when muted."""
    im, d = canvas(n)
    k = n / 22
    w = 1.9 * k
    line(d, p(5 * k, 15.5 * k, 5.5 * k, 9 * k), c, w)
    d.arc([5.5 * k * S, 3.5 * k * S, 16.5 * k * S, 14.5 * k * S], 180, 360, fill=c, width=int(w * S))
    line(d, p(16.5 * k, 9 * k, 17 * k, 15.5 * k), c, w)
    line(d, p(3.5 * k, 16 * k, 18.5 * k, 16 * k), c, w)
    d.arc([8.5 * k * S, 15 * k * S, 13.5 * k * S, 20 * k * S], 0, 180, fill=c, width=int(w * S))
    if slash:
        line(d, p(3 * k, 3 * k, 19 * k, 19 * k), (0, 0, 0, 0), w * 2.4)   # a gap either side of the stroke
        line(d, p(3 * k, 3 * k, 19 * k, 19 * k), c, w)
    return im



def search_glyph(c, n=22):
    """Search at action size: the tab icon's strokes are too thin shrunk to 22 px."""
    im, d = canvas(n)
    k = n / 22
    d.ellipse([3.5 * k * S, 3.5 * k * S, 15 * k * S, 15 * k * S], outline=c, width=int(2.1 * k * S))
    line(d, p(13.6 * k, 13.6 * k, 18.5 * k, 18.5 * k), c, 2.4 * k)
    return im



def offline_glyph(c, n=64):
    """No connection: three Wi-Fi arcs and a dot, struck through (failure screens)."""
    im, d = canvas(n)
    k = n / 64
    cx, cy = 32 * k, 46 * k
    for r in (10, 19, 28):
        d.arc([(cx - r * k) * S, (cy - r * k) * S, (cx + r * k) * S, (cy + r * k) * S], 225, 315, fill=c, width=int(4.2 * k * S))
    d.ellipse([(cx - 3.6 * k) * S, (cy - 3.6 * k) * S, (cx + 3.6 * k) * S, (cy + 3.6 * k) * S], fill=c)
    line(d, p(12 * k, 12 * k, 52 * k, 52 * k), (0, 0, 0, 0), 11 * k)   # a gap either side
    line(d, p(12 * k, 12 * k, 52 * k, 52 * k), c, 4.2 * k)
    return im


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    for name, fn in (("home", tab_home), ("dms", tab_dms), ("activity", tab_activity), ("you", tab_you),
                     ("search", tab_search)):
        save(fn(WHITE), f"tab-{name}-on.png", 40)
        save(fn(GREY), f"tab-{name}.png", 40)
    save(hash_glyph(DIM), "hash.png", 22)
    save(hash_glyph(WHITE), "hash-on.png", 22)
    save(lock_glyph(DIM), "lock.png", 22)
    save(lock_glyph(WHITE), "lock-on.png", 22)
    save(hash_glyph(DIM, 64), "hash-big.png", 64)
    save(thread_glyph(DIM), "thread.png", 22)
    save(thread_glyph(WHITE), "thread-on.png", 22)
    save(reply_glyph(DIM), "reply.png", 22)
    save(chevron(DIM, 16, True), "chevron-down.png", 16)
    save(chevron(DIM, 16, False), "chevron-right.png", 16)
    save(chevron(GREY, 20, False), "chevron-next.png", 20)
    save(plus(DIM), "plus.png", 28)
    save(send(WHITE), "send.png", 26)
    save(send(GREY), "send-off.png", 26)
    save(smile_plus(DIM), "react-add.png", 20)
    save(at_glyph(WHITE), "at.png", 22)
    save(moon(WHITE), "moon.png", 22)
    save(moon(DIM), "moon-dim.png", 22)
    save(check(BLUE), "check.png", 22)
    # theme.js aubergine, bgMention, raised
    for name, rgb in (("aubergine", (0x3F, 0x0E, 0x40)), ("mention", (0x1D, 0x1A, 0x0F)), ("raised", (0x10, 0x12, 0x14)), ("unread", (0x0A, 0x18, 0x20))):
        save(corner_mask(rgb), f"mask-{name}.png", 64)
    save(check(WHITE, w=3.2), "check-white.png", 22)
    save(close(DIM), "close.png", 20)
    save(clock(GREY), "pending.png", 14)
    save(failed(), "failed.png", 14)
    save(ring(GREEN), "presence-active.png", 18)
    save(ring(GREY, inner=False), "presence-away.png", 18)
    save(tab_search(DIM), "search-dim.png", 40)
    save(copy_glyph(DIM), "copy.png", 22)
    save(link_glyph(DIM), "link.png", 22)
    save(link_open_glyph(DIM), "link-open.png", 22)
    save(pencil_glyph(DIM), "edit.png", 22)
    save(trash_glyph((224, 30, 90, 255)), "trash.png", 22)
    save(unread_glyph(DIM), "mark-unread.png", 22)
    save(retry_glyph(DIM), "retry.png", 22)
    save(close((224, 30, 90, 255)), "discard.png", 20)
    save(at_glyph(DIM), "at-dim.png", 22)
    save(bell_glyph(WHITE), "bell.png", 22)
    save(bell_glyph(WHITE, slash=True), "bell-off.png", 22)
    save(link_glyph(WHITE), "link-on.png", 22)
    save(search_glyph(WHITE), "search-on.png", 22)
    save(offline_glyph(DIM), "offline.png", 64)

    # Light theme (theme.js icon / cornerMask): dark-ink twins of the white glyphs that sit on
    # theme surfaces, and corner masks in the light theme's row colours.
    save(hash_glyph(INK), "hash-on-lt.png", 22)
    save(lock_glyph(INK), "lock-on-lt.png", 22)
    save(thread_glyph(INK), "thread-on-lt.png", 22)
    save(at_glyph(INK), "at-lt.png", 22)
    save(moon(INK), "moon-lt.png", 22)
    save(bell_glyph(INK), "bell-lt.png", 22)
    save(bell_glyph(INK, slash=True), "bell-off-lt.png", 22)
    save(link_glyph(INK), "link-on-lt.png", 22)
    save(search_glyph(INK), "search-on-lt.png", 22)
    for name, fn in (("home", tab_home), ("dms", tab_dms), ("activity", tab_activity), ("you", tab_you)):
        save(fn(INK), f"tab-{name}-on-lt.png", 40)
    save(ring(GREEN, cut=WHITE), "presence-active-lt.png", 18)
    save(ring(GREY, inner=False, cut=WHITE), "presence-away-lt.png", 18)
    for name, rgb in (("bg", (0xFF, 0xFF, 0xFF)), ("aubergine", (0x3F, 0x0E, 0x40)), ("mention", (0xFE, 0xF7, 0xE1)),
                      ("raised", (0xF8, 0xF8, 0xF8)), ("unread", (0xEE, 0xF6, 0xFB))):
        save(corner_mask(rgb), f"mask-lt-{name}.png", 64)


if __name__ == "__main__":
    main()
