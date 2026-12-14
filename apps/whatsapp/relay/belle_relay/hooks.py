"""Gateway -> relay: the signed webhook and what each event does to the database."""

from __future__ import annotations

import asyncio
import hmac
import json
import time

from fastapi import Header, Request
from hashlib import sha256

from . import convert, media
from .app import MAX_HOOK_BODY, STATE_OF, err, log
from .openwa import OpenWAError
from .routes.chats import CHAT_SYNC_LIMIT

ARCHIVE_CHECK_TIMEOUT = 5  # seconds; the gateway is waiting for the webhook to answer
MESSAGE_SENT = "message.sent"
ONE_MESSAGE = "SELECT * FROM messages WHERE user_id=? AND id=?"


def register(app, c) -> None:
    # shared state and helpers: the Relay in app.py
    archive_gen = c.archive_gen
    bump_ack = c.bump_ack
    chat_event = c.chat_event
    db = c.db
    emit = c.emit
    emit_message = c.emit_message
    forget_media = c.forget_media
    learn_phone = c.learn_phone
    queue_preview = c.queue_preview
    reactor_number = c.reactor_number
    recheck_state_later = c.recheck_state_later
    recording = c.recording
    save_inline_media = c.save_inline_media
    send_locks = c.send_locks
    set_reaction = c.set_reaction
    set_state = c.set_state
    settings = c.settings
    touch_chat = c.touch_chat
    upsert_message = c.upsert_message
    wa = c.wa

    # -- OpenWA webhooks -----------------------------------------------------
    @app.post("/hook/{uid}")
    async def hook(uid: int, request: Request, x_openwa_signature: str = Header(default="")):
        # capped before reading: the signature is checked over the body, but an
        # oversized one must be refused (413) without being read into memory
        raw = await c.read_capped(request, MAX_HOOK_BODY)
        u = db.user(uid)
        if not u or u["revoked"] == 1:
            raise err(404, "not found")
        want = "sha256=" + hmac.new(u["hook_secret"].encode(), raw, sha256).hexdigest()
        if not hmac.compare_digest(want, x_openwa_signature):
            raise err(401, "bad signature")
        try:
            payload = json.loads(raw)
        except ValueError:
            raise err(400, "bad json")
        if not isinstance(payload, dict):
            raise err(400, "bad json")
        if payload.get("sessionId") != u["session_id"]:
            return {"ok": False}
        event, data = payload.get("event", ""), payload.get("data") or {}
        if not isinstance(data, dict):
            data = {}
        db.x("UPDATE users SET last_hook=? WHERE id=?", (int(time.time()), uid))
        if recording:
            try:
                recording.hook(event, payload)
            except OSError as e:
                log.warning("recording failed: %s", e)
        if u["revoked"] == 2 and not (
            event == "session.authenticated" or (event == "session.status" and data.get("status") == "ready")
        ):
            raise err(404, "not found")
        delivery = payload.get("deliveryId") or ""
        if delivery:
            if db.one("SELECT 1 FROM deliveries WHERE id=?", (delivery,)):
                return {"ok": True, "dup": True}
            db.x("INSERT INTO deliveries (id, ts) VALUES (?,?)", (delivery, int(time.time())))
        try:
            if event == MESSAGE_SENT and data.get("isForwarded") is True:
                # A forwarded echo can arrive before the forward request returns its empty ID.
                async with send_locks[uid]:
                    handle_event(uid, event, data)
            else:
                if event == "message.reaction" and data.get("messageId") and data.get("senderId"):
                    await learn_phone(u)
                if event == "message.received":
                    await refresh_archived(u, data)
                handle_event(uid, event, data)
        except Exception as e:  # noqa: BLE001 - a malformed event must not 500 the gateway (it would retry forever)
            log.warning("hook event %r dropped: %s: %s", event, type(e).__name__, e)
        return {"ok": True}

    async def refresh_archived(u, data: dict) -> None:
        """The phone stays quiet for archived chats, and chats.archived is only as new as its last /chats:
        ask the gateway whether the chat is still archived. Without an answer it stays as it was."""
        if data.get("kind", "individual") not in convert.SHOWN_KINDS or not data.get("id"):
            return
        chat = convert.message_row(data)["chat_id"]
        if not db.one("SELECT 1 FROM chats WHERE user_id=? AND id=? AND archived=1", (u["id"], chat)):
            return
        try:
            async with asyncio.timeout(ARCHIVE_CHECK_TIMEOUT):
                while True:
                    gen = archive_gen[u["id"]]
                    listed = await wa.chats(u["session_id"], CHAT_SYNC_LIMIT)
                    if archive_gen[u["id"]] == gen:
                        break
                    # /chats wrote newer state meanwhile; retry within the same deadline.
        except (OpenWAError, asyncio.TimeoutError) as e:
            log.warning("archive check failed: %s", type(e).__name__)
            return
        if any(x.get("id") == chat and not x.get("archived") for x in listed):
            db.x("UPDATE chats SET archived=0 WHERE user_id=? AND id=?", (u["id"], chat))

    def reconcile_forward(uid: int, row: dict) -> None:
        # OpenWA's echo identifies a forwarded copy but carries no request key. Only claim
        # an unambiguous candidate with the same destination, content and nearby send time.
        real_id = row["id"]
        existing = db.one("SELECT client_id FROM messages WHERE user_id=? AND id=?", (uid, real_id))
        if existing and existing["client_id"]:
            return
        candidates = db.q(
            """SELECT id, client_id, deleted FROM messages WHERE user_id=? AND chat_id=? AND id LIKE 'fwd-%'
               AND type=? AND body=? AND from_me=1 AND client_id IS NOT NULL AND ts BETWEEN ? AND ? LIMIT 2""",
            (uid, row["chat_id"], row["type"], row["body"], row["ts"] - 15, row["ts"] + 15),
        )
        if len(candidates) != 1:
            return
        pending = candidates[0]
        old_id = pending["id"]
        if existing:
            db.x("DELETE FROM messages WHERE user_id=? AND id=?", (uid, old_id))
            db.x("UPDATE messages SET client_id=?, deleted=MAX(deleted, ?) WHERE user_id=? AND id=?",
                 (pending["client_id"], pending["deleted"], uid, real_id))
        else:
            db.x("UPDATE messages SET id=? WHERE user_id=? AND id=?", (real_id, uid, old_id))
        cached = media.cache_path(settings.media_dir, uid, old_id, ".raw")
        try:
            if cached.exists():
                target = media.cache_path(settings.media_dir, uid, real_id, ".raw")
                if not target.exists():
                    cached.replace(target)
                else:
                    cached.unlink()
        except OSError as e:
            log.warning("could not move cached forwarded media: %s", e)

    def handle_event(uid: int, event: str, data: dict) -> None:
        if event in ("message.received", MESSAGE_SENT):
            if data.get("kind", "individual") not in convert.SHOWN_KINDS or not data.get("id"):
                return
            row = convert.message_row(data)
            if event == MESSAGE_SENT:
                row["from_me"], row["ack"] = 1, "sent"
            if not row["chat_id"]:
                return
            if event == MESSAGE_SENT and data.get("isForwarded") is True:
                reconcile_forward(uid, row)
            new = upsert_message(uid, row)
            if row["from_me"]:
                bump_ack(uid, row["id"], "sent")
            save_inline_media(uid, row["id"], data)
            if new or event == MESSAGE_SENT:  # own texts sent from this phone exist before their hook
                queue_preview(uid, row)
            touch_chat(uid, row["chat_id"], data.get("kind", "individual"), row, new and not row["from_me"])
            c = db.one("SELECT name, archived FROM chats WHERE user_id=? AND id=?", (uid, row["chat_id"]))
            if c and not c["name"] and not data.get("isGroup") and row["author_name"] and not row["from_me"]:
                db.x("UPDATE chats SET name=? WHERE user_id=? AND id=?", (row["author_name"], uid, row["chat_id"]))
            m = db.one(ONE_MESSAGE, (uid, row["id"]))
            if not m["deleted"]:
                out = convert.message_out(m)
                out["new"] = new
                out["archived"] = bool(c and c["archived"])
                emit(uid, "msg", out)
            chat_event(uid, row["chat_id"])
        elif event in ("message.ack", "message.failed"):
            # VERIFY-LIVE: ack payload names (messageId|id, status values sent/delivered/read/failed)
            mid = data.get("messageId") or data.get("id")
            status = data.get("status") or ("failed" if event == "message.failed" else "")
            changed = bump_ack(uid, mid, status)
            if changed:
                emit(uid, "ack", changed)
        elif event == "message.revoked":
            mid = data.get("revokedId") or data.get("id")  # VERIFY-LIVE
            m = db.one(ONE_MESSAGE, (uid, mid))
            if m:
                db.x("UPDATE messages SET type='other', body='This message was deleted' WHERE user_id=? AND id=?", (uid, mid))
                forget_media(uid, mid)
                emit(uid, "msg", convert.message_out(db.one(ONE_MESSAGE, (uid, mid))))
        elif event == "message.edited":
            mid = data.get("messageId")  # VERIFY-LIVE: messageId + body
            m = db.one(ONE_MESSAGE, (uid, mid))
            if m and m["type"] in ("text", "image"):
                db.x("UPDATE messages SET body=?, edited=1 WHERE user_id=? AND id=?", ((data.get("body") or "")[:8000], uid, mid))
                emit(uid, "msg", convert.message_out(db.one(ONE_MESSAGE, (uid, mid))))
        elif event == "message.reaction":
            mid, sender = data.get("messageId") or "", str(data.get("senderId") or "")  # VERIFY-LIVE
            reaction = data.get("reaction") or ""
            if not mid or not sender or not isinstance(reaction, str) or len(reaction) > 16:
                return
            own = db.user(uid)["phone"]
            who = "me" if own and reactor_number(sender) == own else sender
            if set_reaction(uid, mid, who, reaction):
                emit_message(uid, mid)
        elif event == "presence.update":
            typing_event(uid, data)
        elif event == "session.status":
            state = STATE_OF.get(data.get("status", ""), "unlinked")  # VERIFY-LIVE: status names
            if state == "unlinked" and db.user(uid)["state"] == "ready":
                # WhatsApp dropped a working link: the strongest sign of trouble with a number. `admin watch`.
                db.watch(uid, "logout")
                log.warning("user %d: the gateway reports the WhatsApp session ended", int(uid))
            set_state(uid, state)
            if state == "connecting":
                recheck_state_later(uid)
        elif event == "session.authenticated":
            set_state(uid, "ready")
        elif event == "session.disconnected":
            db.watch(uid, "disconnect")
            set_state(uid, "connecting")
            recheck_state_later(uid)

    def typing_event(uid: int, data: dict) -> None:
        """presence.update -> a short-lived `typing` event: {chat, state: typing|recording|"", who}."""
        chat = data.get("chatId") or ""
        if not chat or not db.one("SELECT 1 FROM chats WHERE user_id=? AND id=?", (uid, chat)):
            return
        # VERIFY-LIVE: presence.update shape (chatId, participants[].id/state composing|recording)
        active = [p for p in data.get("participants") or [] if isinstance(p, dict)
                  and p.get("state") in ("composing", "recording")]
        if not active:
            emit(uid, "typing", {"chat": chat, "state": "", "who": ""})
            return
        p = active[0]
        who = ""
        if chat.endswith("@g.us"):
            pid = str(p.get("id") or "")
            r = db.one("""SELECT author_name FROM messages WHERE user_id=? AND chat_id=? AND author=? AND author_name!=''
                          ORDER BY ts DESC LIMIT 1""", (uid, chat, pid))
            who = (r["author_name"] if r else convert.number_of(pid)).split(" ")[0]
        emit(uid, "typing", {"chat": chat, "state": "recording" if p["state"] == "recording" else "typing", "who": who})
