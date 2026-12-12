"""Image proxy: fetch Slack images, shrink them to phone size, cache on disk.

Why JPEG with the background baked in: Qt 4 on Symbian decodes small baseline JPEGs fast and
draws opaque images without alpha blending. A round avatar is therefore a square JPEG whose
corners are already the chat background colour: the phone gets a circle for free instead of
a costly clip/mask in QML 1.1. Emoji are small PNGs with alpha (they sit on any background).

Private files (`files.slack.com`) need the session: the relay adds the bearer token and the
`d` cookie itself, so the phone never sees either. Only Slack's own hosts are fetched;
anything else would make the relay an open proxy (SSRF).
"""

from __future__ import annotations

import asyncio
import hashlib
import os
import time
import io
import logging
from pathlib import Path
from typing import Callable
from urllib.parse import urlparse

import aiohttp
from PIL import Image, ImageDraw, ImageFont, ImageOps

from .redact import redact
from .render import AVATAR_PALETTE, avatar_color, emoji_char

log = logging.getLogger("slackrelay.media")

BG = (0, 0, 0)  # matches the QML theme's chat background (true black)
MAX_FETCH = 8 * 1024 * 1024
MIN_SIZE, MAX_SIZE = 16, 360
SHRINK_MAX_PIXELS = 30_000_000  # check the header before decoding: refuses decompression bombs
Image.MAX_IMAGE_PIXELS = SHRINK_MAX_PIXELS
EXACT_HOSTS = {"files.slack.com", "emoji.slack-edge.com", "avatars.slack-edge.com", "ca.slack-edge.com",
               "secure.gravatar.com", "a.slack-edge.com"}
PRIVATE_HOSTS = {"files.slack.com"}


def allowed_url(url: str) -> bool:
    try:
        p = urlparse(url)
        port = p.port
    except ValueError:
        return False
    host = (p.hostname or "").lower()
    if p.scheme != "https" or p.username or p.password or port not in (None, 443):
        return False
    return host in EXACT_HOSTS or host.endswith(".slack-edge.com")


def needs_session(url: str) -> bool:
    return (urlparse(url).hostname or "").lower() in PRIVATE_HOSTS


def clamp_size(raw: str | None, default: int = 120) -> int:
    try:
        return max(MIN_SIZE, min(MAX_SIZE, int(raw or default)))
    except ValueError:
        return default


def _circle(img: Image.Image, size: int) -> Image.Image:
    big = size * 4
    mask = Image.new("L", (big, big), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, big - 1, big - 1), fill=255)
    mask = mask.resize((size, size), Image.LANCZOS)
    out = Image.new("RGB", (size, size), BG)
    out.paste(img, (0, 0), mask)
    return out


def shrink(data: bytes, size: int, circle: bool) -> bytes:
    with Image.open(io.BytesIO(data)) as im:
        w, h = im.size  # header only: nothing decoded yet
        if w < 1 or h < 1 or w * h > SHRINK_MAX_PIXELS:
            raise ValueError("picture too large")
        im.seek(0)  # first frame of GIF/animated WebP
        im = ImageOps.exif_transpose(im)
        rgba = im.convert("RGBA")
    flat = Image.new("RGB", rgba.size, BG)
    flat.paste(rgba, (0, 0), rgba)
    if circle:
        flat = ImageOps.fit(flat, (size, size), Image.LANCZOS)
        flat = _circle(flat, size)
    else:
        flat.thumbnail((size, size), Image.LANCZOS)
    buf = io.BytesIO()
    flat.save(buf, "JPEG", quality=60 if size <= 160 else 70, optimize=True, progressive=False)
    return buf.getvalue()


