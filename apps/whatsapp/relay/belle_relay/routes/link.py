"""Account and linking: /me and the /link routes."""

from __future__ import annotations

import asyncio
import re
import shutil
import time

from fastapi import Depends, Request
from fastapi.responses import Response

from ..app import err, log
from ..openwa import OpenWAError

PHONE_RE = re.compile(r"^[0-9]{6,15}$")
FFMPEG = shutil.which("ffmpeg") is not None


def register(app, c) -> None:
    # shared state and helpers from create_app() in app.py
    db = c.db
    ensure_hook = c.ensure_hook
    ensure_session = c.ensure_session
    hooks_checked = c.hooks_checked
    hooks_pending = c.hooks_pending
    number_tag = c.number_tag
    refresh_state = c.refresh_state
    resets = c.resets
    set_state = c.set_state
    settings = c.settings
    spawn = c.spawn
    spawn_start = c.spawn_start
    user = c.user
    wa = c.wa

    last_code_request: dict[int, float] = {}
    last_reset: dict[int, float] = {}
    qr_cache: dict[int, tuple[bytes, float]] = {}  # user -> (PNG, fetched at)
    QR_FETCH_GAP = 10.0  # the phone refreshes the QR every 15 s; cap gateway fetches at 1 per 10 s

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
        # The QR changes only when the gateway restarts it, and the phone polls every 15 s:
        # serve the cached PNG inside the gap so a stuck phone can't flood the gateway.
        now = time.monotonic()
        cached = qr_cache.get(u["id"])
        if cached is not None and now - cached[1] < QR_FETCH_GAP:
            return Response(cached[0], media_type="image/png", headers={"Cache-Control": "no-store"})
        try:
            png = await wa.qr_png(u["session_id"])
        except OpenWAError:
            raise err(404, "no QR yet")
        qr_cache[u["id"]] = (png, now)
        return Response(png, media_type="image/png", headers={"Cache-Control": "no-store"})

    @app.post("/link/reset")
    async def link_reset(u=Depends(user)):
        """Unlink this account from the gateway and forget its cached chats (a new link may be another number).
        Rate-limited like /link/code: a logout on the gateway is not free, and a stuck phone must not loop it."""
        now = time.monotonic()
        if now - last_reset.get(u["id"], -1e9) < 30:
            raise err(429, "wait before unlinking again", retry_after=30)
        last_reset[u["id"]] = now
        qr_cache.pop(u["id"], None)  # a new link gets a new QR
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
