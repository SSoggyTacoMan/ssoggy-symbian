"""Sending (text, voice, photo) and actions on a message (delete, react, edit, forward).
Every send passes charge() in app.py: the one send budget."""

from __future__ import annotations

import asyncio
import json
import re
import time

from fastapi import Depends, Request
from fastapi.responses import JSONResponse

from .. import convert, media
from ..app import MAX_PHOTO_UPLOAD, err, log
from ..openwa import OpenWAError

CLIENT_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
MAX_TEXT = 4096
MAX_VOICE_UPLOAD = 2_000_000   # ~5 min of AMR, ~2 min of AAC from the phone recorder
MAX_CAPTION = 1024
EDIT_WINDOW = 15 * 60          # WhatsApp lets you edit a message for 15 minutes
DELETE_WINDOW = 2 * 86400      # and unsend it for about two days


def register(app, c) -> None:
    # shared state and helpers from create_app() in app.py
    charge = c.charge
    chat_event = c.chat_event
    db = c.db
    emit = c.emit
    emit_message = c.emit_message
    forget_media = c.forget_media
    learn_phone = c.learn_phone
    linked_now = c.linked_now
    own_chat = c.own_chat
    own_message = c.own_message
    refresh_preview = c.refresh_preview
    require_gateway_id = c.require_gateway_id
    require_number = c.require_number
    send_locks = c.send_locks
    set_reaction = c.set_reaction
    settings = c.settings
    touch_chat = c.touch_chat
    upsert_message = c.upsert_message
    user = c.user
    wa = c.wa

    async def limited_send(u, chat: str, cid: str, kind: str, body: str, call, keep: bytes | None = None,
                           reply_to: str = "", forwarded: bool = False, number: str = ""):
        """Everything that goes out to WhatsApp passes here: existing chats only, linked accounts only,
        one send at a time per key, idempotent per client_id, and the per-key rate limits."""
        uid = u["id"]
        if not isinstance(cid, str) or not CLIENT_ID_RE.match(cid):
            raise err(400, "client_id required")
        own_chat(uid, chat)  # only chats that already exist: no messaging new numbers
        if not await linked_now(u):
            raise err(409, "account not linked")
        u = db.user(uid)

        async with send_locks[uid]:
            dup = db.one("SELECT * FROM messages WHERE user_id=? AND client_id=?", (uid, cid))
            if dup:
                return JSONResponse(convert.message_out(dup), status_code=200)
            await require_number(u, number)
            quoted = ""
            if reply_to:
                if not isinstance(reply_to, str):
                    raise err(400, "bad reply_to")
                q = own_message(uid, reply_to)
                if q["chat_id"] != chat:
                    raise err(400, "reply_to is in another chat")
                require_gateway_id(q)
                quoted = convert.snippet(q["type"], q["body"])[:300]
            now = charge(uid)
            try:
                res = await call(f"belle-{uid}-{cid}")  # VERIFY-LIVE: reply has messageId (empty for forward) and timestamp
            except OpenWAError as e:
                log.warning("send failed: %s", e)
                raise err(502, "WhatsApp did not accept the message, try again")
            mid = f"fwd-{cid}" if forwarded and not res.get("messageId") else res["messageId"]
            row = {
                "id": mid, "chat_id": chat, "from_me": 1, "author": "", "author_name": "",
                "type": kind, "body": body, "ts": int(res.get("timestamp") or now), "ack": "pending",
                "mime": "", "quoted": quoted,
            }
            if keep is not None:  # our own copy, so it shows and plays without a round trip to WhatsApp
                media.cache_path(settings.media_dir, uid, row["id"], ".raw").write_bytes(keep)
            upsert_message(uid, row, cid)
        touch_chat(uid, chat, "individual", row, False)
        m = db.one("SELECT * FROM messages WHERE user_id=? AND id=?", (uid, row["id"]))
        out = convert.message_out(m)
        emit(uid, "msg", out)
        chat_event(uid, chat)
        return out

    async def read_upload(request: Request, limit: int) -> bytes:
        size = int(request.headers.get("content-length") or 0)
        if size > limit:
            raise err(413, "too large")
        data = bytearray()
        async for chunk in request.stream():
            data += chunk
            if len(data) > limit:
                raise err(413, "too large")
        if not data:
            raise err(400, "empty upload")
        return bytes(data)

    @app.post("/messages", status_code=202)
    async def send(request: Request, u=Depends(user)):
        try:
            body = await request.json()
        except json.JSONDecodeError:
            raise err(400, "bad json")
        chat, text, cid = body.get("chat", ""), body.get("text", ""), body.get("client_id", "")
        reply_to = body.get("reply_to") or ""
        if not isinstance(text, str) or not text.strip() or len(text) > MAX_TEXT:
            raise err(400, f"text must be 1-{MAX_TEXT} characters")
        return await limited_send(u, chat, cid, "text", text,
                                  lambda idem: wa.send_text(u["session_id"], chat, text, idem, reply_to),
                                  reply_to=reply_to, number=str(body.get("number") or ""))

    @app.post("/messages/voice", status_code=202)
    async def send_voice(request: Request, chat: str, client_id: str, number: str = "", u=Depends(user)):
        """Body: the phone's recording (AMR, AAC or WAV). Sent as a WhatsApp voice note."""
        if not CLIENT_ID_RE.match(client_id):
            raise err(400, "client_id required")
        own_chat(u["id"], chat)
        raw = await read_upload(request, MAX_VOICE_UPLOAD)
        src = settings.media_dir / str(u["id"]) / f"up-{client_id}.rec"
        dst = src.with_suffix(".ogg")
        src.parent.mkdir(parents=True, exist_ok=True)
        try:
            src.write_bytes(raw)
            await media.to_voice_note(src, dst)
            ogg = dst.read_bytes()
        except RuntimeError as e:
            log.warning("%s", e)
            raise err(415, "unsupported recording")
        finally:
            src.unlink(missing_ok=True)
            dst.unlink(missing_ok=True)
        return await limited_send(u, chat, client_id, "audio", "",
                                  lambda idem: wa.send_voice(u["session_id"], chat, ogg, idem), keep=ogg,
                                  number=number)

    @app.post("/messages/photo", status_code=202)
    async def send_photo(request: Request, chat: str, client_id: str, caption: str = "", number: str = "",
                         u=Depends(user)):
        """Body: a JPEG/PNG from the phone. Shrunk to 1600 px and stripped of EXIF before it goes out."""
        if not CLIENT_ID_RE.match(client_id):
            raise err(400, "client_id required")
        own_chat(u["id"], chat)
        if len(caption) > MAX_CAPTION:
            raise err(400, "caption too long")
        raw = await read_upload(request, MAX_PHOTO_UPLOAD)
        try:
            jpeg = await asyncio.to_thread(media.photo_for_send, raw)
        except Exception as e:
            log.warning("photo convert failed: %s", e)
            raise err(415, "unsupported image")
        return await limited_send(u, chat, client_id, "image", caption,
                                  lambda idem: wa.send_image(u["session_id"], chat, jpeg, caption, idem), keep=jpeg,
                                  number=number)

    @app.delete("/messages/{mid}")
    async def delete_message(mid: str, everyone: bool = False, u=Depends(user)):
        """Default: gone from this phone only. everyone=true: unsent in WhatsApp too (own messages,
        within WhatsApp's time limit), leaving "You deleted this message" like the official app."""
        m = own_message(u["id"], mid)
        if not everyone:
            db.x("UPDATE messages SET deleted=1 WHERE user_id=? AND id=?", (u["id"], mid))
            forget_media(u["id"], mid)
            emit(u["id"], "del", {"id": mid, "chat": m["chat_id"]})
            return {"ok": True}
        if not m["from_me"]:
            raise err(403, "only your own messages can be deleted for everyone")
        if time.time() - m["ts"] > DELETE_WINDOW:
            raise err(409, "too old to delete for everyone")
        await act(u, m, lambda: wa.delete_for_everyone(u["session_id"], m["chat_id"], mid))
        db.x("UPDATE messages SET type='other', body='You deleted this message', reactions='{}' "
             "WHERE user_id=? AND id=?", (u["id"], mid))
        forget_media(u["id"], mid)
        out = emit_message(u["id"], mid)
        if refresh_preview(u["id"], m["chat_id"], mid):
            chat_event(u["id"], m["chat_id"])
        return out

    @app.post("/messages/{mid}/star")
    async def star(mid: str, request: Request, u=Depends(user)):
        """{"on": true|false}. Stars live on the relay only: nothing is sent to WhatsApp, so this is not a
        send and does not touch the send budget (W6)."""
        m = own_message(u["id"], mid)
        try:
            on = (await request.json()).get("on")
        except (ValueError, AttributeError):
            on = None
        if not isinstance(on, bool):
            raise err(400, "on must be true or false")
        db.x("UPDATE messages SET starred=? WHERE user_id=? AND id=?", (int(time.time()) if on else 0, u["id"], mid))
        return emit_message(u["id"], m["id"])

    @app.post("/messages/{mid}/react")
    async def react(mid: str, request: Request, u=Depends(user)):
        """{"emoji": "👍"}; an empty emoji takes our reaction away."""
        m = own_message(u["id"], mid)
        reaction = (await json_body(request)).get("emoji", "")
        if not isinstance(reaction, str) or len(reaction) > 16 or any(c.isspace() for c in reaction):
            raise err(400, "bad emoji")
        if m["type"] == "other":
            raise err(409, "can't react to this message")
        await learn_phone(u)
        await act(u, m, lambda: wa.react(u["session_id"], m["chat_id"], mid, reaction))
        set_reaction(u["id"], mid, "me", reaction)
        return emit_message(u["id"], mid)

    @app.post("/messages/{mid}/edit")
    async def edit(mid: str, request: Request, u=Depends(user)):
        """{"text": "..."}: own text messages, within WhatsApp's 15 minutes."""
        m = own_message(u["id"], mid)
        text = (await json_body(request)).get("text", "")
        if not isinstance(text, str) or not text.strip() or len(text) > MAX_TEXT:
            raise err(400, f"text must be 1-{MAX_TEXT} characters")
        if not m["from_me"] or m["type"] != "text":
            raise err(403, "only your own text messages can be edited")
        if time.time() - m["ts"] > EDIT_WINDOW:
            raise err(409, "too old to edit")
        await act(u, m, lambda: wa.edit(u["session_id"], m["chat_id"], mid, text))
        changed = db.changed("UPDATE messages SET body=?, edited=1 WHERE user_id=? AND id=? AND type='text' AND deleted=0",
                             (text, u["id"], mid))
        if changed and refresh_preview(u["id"], m["chat_id"], mid):
            chat_event(u["id"], m["chat_id"])
        return emit_message(u["id"], mid)

    @app.post("/messages/{mid}/forward", status_code=202)
    async def forward(mid: str, request: Request, u=Depends(user)):
        """{"to": chat, "client_id": ...}: to a chat that already exists, like every other send."""
        m = own_message(u["id"], mid)
        body = await json_body(request)
        to, cid = body.get("to", ""), body.get("client_id", "")
        if m["type"] not in ("text", "image", "audio", "sticker"):
            raise err(409, "can't forward this message")
        if not isinstance(to, str):
            raise err(400, "bad chat")
        require_gateway_id(m)
        keep = media.cache_path(settings.media_dir, u["id"], mid, ".raw")
        return await limited_send(u, to, cid, m["type"], m["body"],
                                  lambda idem: wa.forward(u["session_id"], m["chat_id"], mid, to, idem),
                                  keep=keep.read_bytes() if keep.exists() else None, forwarded=True)

    async def json_body(request: Request) -> dict:
        try:
            body = await request.json()
        except json.JSONDecodeError:
            raise err(400, "bad json")
        if not isinstance(body, dict):
            raise err(400, "bad json")
        return body

    async def act(u, m, call) -> None:
        """A reaction, edit or delete: linked accounts only, and it counts against the send limits."""
        uid = u["id"]
        if not await linked_now(u):
            raise err(409, "account not linked")
        require_gateway_id(m)
        async with send_locks[uid]:
            charge(uid)
            try:
                await call()
            except OpenWAError as e:
                log.warning("message action failed: %s", e)
                raise err(502, "WhatsApp did not accept that, try again")