def shrink_png(data: bytes, size: int) -> bytes:
    """Emoji: keep alpha, fit into size x size."""
    with Image.open(io.BytesIO(data)) as im:
        w, h = im.size
        if w < 1 or h < 1 or w * h > SHRINK_MAX_PIXELS:
            raise ValueError("picture too large")
        im.seek(0)
        rgba = im.convert("RGBA")
    rgba.thumbnail((size, size), Image.LANCZOS)
    out = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    out.paste(rgba, ((size - rgba.width) // 2, (size - rgba.height) // 2))
    buf = io.BytesIO()
    out.save(buf, "PNG", optimize=True)
    return buf.getvalue()


PHOTO_MAX_PIXELS = 40_000_000
PHOTO_MAX_SIDE = 2560


def clean_photo(data: bytes) -> bytes:
    """A picture sent from the phone -> a JPEG safe to post: a real JPEG/PNG, no bigger than
    PHOTO_MAX_SIDE, with no EXIF (a phone photo's location must not leak). The app already
    sends a small clean JPEG; that passes through unchanged. ValueError for anything else."""
    try:
        with Image.open(io.BytesIO(data)) as im:
            fmt = im.format
            w, h = im.size
            if fmt not in ("JPEG", "PNG"):
                raise ValueError("not a JPEG or PNG picture")
            if w < 1 or h < 1 or w * h > PHOTO_MAX_PIXELS:
                raise ValueError("picture too large")
            clean = fmt == "JPEG" and max(w, h) <= PHOTO_MAX_SIDE and not im.info.get("exif") \
                and "icc_profile" not in im.info and not im.info.get("comment")
            if clean:
                im.load()
                return data
            im = ImageOps.exif_transpose(im)
            rgba = im.convert("RGBA")
    except ValueError:
        raise
    except Exception as e:  # PIL raises many kinds for bad data
        raise ValueError("couldn't read the picture") from e
    flat = Image.new("RGB", rgba.size, (255, 255, 255))
    flat.paste(rgba, (0, 0), rgba)
    flat.thumbnail((PHOTO_MAX_SIDE, PHOTO_MAX_SIDE), Image.LANCZOS)
    buf = io.BytesIO()
    flat.save(buf, "JPEG", quality=85)
    return buf.getvalue()


def _font(px: int):
    try:
        return ImageFont.load_default(size=px)
    except TypeError:  # very old Pillow
        return ImageFont.load_default()


def letter_avatar(name: str, size: int, uid: str = "") -> bytes:
    """A round letter avatar in slacklet's AvatarPalette, the colour chosen by user id."""
    name = name.strip() or "?"
    color = avatar_color(uid) if uid else AVATAR_PALETTE[int(hashlib.md5(name.encode(), usedforsecurity=False).hexdigest(), 16) % 10]
    rgb = tuple(int(color[i:i + 2], 16) for i in (1, 3, 5))
    big = size * 4
    img = Image.new("RGB", (big, big), BG)
    d = ImageDraw.Draw(img)
    d.ellipse((0, 0, big - 1, big - 1), fill=rgb)
    d.text((big / 2, big / 2), name[0].upper(), fill=(255, 255, 255), font=_font(int(big * 0.5)), anchor="mm")
    img = img.resize((size, size), Image.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=70)
    return buf.getvalue()


def emoji_codepoints(ch: str, keep_fe0f: bool = False) -> str:
    return "-".join("%x" % ord(c) for c in ch if keep_fe0f or ord(c) != 0xFE0F)


def emoji_tile(name: str, size: int) -> bytes:
    """Fallback for an emoji with no picture available: a small rounded tile with the
    shortcode's first letter, so the chip still shows *something* and stays tappable."""
    big = size * 4
    img = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((0, 0, big - 1, big - 1), radius=big // 4, fill=(0x23, 0x25, 0x29, 255))
    d.text((big / 2, big / 2), (name[:1] or "?").upper(), fill=(0xd1, 0xd2, 0xd3, 255),
           font=_font(int(big * 0.55)), anchor="mm")
    img = img.resize((size, size), Image.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


def draw_emoji(ch: str, size: int, font_path: str) -> bytes | None:
    """Draw a unicode emoji with a colour emoji font. Bitmap emoji fonts only load at their
    strike sizes: 109 px for Noto Color Emoji, 160 (or 96, 64) for Apple Color Emoji."""
    font = None
    for px in (109, 160, 96, 64):
        try:
            font = ImageFont.truetype(font_path, px)
            break
        except Exception:
            continue
    if font is None:
        return None
    img = Image.new("RGBA", (px * 3 // 2, px * 5 // 4), (0, 0, 0, 0))
    try:
        ImageDraw.Draw(img).text((0, 0), ch, font=font, embedded_color=True)
    except Exception:
        return None
    box = img.getbbox()
    if not box:
        return None
    buf = io.BytesIO()
    img.crop(box).save(buf, "PNG")
    return shrink_png(buf.getvalue(), size)


SessionHeaders = Callable[[], dict]


class MediaCache:
    def __init__(self, root: Path, emoji_dir: Path | None = None, emoji_font: str = ""):
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)  # holds decrypted CDN images
        self.emoji_dir = emoji_dir
        self.emoji_font = emoji_font
        self.session_headers: SessionHeaders = lambda: {}
        self._session: aiohttp.ClientSession | None = None
        self._inflight: dict[str, asyncio.Future] = {}

    async def close(self) -> None:
        if self._session:
            await self._session.close()

    def sweep(self, days: int, now: float | None = None) -> tuple[int, int, int]:
        """Remove cache files under ROOT older than DAYS days (0: nothing). The emoji_dir
        is not touched. Symlinks are judged and removed as themselves, never followed.
        Returns (removed, bytes freed, failed)."""
        removed = freed = failed = 0
        if days <= 0 or not self.root.is_dir():
            return removed, freed, failed
        cutoff = (now if now is not None else time.time()) - days * 86400
        for folder, _, names in os.walk(self.root):
            for name in names:
                path = os.path.join(folder, name)
                try:
                    info = os.lstat(path)
                    if info.st_mtime < cutoff:
                        os.unlink(path)
                        removed += 1
                        freed += info.st_size
                except OSError:
                    failed += 1
        return removed, freed, failed

    def _path(self, key: str, ext: str = ".jpg") -> Path:
        h = hashlib.sha1(key.encode(), usedforsecurity=False).hexdigest()
        return self.root / h[:2] / (h + ext)

    async def _cached(self, key: str, produce, ext: str = ".jpg") -> bytes:
        path = self._path(key, ext)
        if path.is_file():
            return path.read_bytes()
        if key in self._inflight:  # coalesce: ten avatars of the same user = one fetch
            return await asyncio.shield(self._inflight[key])
        fut = asyncio.get_running_loop().create_future()
        self._inflight[key] = fut
        try:
            data = await produce()
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            fut.set_result(data)
            return data
        except Exception as e:
            fut.set_exception(e)
            fut.exception()
            raise
        finally:
            self._inflight.pop(key, None)

    async def _fetch(self, url: str) -> bytes:
        if not allowed_url(url):
            raise ValueError("host not allowed")
        if self._session is None:
            self._session = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=15))
        headers = {"User-Agent": "Mozilla/5.0 slackrelay/2"}
        if needs_session(url):
            headers.update(self.session_headers())
        async with self._session.get(url, allow_redirects=False, headers=headers) as r:
            if r.status != 200:
                raise ValueError("upstream status " + str(r.status))
            if r.content_length and r.content_length > MAX_FETCH:
                raise ValueError("too large")
            data = await r.content.read(MAX_FETCH + 1)
            if len(data) > MAX_FETCH:
                raise ValueError("too large")
            return data

    async def image(self, url: str, size: int, circle: bool) -> bytes:
        async def produce() -> bytes:
            raw = await self._fetch(url)
            return await asyncio.to_thread(shrink, raw, size, circle)

        return await self._cached(url + "|" + str(size) + "|" + str(circle), produce)

    async def avatar(self, name: str, size: int, uid: str = "") -> bytes:
        async def produce() -> bytes:
            return await asyncio.to_thread(letter_avatar, name, size, uid)

        return await self._cached("letter|" + uid + "|" + name + "|" + str(size), produce)

    async def custom_emoji(self, url: str, size: int) -> bytes:
        async def produce() -> bytes:
            raw = await self._fetch(url)
            return await asyncio.to_thread(shrink_png, raw, size)

        return await self._cached("emoji|" + url + "|" + str(size), produce, ".png")

    async def standard_emoji(self, name: str, size: int) -> bytes | None:
        """A standard emoji by Slack shortcode: a PNG from RELAY_EMOJI_DIR (<codepoints>.png, e.g. Twemoji),
        else drawn with RELAY_EMOJI_FONT, else a letter tile. None if the name is no emoji."""
        ch = emoji_char(name)
        if ch is None:
            return None

        async def produce() -> bytes:
            if self.emoji_dir:
                for cp in (emoji_codepoints(ch), emoji_codepoints(ch, keep_fe0f=True)):
                    p = self.emoji_dir / (cp + ".png")
                    if p.is_file():
                        return await asyncio.to_thread(shrink_png, p.read_bytes(), size)
            if self.emoji_font:
                drawn = await asyncio.to_thread(draw_emoji, ch, size, self.emoji_font)
                if drawn:
                    return drawn
            return await asyncio.to_thread(emoji_tile, name, size)

        return await self._cached("std|" + name + "|" + str(size), produce, ".png")

    async def emoji_fallback(self, name: str, size: int) -> bytes:
        return await asyncio.to_thread(emoji_tile, name, size)


def describe_failure(url: str, e: Exception) -> str:
    return redact(url.split("?")[0]) + ": " + redact(e)
