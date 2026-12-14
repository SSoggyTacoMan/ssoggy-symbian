"""Chats, the message window and search."""

from __future__ import annotations

import json
import time

from fastapi import Depends, Query, Request

from .. import convert, openwa
from ..app import err, log
from ..openwa import OpenWAError

PRESENCE_RENEW = 60             # re-subscribe a chat's typing updates at most once a minute
TYPING_GAP = 4.0                # the same typing state for the same chat at most every 4 s
TYPING_MIN_GAP = 1.0            # per-user gap for typing and recording; paused can clear immediately
MAX_SEARCH = 64
GROUP_TTL = 600
MAX_STARRED = 200
CHAT_SYNC_LIMIT = 500          # the gateway counts archived chats here too, and they can be many


def register(app, c) -> None:
    # shared state and helpers: the Relay in app.py
    archive_gen = c.archive_gen
    chat_event = c.chat_event
    db = c.db
    emit = c.emit
    linked_now = c.linked_now
    own_chat = c.own_chat
    spawn = c.spawn
    upsert_message = c.upsert_message
    user = c.user
    wa = c.wa

    presence_subs: dict[tuple[int, str], float] = {}
    group_cache: dict[tuple[int, str], tuple[float, dict]] = {}

    typing_sent: dict[int, tuple[str, str, float]] = {}

    # -- chats -------------------------------------------------------------
    @app.get("/chats")
    async def chats(u=Depends(user)):
        uid = u["id"]
        if u["session_id"] and u["state"] == "ready":
            try:
                for c in await wa.chats(u["session_id"], CHAT_SYNC_LIMIT):
                    # VERIFY-LIVE: chat fields kind/archived/lastMessage*/unreadCount/muted
                    if c.get("kind") not in convert.SHOWN_KINDS:
                        continue
                    lt = c.get("lastMessageType") or "text"
                    snippet = convert.label(lt, c.get("lastMessage") or "") if c.get("lastMessage") or lt != "text" else ""
                    db.x(
                        """INSERT INTO chats (user_id, id, name, kind, ts, snippet, snippet_type, unread, muted, archived)
                           VALUES (?,?,?,?,?,?,?,?,?,?)
                           ON CONFLICT(user_id, id) DO UPDATE SET name=excluded.name, kind=excluded.kind,
                             ts=MAX(ts, excluded.ts),
                             snippet=CASE WHEN excluded.ts>=ts AND excluded.snippet!='' THEN excluded.snippet ELSE snippet END,
                             snippet_type=CASE WHEN excluded.ts>=ts THEN excluded.snippet_type ELSE snippet_type END,
                             unread=MAX(excluded.unread, 0), archived=excluded.archived,
                             hidden=CASE WHEN excluded.ts>hidden AND hidden>0 THEN 0 ELSE hidden END""",
                        (uid, c["id"], c.get("name") or "", c.get("kind"), int(c.get("timestamp") or 0),
                         snippet[:200], convert.phone_type(lt), int(c.get("unreadCount") or 0),
                         1 if c.get("muted") else 0, 1 if c.get("archived") else 0),
                    )
                archive_gen[uid] += 1
            except OpenWAError as e:
                log.warning("chat refresh failed: %s", e)

        def listed(archived: int, limit: int) -> list[dict]:
            rows = db.q("SELECT * FROM chats WHERE user_id=? AND hidden=0 AND archived=? ORDER BY ts DESC LIMIT ?",
                        (uid, archived, limit))
            return [convert.chat_out(r) for r in rows]

        # Two lists, so a pile of archived chats can't push live ones out of the first 150. A phone app
        # from before archived chats reads only "chats", which still leaves them out.
        return {"chats": listed(0, 150), "archived": listed(1, 100)}

    @app.post("/chats/{chat}/read")
    async def chat_read(chat: str, u=Depends(user)):
        own_chat(u["id"], chat)
        db.x("UPDATE chats SET unread=0, marked_unread=0 WHERE user_id=? AND id=?", (u["id"], chat))
        if await linked_now(u):
            try:
                await wa.mark_read(u["session_id"], chat)
            except OpenWAError as e:
                log.info("mark_read: %s", e)
        chat_event(u["id"], chat)
        return {"ok": True}

    @app.post("/chats/{chat}/unread")
    async def chat_unread(chat: str, u=Depends(user)):
        """Mark as unread: the dot stays until the chat is opened again, here and in WhatsApp."""
        own_chat(u["id"], chat)
        db.x("UPDATE chats SET marked_unread=1 WHERE user_id=? AND id=?", (u["id"], chat))
        if await linked_now(u):
            spawn(wa.mark_unread(u["session_id"], chat), "mark_unread")
        chat_event(u["id"], chat)
        return {"ok": True}

    @app.post("/chats/{chat}/typing")
    async def chat_typing(chat: str, request: Request, u=Depends(user)):
        """Our own "typing..." / "recording audio..." in the chat, or `paused` to clear it. Not a message,
        so it doesn't count against the send limits, but it is throttled so a keyboard can't flood WhatsApp."""
        own_chat(u["id"], chat)
        try:
            state = str((await request.json()).get("state", ""))
        except (json.JSONDecodeError, AttributeError):
            state = ""
        if state not in openwa.CHAT_STATES:
            raise err(400, "state must be typing, recording or paused")
        if u["state"] != "ready":
            return {"ok": False}
        now = time.monotonic()
        last_chat, last_state, last_t = typing_sent.get(u["id"], ("", "", -1e9))
        # "paused" may skip the 1 s gap only to clear a start we just sent in this chat; any other
        # paused (another chat, a repeat) is throttled like the rest, so alternating can't flood
        clears_start = state == "paused" and last_chat == chat and last_state in ("typing", "recording")
        if ((not clears_start and now - last_t < TYPING_MIN_GAP)
                or (last_chat == chat and last_state == state and now - last_t < TYPING_GAP)):
            return {"ok": True, "skipped": True}
        typing_sent[u["id"]] = (chat, state, now)
        spawn(wa.send_chat_state(u["session_id"], chat, state), "chat state")
        return {"ok": True}

    @app.post("/chats/{chat}/mute")
    async def chat_mute(chat: str, request: Request, u=Depends(user)):
        own_chat(u["id"], chat)
        try:
            muted = bool((await request.json()).get("muted", True))
        except json.JSONDecodeError:
            muted = True
        db.x("UPDATE chats SET muted=? WHERE user_id=? AND id=?", (1 if muted else 0, u["id"], chat))
        chat_event(u["id"], chat)
        return {"ok": True, "muted": muted}

    @app.delete("/chats/{chat}")
    async def chat_hide(chat: str, u=Depends(user)):
        """Hides the chat on the phone until a newer message arrives. Nothing is deleted in WhatsApp."""
        c = own_chat(u["id"], chat)
        db.x("UPDATE chats SET hidden=? WHERE user_id=? AND id=?", (max(c["ts"], 1), u["id"], chat))
        emit(u["id"], "chat_hidden", {"id": chat})
        return {"ok": True}

    # -- messages ----------------------------------------------------------
    @app.get("/messages")
    async def messages(
        chat: str,
        before: str = "",
        limit: int = Query(30, ge=1, le=50),
        around: str = "",
        u=Depends(user),
    ):
        uid = u["id"]
        c = own_chat(uid, chat)

        async def pull(n: int) -> None:
            if not u["session_id"] or u["state"] != "ready":
                return
            try:
                items = await wa.history(u["session_id"], chat, n)
            except OpenWAError as e:
                log.warning("history failed: %s", e)
                return
            for m in items:
                m.setdefault("chatId", chat)
                upsert_message(uid, convert.message_row(m))
            db.x(
                "UPDATE chats SET fetched=1, history_full=? WHERE user_id=? AND id=?",
                (1 if len(items) < n else 0, uid, chat),
            )

        if not c["fetched"]:
            await pull(50)
        if not before and u["state"] == "ready":  # chat opened: follow its typing indicator
            key = (uid, chat)
            now = time.monotonic()
            if now - presence_subs.get(key, -1e9) > PRESENCE_RENEW:
                # keep the map bounded: chats nobody opened for a day are dropped
                for k, t in list(presence_subs.items()):
                    if now - t > 86400:
                        del presence_subs[k]
                presence_subs[key] = now
                spawn(wa.subscribe_presence(u["session_id"], chat), "presence subscribe")

        if around:
            anchor = db.one(
                "SELECT * FROM messages WHERE user_id=? AND chat_id=? AND id=? AND deleted=0",
                (uid, chat, around),
            )
            if not anchor:
                raise err(404, "not found")
            newer_limit = (limit - 1) // 2
            older_limit = limit - 1 - newer_limit
            cursor = (uid, chat, anchor["ts"], anchor["id"])
            older = db.q(
                """SELECT * FROM messages WHERE user_id=? AND chat_id=? AND deleted=0 AND (ts,id)<(?,?)
                   ORDER BY ts DESC, id DESC LIMIT ?""", (*cursor, older_limit + 1),
            )
            newer = db.q(
                """SELECT * FROM messages WHERE user_id=? AND chat_id=? AND deleted=0 AND (ts,id)>(?,?)
                   ORDER BY ts, id LIMIT ?""", (*cursor, newer_limit + 1),
            )
            rows = [*reversed(older[:older_limit]), anchor, *newer[:newer_limit]]
            return {"messages": [convert.message_out(r) for r in rows],
                    "more": len(older) > older_limit or not own_chat(uid, chat)["history_full"],
                    "newer_more": len(newer) > newer_limit}  # the phone offers "Show latest messages"

        def query():
            if before:
                b = db.one("SELECT ts, id FROM messages WHERE user_id=? AND id=?", (uid, before))
                if not b:
                    raise err(404, "not found")
                return db.q(
                    """SELECT * FROM messages WHERE user_id=? AND chat_id=? AND deleted=0 AND (ts<? OR (ts=? AND id<?))
                       ORDER BY ts DESC, id DESC LIMIT ?""",
                    (uid, chat, b["ts"], b["ts"], b["id"], limit),
                )
            return db.q(
                "SELECT * FROM messages WHERE user_id=? AND chat_id=? AND deleted=0 ORDER BY ts DESC, id DESC LIMIT ?",
                (uid, chat, limit),
            )

        rows = query()
        c = own_chat(uid, chat)
        if before and len(rows) < limit and not c["history_full"]:
            have = db.one("SELECT COUNT(*) AS n FROM messages WHERE user_id=? AND chat_id=?", (uid, chat))["n"]
            await pull(min(have + limit, 2000))
            rows = query()
            c = own_chat(uid, chat)
        more = len(rows) == limit or not c["history_full"]
        return {"messages": [convert.message_out(r) for r in reversed(rows)], "more": bool(rows) and more}

    @app.get("/groups/{chat}")
    async def group_info(chat: str, u=Depends(user)):
        """Name, description and members of a group the phone has (W6). Read only: nothing here changes
        the group, and adding or removing people is never offered. Kept 10 minutes per user."""
        c = own_chat(u["id"], chat)
        if c["kind"] != "group":
            raise err(404, "not a group")
        key = (u["id"], chat)
        hit = group_cache.get(key)
        if hit and time.time() - hit[0] < GROUP_TTL:
            return hit[1]
        if not u["session_id"] or u["state"] != "ready":
            raise err(409, "not linked")
        try:
            info = await wa.group(u["session_id"], chat)
        except OpenWAError as e:
            raise err(404 if e.status in (403, 404) else 502, "group unavailable")
        out = convert.group_out(info, db.user(u["id"])["phone"])
        out["name"] = out["name"] or c["name"]
        if len(group_cache) > 500:
            group_cache.clear()
        group_cache[key] = (time.time(), out)
        return out

    @app.get("/starred")
    async def starred(u=Depends(user)):
        """Messages this user starred on the phone, newest star first (W6, local to the relay)."""
        rows = db.q(
            """SELECT m.*, c.name AS chat_name, c.kind AS chat_kind FROM messages m
                 JOIN chats c ON c.user_id=m.user_id AND c.id=m.chat_id
               WHERE m.user_id=? AND m.deleted=0 AND m.starred>0 ORDER BY m.starred DESC LIMIT ?""",
            (u["id"], MAX_STARRED))
        out = []
        for r in rows:
            m = convert.message_out(r)
            m["chat_name"] = r["chat_name"] or convert.number_of(r["chat_id"])
            m["chat_initials"] = convert.initials(m["chat_name"])
            m["group"] = r["chat_kind"] == "group"
            out.append(m)
        return {"messages": out}

    @app.get("/search")
    async def search(q: str = "", u=Depends(user)):
        """Chats by name, and messages by text among those the relay has cached (chats opened before)."""
        q = q.strip()[:MAX_SEARCH]
        if not q:
            return {"chats": [], "messages": []}
        like = "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        uid = u["id"]
        chats_ = db.q(
            """SELECT * FROM chats WHERE user_id=? AND hidden=0 AND (name LIKE ? ESCAPE '\\' OR id LIKE ? ESCAPE '\\')
               ORDER BY ts DESC LIMIT 20""", (uid, like, like))
        rows = db.q(
            """SELECT m.*, c.name AS chat_name, c.kind AS chat_kind,
                      MAX(c.unread, c.marked_unread, 0) AS chat_unread,
                      c.archived AS chat_archived FROM messages m
                 JOIN chats c ON c.user_id=m.user_id AND c.id=m.chat_id
               WHERE m.user_id=? AND m.deleted=0 AND m.body LIKE ? ESCAPE '\\'
                 AND (m.type IN ('text', 'image') OR (m.type='other' AND m.extra!='' AND json_extract(m.extra, '$.kind') IN ('file', 'location', 'contact', 'poll')))
               ORDER BY m.ts DESC LIMIT 30""", (uid, like))
        hits = []
        for r in rows:
            out = convert.message_out(r)
            out["chat_name"] = r["chat_name"] or convert.number_of(r["chat_id"])
            out["chat_initials"] = convert.initials(out["chat_name"])
            out["group"] = r["chat_kind"] == "group"
            out["unread"] = r["chat_unread"]
            out["archived"] = bool(r["chat_archived"])
            hits.append(out)
        return {"chats": [convert.chat_out(c) for c in chats_], "messages": hits}
