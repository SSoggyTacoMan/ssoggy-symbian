"""Pictures and sound for the phone: emoji, avatars, message images, voice notes, videos and documents."""

from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path
from urllib.parse import quote

from fastapi import Depends, HTTPException, Query
from fastapi.responses import FileResponse, Response

from .. import emoji, media
from ..app import err, log
from ..openwa import MediaTooBig, OpenWAError

AVATAR_TTL = 24 * 3600
MEDIA_CACHE = "private, max-age=604800"
TOO_BIG = "too big for the phone; open it on your phone"
EXPIRED = "Expired: open it on your main phone"


def expired(m, days: int) -> bool:
    """Old enough that the age sweep may have removed what was cached for this message."""
    return bool(days) and m["ts"] < time.time() - days * 86400


def refuse_swept_forward(m, days: int) -> None:
    """A forward without a gateway id can't be fetched again: for an old one the swept copy was the only one."""
    if m["id"].startswith("fwd-") and expired(m, days):
        raise err(410, EXPIRED)


def fetch_failed(e: OpenWAError, m, days: int) -> HTTPException:
    """What to answer when the gateway did not hand over a message's media."""
    if e.status != 404:
        return err(502, "media unavailable")
    if expired(m, days):
        return err(410, EXPIRED)
    return err(404, "media unavailable")


