"""Public routes: invite, sign-up, health, pairing, download page. No key needed."""

from __future__ import annotations

import time

from fastapi import Header, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse

from .. import __version__, pairing, signing
from ..app import err, log

REDEEM_FAILS_PER_IP = 5         # wrong invite codes per IP per 10 minutes
REDEEM_FAILS_GLOBAL = 30        # wrong codes per hour from everyone: with 10^9 codes, guessing stays hopeless
SIGNUPS_PER_IP = 3              # open sign-up: new phones per IP per day
SIGNUPS_PER_HOUR = 10           # ...and from everyone per hour
# Protocol level reported by /health (docs/PROTOCOL.md). Bump when a route or field is added.
PROTO = 2  # 2: signed requests, /pair, /health time


def register(app, c) -> None:
    # shared state and helpers: the Relay in app.py
    client_ip = c.client_ip
    db = c.db
    read_capped = c.read_capped
    settings = c.settings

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
            await read_capped(request, 4096)  # unauthenticated: a tiny cap, checked before reading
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
    async def health(request: Request, n: str = ""):
        # time: the phone signs with the relay's clock (signing.SKEW), whatever its own says. A phone that
        # sends its X-Belle-Id and a fresh nonce (?n=) also gets time_sig, and only trusts a time that carries it.
        t = int(time.time())
        out = {"ok": True, "version": __version__, "proto": PROTO, "tls": settings.tls, "signup": settings.signup,
               "time": t}
        sid = request.headers.get("x-belle-id", "")
        if sid and signing.NONCE_RE.match(n):
            u = db.user_by_sign_id(sid)
            if u is not None and u["sign_key"]:
                out["time_sig"] = signing.time_proof(u["sign_key"], t, n)
        return out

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
                await read_capped(request, 4096)  # unauthenticated: tiny cap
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
        link = ('<p><a href="/dl/app.sis" style="display:block;padding:14px;background:#075e54;color:#fff;'
                'text-align:center;text-decoration:none">Install Symchat</a></p>' if have
                else "<p>The app isn't on this server yet. Ask whoever runs it to add Symchat.sis.</p>")
        return (
            "<!DOCTYPE html><html><head><meta name='viewport' content='width=device-width'>"
            "<title>Install Symchat</title></head><body style='font-family:sans-serif;margin:16px'>"
            f"<h2>Symchat</h2><p>An unofficial WhatsApp app for Symbian phones.</p>{link}"
            f"<p>Once it's installed, open it and {how}.</p>"
            "</body></html>"
        )

    @app.get("/dl/app.sis")
    async def dl_sis():
        if not settings.app_sis.exists():
            raise err(404, "not found")
        return FileResponse(settings.app_sis, media_type="application/vnd.symbian.install", filename="Symchat.sis")
