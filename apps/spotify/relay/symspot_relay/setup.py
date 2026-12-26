"""The setup page, in two places.

* **Local**, http://127.0.0.1:8800/setup in a browser on the relay host,
  for the LAN relay's single account. It trusts whoever sits there: the
  request must come from a loopback address *and* name a loopback Host (so
  a web page can't reach it through DNS rebinding).
* **Public**, https://<your domain>/setup, through nginx to a port the relay
  opens on 127.0.0.1 only. Anyone can make an account there with the code
  their phone shows, and then manages only that account (see accounts.py).

Four steps, as in Spotifast: paste your Client ID, sign in with Spotify,
set up the phone player (librespot), and pair the phone. Every POST needs
the page's CSRF token, so another site open in your browser can't press the
buttons for you.
"""

from __future__ import annotations

import asyncio
import html
import ipaddress
import json
import logging
import secrets
import time
from typing import Any

from aiohttp import ClientError, web
from yarl import URL

from . import tls
from .accounts import MAIN, SESSION_DAYS, AccountsFull, normalize_code, show_code
from .auth import AuthError
from .scrobble import SERVICES as SCROBBLE_SERVICES
from .scrobble import ConnectError

log = logging.getLogger(__name__)

LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}
COOKIE = "symspot_session"
SECURITY_HEADERS = {
    "Cache-Control": "no-store",
    "X-Frame-Options": "DENY",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Content-Security-Policy": (
        "default-src 'self'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
        "img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
    ),
}


def is_local(request: web.Request) -> bool:
    try:
        if not ipaddress.ip_address(request.remote or "").is_loopback:
            return False
        host = URL.build(scheme="http", authority=request.host or "").host or ""
    except ValueError:
        return False
    return host.lower() in LOOPBACK_HOSTS


def client_address(request: web.Request) -> str:
    """The browser's address. Behind nginx (which connects from loopback),
    nginx's X-Real-IP; never trusted from anyone else."""
    remote = request.remote or ""
    try:
        if ipaddress.ip_address(remote).is_loopback:
            return request.headers.get("X-Real-IP", remote)[:64]
    except ValueError:
        pass
    return remote