def register(app, c) -> None:
    # shared state and helpers from create_app() in app.py
    own_chat = c.own_chat
    own_message = c.own_message
    require_gateway_id = c.require_gateway_id
    settings = c.settings
    user = c.user
    wa = c.wa

    async def raw_media(u, m, cap: int | None = None) -> bytes:
        """The original bytes, cached as .raw. With CAP, a bigger original is refused (413) without
        being kept: a cached copy over the cap is removed, a download stops as soon as it passes it."""
        p = media.cache_path(settings.media_dir, u["id"], m["id"], ".raw")
        try:
            if cap is not None and p.stat().st_size > cap:
                p.unlink(missing_ok=True)
                raise err(413, TOO_BIG)
            return p.read_bytes()
        except FileNotFoundError:
            pass  # not cached, or the age sweep just removed it from its own thread
        refuse_swept_forward(m, settings.media_days)
        require_gateway_id(m)
        try:
            raw, _ = await wa.media(u["session_id"], m["chat_id"], m["id"], limit=cap)
        except MediaTooBig:
            raise err(413, TOO_BIG)
        except OpenWAError as e:
            raise fetch_failed(e, m, settings.media_days)
        p.write_bytes(raw)
        return raw

    @app.get("/emoji/{name}.png")
    async def emoji_png(name: str, s: int = Query(32, ge=8, le=96), u=Depends(user)):
        """Any emoji the app doesn't carry itself, as a picture (the phone's font has none)."""
        e = emoji.from_key(name)
        if e is None:
            raise err(404, "not found")
        size = next((a for a in emoji.SIZES if s <= a), emoji.SIZES[-1])
        cache = {"Cache-Control": "public, max-age=31536000"}
        out = settings.media_dir / "emoji" / f"{name}.{size}.png"
        if out.exists():
            return FileResponse(out, media_type="image/png", headers=cache)
        png = await asyncio.to_thread(emoji.render, e, size)
        if png is None:
            raise err(404, "no picture for that emoji")
        out.parent.mkdir(parents=True, exist_ok=True)
        # canonical names with a picture are a few thousand; the cap keeps the disk bounded regardless
        if sum(1 for _ in out.parent.iterdir()) < emoji.CACHE_MAX:
            out.write_bytes(png)
        return Response(png, media_type="image/png", headers=cache)

    @app.get("/avatar/{chat}")
    async def avatar(chat: str, s: int = Query(48, ge=16, le=200), u=Depends(user)):
        own_chat(u["id"], chat)
        size = next((a for a in media.AVATAR_SIZES if s <= a), media.AVATAR_SIZES[-1])
        out = media.cache_path(settings.media_dir, u["id"], "avatar:" + chat, f".{size}.png")
        none = out.with_suffix(".none")
        fresh = lambda p: p.exists() and time.time() - p.stat().st_mtime < AVATAR_TTL  # noqa: E731
        if fresh(none):
            raise err(404, "no picture")
        if not fresh(out):
            if not u["session_id"] or u["state"] != "ready":
                raise err(404, "no picture")
            try:
                raw = await wa.picture(u["session_id"], chat)
            except OpenWAError:
                if out.exists():  # stale beats nothing while WhatsApp is unreachable
                    return FileResponse(out, media_type="image/png", headers={"Cache-Control": "private, max-age=3600"})
                raise err(503, "gateway unavailable")
            if not raw:
                none.touch()
                out.unlink(missing_ok=True)
                raise err(404, "no picture")
            try:
                out.write_bytes(await asyncio.to_thread(media.avatar, raw, size))
            except Exception as e:
                log.warning("avatar convert failed: %s", e)
                none.touch()
                raise err(404, "no picture")
            none.unlink(missing_ok=True)
        return FileResponse(out, media_type="image/png", headers={"Cache-Control": "private, max-age=3600"})

    # -- media -------------------------------------------------------------
    @app.get("/media/{mid}")
    async def media_image(mid: str, w: int = Query(320, ge=32, le=2000), u=Depends(user)):
        m = own_message(u["id"], mid)
        if m["type"] not in ("image", "sticker"):
            raise err(404, "not found")
        width = media.pick_width(w)
        sticker = m["type"] == "sticker"
        out = media.cache_path(settings.media_dir, u["id"], mid, f".{width}.{'png' if sticker else 'jpg'}")
        if not out.exists():
            raw = await raw_media(u, m)
            try:
                data, _ = await asyncio.to_thread(media.shrink_image, raw, width, sticker)
            except Exception as e:
                log.warning("image convert failed: %s", e)
                raise err(415, "unsupported image")
            out.write_bytes(data)
        return FileResponse(out, media_type="image/png" if sticker else "image/jpeg", headers={"Cache-Control": MEDIA_CACHE})

    def kind_of(m) -> tuple[str, dict]:
        """The W5 kind of a live message. Only `type: other` rows carry one; a deleted, revoked or
        view-once message never yields a kind the media routes would serve."""
        if m["type"] != "other" or m["deleted"]:
            return "", {}
        try:
            extra = json.loads(m["extra"] or "{}")
        except ValueError:
            return "", {}
        kind = str(extra.get("kind") or "")
        return ("", {}) if kind == "viewonce" else (kind, extra)

    async def capped_raw(u, m, cap: int) -> bytes:
        """The original bytes, refused before download when WhatsApp already said it is too big."""
        _, extra = kind_of(m)
        size = (extra.get("video") or extra.get("file") or {}).get("size") or 0
        if size > cap:
            raise err(413, TOO_BIG)
        return await raw_media(u, m, cap)

    async def video_source(u, m) -> Path:
        kind, _ = kind_of(m)
        if kind not in ("video", "gif"):
            raise err(404, "not found")
        await capped_raw(u, m, media.MAX_VIDEO_SOURCE)
        return media.cache_path(settings.media_dir, u["id"], m["id"], ".raw")

    @app.get("/media/{mid}/video")
    async def media_video(mid: str, u=Depends(user)):
        """360p H.264 MP4 the phone hands to its own player (W5). Big clips: 413, open on the phone."""
        m = own_message(u["id"], mid)
        out = media.cache_path(settings.media_dir, u["id"], mid, ".360.mp4")
        if not out.exists():
            src = await video_source(u, m)
            try:
                await media.to_phone_video(src, out)
            except RuntimeError as e:
                log.warning("%s", e)
                raise err(415, "unsupported video")
        return FileResponse(out, media_type="video/mp4", headers={"Cache-Control": MEDIA_CACHE})

    @app.get("/media/{mid}/thumb")
    async def media_thumb(mid: str, u=Depends(user)):
        m = own_message(u["id"], mid)
        out = media.cache_path(settings.media_dir, u["id"], mid, ".thumb.jpg")
        if not out.exists():
            src = await video_source(u, m)
            try:
                await media.video_thumb(src, out)
            except RuntimeError as e:
                log.warning("%s", e)
                raise err(415, "unsupported video")
        return FileResponse(out, media_type="image/jpeg", headers={"Cache-Control": MEDIA_CACHE})

    @app.get("/media/{mid}/file")
    async def media_file(mid: str, u=Depends(user)):
        """A document as sent, with a name the phone can save it under (Content-Disposition)."""
        m = own_message(u["id"], mid)
        kind, extra = kind_of(m)
        if kind != "file":
            raise err(404, "not found")
        raw = await capped_raw(u, m, media.MAX_FILE_BYTES)
        info = extra.get("file") or {}
        name = media.safe_filename(str(info.get("name") or "file"), str(info.get("mime") or ""))
        ascii_name = name.encode("ascii", "replace").decode().replace("?", "_")
        disposition = f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(name)}"
        # Never let the phone or a browser sniff a document into something it runs.
        return Response(raw, media_type="application/octet-stream",
                        headers={"Content-Disposition": disposition, "X-Content-Type-Options": "nosniff",
                                 "Cache-Control": MEDIA_CACHE})

    @app.get("/media/{mid}/preview")
    async def media_preview(mid: str, u=Depends(user)):
        """The picture of a link preview card, when the relay found one (message has preview.thumb)."""
        own_message(u["id"], mid)
        p = media.cache_path(settings.media_dir, u["id"], "preview:" + mid, ".jpg")
        if not p.exists():
            raise err(404, "not found")
        return FileResponse(p, media_type="image/jpeg", headers={"Cache-Control": MEDIA_CACHE})

    @app.get("/media/{mid}/audio")
    async def media_audio(mid: str, u=Depends(user)):
        m = own_message(u["id"], mid)
        if m["type"] != "audio":
            raise err(404, "not found")
        out = media.cache_path(settings.media_dir, u["id"], mid, ".m4a")
        if not out.exists():
            raw = await raw_media(u, m)
            src = media.cache_path(settings.media_dir, u["id"], mid, ".raw")
            if not src.exists():
                src.write_bytes(raw)
            try:
                await media.to_m4a(src, out)
            except RuntimeError as e:
                log.warning("%s", e)
                raise err(415, "unsupported audio")
        return FileResponse(out, media_type="audio/mp4", headers={"Cache-Control": MEDIA_CACHE})
