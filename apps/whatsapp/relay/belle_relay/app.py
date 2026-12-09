"""HTTP API for the phone (docs/PLAN.md §3) plus the webhook endpoint OpenWA posts to."""

from __future__ import annotations

import asyncio
import base64
import hmac
import json
import logging
import re
import shutil
import time
from collections import defaultdict
from contextlib import asynccontextmanager
from hashlib import sha256
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response

from . import __version__, convert, emoji, limits, media, openwa, pairing, redact, signing
from .config import Settings
from .db import DB
from .openwa import OpenWA, OpenWAError
from .record import Recording

log = logging.getLogger("belle.relay")
redact.install_log_mask(log)  # phone numbers, keys and secrets never reach the server log
_METHODS = frozenset({"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"})  # what logs may echo

CLIENT_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
PHONE_RE = re.compile(r"^[0-9]{6,15}$")
MAX_TEXT = 4096
MAX_VOICE_UPLOAD = 2_000_000   # ~5 min of AMR, ~2 min of AAC from the phone recorder
MAX_PHOTO_UPLOAD = 8_000_000
FFMPEG = shutil.which("ffmpeg") is not None
MAX_SIGNED_BODY = MAX_PHOTO_UPLOAD  # a signed body is read whole to check its hash
MAX_CAPTION = 1024
AVATAR_TTL = 24 * 3600
EDIT_WINDOW = 15 * 60          # WhatsApp lets you edit a message for 15 minutes
DELETE_WINDOW = 2 * 86400      # and unsend it for about two days
REDEEM_FAILS_PER_IP = 5         # wrong invite codes per IP per 10 minutes
REDEEM_FAILS_GLOBAL = 30        # wrong codes per hour from everyone: with 10^9 codes, guessing stays hopeless
MEDIA_CACHE = "private, max-age=604800"
SIGNUPS_PER_IP = 3              # open sign-up: new phones per IP per day
SIGNUPS_PER_HOUR = 10           # ...and from everyone per hour
STALE_SIGNUP = 24 * 3600        # an open sign-up that never linked is removed after a day
PRESENCE_RENEW = 60             # re-subscribe a chat's typing updates at most once a minute
TYPING_GAP = 4.0                # the same typing state for the same chat at most every 4 s
TYPING_MIN_GAP = 1.0            # per-user gap for typing and recording; paused can clear immediately
MAX_SEARCH = 64
STATE_RECHECKS = (5, 15, 30, 60, 120)  # seconds after a disconnect to look at the session again
STATE_POLL = 30                 # a waiting phone re-checks a not-ready account at most this often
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

    def __init__(self) -> None:
        self.waiters: dict[int, set[asyncio.Event]] = defaultdict(set)

    def notify(self, uid: int) -> None:
        for ev in list(self.waiters.get(uid, ())):
            ev.set()

    async def wait(self, uid: int, timeout: float) -> None:
        ev = asyncio.Event()
        self.waiters[uid].add(ev)
        try:
            await asyncio.wait_for(ev.wait(), timeout)
        except asyncio.TimeoutError:
            pass
        finally:
            self.waiters[uid].discard(ev)


# Protocol level reported by /health (docs/PROTOCOL.md). Bump when a route or field is added.
PROTO = 2  # 2: signed requests, /pair, /health time
# How long a phone waits before trying again while sending is paused (admin sends off / RELAY_SENDS=off).
PAUSED_RETRY = 300


def err(status: int, msg: str, **extra: Any) -> HTTPException:
    return HTTPException(status, {"error": msg, **extra})


