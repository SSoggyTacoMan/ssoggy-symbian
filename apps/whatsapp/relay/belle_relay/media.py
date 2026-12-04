"""Media conversion for the phone: images -> small JPEG, stickers (WebP) -> PNG, voice notes (Opus) -> AAC .m4a."""

from __future__ import annotations

import asyncio
import hashlib
import io
from pathlib import Path

from PIL import Image, ImageOps

WIDTHS = (160, 320, 640)
AUDIO_DEMUXERS = "ogg,mp3,mov,matroska,wav,aac,amr,flac"


def pick_width(w: int) -> int:
    for allowed in WIDTHS:
        if w <= allowed:
            return allowed
    return WIDTHS[-1]


def cache_path(root: Path, uid: int, msg_id: str, suffix: str) -> Path:
    h = hashlib.sha256(msg_id.encode()).hexdigest()[:32]
    p = root / str(uid) / h[:2] / f"{h}{suffix}"
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def shrink_image(raw: bytes, width: int, sticker: bool) -> tuple[bytes, str]:
    im = Image.open(io.BytesIO(raw))
    im.seek(0)  # animated stickers: first frame
    im = ImageOps.exif_transpose(im)
    im.thumbnail((width, width), Image.LANCZOS)
    out = io.BytesIO()
    if sticker:
        im.convert("RGBA").save(out, "PNG", optimize=True)
        return out.getvalue(), "image/png"
    if im.mode not in ("RGB", "L"):
        bg = Image.new("RGB", im.size, (255, 255, 255))
        rgba = im.convert("RGBA")
        bg.paste(rgba, mask=rgba.split()[3])
        im = bg
    im.save(out, "JPEG", quality=78, progressive=False)
    return out.getvalue(), "image/jpeg"


async def to_m4a(src: Path, dst: Path) -> None:
    """Mono 32 kbps AAC-LC in an MP4 container: plays in the Symbian media framework."""
    tmp = dst.with_suffix(".tmp.m4a")
    # The bytes come from whoever sent the voice note: let ffmpeg read only this local file, and only
    # through plain audio demuxers (no playlists/concat lists that could pull in other files or URLs).
    head = src.read_bytes()[:64].lstrip()
    if head.startswith((b"#EXTM3U", b"ffconcat", b"#EXT")):
        raise RuntimeError("refusing playlist-like input")
    proc = await asyncio.create_subprocess_exec(
        "ffmpeg", "-nostdin", "-loglevel", "error", "-y",
        "-protocol_whitelist", "file", "-format_whitelist", AUDIO_DEMUXERS,
        "-i", str(src),
        "-vn", "-ac", "1", "-ar", "22050", "-c:a", "aac", "-b:a", "32k", "-movflags", "+faststart",
        str(tmp),
        stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE,
    )
    _, err = await proc.communicate()
    if proc.returncode != 0:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"ffmpeg failed: {err.decode(errors='replace')[:300]}")
    tmp.replace(dst)
