"""The relay's FastAPI app: shared state and helpers in create_app(), routes in their own modules.

routes/public.py   invite, sign-up, health, pairing, download page (no key)
routes/link.py     /me and linking            routes/chats.py    chats, message window, search
routes/messages.py sends and message actions  routes/media.py    emoji, avatars, images, voice
routes/events.py   the phone's long-poll      hooks.py           OpenWA webhooks
charge() below is the one send budget every send passes. Contract: docs/PROTOCOL.md."""

from __future__ import annotations

import asyncio
import base64
import hmac
import json
import logging
import re
import time
from collections import defaultdict
from contextlib import asynccontextmanager
from hashlib import sha256
from types import SimpleNamespace
from typing import Any

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse

from . import __version__, convert, limits, media, openwa, pairing, preview, redact, signing
from .config import Settings
from .db import DB
from .openwa import OpenWA, OpenWAError
from .record import Recording

log = logging.getLogger("belle.relay")
redact.install_log_mask(log)  # phone numbers, keys and secrets never reach the server log
_METHODS = frozenset({"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"})  # what logs may echo

MAX_PHOTO_UPLOAD = 8_000_000
MAX_SIGNED_BODY = MAX_PHOTO_UPLOAD  # a signed body is read whole to check its hash
MAX_HOOK_BODY = media.MAX_VIDEO_SOURCE * 4 // 3 + 1_000_000  # a hook may carry inline media as base64; bound the read anyway
STALE_SIGNUP = 24 * 3600        # an open sign-up that never linked is removed after a day
STATE_RECHECKS = (5, 15, 30, 60, 120)  # seconds after a disconnect to look at the session again
PREVIEW_MAX_AGE = 24 * 3600      # links in older messages (history sync) are never opened
EARLY_ACK_TTL = 120             # an ack that beats its send's answer is kept this long

STATE_OF = {
    "ready": "ready",
    "qr_ready": "linking",
    "created": "connecting",
    "initializing": "connecting",
    "authenticating": "connecting",
    "disconnected": "connecting",
    "failed": "unlinked",
    "action_required": "unlinked",
}


class Hub:
    """Wakes the long-polls of one user when something new is stored for them."""

    MAX_WAITERS = 64          # concurrent /events long-polls process-wide

    def __init__(self) -> None:
        self.waiters: dict[int, set[asyncio.Event]] = defaultdict(set)
        self._waiting = 0

    def notify(self, uid: int) -> None:
        for ev in list(self.waiters.get(uid, ())):
            ev.set()

    async def wait(self, uid: int, timeout: float) -> None:
        if self._waiting >= self.MAX_WAITERS:
            raise err(429, "busy", detail="too many open event polls; retry shortly")
        ev = asyncio.Event()
        self.waiters[uid].add(ev)
        self._waiting += 1
        try:
            await asyncio.wait_for(ev.wait(), timeout)
        except asyncio.TimeoutError:
            pass
        finally:
            self.waiters[uid].discard(ev)
            self._waiting -= 1


# How long a phone waits before trying again while sending is paused (admin sends off / RELAY_SENDS=off).
PAUSED_RETRY = 300


def err(status: int, msg: str, **extra: Any) -> HTTPException:
    return HTTPException(status, {"error": msg, **extra})