def create_app(settings: Settings, wa: OpenWA | None = None, db: DB | None = None) -> FastAPI:
    db = db or DB(settings.db_path)
    settings.app_sis.parent.mkdir(parents=True, exist_ok=True)  # docker compose cp Symchat.sis relay:/data/dl/
    wa = wa or OpenWA(settings.openwa_url, settings.openwa_key)
    recording = Recording(settings.record_dir) if settings.record_dir else None
    if recording:
        wa.recording = recording
        log.warning("recording OpenWA replies and webhooks (redacted) to %s", settings.record_dir)
    hub = Hub()
    send_locks: dict[int, asyncio.Lock] = defaultdict(asyncio.Lock)
    last_code_request: dict[int, float] = {}
    started_at: dict[int, float] = {}
    background: set[asyncio.Task] = set()
    hooks_checked: set[int] = set()
    presence_subs: dict[tuple[int, str], float] = {}
    typing_sent: dict[int, tuple[str, str, float]] = {}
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

    async def housekeeping() -> None:
        while True:
            await asyncio.sleep(3600)
            now = int(time.time())
            db.prune(now)
            await drop_stale_signups(now)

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
        try:
            db.checkpoint()
        except Exception as e:  # noqa: BLE001 - shutting down; say so and go
            log.warning("checkpoint on shutdown failed: %s", e)
        log.info("relay stopped")

    app = FastAPI(title="Symchat relay", version=__version__, docs_url=None, redoc_url=None, lifespan=lifespan)
    app.state.db, app.state.wa, app.state.hub = db, wa, hub
    app.state.drop_stale_signups = drop_stale_signups  # housekeeping step, callable from tests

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

    def upsert_message(uid: int, row: dict, client_id: str | None = None) -> bool:
        """Returns True when the message is new."""
        existed = db.one("SELECT 1 FROM messages WHERE user_id=? AND id=?", (uid, row["id"])) is not None
        db.x(
            """INSERT INTO messages (user_id, id, chat_id, from_me, author, author_name, type, body, ts, ack, client_id, mime, quoted)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
               ON CONFLICT(user_id, id) DO UPDATE SET
                 body=excluded.body, type=excluded.type, mime=CASE WHEN excluded.mime!='' THEN excluded.mime ELSE mime END,
                 author_name=CASE WHEN excluded.author_name!='' THEN excluded.author_name ELSE author_name END,
                 client_id=COALESCE(client_id, excluded.client_id),
                 quoted=CASE WHEN excluded.quoted!='' THEN excluded.quoted ELSE quoted END""",
            (uid, row["id"], row["chat_id"], row["from_me"], row["author"], row["author_name"], row["type"],
             row["body"], row["ts"], row["ack"], client_id, row["mime"], row["quoted"]),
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

    def save_inline_media(uid: int, mid: str, m: dict) -> None:
        data = (m.get("media") or {}).get("data")
        if data:
            try:
                media.cache_path(settings.media_dir, uid, mid, ".raw").write_bytes(base64.b64decode(data))
            except (ValueError, OSError) as e:
                log.warning("could not keep inline media: %s", e)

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
            return u
        if "x-belle-sig" not in request.headers:
            raise err(401, "invalid key")
        if int(request.headers.get("content-length") or 0) > MAX_SIGNED_BODY:
            raise err(413, "too large")
        body = await request.body()  # kept by Starlette: the route reads the same bytes again
        target = request.scope.get("raw_path") or request.url.path.encode()
        if request.scope.get("query_string"):
            target += b"?" + request.scope["query_string"]
        try:
            return signing.check(request.headers, request.method, target, body, db.user_by_sign_id, nonces)
        except signing.Refused as e:
            log.info("signed request refused: %s", e)
            raise err(401, "invalid signature")

    # -- invites ---------------------------------------------------------
    redeem_fails: list[tuple[float, str]] = []

    @app.post("/invite")
    async def redeem_invite(request: Request):
        """The phone swaps a one-time code for its key. Brute force is capped per IP and in total."""
        now = time.time()
        redeem_fails[:] = [(t, ip) for t, ip in redeem_fails if t > now - 3600]
        ip = client_ip(request)
        if (len(redeem_fails) >= REDEEM_FAILS_GLOBAL
                or sum(1 for t, i in redeem_fails if i == ip and t > now - 600) >= REDEEM_FAILS_PER_IP):
            raise err(429, "too many tries, wait a while", retry_after=600)
        try:
            body = await request.json()
        except ValueError:
            raise err(400, "bad request")
        got = db.redeem(str(body.get("code", ""))[:32]) if isinstance(body, dict) else None
        if not got:
            redeem_fails.append((now, ip))
            log.warning("invite: wrong or used code from %s", ip)
            raise err(403, "That code is wrong, used or expired. Ask for a new one.")
        name, key = got
        log.info("invite redeemed for %s", name)
        return {"name": name, "key": key}

    @app.post("/signup")
    async def signup(request: Request):
        """Open servers only (RELAY_SIGNUP=open): a fresh install gets its own key with no code, so the
        first thing the phone shows is the QR code. Capped per IP, per hour and in total."""
        if settings.signup != "open":
            raise err(403, "This server is invite-only. Ask for an invite code.", signup="invite")
        now = int(time.time())
        ip = client_ip(request)
        if (db.recent_signups_from(ip, now - 86400) >= SIGNUPS_PER_IP
                or db.recent_signups(now - 3600) >= SIGNUPS_PER_HOUR):
            raise err(429, "Too many new phones right now, try again later.", retry_after=3600)
        if db.active_users() >= settings.max_users:
            raise err(403, "This server is full. Ask its owner for an invite code.", signup="full")
        name, key = db.signup(ip)
        log.info("open sign-up: %s from %s", name, ip)
        return {"name": name, "key": key}

    # -- public ----------------------------------------------------------
    @app.get("/health")
    async def health():
        # time: the phone signs with the relay's clock (signing.SKEW), whatever its own says
        return {"ok": True, "version": __version__, "proto": PROTO, "tls": settings.tls, "signup": settings.signup,
                "time": int(time.time())}

    # -- pairing (pairing.py): show a code, the owner approves it, collect the key --------------
    @app.post("/pair")
    async def pair_start(request: Request):
        got = pairing.start(db, client_ip(request))
        if got is None:
            raise err(429, "Too many pairing requests, try again later.", retry_after=3600)
        log.info("pairing requested from %s", client_ip(request))
        return got

    @app.post("/pair/poll")
    async def pair_poll(request: Request, x_pair_token: str = Header(default="")):
        token = x_pair_token
        if not token:
            try:
                body = await request.json()
            except ValueError:
                body = None
            token = str(body.get("token", "")) if isinstance(body, dict) else ""
        state, got = pairing.collect(db, token)
        if state == "waiting":
            return JSONResponse({"state": "waiting"}, status_code=202)
        if state == "gone":
            raise err(404, "expired")
        log.info("pairing collected for %s", got["name"])
        return got

    @app.get("/dl", response_class=HTMLResponse)
    async def dl_page():
        have = settings.app_sis.exists()
        how = ("scan the code it shows with WhatsApp on your main phone" if settings.signup == "open"
               else "type the invite code you were given")
        link = '<p><a href="/dl/app.sis">Install Symchat</a></p>' if have else "<p>No build uploaded yet.</p>"
        return (
            "<!DOCTYPE html><html><head><meta name='viewport' content='width=device-width'>"
            "<title>Symchat</title></head><body style='font-family:sans-serif'>"
            f"<h2>Symchat</h2><p>Unofficial WhatsApp client for Symbian. Install it, open it and {how}.</p>{link}"
            "</body></html>"
        )

    @app.get("/dl/app.sis")
    async def dl_sis():
        if not settings.app_sis.exists():
            raise err(404, "not found")
        return FileResponse(settings.app_sis, media_type="application/vnd.symbian.install", filename="Symchat.sis")

    # -- account & linking -------------------------------------------------
    @app.get("/me")
    async def me(u=Depends(user)):
        gateway = "up"
        try:
            state = await refresh_state(u)
        except OpenWAError as e:  # gateway down must not break the phone
            log.warning("gateway check failed: %s", e)
            state, gateway = db.user(u["id"])["state"], "down"
        uid = u["id"]
        if state == "ready" and uid not in hooks_checked and uid not in hooks_pending and u["session_id"]:
            async def check_hook():
                try:
                    await ensure_hook(uid, u["session_id"], u["hook_secret"])
                finally:
                    hooks_pending.discard(uid)

            hooks_pending.add(uid)
            spawn(check_hook(), "webhook check")
        number = number_tag(uid) if state == "ready" and gateway == "up" else ""
        # ffmpeg: voice notes and stickers need it on the server (Device Check shows it)
        return {"name": u["name"], "state": state, "gateway": gateway, "number": number,
                "last_seq": db.last_seq(uid), "ffmpeg": FFMPEG}

    @app.post("/link/start")
    async def link_start(u=Depends(user)):
        try:
            sid = await ensure_session(u)
            s = await wa.session(sid)
            if s.get("status") == "ready":
                set_state(u["id"], "ready")
                return {"state": "ready"}
            if not s.get("engineLoaded"):
                spawn_start(u["id"], sid)
            set_state(u["id"], "connecting" if s.get("status") != "qr_ready" else "linking")
            return {"state": db.user(u["id"])["state"]}
        except OpenWAError as e:
            raise err(502, "gateway error", detail=e.body[:200])

    @app.post("/link/code")
    async def link_code(request: Request, u=Depends(user)):
        body = await request.json()
        phone = re.sub(r"[^0-9]", "", str(body.get("phone", "")))
        if not PHONE_RE.match(phone):
            raise err(400, "phone must be 6-15 digits with country code")
        now = time.monotonic()
        if now - last_code_request.get(u["id"], -1e9) < 30:
            raise err(429, "wait before asking for another code", retry_after=30)
        last_code_request[u["id"]] = now
        sid = u["session_id"] or await ensure_session(u)
        for _ in range(60):  # wait until the engine is up and offering a link
            s = await wa.session(sid)
            if s.get("status") == "ready":
                return {"state": "ready"}
            if s.get("status") == "qr_ready":
                break
            await asyncio.sleep(1)
        else:
            raise err(504, "WhatsApp did not start in time, try again")
        try:
            code = await wa.pairing_code(sid, phone)
        except OpenWAError as e:
            raise err(502, "could not get a code", detail=e.body[:200])
        code = code.replace("-", "")
        return {"code": f"{code[:4]}-{code[4:]}" if len(code) == 8 else code}

    @app.get("/link/qr.png")
    async def link_qr(u=Depends(user)):
        if not u["session_id"]:
            raise err(404, "no session")
        try:
            png = await wa.qr_png(u["session_id"])
        except OpenWAError:
            raise err(404, "no QR yet")
        return Response(png, media_type="image/png", headers={"Cache-Control": "no-store"})

    @app.post("/link/reset")
    async def link_reset(u=Depends(user)):
        """Unlink this account from the gateway and forget its cached chats (a new link may be another number)."""
        resets[u["id"]] = resets.get(u["id"], 0) + 1  # state checks already under way are now stale
        if u["session_id"]:
            try:
                await wa.logout(u["session_id"])
            except OpenWAError as e:
                log.info("logout: %s", e)
        uid = u["id"]
        db.x("DELETE FROM chats WHERE user_id=?", (uid,))
        db.x("DELETE FROM messages WHERE user_id=?", (uid,))
        shutil.rmtree(settings.media_dir / str(uid), ignore_errors=True)
        set_state(uid, "unlinked")
        # Again now that logout is done: a check started while it ran answers for the old link.
        resets[uid] = resets.get(uid, 0) + 1
        # The phone resumes its event cursor here, so nothing from the old link is replayed.
        return {"state": "unlinked", "seq": db.last_seq(uid)}

    # -- chats -------------------------------------------------------------
    @app.get("/chats")
    async def chats(u=Depends(user)):
        uid = u["id"]
        if u["session_id"] and u["state"] == "ready":
            try:
                for c in await wa.chats(u["session_id"], 100):  # VERIFY-LIVE: chat fields kind/archived/lastMessage*/unreadCount/muted
                    if c.get("kind") not in convert.SHOWN_KINDS or c.get("archived"):
                        continue
                    lt = c.get("lastMessageType") or "text"
                    snippet = convert.label(lt, c.get("lastMessage") or "") if c.get("lastMessage") or lt != "text" else ""
                    db.x(
                        """INSERT INTO chats (user_id, id, name, kind, ts, snippet, snippet_type, unread, muted)
                           VALUES (?,?,?,?,?,?,?,?,?)
                           ON CONFLICT(user_id, id) DO UPDATE SET name=excluded.name, kind=excluded.kind,
                             ts=MAX(ts, excluded.ts),
                             snippet=CASE WHEN excluded.ts>=ts AND excluded.snippet!='' THEN excluded.snippet ELSE snippet END,
                             snippet_type=CASE WHEN excluded.ts>=ts THEN excluded.snippet_type ELSE snippet_type END,
                             unread=MAX(excluded.unread, 0),
                             hidden=CASE WHEN excluded.ts>hidden AND hidden>0 THEN 0 ELSE hidden END""",
                        (uid, c["id"], c.get("name") or "", c.get("kind"), int(c.get("timestamp") or 0),
                         snippet[:200], convert.phone_type(lt), int(c.get("unreadCount") or 0),
                         1 if c.get("muted") else 0),
                    )
            except OpenWAError as e:
                log.warning("chat refresh failed: %s", e)
        rows = db.q("SELECT * FROM chats WHERE user_id=? AND hidden=0 ORDER BY ts DESC LIMIT 150", (uid,))
        return {"chats": [convert.chat_out(r) for r in rows]}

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
            if time.monotonic() - presence_subs.get(key, -1e9) > PRESENCE_RENEW:
                presence_subs[key] = time.monotonic()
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
                      MAX(c.unread, c.marked_unread, 0) AS chat_unread FROM messages m
                 JOIN chats c ON c.user_id=m.user_id AND c.id=m.chat_id
               WHERE m.user_id=? AND m.deleted=0 AND m.type IN ('text', 'image') AND m.body LIKE ? ESCAPE '\\'
               ORDER BY m.ts DESC LIMIT 30""", (uid, like))
        hits = []
        for r in rows:
            out = convert.message_out(r)
            out["chat_name"] = r["chat_name"] or convert.number_of(r["chat_id"])
            out["chat_initials"] = convert.initials(out["chat_name"])
            out["group"] = r["chat_kind"] == "group"
            out["unread"] = r["chat_unread"]
            hits.append(out)
        return {"chats": [convert.chat_out(c) for c in chats_], "messages": hits}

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

    @app.delete("/messages/{mid}")
    async def delete_message(mid: str, everyone: bool = False, u=Depends(user)):
        """Default: gone from this phone only. everyone=true: unsent in WhatsApp too (own messages,
        within WhatsApp's time limit), leaving "You deleted this message" like the official app."""
        m = own_message(u["id"], mid)
        if not everyone:
            db.x("UPDATE messages SET deleted=1 WHERE user_id=? AND id=?", (u["id"], mid))
            emit(u["id"], "del", {"id": mid, "chat": m["chat_id"]})
            return {"ok": True}
        if not m["from_me"]:
            raise err(403, "only your own messages can be deleted for everyone")
        if time.time() - m["ts"] > DELETE_WINDOW:
            raise err(409, "too old to delete for everyone")
        await act(u, m, lambda: wa.delete_for_everyone(u["session_id"], m["chat_id"], mid))
        db.x("UPDATE messages SET type='other', body='You deleted this message', reactions='{}' "
             "WHERE user_id=? AND id=?", (u["id"], mid))
        out = emit_message(u["id"], mid)
        if refresh_preview(u["id"], m["chat_id"], mid):
            chat_event(u["id"], m["chat_id"])
        return out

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

    def require_gateway_id(m) -> None:
        if m["id"].startswith(("local-", "fwd-")):
            raise err(409, "message id not available yet")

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

    # -- live events --------------------------------------------------------
    @app.get("/events")
    async def events(since: int = Query(0, ge=0), u=Depends(user)):
        uid = u["id"]
        if (u["state"] == "connecting" and u["session_id"] and uid not in recheck_pending
                and time.monotonic() - state_checked.get(uid, -1e9) > STATE_POLL):
            state_checked[uid] = time.monotonic()

            async def check() -> None:
                try:
                    await refresh_state(db.user(uid))
                except OpenWAError as e:
                    log.info("state check: %s", e)

            spawn(check(), "state check")
        deadline = time.monotonic() + settings.poll_timeout
        while True:
            last = db.last_seq(uid)
            if since > last:  # relay database was reset; tell the phone to resync
                return {"events": [], "seq": last, "reset": True}
            evs = db.events_since(uid, since)
            if evs:
                return {"events": evs, "seq": evs[-1]["seq"]}
            left = deadline - time.monotonic()
            if left <= 0:
                return {"events": [], "seq": since}
            await hub.wait(uid, min(left, 2.0))
            if not db.is_active(uid):  # key revoked while waiting
                raise err(401, "invalid key")

    # -- OpenWA webhooks -----------------------------------------------------
    @app.post("/hook/{uid}")
    async def hook(uid: int, request: Request, x_openwa_signature: str = Header(default="")):
        raw = await request.body()
        u = db.user(uid)
        if not u or u["revoked"] == 1:
            raise err(404, "not found")
        want = "sha256=" + hmac.new(u["hook_secret"].encode(), raw, sha256).hexdigest()
        if not hmac.compare_digest(want, x_openwa_signature):
            raise err(401, "bad signature")
        payload = json.loads(raw)
        if payload.get("sessionId") != u["session_id"]:
            return {"ok": False}
        event, data = payload.get("event", ""), payload.get("data") or {}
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
        if event == "message.sent" and data.get("isForwarded") is True:
            # A forwarded echo can arrive before the forward request returns its empty ID.
            async with send_locks[uid]:
                handle_event(uid, event, data)
        else:
            if event == "message.reaction" and data.get("messageId") and data.get("senderId"):
                await learn_phone(u)
            handle_event(uid, event, data)
        return {"ok": True}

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
        if event in ("message.received", "message.sent"):
            if data.get("kind", "individual") not in convert.SHOWN_KINDS or not data.get("id"):
                return
            row = convert.message_row(data)
            if event == "message.sent":
                row["from_me"], row["ack"] = 1, "sent"
            if not row["chat_id"]:
                return
            if event == "message.sent" and data.get("isForwarded") is True:
                reconcile_forward(uid, row)
            new = upsert_message(uid, row)
            if row["from_me"]:
                bump_ack(uid, row["id"], "sent")
            save_inline_media(uid, row["id"], data)
            touch_chat(uid, row["chat_id"], data.get("kind", "individual"), row, new and not row["from_me"])
            c = db.one("SELECT name FROM chats WHERE user_id=? AND id=?", (uid, row["chat_id"]))
            if c and not c["name"] and not data.get("isGroup") and row["author_name"] and not row["from_me"]:
                db.x("UPDATE chats SET name=? WHERE user_id=? AND id=?", (row["author_name"], uid, row["chat_id"]))
            m = db.one("SELECT * FROM messages WHERE user_id=? AND id=?", (uid, row["id"]))
            if not m["deleted"]:
                out = convert.message_out(m)
                out["new"] = new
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
            m = db.one("SELECT * FROM messages WHERE user_id=? AND id=?", (uid, mid))
            if m:
                db.x("UPDATE messages SET type='other', body='This message was deleted' WHERE user_id=? AND id=?", (uid, mid))
                emit(uid, "msg", convert.message_out(db.one("SELECT * FROM messages WHERE user_id=? AND id=?", (uid, mid))))
        elif event == "message.edited":
            mid = data.get("messageId")  # VERIFY-LIVE: messageId + body
            m = db.one("SELECT * FROM messages WHERE user_id=? AND id=?", (uid, mid))
            if m and m["type"] in ("text", "image"):
                db.x("UPDATE messages SET body=?, edited=1 WHERE user_id=? AND id=?", ((data.get("body") or "")[:8000], uid, mid))
                emit(uid, "msg", convert.message_out(db.one("SELECT * FROM messages WHERE user_id=? AND id=?", (uid, mid))))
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

    return app
