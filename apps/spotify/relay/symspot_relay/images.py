"""Cover art: fetch from Spotify's CDN, shrink for the phone, cache on disk.

The phone decodes images slowly and has little RAM, so it never sees the
640 px originals: it asks for `/v1/img?u=<url>&s=200` and gets a small
baseline (non-progressive) JPEG, which old decoders handle fastest.
"""

from __future__ import annotations

import hashlib
import io
import os
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

from PIL import Image

MIN_SIZE = 32
MAX_SIZE = 400
DEFAULT_SIZE = 200
MAX_SOURCE_BYTES = 10 * 1024 * 1024
# Spotify covers are at most 640x640 (some 1000+ px). Anything far bigger is
# a decompression bomb: a tiny PNG that decodes into hundreds of MB.
MAX_SOURCE_PIXELS = 4096 * 4096


class ImageTooLarge(ValueError):
    pass

# Only Spotify's image CDNs: without this the endpoint would be an open proxy.
_ALLOWED_SUFFIXES = (".scdn.co", ".spotifycdn.com")


def is_allowed_image_url(url: str) -> bool:
    try:
        parts = urlsplit(url)
    except ValueError:
        return False
    host = (parts.hostname or "").lower()
    if parts.scheme != "https" or not host or parts.username or parts.password:
        return False
    if parts.port not in (None, 443):
        return False
    return host.endswith(_ALLOWED_SUFFIXES)


def clamp_size(raw: str | None) -> int:
    """Parse the `s` query parameter; raises ValueError if it isn't a number."""
    if raw is None or raw == "":
        return DEFAULT_SIZE
    return max(MIN_SIZE, min(MAX_SIZE, int(raw)))


def resize_to_jpeg(data: bytes, size: int) -> bytes:
    """Fit the image inside size x size (covers are square) as a baseline JPEG."""
    try:
        opened = Image.open(io.BytesIO(data))
    except Image.DecompressionBombError as exc:
        raise ImageTooLarge(str(exc)) from None
    with opened as img:
        # Image.open only reads the header, so this check runs before decoding.
        width, height = img.size
        if width * height > MAX_SOURCE_PIXELS:
            raise ImageTooLarge(f"{width}x{height} exceeds the pixel limit")
        img = img.convert("RGB")
        img.thumbnail((size, size), Image.Resampling.LANCZOS)
        out = io.BytesIO()
        img.save(out, "JPEG", quality=85, optimize=True, progressive=False)
        return out.getvalue()


class ImageCache:
    """Resized covers on disk, keyed by source URL and size."""

    def __init__(self, directory: Path) -> None:
        self.directory = directory

    def _path(self, url: str, size: int) -> Path:
        digest = hashlib.sha256(f"{size}:{url}".encode()).hexdigest()
        return self.directory / digest[:2] / f"{digest}.jpg"

    def get(self, url: str, size: int) -> bytes | None:
        try:
            return self._path(url, size).read_bytes()
        except FileNotFoundError:
            return None

    def put(self, url: str, size: int, jpeg: bytes) -> None:
        path = self._path(url, size)
        path.parent.mkdir(parents=True, exist_ok=True)
        # Write then rename, so a crash never leaves a half-written cover.
        fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".part")
        with os.fdopen(fd, "wb") as f:
            f.write(jpeg)
        os.replace(tmp, path)