def create_app(settings: Settings, wa: OpenWA | None = None, db: DB | None = None,
               previewer: preview.Fetcher | None = None) -> FastAPI:
    db = db or DB(settings.db_path)
    previewer = previewer or preview.Fetcher(allow_hosts=settings.preview_hosts)
    settings.app_sis.parent.mkdir(parents=True, exist_ok=True)  # docker compose cp Symchat.sis relay:/data/dl/
    wa = wa or OpenWA(settings.openwa_url, settings.openwa_key)
    recording = Recording(settings.record_dir) if settings.record_dir else None
    if recording:
        wa.recording = recording
        log.warning("recording OpenWA replies and webhooks (redacted) to %s", settings.record_dir)
    hub = Hub()
    send_locks: dict[int, asyncio.Lock] = defaultdict(asyncio.Lock)
    started_at: dict[int, float] = {}
    background: set[asyncio.Task] = set()
    hooks_checked: set[int] = set()
    hooks_pending: set[int] = set()
    state_checked: dict[int, float] = {}       # uid -> when the gateway was last asked for its state
    recheck_pending: set[int] = set()          # uids with a post-disconnect recheck running
    early_acks: dict[tuple[int, str], tuple[str, float]] = {}  # acks that arrived before their row
    told_wait: dict[int, float] = {}           # uid -> when its last "slow down" said it may send again
    resets: dict[int, int] = {}                # uid -> unlinks so far; a state check started before one is stale

    def spawn(coro, what: str) -> None:
        """Fire and forget, with the error logged: for gateway calls the phone shouldn't wait on."""
        async def run() -> None:
            try:
                await coro
            except OpenWAError as e:
                log.info("%s: %s", what, e)
            except Exception as e:  # noqa: BLE001 - a spawned task must never die silently
                log.warning("%s failed: %s: %s", what, type(e).__name__, e)

        t = asyncio.create_task(run())
        background.add(t)
        t.add_done_callback(background.discard)

    def spawn_start(uid: int, sid: str) -> None:
        """Starting a browser engine takes a while; never hold the phone's request open for it."""
        if time.monotonic() - started_at.get(uid, -1e9) < 120:
            return
        started_at[uid] = time.monotonic()
        spawn(wa.start(sid), f"start for user {uid}")

    async def drop_stale_signups(now: int) -> None:
        for u in db.stale_signups(now - STALE_SIGNUP):
            uid, sid = u["id"], u["session_id"]
            eligible = "id=? AND open_signup=1 AND ever_ready=0 AND state!='ready' AND session_id IS ?"
            if sid:
                absent = False
                for call in (wa.logout, wa.delete_session):
                    try:
                        if (await wa.session(sid)).get("status") == "ready":
                            if db.one(f"SELECT 1 FROM users WHERE {eligible} AND revoked IN (0,2)", (uid, sid)):
                                set_state(uid, "ready")
                            break
                    except OpenWAError as e:
                        if e.status == 404:
                            absent = True
                        else:
                            log.info("stale sign-up %s: %s", u["name"], e)
                            break
                    # Claim only after confirming the gateway is not ready. Admin revocation (1) is independent.
                    if not db.changed(f"UPDATE users SET revoked=2 WHERE {eligible} AND revoked IN (0,2)", (uid, sid)):
                        break
                    if absent:
                        break
                    try:
                        await call(sid)
                    except OpenWAError as e:
                        if e.status == 404:
                            absent = True
                            break
                        log.info("stale sign-up %s: %s", u["name"], e)
                        if call == wa.delete_session:
                            break
                    else:
                        if call == wa.delete_session:
                            absent = True
                if not absent:
                    continue

            if db.changed(f"UPDATE users SET revoked=1, session_id=NULL WHERE {eligible} AND revoked IN (0,2)", (uid, sid)):
                db.x("DELETE FROM chats WHERE user_id=?", (uid,))
                db.x("DELETE FROM messages WHERE user_id=?", (uid,))
                log.info("removed open sign-up %s: never linked", u["name"])

    async def sweep_media(now: int) -> None:
        # In a thread: a large cache takes a while to walk, and phones are waiting on the event loop.
        await asyncio.to_thread(media.sweep, settings.media_dir, settings.media_days, now)

    async def housekeeping() -> None:
        while True:
            await asyncio.sleep(3600)
            try:
                now = int(time.time())
                db.prune(now)
                await sweep_media(now)
                await drop_stale_signups(now)
            except Exception as e:  # noqa: BLE001 - housekeeping must survive one bad pass
                log.warning("housekeeping pass failed: %s: %s", type(e).__name__, e)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        db.set_meta("started", str(int(time.time())))
        db.set_meta("version", __version__)
        if not settings.sends:
            log.warning("RELAY_SENDS=off: nothing will be sent to WhatsApp")
        task = asyncio.create_task(housekeeping())
        yield
        # SIGTERM (docker stop) lands here: fold the write-ahead log into the file so a copy of relay.db
        # taken after the stop is complete on its own.
        task.cancel()
        await previewer.close()
        try:
            db.checkpoint()
        except Exception as e:  # noqa: BLE001 - shutting down; say so and go
            log.warning("checkpoint on shutdown failed: %s", e)
        log.info("relay stopped")

    app = FastAPI(title="Symchat relay", version=__version__, docs_url=None, redoc_url=None, lifespan=lifespan)

    @app.middleware("http")
    async def nosniff(request: Request, call_next):
        # every response, including errors and media files: the phone must never
        # content-sniff a relay answer as something else
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        return response

    app.state.db, app.state.wa, app.state.hub = db, wa, hub
    app.state.drop_stale_signups = drop_stale_signups  # housekeeping steps, callable from tests
    app.state.sweep_media = sweep_media

    @app.exception_handler(HTTPException)
    async def http_error(request: Request, exc: HTTPException):
        body = exc.detail if isinstance(exc.detail, dict) else {"error": str(exc.detail)}
        if exc.status_code not in (401, 404):  # the phone asks for pictures that don't exist all the time
            # The route's pattern, not the path: no chat ids or numbers in the server log.
            route = getattr(request.scope.get("route"), "path", "?")
            method = request.method if request.method in _METHODS else "?"
            log.info("%s %s -> %s %s", method, route, exc.status_code, body.get("error", ""))
        return JSONResponse(body, status_code=exc.status_code, headers=getattr(exc, "headers", None))

    # -- helpers ---------------------------------------------------------
    def emit(uid: int, kind: str, data: dict) -> None:
        db.add_event(uid, kind, data)
        hub.notify(uid)

    def set_state(uid: int, state: str) -> None:
        u = db.user(uid)
        if u and u["state"] != state:
            db.x("UPDATE users SET state=? WHERE id=?", (state, uid))
            emit(uid, "session", {"state": state})
        if u and state == "ready":
            db.x("UPDATE users SET ever_ready=1, revoked=CASE WHEN revoked=2 THEN 0 ELSE revoked END "
                 "WHERE id=? AND (ever_ready=0 OR revoked=2)", (uid,))

    def client_ip(request: Request) -> str:
        # X-Real-IP only counts behind our own nginx (RELAY_TRUST_PROXY, on with RELAY_TLS=1), where the
        # relay is bound to 127.0.0.1 and nobody else can send it. Anywhere else a phone could forge it.
        peer = request.client.host if request.client else "?"
        if settings.trust_proxy:
            return request.headers.get("x-real-ip") or peer
        return peer

    async def ensure_session(u) -> str:
        sid = u["session_id"]
        if sid:
            try:
                await wa.session(sid)
            except OpenWAError as e:
                if e.status != 404:
                    raise
                sid = None
        if not sid:
            safe = re.sub(r"[^a-zA-Z0-9-]", "-", u["name"])[:40]
            sid = await wa.create_session(f"belle-{u['id']}-{safe}")
            db.x("UPDATE users SET session_id=? WHERE id=?", (sid, u["id"]))
        await ensure_hook(u["id"], sid, u["hook_secret"])
        return sid

    async def ensure_hook(uid: int, sid: str, secret: str) -> None:
        """Our webhook on the session, subscribed to every event we handle. Hooks made by an older
        relay lack the newer events (presence.update): those get the current list."""
        url = f"{settings.hook_base}/hook/{uid}"
        hooks = [h for h in await wa.webhooks(sid) if h.get("url") == url]
        if not hooks:
            await wa.add_webhook(sid, url, secret)
        elif hooks[0].get("id") and not set(openwa.HOOK_EVENTS) <= set(hooks[0].get("events") or []):
            await wa.update_webhook_events(sid, str(hooks[0]["id"]))
        hooks_checked.add(uid)

    async def refresh_state(u) -> str:
        if not u["session_id"]:
            return "unlinked"
        state_checked[u["id"]] = time.monotonic()
        generation = resets.get(u["id"], 0)
        s = await wa.session(u["session_id"])
        if resets.get(u["id"], 0) != generation:
            # Unlinked while we waited: this answer is about the old session.
            return db.user(u["id"])["state"]
        state = STATE_OF.get(s.get("status", ""), "unlinked")
        remember_phone(u["id"], s)
        # The gateway restarted and left a previously linked session stopped: bring it back.
        # VERIFY-LIVE: engineLoaded after a gateway restart
        if not s.get("engineLoaded", True) and u["state"] in ("ready", "connecting") and state != "ready":
            spawn_start(u["id"], u["session_id"])
            state = "connecting"
        set_state(u["id"], state)
        return state

    async def linked_now(u) -> bool:
        """Whether the account can send right now. The stored state can be stale: OpenWA announces
        session.disconnected for a socket drop that Baileys recovers from without the session row
        ever leaving `ready`, and it never repeats an unchanged status, so no `ready` follows. Ask
        the gateway before refusing."""
        if u["state"] == "ready":
            return True
        try:
            return await refresh_state(u) == "ready"
        except OpenWAError as e:
            log.info("state check before send: %s", e)
            return False

    def recheck_state_later(uid: int) -> None:
        """After a disconnect, look at the session again a few times until it is back."""
        if uid in recheck_pending:
            return
        recheck_pending.add(uid)

        generation = resets.get(uid, 0)

        async def run() -> None:
            try:
                for delay in STATE_RECHECKS:
                    await asyncio.sleep(delay)
                    u = db.user(uid)
                    if not u or u["state"] == "ready" or not u["session_id"] or resets.get(uid, 0) != generation:
                        return
                    try:
                        if await refresh_state(u) == "ready":
                            return
                    except OpenWAError as e:
                        log.info("state recheck: %s", e)
            finally:
                recheck_pending.discard(uid)

        spawn(run(), "state recheck")

    def reactor_number(sender: str) -> str:
        return sender.split("@", 1)[0].split(":", 1)[0]

    def remember_phone(uid: int, session: dict) -> None:
        phone = "".join(c for c in str(session.get("phone") or "") if c.isdigit())
        previous = db.user(uid)["phone"]
        if not phone or phone == previous:
            return
        db.x("UPDATE users SET phone=? WHERE id=?", (phone, uid))
        if not previous:
            # Older webhooks could have arrived before the linked number was known.
            for m in db.q("SELECT id, reactions FROM messages WHERE user_id=? AND deleted=0 AND instr(reactions, ?)>0",
                          (uid, phone)):
                by = reaction_map(m["reactions"])
                aliases = [key for key in by if reactor_number(key) == phone]
                if aliases:
                    for key in aliases:
                        by.setdefault("me", by.pop(key))
                    db.x("UPDATE messages SET reactions=? WHERE user_id=? AND id=?", (json.dumps(by), uid, m["id"]))
                    emit_message(uid, m["id"])

    def number_tag(uid: int) -> str:
        """Names the linked number without telling it ("" until known). The phone stamps what it
        queues with this, so a message never goes out from a number it was not written under."""
        u = db.user(uid)
        if not u["phone"]:
            return ""
        return hmac.new(u["hook_secret"].encode(), u["phone"].encode(), sha256).hexdigest()[:16]

    async def require_number(u, number: str) -> None:
        if not number:  # an app from before the stamp, or nothing was known when it queued
            return
        try:  # ask now: the stored number is old right after a new link
            remember_phone(u["id"], await wa.session(u["session_id"]))
        except OpenWAError as e:
            log.info("number check before send: %s", e)
            raise err(409, "account not linked")  # the phone holds it and tries again
        if not hmac.compare_digest(number.encode(), number_tag(u["id"]).encode()):
            raise err(403, "written for another WhatsApp number")

    async def learn_phone(u) -> None:
        if u["session_id"] and not db.user(u["id"])["phone"]:
            try:
                remember_phone(u["id"], await wa.session(u["session_id"]))
            except OpenWAError as e:
                log.warning("could not learn linked number: %s", e)

    def own_chat(uid: int, chat: str):
        row = db.one("SELECT * FROM chats WHERE user_id=? AND id=?", (uid, chat))
        if not row:
            raise err(404, "not found")
        return row

    def own_message(uid: int, mid: str):
        row = db.one("SELECT * FROM messages WHERE user_id=? AND id=? AND deleted=0", (uid, mid))
        if not row:
            raise err(404, "not found")
        return row

    def resolve_mentions(uid: int, row: dict) -> None:
        """Turn "@4915..." in a message into "@Name" for people this chat has seen, and flag a message that
        mentions this account (mentions_me), so the phone can highlight it without knowing its own number."""
        extra = json.loads(row.get("extra") or "{}")
        mentioned = extra.pop("mentions", None)
        if not mentioned:
            return
        own = db.user(uid)["phone"]
        body = row["body"]
        for jid in mentioned:
            number = reactor_number(jid)
            if not number.isdigit():
                continue
            if own and number == own:
                extra["mentions_me"] = True
                name = "you"
            else:
                seen = db.one("SELECT author_name FROM messages WHERE user_id=? AND chat_id=? AND author LIKE ? "
                              "AND author_name!='' ORDER BY ts DESC LIMIT 1", (uid, row["chat_id"], number + "@%"))
                name = seen["author_name"] if seen else ""
            if name:
                body = body.replace("@" + number, "@" + name[:60])
        row["body"] = body[:8000]
        row["extra"] = json.dumps(extra, separators=(",", ":")) if extra else ""

    def upsert_message(uid: int, row: dict, client_id: str | None = None) -> bool:
        """Returns True when the message is new."""
        resolve_mentions(uid, row)
        existed = db.one("SELECT 1 FROM messages WHERE user_id=? AND id=?", (uid, row["id"])) is not None
        db.x(
            """INSERT INTO messages (user_id, id, chat_id, from_me, author, author_name, type, body, ts, ack, client_id, mime, quoted, extra)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)
               ON CONFLICT(user_id, id) DO UPDATE SET
                 body=excluded.body, type=excluded.type, mime=CASE WHEN excluded.mime!='' THEN excluded.mime ELSE mime END,
                 author_name=CASE WHEN excluded.author_name!='' THEN excluded.author_name ELSE author_name END,
                 client_id=COALESCE(client_id, excluded.client_id),
                 quoted=CASE WHEN excluded.quoted!='' THEN excluded.quoted ELSE quoted END,
                 extra=CASE WHEN excluded.extra!='' THEN excluded.extra ELSE extra END""",
            (uid, row["id"], row["chat_id"], row["from_me"], row["author"], row["author_name"], row["type"],
             row["body"], row["ts"], row["ack"], client_id, row["mime"], row["quoted"], row.get("extra", "")),
        )
        early = early_acks.pop((uid, row["id"]), None)
        if early:  # its ack came first; the caller reads the row back and sends it with this tick
            bump_ack(uid, row["id"], early[0])
        return not existed

    def ack_advances(current_ack: str, status: str) -> bool:
        """Whether STATUS replaces CURRENT_ACK. A late failure must not undo a delivered or read
        message; any real status replaces a failure."""
        current = convert.ACK_ORDER.get(current_ack, 0)
        if status == "failed":
            return current_ack != "failed" and current < convert.ACK_ORDER["delivered"]
        return current_ack == "failed" or convert.ACK_ORDER[status] > current

    def bump_ack(uid: int, mid: str, status: str) -> dict | None:
        m = db.one("SELECT * FROM messages WHERE user_id=? AND id=?", (uid, mid))
        if status not in convert.ACK_ORDER:
            return None
        if not m:
            # The ack can arrive before the send call returns and the row exists: keep it.
            now = time.monotonic()
            for k in [k for k, (_, t) in early_acks.items() if now - t > EARLY_ACK_TTL]:
                del early_acks[k]
            prev = early_acks.get((uid, mid))
            if not prev or ack_advances(prev[0], status):
                early_acks[(uid, mid)] = (status, now)
            return None
        if ack_advances(m["ack"], status):
            db.x("UPDATE messages SET ack=? WHERE user_id=? AND id=?", (status, uid, mid))
            return {"id": mid, "chat": m["chat_id"], "ack": status}
        return None

    def latest_message_id(uid: int, chat: str) -> str | None:
        latest = db.one(
            "SELECT id FROM messages WHERE user_id=? AND chat_id=? AND deleted=0 ORDER BY ts DESC, id DESC LIMIT 1",
            (uid, chat),
        )
        return latest["id"] if latest else None

    def touch_chat(uid: int, chat_id: str, kind: str, row: dict, inbound_new: bool) -> None:
        db.x(
            "INSERT OR IGNORE INTO chats (user_id, id, kind) VALUES (?,?,?)",
            (uid, chat_id, kind),
        )
        db.x("UPDATE chats SET unread=unread+?, hidden=0 WHERE user_id=? AND id=?",
             (1 if inbound_new else 0, uid, chat_id))
        refresh_preview(uid, chat_id, row["id"])

    def refresh_preview(uid: int, chat: str, mid: str) -> bool:
        if latest_message_id(uid, chat) != mid:
            return False
        row = db.one("SELECT * FROM messages WHERE user_id=? AND id=?", (uid, mid))
        snippet = convert.snippet(row["type"], row["body"])
        if chat.endswith("@g.us") and not row["from_me"]:
            who = (row["author_name"] or convert.number_of(row["author"])).split(" ")[0]
            if who:
                snippet = f"{who}: {snippet}"
        return bool(db.changed(
            """UPDATE chats SET ts=?, snippet=?, snippet_type=?, snippet_from_me=?
               WHERE user_id=? AND id=? AND ts<=?""",
            (row["ts"], snippet[:200], row["type"], row["from_me"], uid, chat, row["ts"]),
        ))

    def chat_event(uid: int, chat_id: str) -> None:
        c = db.one("SELECT * FROM chats WHERE user_id=? AND id=?", (uid, chat_id))
        if c:
            emit(uid, "chat", convert.chat_out(c))

    def forget_media(uid: int, mid: str) -> None:
        """A deleted or revoked message keeps no structured fields, preview or cached media of any size."""
        db.x("UPDATE messages SET extra='', preview='' WHERE user_id=? AND id=?", (uid, mid))
        for key in (mid, "preview:" + mid):
            probe = media.cache_path(settings.media_dir, uid, key, "")
            for f in probe.parent.glob(probe.name + "*"):
                f.unlink(missing_ok=True)

    def queue_preview(uid: int, row: dict) -> None:
        """Read the first link of a fresh text message in the background; the message goes out at once and
        again, with `preview`, when the card is ready. Old history is never crawled."""
        if not settings.previews or row["type"] != "text" or row["chat_id"].endswith("@broadcast"):
            return
        url = preview.first_url(row["body"])
        if not url or abs(time.time() - row["ts"]) > PREVIEW_MAX_AGE:
            return
        mid = row["id"]
        have = db.one("SELECT preview FROM messages WHERE user_id=? AND id=?", (uid, mid))
        if (have and have["preview"]) or not previewer.charge(uid):
            return

        async def run() -> None:
            try:
                page = await previewer.page(url)
                if not page:
                    return
                card = {"url": url[:500], "title": page.title, "desc": page.desc}
                thumb = media.cache_path(settings.media_dir, uid, "preview:" + mid, ".jpg")
                if page.image:
                    pic = await previewer.image(page.image)
                    if pic:
                        thumb.write_bytes(pic)
                        card["thumb"] = True
                # The message may have been deleted or revoked while the page loaded: then keep nothing.
                if db.changed("UPDATE messages SET preview=? WHERE user_id=? AND id=? AND deleted=0 AND type='text'",
                              (json.dumps(card, separators=(",", ":")), uid, mid)):
                    emit_message(uid, mid)
                else:
                    thumb.unlink(missing_ok=True)
            except Exception as e:  # noqa: BLE001 - a preview is optional; never log the link itself
                log.info("link preview failed: %s", type(e).__name__)

        t = asyncio.create_task(run())
        background.add(t)
        t.add_done_callback(background.discard)

    def save_inline_media(uid: int, mid: str, m: dict) -> None:
        if m.get("isViewOnce") or m.get("viewOnce"):
            return  # never kept (W5): WhatsApp opens these only on the main phone
        data = (m.get("media") or {}).get("data")
        if data and len(data) <= media.MAX_VIDEO_SOURCE * 4 // 3 + 4:
            try:
                media.cache_path(settings.media_dir, uid, mid, ".raw").write_bytes(base64.b64decode(data))
            except (ValueError, OSError) as e:
                log.warning("could not keep inline media: %s", e)

    # -- auth ------------------------------------------------------------
    nonces = signing.Nonces()
    pairing.ensure(db)

    async def user(request: Request, x_api_key: str = Header(default="")):
        """X-Api-Key (over TLS), or a signed request (plain http; signing.py). 401 either way when wrong."""
        if x_api_key:
            if settings.http_auth == "signed" and not settings.tls:
                raise err(401, "signed requests only")
            u = db.user_by_key(x_api_key)
            if not u:
                raise err(401, "invalid key")
            # Bound the body like the signed path below: Starlette would otherwise read
            # an arbitrarily large one into memory before the route validates anything.
            await read_capped(request, MAX_SIGNED_BODY)
            return u
        if "x-belle-sig" not in request.headers:
            raise err(401, "invalid key")
        try:
            # headers, clock and id first: a request that cannot be valid never gets its body read
            u, ts, nonce, sig = signing.precheck(request.headers, db.user_by_sign_id)
            body = await read_capped(request, MAX_SIGNED_BODY)
            target = request.scope.get("raw_path") or request.url.path.encode()
            if request.scope.get("query_string"):
                target += b"?" + request.scope["query_string"]
            return signing.verify(u, ts, nonce, sig, request.method, target, body, nonces)
        except signing.Refused as e:
            log.info("signed request refused: %s", e)
            raise err(401, "invalid signature")

    async def read_capped(request: Request, limit: int) -> bytes:
        """The body, refused (413) as soon as more than limit bytes arrive, whatever Content-Length says
        (or if it says nothing: chunked). Starlette keeps it, so the route reads the same bytes again."""
        declared = request.headers.get("content-length", "")
        if declared and (not declared.isdigit() or int(declared) > limit):
            raise err(413, "too large")
        chunks, size = [], 0
        async for chunk in request.stream():
            size += len(chunk)
            if size > limit:
                raise err(413, "too large")
            chunks.append(chunk)
        body = b"".join(chunks)
        request._body = body  # Starlette's cache for request.body(): the route and FastAPI read it from here
        return body

    def charge(uid: int) -> float:
        """One more thing sent to WhatsApp for this key: refused (429) past the per-key limits, with
        strikes and a cooldown for keys that keep pushing. Callers hold send_locks[uid]."""
        now = time.time()
        if not settings.sends or db.meta("sends") == "off":
            # The kill switch: no strike, nothing counted. The phone holds its queue and tries again later.
            raise err(429, "sending is paused on this server", retry_after=PAUSED_RETRY, reason="paused")
        u = db.user(uid)
        cool = u["cooldown_until"]
        if cool > now:
            raise err(429, "cooling down", retry_after=int(cool - now) + 1, reason="cooldown")
        history = [r["ts"] for r in db.q("SELECT ts FROM sends WHERE user_id=? AND ts>? ORDER BY ts", (uid, now - 86400))]
        d = limits.check_send_allowed(history, now, slow=bool(u["slow"]))
        if not d.allowed:
            db.watch(uid, "refused", int(now))
            # A strike is for a phone that ignores "wait": one that waited as told and still hit a limit
            # (it can't see the token bucket) just gets the next wait, not a step towards a cool-down.
            ignored = now < told_wait.get(uid, 0.0)
            told_wait[uid] = now + d.retry_after
            if not ignored:
                log.info("send refused for user %d (%s), wait %d s", int(uid),
                         d.reason if d.reason in limits.REASONS else "?", int(d.retry_after))
                raise err(429, "slow down", retry_after=d.retry_after, reason=d.reason)
            db.x("INSERT INTO strikes (user_id, ts, reason) VALUES (?,?,?)", (uid, int(now), d.reason))
            strikes = [r["ts"] for r in db.q("SELECT ts FROM strikes WHERE user_id=? AND ts>?", (uid, int(now) - 600))]
            until = limits.cooldown_after_strikes(strikes, int(now))
            if until:
                db.x("UPDATE users SET cooldown_until=? WHERE id=?", (until, uid))
                raise err(429, "cooling down", retry_after=until - int(now), reason="cooldown")
            raise err(429, "slow down", retry_after=d.retry_after, reason=d.reason)
        db.x("INSERT INTO sends (user_id, ts) VALUES (?,?)", (uid, now))
        return now

    def require_gateway_id(m) -> None:
        if m["id"].startswith(("local-", "fwd-")):
            raise err(409, "message id not available yet")

    def reaction_map(raw: str) -> dict:
        try:
            by = json.loads(raw or "{}")
        except ValueError:
            return {}
        return by if isinstance(by, dict) else {}

    def set_reaction(uid: int, mid: str, who: str, reaction: str) -> bool:
        m = db.one("SELECT reactions FROM messages WHERE user_id=? AND id=? AND deleted=0", (uid, mid))
        if not m:
            return False
        by = reaction_map(m["reactions"])
        if reaction:
            by[who] = reaction
        else:
            by.pop(who, None)
        db.x("UPDATE messages SET reactions=? WHERE user_id=? AND id=?", (json.dumps(by), uid, mid))
        return True

    def emit_message(uid: int, mid: str) -> dict:
        m = db.one("SELECT * FROM messages WHERE user_id=? AND id=?", (uid, mid))
        out = convert.message_out(m)
        if not m["deleted"]:
            emit(uid, "msg", out)
        return out

    # Route groups live in their own modules; each takes the names it uses from here (c).
    c = SimpleNamespace(**locals())
    from . import hooks
    from .routes import chats, events, link, messages, public
    from .routes import media as media_routes  # not belle_relay.media
    for group in (public, link, chats, messages, media_routes, events, hooks):
        group.register(app, c)
    return app