class SetupRoutes:
    def __init__(self, ctx: Any, public: bool = False) -> None:
        # ctx: the relay's Services (accounts, pairing, config, live accounts)
        self.ctx = ctx
        self.public = public
        self.csrf = secrets.token_urlsafe(24)
        self._tasks: set[asyncio.Task] = set()
        # Accounts whose phone player is being signed in with their Spotify
        # login right now, so the page doesn't offer "Approve playback" yet.
        self._auto_player: set[str] = set()

    @property
    def redirect_uri(self) -> str:
        c = self.ctx.config
        return c.public_url.rstrip("/") + "/login" if self.public else c.redirect_uri

    def add_to(self, app: web.Application) -> None:
        r = app.router
        r.add_get("/setup", self.page)
        r.add_get("/setup/status", self.status)
        r.add_post("/setup/client-id", self.client_id)
        r.add_get("/setup/signin", self.signin)
        r.add_get("/login", self.login_callback)
        r.add_post("/setup/signout", self.signout)
        r.add_post("/setup/playback", self.playback)
        r.add_post("/setup/playback/forget", self.playback_forget)
        r.add_post("/setup/phones/{key}/revoke", self.revoke)
        r.add_post("/setup/scrobble/listenbrainz", self.scrobble_listenbrainz)
        r.add_post("/setup/scrobble/lastfm", self.scrobble_lastfm)
        r.add_post("/setup/scrobble/lastfm/finish", self.scrobble_lastfm_finish)
        r.add_post("/setup/scrobble/{service}/off", self.scrobble_off)
        if self.public:
            r.add_get("/", self.home)
            r.add_get("/c/{code}", self.code_link)
            r.add_post("/setup/code", self.enter_code)
            r.add_post("/setup/logout", self.logout)
            r.add_post("/setup/account/delete", self.delete_account)
            r.add_post("/setup/playback/callback", self.playback_callback)
        else:
            r.add_post("/setup/pair/{id}/{action}", self.pair_action)

    # --- whose account ---------------------------------------------------------
    def account_of(self, request: web.Request):
        """The account this browser manages, or None."""
        if self.public:
            return self.ctx.account(self.ctx.accounts.session_account(request.cookies.get(COOKIE)))
        # A relay with a public site has no local account: everything is on the site.
        if is_local(request) and not self.ctx.config.public_url:
            return self.ctx.account(MAIN)
        return None

    def _guard(self, request: web.Request):
        account = self.account_of(request)
        if account is not None:
            return account
        if self.public:
            raise web.HTTPUnauthorized(text="Sign in on the setup page first.")
        raise web.HTTPForbidden(text="The setup page only opens on the relay computer: http://127.0.0.1:8800/setup")

    def _csrf(self, request: web.Request) -> None:
        if not secrets.compare_digest(request.headers.get("X-Symspot-CSRF", ""), self.csrf):
            raise web.HTTPForbidden(text="bad CSRF token; reload the page")

    def _post(self, request: web.Request):
        account = self._guard(request)
        self._csrf(request)
        return account

    def _set_session(self, resp: web.StreamResponse, token: str) -> None:
        resp.set_cookie(
            COOKIE, token, max_age=SESSION_DAYS * 86400, path="/", httponly=True,
            secure=self.ctx.config.public_url.startswith("https://"), samesite="Lax",
        )

    # --- JSON status (the page polls it) -----------------------------------
    def snapshot(self, a) -> dict[str, Any]:
        c = self.ctx
        busy = c.signing_in_player()
        return {
            "owner": True,
            "public": self.public,
            "client_id": a.auth.client_id or "",
            # Signed in before Symspot asked for these (playlist editing):
            # signing in again adds them.
            "missing_scopes": a.auth.missing_scopes(),
            "redirect_uri": self.redirect_uri,
            "signed_in": a.auth.signed_in,
            "account": a.auth.account_name or "",
            "playback": {
                "status": a.librespot.status,
                "detail": a.librespot.detail,
                "login_url": a.librespot.login_url,
                "device_name": a.config.device_name,
                # Signing the player in with the Spotify login just made:
                # nothing to approve unless that fails.
                "auto": a.id in self._auto_player or a.librespot.signing_in_with_token,
                # Another account's player sign-in holds librespot's callback port.
                "busy": busy is not None and busy is not a,
            },
            # Public site: phones pair by typing their code, never by a list
            # anyone could add to.
            "pending": [] if self.public else [
                {"id": r.id, "code": show_code(r.code), "name": r.name, "source": r.source,
                 "age": int(time.monotonic() - r.created)}
                for r in c.pairing.pending()
            ],
            "phones": [
                {"key": k, "name": v.get("name", ""), "last_seen": v.get("last_seen", 0)}
                for k, v in c.pairing.phones(a.id).items()
            ],
            "log": list(a.librespot.log_tail)[-15:],
            "scrobble": a.scrobbler.status(),
            "tls": {
                "port": c.config.tls_port or None,
                "fingerprint": tls.short_fingerprint(c.tls_fingerprint) if c.tls_fingerprint else "",
                # What an older Symspot build shows instead.
                "fingerprint_sha1": tls.short_fingerprint(c.tls_fingerprint_sha1) if c.tls_fingerprint_sha1 else "",
            },
        }

    async def status(self, request: web.Request) -> web.Response:
        account = self.account_of(request)
        if self.public and account is None:
            c = self.ctx
            accounts = c.accounts
            full = len([a for a in accounts.all() if a != MAIN]) >= accounts.max_accounts
            return web.json_response(
                {"owner": False, "public": True, "full": full, "tls": {
                    "fingerprint": tls.short_fingerprint(c.tls_fingerprint) if c.tls_fingerprint else ""}},
                headers={"Cache-Control": "no-store"})
        account = self._guard(request)
        return web.json_response(self.snapshot(account), headers={"Cache-Control": "no-store"})

    # --- accounts (public site) --------------------------------------------------
    async def home(self, request: web.Request) -> web.Response:
        raise web.HTTPFound("/setup")

    async def code_link(self, request: web.Request) -> web.Response:
        """symspot.example.com/c/KQ7M4HXT, the link the phone shows (and its
        QR code): the setup page with the code filled in. It never pairs by
        itself: a link anyone can send you mustn't add their phone to your
        account, so the page still waits for you to press the button."""
        code = normalize_code(request.match_info["code"])[:16]
        raise web.HTTPFound(f"/setup?code={code}" if code else "/setup")

    async def enter_code(self, request: web.Request) -> web.Response:
        """A code from a phone.

        * A sign-in code (Settings → Sign in on a computer): signs this
          browser in to that phone's account.
        * A pairing code: pairs the phone to this browser's account; with no
          account yet, makes one first.
        """
        self._csrf(request)
        c = self.ctx
        accounts = c.accounts
        source = client_address(request)
        if accounts.blocked(source):
            return web.json_response(
                {"ok": False, "error": "Too many wrong codes. Wait ten minutes."}, status=429)
        code = normalize_code(str((await _json(request)).get("code", "")))
        signed = accounts.redeem_browser_code(code)
        if signed:
            resp = web.json_response({"ok": True, "kind": "signed_in"})
            self._set_session(resp, signed[1])
            return resp
        req = c.pairing.find_by_code(code)
        if req is None:
            accounts.failed(source)
            return web.json_response(
                {"ok": False, "error": "That code isn't valid. Codes last ten minutes; check it and try again."},
                status=400)
        account = self.account_of(request)
        if account is not None:
            c.pairing.approve(req.id, account.id)
            log.info("paired %r to account %s", req.name, account.id)
            return web.json_response({"ok": True, "kind": "paired", "name": req.name})
        try:
            account = c.create_account(req.name, source)
        except AccountsFull as exc:
            return web.json_response({"ok": False, "error": str(exc)}, status=403)
        c.pairing.approve(req.id, account.id)
        log.info("new account %s for %r from %s", account.id, req.name, source)
        resp = web.json_response({"ok": True, "kind": "created", "name": req.name})
        self._set_session(resp, accounts.new_session(account.id))
        return resp

    async def logout(self, request: web.Request) -> web.Response:
        self._csrf(request)
        self.ctx.accounts.end_session(request.cookies.get(COOKIE))
        resp = web.json_response({"ok": True})
        resp.del_cookie(COOKIE, path="/")
        return resp

    async def delete_account(self, request: web.Request) -> web.Response:
        """Delete this account: its Spotify sign-ins, player and phones."""
        account = self._post(request)
        await self.ctx.delete_account(account.id)
        log.info("account %s deleted by its owner", account.id)
        resp = web.json_response({"ok": True})
        resp.del_cookie(COOKIE, path="/")
        return resp

    # --- actions -------------------------------------------------------------
    async def client_id(self, request: web.Request) -> web.Response:
        a = self._post(request)
        body = await _json(request)
        try:
            a.auth.set_client_id(str(body.get("client_id", "")))
        except AuthError as exc:
            return web.json_response({"ok": False, "error": str(exc)}, status=400)
        return web.json_response({"ok": True})

    async def signin(self, request: web.Request) -> web.Response:
        a = self._guard(request)
        try:
            url = a.auth.authorize_url(self.redirect_uri)
        except AuthError:
            raise web.HTTPFound("/setup") from None
        raise web.HTTPFound(url)

    async def login_callback(self, request: web.Request) -> web.Response:
        a = self._guard(request)
        if "error" in request.query:
            return _message_page("Sign-in cancelled", f"Spotify said: {request.query['error']}.")
        library_id = None
        try:
            await a.auth.finish(request.query.get("code", ""), request.query.get("state", ""))
            a.api._me = None
            a.cache.clear()
            library_id = await a.api.my_id()
        except AuthError as exc:
            return _message_page("Sign-in failed", str(exc))
        except Exception:  # the profile fetch is nice to have
            log.warning("could not read the Spotify profile", exc_info=True)
        a.sync.nudge()
        self._start_player_sign_in(a, library_id)
        raise web.HTTPFound("/setup")

    def _start_player_sign_in(self, a, library_id: str | None) -> None:
        """Right after "Sign in with Spotify", sign the phone player in with
        that same login (it includes "streaming"), so there's no second
        approval. If Spotify won't take it, the page offers "Approve
        playback" as before."""
        lib = a.librespot
        replace = bool(lib.has_credentials and library_id and lib.credential_username != library_id)
        if lib.status == "logging_in":
            return
        if not replace and (lib.has_credentials or lib.status not in ("needs_login", "error", "off")):
            return
        if not (a.config.librespot and a.auth.has_scope("streaming")):
            return

        async def run() -> None:
            try:
                await self._try_player_token(a, replace=replace)
            except Exception:
                log.warning("could not reset playback after automatic sign-in failed", exc_info=True)

        task = asyncio.create_task(run(), name=f"player-sign-in-{a.id}")
        self._tasks.add(task)
        self._auto_player.add(a.id)

        def done(t: asyncio.Task) -> None:
            self._tasks.discard(t)
            if not any(o.get_name() == t.get_name() for o in self._tasks):
                self._auto_player.discard(a.id)

        task.add_done_callback(done)

    async def _try_player_token(self, a, *, replace: bool = False) -> bool:
        lib = a.librespot
        if lib.status == "logging_in":
            return False
        if lib.has_credentials and not replace:
            return True
        try:
            token = await a.auth.access_token()
        except Exception:
            log.warning("could not get a Spotify token for playback", exc_info=True)
            if lib.status != "logging_in":
                await lib.token_login_failed()
            return False
        try:
            return await lib.login_with_token(token, replace=replace)
        except Exception:
            log.warning("signing the player in with the Spotify login failed", exc_info=True)
            return False

    async def signout(self, request: web.Request) -> web.Response:
        a = self._post(request)
        a.auth.sign_out()
        a.api._me = None
        a.sync.nudge()
        return web.json_response({"ok": True})

    async def playback(self, request: web.Request) -> web.Response:
        a = self._post(request)
        lib = a.librespot
        # First try the Spotify sign-in we already have: then there's nothing
        # more to approve.
        if a.auth.signed_in and a.auth.has_scope("streaming") and await self._try_player_token(a):
            return web.json_response({"ok": True, "done": True})
        busy = self.ctx.signing_in_player()
        if busy is not None and busy is not a:
            return web.json_response(
                {"ok": False, "error": "Someone else on this relay is approving playback right now. Try again in a minute."},
                status=409)
        try:
            url = await lib.begin_login()
        except RuntimeError as exc:
            return web.json_response({"ok": False, "error": str(exc)}, status=500)
        return web.json_response({"ok": True, "url": url})

    async def playback_callback(self, request: web.Request) -> web.Response:
        """The address the browser landed on after librespot's Spotify sign-in.

        That address is http://127.0.0.1:5588/login?code=... on *your*
        computer, where nothing answers. Pasted here, it goes to librespot,
        which is waiting on the relay's own 127.0.0.1:5588.
        """
        a = self._post(request)
        port = a.config.librespot_oauth_port
        if a.librespot.status != "logging_in":
            return web.json_response(
                {"ok": False, "error": "Playback sign-in isn't waiting. Click Approve playback first."}, status=409)
        try:
            url = URL(str((await _json(request)).get("url", "")).strip())
        except ValueError:
            url = URL()
        if url.host not in LOOPBACK_HOSTS or url.port != port or url.path != "/login" or "code" not in url.query:
            return web.json_response(
                {"ok": False, "error": f"Paste the whole address, starting with http://127.0.0.1:{port}/login?code="},
                status=400)
        target = URL.build(scheme="http", host="127.0.0.1", port=port, path="/login", query=url.query)
        try:
            async with self.ctx.session.get(target, allow_redirects=False) as resp:
                await resp.read()
        except (ClientError, OSError) as exc:
            return web.json_response(
                {"ok": False, "error": f"The player's sign-in isn't waiting any more ({exc}). Start again."},
                status=502)
        return web.json_response({"ok": True})

    async def playback_forget(self, request: web.Request) -> web.Response:
        a = self._post(request)
        a.librespot.forget()
        return web.json_response({"ok": True})

    async def pair_action(self, request: web.Request) -> web.Response:
        a = self._post(request)
        req_id, action = request.match_info["id"], request.match_info["action"]
        if action == "approve":
            ok = self.ctx.pairing.approve(req_id, a.id)
        elif action == "deny":
            ok = self.ctx.pairing.deny(req_id)
        else:
            raise web.HTTPNotFound()
        return web.json_response({"ok": ok})

    async def revoke(self, request: web.Request) -> web.Response:
        a = self._post(request)
        return web.json_response({"ok": self.ctx.pairing.revoke(request.match_info["key"], a.id)})

    # --- scrobbling (scrobble.py) --------------------------------------------
    @staticmethod
    async def _connecting(job) -> web.Response:
        try:
            url = await job
        except ConnectError as exc:
            return web.json_response({"ok": False, "error": str(exc)}, status=400)
        return web.json_response({"ok": True, "url": url} if url else {"ok": True})

    async def scrobble_listenbrainz(self, request: web.Request) -> web.Response:
        a = self._post(request)
        token = str((await _json(request)).get("token", "")).strip()
        return await self._connecting(a.scrobbler.connect_listenbrainz(token))

    async def scrobble_lastfm(self, request: web.Request) -> web.Response:
        a = self._post(request)
        body = await _json(request)
        return await self._connecting(a.scrobbler.begin_lastfm(
            str(body.get("key", "")).strip().lower(), str(body.get("secret", "")).strip().lower()))

    async def scrobble_lastfm_finish(self, request: web.Request) -> web.Response:
        a = self._post(request)
        return await self._connecting(a.scrobbler.finish_lastfm())

    async def scrobble_off(self, request: web.Request) -> web.Response:
        a = self._post(request)
        service = request.match_info["service"]
        if service not in SCROBBLE_SERVICES:
            raise web.HTTPNotFound()
        a.scrobbler.disconnect(service)
        return web.json_response({"ok": True})

    # --- the page ----------------------------------------------------------
    async def page(self, request: web.Request) -> web.Response:
        c = self.ctx.config
        if not self.public:
            if c.public_url and is_local(request):
                return _message_page(
                    "Set up on the website",
                    f"This relay has a setup site, where each person makes their own account: {c.public_url}")
            self._guard(request)
        # Public: the page itself is served to anyone; without a session it
        # only shows the code box (the data comes from /status).
        body = (
            PAGE.replace("{{CSRF}}", json.dumps(self.csrf))
            .replace("{{REDIRECT}}", html.escape(self.redirect_uri))
            .replace("{{DEVICE}}", html.escape(c.device_name))
            .replace("{{OAUTHPORT}}", str(c.librespot_oauth_port))
            .replace("{{PUBLIC}}", "true" if self.public else "false")
        )
        return web.Response(text=body, content_type="text/html", headers=SECURITY_HEADERS)


