"""Pictures and sound for the phone: emoji, avatars, message images and voice notes."""

from __future__ import annotations

import asyncio
import time

from fastapi import Depends, Query
from fastapi.responses import FileResponse, Response

from .. import emoji, media
from ..app import err, log
from ..openwa import OpenWAError

AVATAR_TTL = 24 * 3600
MEDIA_CACHE = "private, max-age=604800"


def register(app, c) -> None:
    # shared state and helpers from create_app() in app.py
    own_chat = c.own_chat
    own_message = c.own_message
    require_gateway_id = c.require_gateway_id
    settings = c.settings
    user = c.user
    wa = c.wa

    async def raw_media(u, m) -> bytes:
        p = media.cache_path(settings.media_dir, u["id"], m["id"], ".raw")
        if p.exists():
            return p.read_bytes()
        require_gateway_id(m)
        try:
            raw, _ = await wa.media(u["session_id"], m["chat_id"], m["id"])
        except OpenWAError as e:
            raise err(404 if e.status == 404 else 502, "media unavailable")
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
