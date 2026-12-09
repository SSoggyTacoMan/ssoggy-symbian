"""Media conversion.

To the phone: images -> small JPEG, stickers (WebP) -> PNG, voice notes (Opus) -> AAC .m4a, avatars -> square JPEG.
From the phone: recordings (AMR / AAC / WAV) -> Opus voice notes, photos -> JPEG without metadata."""

from __future__ import annotations

import asyncio
import hashlib
import io
from pathlib import Path

from PIL import Image, ImageOps

WIDTHS = (160, 320, 640)
AVATAR_SIZES = (48, 96)
SEND_PHOTO_MAX = 1600
MAX_VOICE_SECONDS = 300
Image.MAX_IMAGE_PIXELS = 40_000_000  # refuse decompression bombs early (a 40 MP photo still passes)
AUDIO_DEMUXERS = "ogg,mp3,mov,matroska,wav,aac,amr,flac"
FFMPEG_SLOTS = 2        # conversions at once; the rest wait their turn (a small server has 1-4 cores)
FFMPEG_TIMEOUT = 60.0   # seconds; a 5-minute voice note converts in a few, so anything longer is stuck
_slots: dict = {}       # one semaphore per event loop (tests run several loops)


def _slot() -> asyncio.Semaphore:
    loop = asyncio.get_running_loop()
    if loop not in _slots:
        _slots.clear()  # an old loop's semaphore is of no use any more
        _slots[loop] = asyncio.Semaphore(FFMPEG_SLOTS)
    return _slots[loop]


async def _run(args: list[str]) -> tuple[int, bytes]:
    """Runs ffmpeg; kills it after FFMPEG_TIMEOUT. Returns (exit code, stderr)."""
    proc = await asyncio.create_subprocess_exec(*args, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE)
    try:
        _, err = await asyncio.wait_for(proc.communicate(), FFMPEG_TIMEOUT)
    except asyncio.TimeoutError:
        proc.kill()
        await proc.wait()
        return -1, b"took longer than %d s" % FFMPEG_TIMEOUT
    return proc.returncode, err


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


def avatar(raw: bytes, size: int) -> bytes:
    """Round, with transparent corners: Qt Quick 1 on the phone can't clip an image to a circle."""
    from PIL import ImageDraw

    im = Image.open(io.BytesIO(raw))
    im = ImageOps.exif_transpose(im).convert("RGB")
    big = size * 4  # draw the mask large and scale down: smooth edge
    im = ImageOps.fit(im, (big, big), Image.LANCZOS)
    mask = Image.new("L", (big, big), 0)
    ImageDraw.Draw(mask).ellipse([0, 0, big - 1, big - 1], fill=255)
    im.putalpha(mask)
    im = im.resize((size, size), Image.LANCZOS)
    out = io.BytesIO()
    im.save(out, "PNG", optimize=True)
    return out.getvalue()


def photo_for_send(raw: bytes) -> bytes:
    """A photo from the phone -> JPEG, at most 1600 px, upright, without EXIF (no location leaks)."""
    im = Image.open(io.BytesIO(raw))
    im = ImageOps.exif_transpose(im)
    if im.mode not in ("RGB", "L"):
        im = im.convert("RGB")
    im.thumbnail((SEND_PHOTO_MAX, SEND_PHOTO_MAX), Image.LANCZOS)
    out = io.BytesIO()
    im.save(out, "JPEG", quality=82)  # Pillow writes no EXIF unless asked
    return out.getvalue()


async def _ffmpeg(src: Path, dst: Path, out_args: list[str]) -> None:
    tmp = dst.with_name(dst.stem + ".tmp" + dst.suffix)
    # The bytes come from someone else's phone: let ffmpeg read only this local file, and only
    # through plain audio demuxers (no playlists/concat lists that could pull in other files or URLs).
    head = src.read_bytes()[:64].lstrip()
    if head.startswith((b"#EXTM3U", b"ffconcat", b"#EXT")):
        raise RuntimeError("refusing playlist-like input")
    async with _slot():
        code, err = await _run([
            "ffmpeg", "-nostdin", "-loglevel", "error", "-y",
            "-protocol_whitelist", "file", "-format_whitelist", AUDIO_DEMUXERS,
            "-i", str(src),
            *out_args,
            str(tmp),
        ])
    if code != 0:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"ffmpeg failed: {err.decode(errors='replace')[:300]}")
    tmp.replace(dst)


async def to_m4a(src: Path, dst: Path) -> None:
    """Mono 32 kbps AAC-LC in an MP4 container: plays in the Symbian media framework."""
    await _ffmpeg(src, dst, ["-vn", "-ac", "1", "-ar", "22050", "-c:a", "aac", "-b:a", "32k", "-movflags", "+faststart"])


async def to_voice_note(src: Path, dst: Path) -> None:
    """A recording from the phone -> what WhatsApp sends as a voice note: Opus in Ogg, mono, 16 kHz."""
    await _ffmpeg(src, dst, ["-vn", "-t", str(MAX_VOICE_SECONDS), "-ac", "1", "-ar", "16000",
                             "-c:a", "libopus", "-b:a", "24k", "-application", "voip", "-f", "ogg"])
