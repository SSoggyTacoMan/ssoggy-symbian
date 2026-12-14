"""Media conversion.

To the phone: images -> small JPEG, stickers (WebP) -> PNG, voice notes (Opus) -> AAC .m4a, avatars -> square JPEG,
videos and GIFs -> 360p H.264 baseline MP4 plus a first-frame JPEG.
From the phone: recordings (AMR / AAC / WAV) -> Opus voice notes, photos -> JPEG without metadata."""

from __future__ import annotations

import asyncio
import hashlib
import io
import logging
import os
import sys
from pathlib import Path

from PIL import Image, ImageOps

log = logging.getLogger("belle.relay")

WIDTHS = (160, 320, 640, 1280)   # 1280: "Save to phone" (W7); bubbles use 320, the viewer 640
AVATAR_SIZES = (48, 96)
SEND_PHOTO_MAX = 1600
MAX_VOICE_SECONDS = 300
Image.MAX_IMAGE_PIXELS = 40_000_000  # refuse decompression bombs early (a 40 MP photo still passes)
AUDIO_DEMUXERS = "ogg,mp3,mov,matroska,wav,aac,amr,flac"
FFMPEG_SLOTS = 2        # conversions at once; the rest wait their turn (a small server has 1-4 cores)
FFMPEG_TIMEOUT = 60.0   # seconds; a 5-minute voice note converts in a few, so anything longer is stuck
VIDEO_DEMUXERS = "mov,matroska,gif,avi"   # mp4/3gp/m4v are the mov demuxer, webm is matroska
VIDEO_TIMEOUT = 240.0   # a 3-minute clip at 360p takes well under a minute on one core
MAX_VIDEO_SECONDS = 600
MAX_VIDEO_SOURCE = 64 * 1024 * 1024   # bytes fetched from WhatsApp before converting; bigger -> "open it on your phone"
MAX_FILE_BYTES = 25 * 1024 * 1024     # documents handed to the phone as they are
MAX_DECODE_PIXELS = 4096 * 4096       # per frame; a tiny file claiming 60000x60000 is refused by the decoder
RECV_MAX_PIXELS = 30_000_000          # received images/avatars: check the header before decoding
SEND_MAX_PIXELS = 40_000_000          # own photos from the phone


def _check_pixels(im, cap: int) -> None:
    w, h = im.size  # header only: nothing is decoded yet
    if w < 1 or h < 1 or w * h > cap:
        raise ValueError("picture too large")
FFMPEG_MEMORY = 1536 * 1024 * 1024    # address-space limit for one ffmpeg (Linux; macOS ignores RLIMIT_AS)
_slots: dict = {}       # one semaphore per event loop (tests run several loops)


def _slot() -> asyncio.Semaphore:
    loop = asyncio.get_running_loop()
    if loop not in _slots:
        _slots.clear()  # an old loop's semaphore is of no use any more
        _slots[loop] = asyncio.Semaphore(FFMPEG_SLOTS)
    return _slots[loop]


def _limit_memory() -> None:  # runs in the child between fork and exec
    try:
        import resource
        resource.setrlimit(resource.RLIMIT_AS, (FFMPEG_MEMORY, FFMPEG_MEMORY))
    except (ImportError, ValueError, OSError):
        pass


async def _run(args: list[str], timeout: float | None = None) -> tuple[int, bytes]:
    """Runs ffmpeg; kills it after TIMEOUT (FFMPEG_TIMEOUT). Returns (exit code, stderr)."""
    limit = FFMPEG_TIMEOUT if timeout is None else timeout
    extra = {"preexec_fn": _limit_memory} if sys.platform.startswith("linux") else {}
    proc = await asyncio.create_subprocess_exec(*args, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE,
                                                **extra)
    try:
        _, err = await asyncio.wait_for(proc.communicate(), limit)
    except asyncio.TimeoutError:
        proc.kill()
        await proc.wait()
        return -1, b"took longer than %d s" % limit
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


def _account_files(root: Path):
    """Every file in the numbered per-account folders under ROOT. Symlinked folders are not followed."""
    for account in root.iterdir():
        if account.name.isdigit() and not account.is_symlink() and account.is_dir():
            for folder, _, names in os.walk(account):
                for name in names:
                    yield os.path.join(folder, name)


def _remove_if_older(path: str, cutoff: float) -> int | None:
    """Remove PATH when it was written before CUTOFF. Its size, or None when it stays."""
    info = os.lstat(path)  # a link is judged and removed as itself, never what it points at
    if info.st_mtime >= cutoff:
        return None
    os.unlink(path)
    return info.st_size


def sweep(root: Path, days: int, now: float) -> tuple[int, int, int]:
    """Remove cached files written more than DAYS days ago (0: remove nothing).

    Only the account folders are walked, so the shared emoji pictures stay. Folders are left in place: a
    request may be about to write there. Returns (files removed, bytes freed, files that could not be removed)."""
    removed = freed = failed = 0
    if days <= 0 or not root.is_dir():
        return removed, freed, failed
    cutoff = now - days * 86400
    for path in _account_files(root):
        try:
            size = _remove_if_older(path, cutoff)
        except FileNotFoundError:
            continue  # deleted or replaced while we walked
        except OSError:
            failed += 1
            continue
        if size is not None:
            removed += 1
            freed += size
    if removed or failed:
        log.info("media cache: removed %d files (%d bytes) older than %d days, %d could not be removed",
                 removed, freed, days, failed)
    return removed, freed, failed


