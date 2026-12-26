"""Lyrics share cards (BitChord plan F3): a few lines of a song as a 9:16 picture.

The idea and layout are from BitChord's `LyricsShareCard.kt` (GPL-3.0, see NOTICE.md). The
N8 can't pass a picture on to another app, so the relay draws it and keeps it for an hour
under an address nobody can guess; the phone shows that address as a QR code.
"""

from __future__ import annotations

import io
import secrets
import time
import unicodedata
from collections import OrderedDict
from collections.abc import Callable
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from . import art

WIDTH, HEIGHT = 1080, 1920
MARGIN = 96
COVER = 260
MAX_LINES = 8
KEEP_S = 3600
KEEP_CARDS = 20

# Bold faces likely to exist on a relay (Linux, then macOS). Pillow's own face is the
# fallback: it always works, but knows plain A to Z only.
FONT_FILES = (
    "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
)


class NoFont(Exception):
    """No font on this computer has the letters of these lines."""


@lru_cache(maxsize=32)
def _font(path: str | None, size: int):
    return ImageFont.truetype(path, size) if path else ImageFont.load_default(size)


def _covers(path: str | None, text: str) -> bool:
    """Whether the font has every letter: a missing one is drawn as the same box as U+FFFF."""
    font = _font(path, 40)
    missing = bytes(font.getmask("\uffff"))
    return all(bytes(font.getmask(c)) != missing for c in set(text) if not c.isspace())


def _plain(text: str) -> str:
    """Without ♪, emoji and the like: no reason to refuse a card, and few fonts have them."""
    return " ".join("".join(c for c in text if unicodedata.category(c) not in ("So", "Sk", "Cf", "Cn", "Co", "Cs")).split())


def font_for(text: str) -> str | None:
    for path in (*(f for f in FONT_FILES if Path(f).is_file()), None):
        if _covers(path, text):
            return path
    raise NoFont(text)


def _wrapped(draw: ImageDraw.ImageDraw, text: str, font, width: int) -> list[str]:
    rows, row = [], ""
    for word in text.split():
        longer = f"{row} {word}".strip()
        if row and draw.textlength(longer, font=font) > width:
            rows.append(row)
            row = word
        else:
            row = longer
    return [*rows, row] if row else rows


def _fit(draw: ImageDraw.ImageDraw, lines: list[str], path: str | None, width: int, height: int):
    """The largest size at which the lines fit, and how they wrap at it."""
    for size in range(84, 30, -4):
        font = _font(path, size)
        rows = [_wrapped(draw, line, font, width) for line in lines]
        flat = [r for group in rows for r in group]
        tall = len(flat) * size * 1.25 + (len(rows) - 1) * size * 0.5
        if tall <= height and all(draw.textlength(r, font=font) <= width for r in flat):
            break
    return font, size, [[_clipped(draw, r, font, width) for r in group] for group in rows]


def _clipped(draw: ImageDraw.ImageDraw, text: str, font, width: int) -> str:
    if draw.textlength(text, font=font) <= width:
        return text
    while text and draw.textlength(text + "…", font=font) > width:
        text = text[:-1]
    return text.rstrip() + "…"


def draw_card(cover: bytes, url: str, title: str, artists: str, lines: list[str]) -> bytes:
    """A JPEG: the cover and song on top, the lines large below, on the cover's own colours."""
    title, artists, lines = _plain(title), _plain(artists), [p for p in map(_plain, lines) if p]
    title_font, body_font = font_for(title + artists), font_for("".join(lines))
    mesh = art.mesh_texture(cover, art.seed_of(url)).resize((WIDTH, HEIGHT), Image.Resampling.BICUBIC)
    img = Image.blend(mesh, Image.new("RGB", mesh.size), 0.35)
    draw = ImageDraw.Draw(img)

    with Image.open(io.BytesIO(cover)) as src:
        sleeve = src.convert("RGB").resize((COVER, COVER), Image.Resampling.LANCZOS)
    corners = Image.new("L", (COVER, COVER), 0)
    ImageDraw.Draw(corners).rounded_rectangle((0, 0, COVER - 1, COVER - 1), radius=24, fill=255)
    img.paste(sleeve, (MARGIN, MARGIN), corners)

    x, width = MARGIN + COVER + 40, WIDTH - 2 * MARGIN - COVER - 40
    big, small = _font(title_font, 52), _font(title_font, 38)
    draw.text((x, MARGIN + 70), _clipped(draw, title, big, width), font=big, fill="#ffffff")
    draw.text((x, MARGIN + 142), _clipped(draw, artists, small, width), font=small, fill="#d0d0d0")

    top, bottom = MARGIN + COVER + 120, HEIGHT - 220
    font, size, rows = _fit(draw, lines, body_font, WIDTH - 2 * MARGIN, bottom - top)
    y = float(top)
    for group in rows:
        for row in group:
            if y + size > bottom:   # longer than any lyric: better cut than over the edge
                break
            draw.text((MARGIN, y), row, font=font, fill="#ffffff")
            y += size * 1.25
        y += size * 0.5
    draw.text((MARGIN, HEIGHT - MARGIN - 34), "Symspot", font=_font(None, 34), fill="#c0c0c0")

    out = io.BytesIO()
    img.save(out, "JPEG", quality=92, optimize=True)
    return out.getvalue()


class CardShelf:
    """The cards made in the last hour, by an id that can't be guessed. In memory only."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self.clock = clock
        self._cards: OrderedDict[str, tuple[float, bytes]] = OrderedDict()

    def put(self, jpeg: bytes) -> str:
        card_id = secrets.token_urlsafe(16)
        self._cards[card_id] = (self.clock() + KEEP_S, jpeg)
        while len(self._cards) > KEEP_CARDS:
            self._cards.popitem(last=False)
        return card_id

    def get(self, card_id: str) -> bytes | None:
        until, jpeg = self._cards.get(card_id, (0.0, b""))
        return jpeg if self.clock() < until else None