async def _json(request: web.Request) -> dict[str, Any]:
    try:
        body = await request.json()
    except ValueError:
        return {}
    return body if isinstance(body, dict) else {}


def _message_page(title: str, text: str, status: int = 200) -> web.Response:
    return web.Response(
        text=f"<!doctype html><meta charset=utf-8><title>{html.escape(title)}</title>"
        f"<body style='font:16px system-ui;margin:3em'><h1>{html.escape(title)}</h1>"
        f"<p>{html.escape(text)}</p><p><a href='/setup'>Back to setup</a></p>",
        content_type="text/html",
        status=status,
        headers=SECURITY_HEADERS,
    )


PAGE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Symspot setup</title>
<style>
  :root { color-scheme: light dark; --accent: #1db954; --muted: #888; }
  body { font: 16px/1.5 system-ui, sans-serif; max-width: 44rem; margin: 2rem auto; padding: 0 1rem; }
  h1 { font-size: 1.6rem; margin-bottom: .2rem; }
  .sub { color: var(--muted); margin-top: 0; }
  section { border: 1px solid #8884; border-radius: 12px; padding: 1rem 1.2rem; margin: 1rem 0; }
  section h2 { font-size: 1.1rem; margin: 0 0 .4rem; display: flex; gap: .6rem; align-items: center; }
  .n { display: inline-grid; place-items: center; width: 1.6rem; height: 1.6rem; border-radius: 50%;
       background: #8883; font-size: .9rem; }
  .done .n { background: var(--accent); color: #fff; }
  .done .n::after { content: "✓"; } .done .n span { display: none; }
  [hidden] { display: none !important; }  /* .btn/.row set display, which would beat it */
  button, .btn { font: inherit; padding: .45rem .9rem; border-radius: 999px; border: 1px solid #8886;
       background: transparent; color: inherit; cursor: pointer; text-decoration: none; display: inline-block; }
  .primary { background: var(--accent); border-color: var(--accent); color: #fff; font-weight: 600; }
  input { font: inherit; padding: .4rem .6rem; width: 22rem; max-width: 100%; border-radius: 8px; border: 1px solid #8886; }
  code { background: #8882; padding: .1rem .3rem; border-radius: 4px; }
  .code { font-size: 2rem; letter-spacing: .4rem; font-weight: 700; }
  .muted { color: var(--muted); } .err { color: #e5484d; }
  .warn { color: #c77700; } .ok { color: #1db954; font-weight: 600; }
  ol { padding-left: 1.2rem; } li { margin: .2rem 0; }
  pre { font-size: .75rem; max-height: 12rem; overflow: auto; background: #8881; padding: .5rem; border-radius: 6px; }
  .row { display: flex; gap: .6rem; align-items: center; flex-wrap: wrap; margin: .4rem 0; }
  .codein { width: 11rem; font-size: 1.3rem; letter-spacing: .15rem; text-transform: uppercase; font-family: ui-monospace, monospace; }
</style></head>
<body>
<h1>Symspot</h1>
<p class="sub" id="sub">Spotify on your Nokia. This page sets up the relay on this computer.</p>

<section id="locked" hidden><h2>Get started</h2>
  <p>Open Symspot on your Nokia and enter the code it shows here (or scan the QR code it shows with
  another phone). New here? That makes your account and pairs the phone in one go.</p>
  <div class="row"><input id="lockcode" class="codein" placeholder="ABCD-EFGH" autocomplete="off" spellcheck="false">
  <button class="primary" onclick="enterCode('lockcode')">Continue</button></div>
  <p id="linkwarn" class="warn" hidden>This code came from a link. Only continue if <b>your own phone</b> shows
  this code right now. If someone sent you the link, don't: it would make their phone the owner of what you set up here.</p>
  <p id="lockkey" class="muted" hidden>The phone also shows a key. Only go on if it reads <b class="fp"></b>:
  if not, something is between the phone and this site.</p>
  <p id="lockfull" class="warn" hidden>This relay has no room for new accounts right now. You can still sign in to an account you have.</p>
  <p class="muted">Already have an account? On a paired phone: Settings → <b>Sign in on a computer</b>, then enter that code.</p>
</section>

<section id="pairbox" hidden><h2>Pair another phone</h2>
  <p>Type the code that phone shows:</p>
  <div class="row"><input id="paircode" class="codein" placeholder="ABCD-EFGH" autocomplete="off" spellcheck="false">
  <button class="primary" onclick="enterCode('paircode')">Pair</button></div>
  <p id="pairkey" class="muted" hidden>The phone also shows a key. Only pair if it reads <b class="fp"></b>:
  if not, something is between the phone and this relay.</p>
  <p id="pairmsg" class="muted"></p>
</section>

<div id="steps">
<p id="welcome" class="ok" hidden>Your account is made and your phone is paired.</p>
<p id="nextstep" class="ok" hidden></p>

<section id="s1"><h2><span class="n"><span>1</span></span> Register Symspot with Spotify</h2>
  <div id="s1body">
  <ol>
    <li>Open the <a href="https://developer.spotify.com/dashboard" target="_blank" rel="noopener">Spotify developer dashboard</a> and click <b>Create app</b>.</li>
    <li>Any name and description. Redirect URI: <code>{{REDIRECT}}</code> (click <b>Add</b>). Tick <b>Web API</b>.</li>
    <li>Save, then copy the <b>Client ID</b> here:</li>
  </ol>
  <div class="row"><input id="cid" placeholder="32-character Client ID" autocomplete="off" spellcheck="false">
  <button class="primary" onclick="saveClientId()">Save</button></div>
  <p class="muted">Spotify requires Premium on the account that creates the app.</p>
  </div>
  <p id="s1done" hidden>Client ID <code id="cidshow"></code> · <a href="#" onclick="editCid();return false">change</a></p>
</section>

<section id="s2"><h2><span class="n"><span>2</span></span> Sign in with Spotify</h2>
  <p id="s2text">Lets Symspot show your library and control playback.</p>
  <p id="s2play" class="muted" hidden></p>
  <div class="row"><a class="btn primary" id="signin" href="/setup/signin">Sign in with Spotify</a>
  <button id="signout" hidden onclick="post('/setup/signout')">Sign out</button>
  <button id="forget" hidden onclick="if(confirm('Sign the phone player out?'))post('/setup/playback/forget')">Sign out player</button></div>
</section>

<!-- Only shown when the phone player couldn't use the sign-in above. -->
<section id="s3" hidden><h2><span class="n"><span>3</span></span> Approve playback on the phone</h2>
  <p>Spotify didn't let the phone player use your sign-in, so it needs one more approval. Then the relay
  plays as the Spotify Connect device <b>{{DEVICE}}</b>, which streams to the phone.</p>
  <p id="s3status" class="muted"></p>
  <div class="row"><button class="primary" id="playback" onclick="startPlayback()">Approve playback</button>
  <a id="playlink" class="btn" target="_blank" rel="noopener" hidden>Open the Spotify sign-in</a></div>
  <div id="pastebox" hidden>
    <p>After you approve, Spotify sends you to a page that <b>won't load</b> (its address starts with
    <code>http://127.0.0.1:{{OAUTHPORT}}/login</code>). That's expected: copy the whole address from that tab and paste it here.</p>
    <div class="row"><input id="pasteurl" placeholder="http://127.0.0.1:{{OAUTHPORT}}/login?code=…" autocomplete="off" spellcheck="false">
    <button class="primary" onclick="pasteCallback()">Done</button></div>
  </div>
  <details><summary class="muted">librespot log</summary><pre id="log"></pre></details>
</section>

<section id="s4"><h2><span class="n"><span>4</span></span> Pair your phone</h2>
  <p id="s4text">Open Symspot on the phone. It finds this relay on the same WLAN (or type its address) and shows a code. Approve the same code here, and only if it's your phone: check the address it comes from.</p>
  <p id="tlsnote" class="muted" hidden>The phone connects with HTTPS. It also shows a fingerprint: check it reads <b id="tlsfp"></b><span id="tlsold"></span>. If it doesn't, deny the request: something is between the phone and this relay.</p>
  <div id="pending"></div>
  <div id="phones"></div>
</section>
<section id="s5"><h2>Scrobbling <span class="muted">(optional)</span></h2>
  <p>Adds every song you play to your listening history, whichever device plays it.</p>
  <div id="lb"><p><b>ListenBrainz</b> <span id="lbstate" class="muted"></span></p>
    <div class="row" id="lbform"><input id="lbtoken" type="password" placeholder="User token" autocomplete="off">
    <button class="primary" onclick="scrobble('listenbrainz', {token: val('lbtoken')})">Connect</button>
    <a class="btn" href="https://listenbrainz.org/settings/" target="_blank" rel="noopener">Find my token</a></div>
    <button id="lboff" hidden onclick="scrobble('listenbrainz/off')">Disconnect</button></div>
  <div id="lf"><p><b>Last.fm</b> <span id="lfstate" class="muted"></span></p>
    <div id="lfform"><p class="muted">Make a free <a href="https://www.last.fm/api/account/create" target="_blank" rel="noopener">API account</a> (any name, no callback address), then copy both values here.</p>
    <div class="row"><input id="lfkey" placeholder="API key" autocomplete="off" spellcheck="false">
    <input id="lfsecret" type="password" placeholder="Shared secret" autocomplete="off">
    <button class="primary" onclick="connectLastfm()">Connect</button></div></div>
    <div id="lfwait" hidden><p>Allow access in the Last.fm tab that opened, then come back.</p>
    <p><a id="lflink" hidden target="_blank" rel="noopener">No tab opened? Allow access here.</a></p>
    <button class="primary" onclick="scrobble('lastfm/finish')">I allowed it</button></div>
    <button id="lfoff" hidden onclick="scrobble('lastfm/off')">Disconnect</button></div>
</section>
<p id="logoutrow" hidden><button onclick="logout()">Sign this browser out</button>
  <button onclick="deleteAccount()">Delete my account</button></p>
</div>

<script>
const CSRF = {{CSRF}};
const PUBLIC = {{PUBLIC}};
let editingCid = false;
// symspot.example.com/c/CODE (the phone's link or QR code) fills the code in
// on the "Get started" box only, with a warning, and still waits for the
// button. Never in "Pair another phone": a link someone sends you must not
// be one click away from adding their phone to your account.
const linkCode = (new URLSearchParams(location.search).get("code") || "").replace(/[^A-Za-z0-9]/g, "").toUpperCase();
if (linkCode) {
  const shown = linkCode.length === 8 ? linkCode.slice(0, 4) + "-" + linkCode.slice(4) : linkCode;
  document.getElementById("lockcode").value = shown;
  document.getElementById("linkwarn").hidden = false;
  history.replaceState(null, "", "/setup");
}
async function enterCode(id) {
  const box = document.getElementById(id);
  const j = await post("/setup/code", {code: box.value});
  const msg = document.getElementById("pairmsg");
  if (j.ok) {
    for (const other of ["lockcode", "paircode"]) document.getElementById(other).value = "";
    document.getElementById("linkwarn").hidden = true;
    if (j.kind === "paired") msg.textContent = "Paired " + j.name + ". It connects in a moment.";
    if (j.kind === "created") document.getElementById("welcome").hidden = false;
  } else {
    if (id === "paircode") msg.textContent = j.error || "That didn't work."; else alert(j.error || "That didn't work.");
  }
}
async function pasteCallback() {
  const j = await post("/setup/playback/callback", {url: document.getElementById("pasteurl").value});
  if (!j.ok) alert(j.error || "That didn't work."); else document.getElementById("pasteurl").value = "";
}
async function logout() { await post("/setup/logout"); location.reload(); }
async function deleteAccount() {
  if (!confirm("Delete your Symspot account? This signs out Spotify and the phone player, and unpairs your phones. It can't be undone.")) return;
  await post("/setup/account/delete"); location.reload();
}
for (const id of ["lockcode", "paircode"])
  document.getElementById(id).addEventListener("keydown", e => { if (e.key === "Enter") enterCode(id); });
async function post(url, body) {
  const r = await fetch(url, {method: "POST", headers: {"Content-Type": "application/json", "X-Symspot-CSRF": CSRF},
                              body: JSON.stringify(body || {})});
  const j = await r.json().catch(() => ({}));
  refresh();
  return j;
}
async function saveClientId() {
  const j = await post("/setup/client-id", {client_id: document.getElementById("cid").value});
  if (!j.ok) alert(j.error || "That doesn't look like a Client ID.");
  else editingCid = false;
}
const val = id => document.getElementById(id).value;
async function scrobble(what, body) {
  const j = await post("/setup/scrobble/" + what, body);
  if (!j.ok) alert(j.error || "That didn't work.");
  else for (const id of ["lbtoken", "lfkey", "lfsecret"]) document.getElementById(id).value = "";
  return j;
}
async function connectLastfm() {
  const j = await scrobble("lastfm", {key: val("lfkey"), secret: val("lfsecret")});
  if (j.url) { const a = document.getElementById("lflink"); a.href = j.url; a.hidden = false; window.open(j.url, "_blank", "noopener"); }
}
function showScrobble(id, row) {
  const on = !!row.user;
  document.getElementById(id + "state").textContent = row.rejected ? "Connect again: it stopped accepting " + row.user + "."
    : on ? "Connected as " + row.user + "." + (row.waiting ? " " + row.waiting + " waiting to be sent." : "") : "";
  document.getElementById(id + "form").hidden = (on && !row.rejected) || row.approving;
  document.getElementById(id + "off").hidden = !on && !row.approving;
}
function editCid() { editingCid = true; refresh(); }
async function startPlayback() {
  document.getElementById("s3status").textContent = "Starting the sign-in…";
  const j = await post("/setup/playback");
  if (j.done) document.getElementById("s3status").textContent = "Signed in with your Spotify account.";
  else if (j.url) { const a = document.getElementById("playlink"); a.href = j.url; a.hidden = false; window.open(j.url, "_blank", "noopener"); }
  else if (j.error) document.getElementById("s3status").textContent = j.error;
}
const STATUS = {
  missing: "librespot is not installed (macOS: brew install librespot; Linux: see relay/deploy/README.md).",
  needs_login: "Not set up yet.",
  logging_in: PUBLIC ? "Approve in the Spotify tab that opened, then paste the address below." : "Waiting for you to approve in the browser tab that just opened…",
  starting: "Connecting to Spotify…",
  ready: "Ready. “{{DEVICE}}” is in every Spotify app’s device list.",
  error: "Problem: ",
  off: "Starting…",
};
function el(tag, attrs, ...kids) {
  const e = document.createElement(tag);
  Object.assign(e, attrs || {});
  for (const k of kids) e.append(k);
  return e;
}
async function refresh() {
  let s;
  try { s = await (await fetch("/setup/status")).json(); } catch (e) { return; }
  document.getElementById("locked").hidden = s.owner;
  document.getElementById("steps").hidden = !s.owner;
  document.getElementById("pairbox").hidden = !(s.owner && s.public);
  document.getElementById("logoutrow").hidden = !(s.owner && s.public);
  if (s.public) document.getElementById("sub").textContent = "Spotify on your Nokia, through this Symspot relay.";
  for (const b of document.querySelectorAll(".fp")) b.textContent = s.tls ? s.tls.fingerprint : "";
  if (!s.owner) {
    document.getElementById("lockfull").hidden = !s.full;
    document.getElementById("lockkey").hidden = !(s.tls && s.tls.fingerprint);
    return;
  }
  if (s.public) document.getElementById("s4text").textContent =
    "Your phone is paired. To add another one, type its code in “Pair another phone” above.";
  const step = (id, done) => document.getElementById(id).classList.toggle("done", !!done);
  const reauth = s.signed_in && s.missing_scopes.length > 0;
  step("s1", s.client_id); step("s2", s.signed_in && !reauth);
  step("s3", s.playback.status === "ready"); step("s4", s.phones.length > 0);
  document.getElementById("s1body").hidden = !!s.client_id && !editingCid;
  document.getElementById("s1done").hidden = !s.client_id || editingCid;
  document.getElementById("cidshow").textContent = s.client_id;
  document.getElementById("signin").hidden = (s.signed_in && !reauth) || !s.client_id;
  document.getElementById("signin").textContent = reauth ? "Sign in again" : "Sign in with Spotify";
  document.getElementById("signout").hidden = !s.signed_in;
  document.getElementById("s2text").textContent = reauth
    ? "Signed in" + (s.account ? " as " + s.account : "") + ". Sign in once more to let Symspot add songs to your playlists."
    : s.signed_in
    ? "Signed in" + (s.account ? " as " + s.account : "") + "."
    : (s.client_id ? "Lets Symspot show your library and control playback, and sets up playback on the phone too."
                 : "Save a Client ID first.");
  const p = s.playback;
  // Signing in with Spotify signs the phone player in too, so playback only
  // gets a step of its own when that didn't work.
  const approve = s.signed_in && !p.auto && ["needs_login", "error", "missing", "logging_in"].includes(p.status);
  const s3 = document.getElementById("s3"); s3.hidden = !approve;
  let num = 0;
  for (const sec of ["s1", "s2", "s3", "s4"].map(id => document.getElementById(id)))
    if (!sec.hidden) sec.querySelector(".n span").textContent = ++num;
  const stepOf = id => document.querySelector("#" + id + " .n span").textContent;
  const left = !s.client_id ? "Next: register Symspot with Spotify (step 1)."
    : !s.signed_in ? "Next: sign in with Spotify (step 2)." + (s.phones.length ? " That's the last thing to do." : "")
    : approve && p.status !== "logging_in" ? "Next: approve playback (step " + stepOf("s3") + ")."
    : p.status === "ready" && s.phones.length ? "All set. Open Symspot on your phone and play something."
    : "";
  const ns = document.getElementById("nextstep"); ns.textContent = left; ns.hidden = !left;
  const s2play = document.getElementById("s2play");
  s2play.hidden = !s.signed_in || approve;
  s2play.textContent = p.auto ? "Setting up playback on the phone with this sign-in…"
    : "Playback on the phone: " + (STATUS[p.status] || p.status);
  document.getElementById("s3status").textContent = (p.busy && p.status !== "logging_in"
    ? "Someone else on this relay is approving playback right now; if you click below, wait a minute first. " : "")
    + (STATUS[p.status] || p.status) + (p.status === "error" ? p.detail : (p.detail ? " (" + p.detail + ")" : ""));
  document.getElementById("playback").hidden = !["needs_login", "error"].includes(p.status) || !s.signed_in;
  document.getElementById("forget").hidden = !["ready", "starting"].includes(p.status);
  const link = document.getElementById("playlink");
  link.hidden = !(p.status === "logging_in" && p.login_url);
  document.getElementById("pastebox").hidden = !(PUBLIC && p.status === "logging_in");
  if (p.login_url) link.href = p.login_url;
  document.getElementById("log").textContent = s.log.join("\n");
  document.getElementById("tlsnote").hidden = !s.tls.fingerprint || s.public;
  document.getElementById("tlsfp").textContent = s.tls.fingerprint;
  document.getElementById("tlsold").textContent = s.tls.fingerprint_sha1
    ? " (an older Symspot shows " + s.tls.fingerprint_sha1 + ")" : "";
  document.getElementById("pairkey").hidden = !s.tls.fingerprint;
  for (const row of s.scrobble) showScrobble(row.name === "lastfm" ? "lf" : "lb", row);
  document.getElementById("lfwait").hidden = !s.scrobble.some(row => row.approving);
  const pend = document.getElementById("pending"); pend.replaceChildren(); pend.hidden = s.public;
  for (const r of s.pending) {
    pend.append(el("div", {className: "row"},
      el("span", {className: "code", textContent: r.code}),
      el("span", {textContent: r.name + (r.source ? " · from " + r.source : "")}),
      el("button", {className: "primary", textContent: "Approve", onclick: () => post(`/setup/pair/${r.id}/approve`)}),
      el("button", {textContent: "Deny", onclick: () => post(`/setup/pair/${r.id}/deny`)})));
  }
  if (!s.pending.length) pend.append(el("p", {className: "muted", textContent: "No phone is asking right now."}));
  const ph = document.getElementById("phones"); ph.replaceChildren();
  for (const p2 of s.phones) {
    ph.append(el("div", {className: "row"},
      el("span", {textContent: "📱 " + p2.name}),
      el("span", {className: "muted", textContent: "last seen " + new Date(p2.last_seen * 1000).toLocaleString()}),
      el("button", {textContent: "Unpair", onclick: () => confirm("Unpair " + p2.name + "?") && post(`/setup/phones/${p2.key}/revoke`)})));
  }
}
refresh(); setInterval(refresh, 1500);
</script>
</body></html>
"""