def shrink_image(raw: bytes, width: int, sticker: bool) -> tuple[bytes, str]:
    im = Image.open(io.BytesIO(raw))
    _check_pixels(im, RECV_MAX_PIXELS)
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
    _check_pixels(im, RECV_MAX_PIXELS)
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
    _check_pixels(im, SEND_MAX_PIXELS)
    im = ImageOps.exif_transpose(im)
    if im.mode not in ("RGB", "L"):
        im = im.convert("RGB")
    im.thumbnail((SEND_PHOTO_MAX, SEND_PHOTO_MAX), Image.LANCZOS)
    out = io.BytesIO()
    im.save(out, "JPEG", quality=82)  # Pillow writes no EXIF unless asked
    return out.getvalue()


async def _ffmpeg(src: Path, dst: Path, out_args: list[str], demuxers: str = AUDIO_DEMUXERS,
                  timeout: float | None = None) -> None:
    tmp = dst.with_name(dst.stem + ".tmp" + dst.suffix)
    # The bytes come from someone else's phone: let ffmpeg read only this local file, and only
    # through plain audio demuxers (no playlists/concat lists that could pull in other files or URLs).
    head = src.read_bytes()[:64].lstrip()
    if head.startswith((b"#EXTM3U", b"ffconcat", b"#EXT")):
        raise RuntimeError("refusing playlist-like input")
    async with _slot():
        code, err = await _run([
            "ffmpeg", "-nostdin", "-loglevel", "error", "-y",
            "-protocol_whitelist", "file", "-format_whitelist", demuxers,
            "-max_pixels", str(MAX_DECODE_PIXELS),
            "-i", str(src),
            *out_args,
            str(tmp),
        ], timeout)
    if code != 0:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"ffmpeg failed: {err.decode(errors='replace')[:300]}")
    tmp.replace(dst)


async def to_m4a(src: Path, dst: Path) -> None:
    """Mono 32 kbps AAC-LC in an MP4 container: plays in the Symbian media framework."""
    await _ffmpeg(src, dst, ["-vn", "-ac", "1", "-ar", "22050", "-c:a", "aac", "-b:a", "32k", "-movflags", "+faststart"])


async def to_phone_video(src: Path, dst: Path) -> None:
    """Something the N8's player opens: H.264 baseline 3.0 at most 360 lines, AAC stereo, moov first so
    playback starts before the download ends. A GIF (no audio) gets a silent MP4 the same way."""
    await _ffmpeg(src, dst, [
        "-t", str(MAX_VIDEO_SECONDS),
        "-vf", "scale=-2:'min(360,ih)':flags=bicubic,fps=fps='min(25,source_fps)',format=yuv420p",
        "-c:v", "libx264", "-profile:v", "baseline", "-level", "3.0", "-preset", "veryfast",
        "-crf", "28", "-maxrate", "700k", "-bufsize", "1400k",
        "-c:a", "aac", "-b:a", "64k", "-ac", "2", "-ar", "44100",
        "-movflags", "+faststart", "-f", "mp4",
    ], VIDEO_DEMUXERS, VIDEO_TIMEOUT)


async def video_thumb(src: Path, dst: Path) -> None:
    """The first frame as a 320-wide JPEG for the bubble."""
    await _ffmpeg(src, dst, ["-frames:v", "1", "-an", "-vf", "scale='min(320,iw)':-2", "-q:v", "5", "-f", "image2"],
                  VIDEO_DEMUXERS)


def safe_filename(name: str, mime: str = "") -> str:
    """A name the phone's file system takes: no path, no reserved characters, at most 80 chars, an extension
    kept. Symbian refuses \\ / : * ? " < > | and names ending in a dot or space."""
    base = name.replace("\\", "/").rsplit("/", 1)[-1]
    base = "".join("_" if (c in '\\/:*?"<>|' or ord(c) < 32) else c for c in base).strip(" .")
    stem, dot, ext = base.rpartition(".")
    if not dot:
        stem, ext = base, ""
    ext = "".join(c for c in ext if c.isalnum())[:8]
    if not ext and mime:
        ext = {"application/pdf": "pdf", "text/plain": "txt", "application/zip": "zip"}.get(mime, "")
    stem = stem[: 80 - len(ext) - 1].strip(" .") or "file"
    return f"{stem}.{ext}" if ext else stem


async def to_voice_note(src: Path, dst: Path) -> None:
    """A recording from the phone -> what WhatsApp sends as a voice note: Opus in Ogg, mono, 16 kHz."""
    await _ffmpeg(src, dst, ["-vn", "-t", str(MAX_VOICE_SECONDS), "-ac", "1", "-ar", "16000",
                             "-c:a", "libopus", "-b:a", "24k", "-application", "voip", "-f", "ogg"])
