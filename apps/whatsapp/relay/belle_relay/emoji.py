"""Emoji as small PNGs for the phone. Nokia Pure has no emoji glyphs, so the phone shows pictures:
the most used ones ship inside the app (tools/make_emoji.py), the rest the relay draws here on demand
from Noto Color Emoji (Debian's fonts-noto-color-emoji, or EMOJI_FONT)."""

from __future__ import annotations

import io
import os
import re
from functools import lru_cache

from PIL import Image, ImageDraw, ImageFont

FONT_PATHS = (
    os.environ.get("EMOJI_FONT", ""),
    "/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf",
    "/usr/share/fonts/noto/NotoColorEmoji.ttf",
)
SIZES = (16, 24, 32, 40, 48)
NATIVE = 109  # CBDT bitmap strike in Noto Color Emoji
KEY_RE = re.compile(r"[0-9a-f]{2,6}(-[0-9a-f]{2,6}){0,9}")
CACHE_MAX = 4000  # pictures kept on disk; past that they are drawn per request (all of Unicode's emoji fit)
VS16 = 0xFE0F


def key(emoji: str) -> str:
    """'❤️' -> '2764': code points in hex, joined by '-', without the emoji variation selector.
    The phone (js/Util.js emojiKey) computes the same, so file and URL names line up."""
    return "-".join(f"{ord(c):x}" for c in emoji if ord(c) != VS16)


def from_key(k: str) -> str | None:
    """Only the canonical spelling: lower-case hex, no leading zeros, no U+FE0F. So each emoji has
    one name, and the disk cache can't be filled with spellings of the same picture."""
    if not KEY_RE.fullmatch(k):
        return None
    try:
        cps = [int(p, 16) for p in k.split("-")]
    except ValueError:
        return None
    if any(cp > 0x10FFFF or 0xD800 <= cp <= 0xDFFF or cp < 0x20 for cp in cps):
        return None
    e = "".join(chr(cp) for cp in cps)
    if key(e) != k or cps.count(0x200D) > 4:  # ZWJ: real sequences join at most 4 times (families)
        return None
    # zip pairs each cp with its successor: cps[1:] is one shorter by design.
    if any(a == b == 0x200D for a, b in zip(cps, cps[1:], strict=False)) or cps[0] == 0x200D or cps[-1] == 0x200D:
        return None
    return e


@lru_cache(maxsize=1)
def font() -> ImageFont.FreeTypeFont | None:
    for p in FONT_PATHS:
        if p and os.path.exists(p):
            return ImageFont.truetype(p, NATIVE)
    return None


def render(emoji: str, size: int, fnt: ImageFont.FreeTypeFont | None = None) -> bytes | None:
    """A square transparent PNG of `size` px, or None when the font has no single picture for it
    (unknown sequences come out as several glyphs or tofu, which is worse than the text)."""
    fnt = fnt or font()
    if fnt is None:
        return None
    # A sequence the font knows is one glyph, about NATIVE*1.2 wide; wider means it fell apart.
    # Without a shaping engine (raqm) U+FE0F gets its own advance, so try the bare form too.
    for text in (emoji, emoji.replace(chr(VS16), "")):
        w = fnt.getlength(text)
        if text and 0 < w <= NATIVE * 1.5:
            emoji = text
            break
    else:
        return None
    canvas = Image.new("RGBA", (int(NATIVE * 1.6), int(NATIVE * 1.6)), (0, 0, 0, 0))
    ImageDraw.Draw(canvas).text((4, 4), emoji, font=fnt, embedded_color=True)
    box = canvas.getbbox()
    if not box:
        return None
    glyph = canvas.crop(box)
    side = max(glyph.size)
    square = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    square.paste(glyph, ((side - glyph.width) // 2, (side - glyph.height) // 2))
    out = io.BytesIO()
    small = square.resize((size, size), Image.LANCZOS)
    # a 256-colour palette with alpha: about half the bytes, no visible difference at this size
    small.quantize(256, method=Image.Quantize.FASTOCTREE).save(out, "PNG", optimize=True)
    return out.getvalue()
