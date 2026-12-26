"""Pictures for the phone: small JPEGs, and favicons as 48 px PNGs. Blocking: run in a thread."""

from __future__ import annotations

import hashlib
import io
import warnings
from dataclasses import dataclass

from PIL import Image, ImageOps

FORMATS = ("JPEG", "PNG", "WEBP", "GIF")
ICON_FORMATS = (*FORMATS, "ICO")
ORIGINAL = 1024          # the kept copy; the sizes below are made from it
WIDTHS = (360, 720, ORIGINAL)
ICON = 48
MAX_PIXELS = 40_000_000
QUALITY = 78

Image.MAX_IMAGE_PIXELS = MAX_PIXELS


class BadImage(ValueError):
    pass


@dataclass
class Picture:
    data: bytes
    content_type: str
    width: int
    height: int


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _open(data: bytes, formats) -> Image.Image:
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            img = Image.open(io.BytesIO(data), formats=formats)
            img.load()
            return img
    except Exception as e:  # noqa: BLE001 - Pillow raises many types on broken files; all mean "no picture"
        raise BadImage("no usable picture") from e


def shrink(data: bytes, width: int) -> Picture:
    """A JPEG at most `width` wide (never enlarged), without metadata."""
    img = _open(data, FORMATS)
    if img.format == "JPEG":
        img = ImageOps.exif_transpose(img)
    if img.mode in ("RGBA", "LA", "PA") or "transparency" in img.info:
        img = img.convert("RGBA")
        paper = Image.new("RGB", img.size, "white")
        paper.paste(img, mask=img.getchannel("A"))
        img = paper
    img = img.convert("RGB")
    img.thumbnail((width, width * 4), Image.Resampling.LANCZOS)
    out = io.BytesIO()
    img.save(out, "JPEG", quality=QUALITY, optimize=True)
    return Picture(out.getvalue(), "image/jpeg", *img.size)


def icon(data: bytes) -> Picture:
    img = _open(data, ICON_FORMATS).convert("RGBA")
    img.thumbnail((ICON, ICON), Image.Resampling.LANCZOS)
    out = io.BytesIO()
    img.save(out, "PNG", optimize=True)
    return Picture(out.getvalue(), "image/png", *img.size)
