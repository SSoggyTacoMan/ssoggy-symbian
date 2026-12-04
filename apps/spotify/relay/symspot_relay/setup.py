"""The setup page, http://127.0.0.1:8800/setup, in a browser on the relay host.

Four steps, as in Spotifast: paste your Client ID, sign in with Spotify,
approve playback (librespot), and approve the phone's pairing code.

Only answers on the relay host itself: the request must come from a
loopback address *and* name a loopback Host (so a web page can't reach it
through DNS rebinding). Every POST needs the page's CSRF token, so another
site open in your browser can't press the buttons for you.
"""

from __future__ import annotations

import html
import ipaddress
import json
import logging
import secrets
import time
from typing import Any

from aiohttp import web
from yarl import URL

from . import tls
from .auth import AuthError, SpotifyAuth

log = logging.getLogger(__name__)

LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}


def is_local(request: web.Request) -> bool:
    try:
        if not ipaddress.ip_address(request.remote or "").is_loopback:
            return False
        host = URL.build(scheme="http", authority=request.host or "").host or ""
    except ValueError:
        return False
    return host.lower() in LOOPBACK_HOSTS


class SetupRoutes:
    def __init__(self, ctx: Any) -> None:
        # ctx: the relay's Services (auth, api, librespot, pairing, hub, config)
        self.ctx = ctx
        self.csrf = secrets.token_urlsafe(24)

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
        r.add_post("/setup/pair/{id}/{action}", self.pair_action)
        r.add_post("/setup/phones/{key}/revoke", self.revoke)

    # --- guards ------------------------------------------------------------
    def _local(self, request: web.Request) -> None:
        if not is_local(request):
            raise web.HTTPForbidden(text="The setup page only opens on the relay computer: http://127.0.0.1:8800/setup")

    def _post(self, request: web.Request) -> None:
        self._local(request)
        if not secrets.compare_digest(request.headers.get("X-Symspot-CSRF", ""), self.csrf):
            raise web.HTTPForbidden(text="bad CSRF token; reload the page")

    # --- JSON status (the page polls it) -----------------------------------
    def snapshot(self) -> dict[str, Any]:
        c = self.ctx
        return {
            "client_id": c.auth.client_id or "",
            "redirect_uri": c.config.redirect_uri,
            "signed_in": c.auth.signed_in,
            "account": c.auth.account_name or "",
            "playback": {
                "status": c.librespot.status,
                "detail": c.librespot.detail,
                "login_url": c.librespot.login_url,
                "device_name": c.config.device_name,
            },
            "pending": [
                {"id": r.id, "code": r.code, "name": r.name, "source": r.source,
                 "age": int(time.monotonic() - r.created)}
                for r in c.pairing.pending()
            ],
            "phones": [
                {"key": k, "name": v.get("name", ""), "last_seen": v.get("last_seen", 0)}
                for k, v in c.pairing.phones().items()
            ],
            "log": list(c.librespot.log_tail)[-15:],
            "tls": {
                "port": c.config.tls_port or None,
                "fingerprint": tls.short_fingerprint(c.tls_fingerprint) if c.tls_fingerprint else "",
            },
        }

    async def status(self, request: web.Request) -> web.Response:
        self._local(request)
        return web.json_response(self.snapshot())

    # --- actions -------------------------------------------------------------
    async def client_id(self, request: web.Request) -> web.Response:
        self._post(request)
        body = await _json(request)
        try:
            self.ctx.auth.set_client_id(str(body.get("client_id", "")))
        except AuthError as exc:
            return web.json_response({"ok": False, "error": str(exc)}, status=400)
        return web.json_response({"ok": True})

    async def signin(self, request: web.Request) -> web.Response:
        self._local(request)
        try:
            url = self.ctx.auth.authorize_url()
        except AuthError:
            raise web.HTTPFound("/setup") from None
        raise web.HTTPFound(url)

    async def login_callback(self, request: web.Request) -> web.Response:
        self._local(request)
        auth: SpotifyAuth = self.ctx.auth
        if "error" in request.query:
            return _message_page("Sign-in cancelled", f"Spotify said: {request.query['error']}.")
        try:
            await auth.finish(request.query.get("code", ""), request.query.get("state", ""))
            await self.ctx.api.me()
        except AuthError as exc:
            return _message_page("Sign-in failed", str(exc))
        except Exception:  # the profile fetch is nice to have
            log.warning("could not read the Spotify profile", exc_info=True)
        self.ctx.sync.nudge()
        raise web.HTTPFound("/setup")

    async def signout(self, request: web.Request) -> web.Response:
        self._post(request)
        self.ctx.auth.sign_out()
        self.ctx.api._me = None
        self.ctx.sync.nudge()
        return web.json_response({"ok": True})

    async def playback(self, request: web.Request) -> web.Response:
        self._post(request)
        try:
            url = await self.ctx.librespot.begin_login()
        except RuntimeError as exc:
            return web.json_response({"ok": False, "error": str(exc)}, status=500)
        return web.json_response({"ok": True, "url": url})

    async def playback_forget(self, request: web.Request) -> web.Response:
        self._post(request)
        self.ctx.librespot.forget()
        return web.json_response({"ok": True})

    async def pair_action(self, request: web.Request) -> web.Response:
        self._post(request)
        req_id, action = request.match_info["id"], request.match_info["action"]
        if action == "approve":
            ok = self.ctx.pairing.approve(req_id)
        elif action == "deny":
            ok = self.ctx.pairing.deny(req_id)
        else:
            raise web.HTTPNotFound()
        return web.json_response({"ok": ok})

    async def revoke(self, request: web.Request) -> web.Response:
        self._post(request)
        return web.json_response({"ok": self.ctx.pairing.revoke(request.match_info["key"])})

    # --- the page ----------------------------------------------------------
    async def page(self, request: web.Request) -> web.Response:
        self._local(request)
        body = PAGE.replace("{{CSRF}}", json.dumps(self.csrf)).replace(
            "{{REDIRECT}}", html.escape(self.ctx.config.redirect_uri)
        ).replace("{{DEVICE}}", html.escape(self.ctx.config.device_name))
        return web.Response(
            text=body,
            content_type="text/html",
            headers={
                "Cache-Control": "no-store",
                "X-Frame-Options": "DENY",
                "Content-Security-Policy": "default-src 'self'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; frame-ancestors 'none'",
            },
        )


async def _json(request: web.Request) -> dict[str, Any]:
    try:
        body = await request.json()
    except ValueError:
        return {}
    return body if isinstance(body, dict) else {}


def _message_page(title: str, text: str) -> web.Response:
    return web.Response(
        text=f"<!doctype html><meta charset=utf-8><title>{html.escape(title)}</title>"
        f"<body style='font:16px system-ui;margin:3em'><h1>{html.escape(title)}</h1>"
        f"<p>{html.escape(text)}</p><p><a href='/setup'>Back to setup</a></p>",
        content_type="text/html",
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
  button, .btn { font: inherit; padding: .45rem .9rem; border-radius: 999px; border: 1px solid #8886;
       background: transparent; color: inherit; cursor: pointer; text-decoration: none; display: inline-block; }
  .primary { background: var(--accent); border-color: var(--accent); color: #fff; font-weight: 600; }
  input { font: inherit; padding: .4rem .6rem; width: 22rem; max-width: 100%; border-radius: 8px; border: 1px solid #8886; }
  code { background: #8882; padding: .1rem .3rem; border-radius: 4px; }
  .code { font-size: 2rem; letter-spacing: .4rem; font-weight: 700; }
  .muted { color: var(--muted); } .err { color: #e5484d; }
  ol { padding-left: 1.2rem; } li { margin: .2rem 0; }
  pre { font-size: .75rem; max-height: 12rem; overflow: auto; background: #8881; padding: .5rem; border-radius: 6px; }
  .row { display: flex; gap: .6rem; align-items: center; flex-wrap: wrap; margin: .4rem 0; }
</style></head>
<body>
<h1>Symspot</h1>
<p class="sub">Spotify on your Nokia. This page sets up the relay on this computer.</p>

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
  <div class="row"><a class="btn primary" id="signin" href="/setup/signin">Sign in with Spotify</a>
  <button id="signout" hidden onclick="post('/setup/signout')">Sign out</button></div>
</section>

<section id="s3"><h2><span class="n"><span>3</span></span> Set up playback on the phone</h2>
  <p>A separate approval lets the relay play as the Spotify Connect device <b>{{DEVICE}}</b>, which streams to the phone.</p>
  <p id="s3status" class="muted"></p>
  <div class="row"><button class="primary" id="playback" onclick="startPlayback()">Approve playback</button>
  <a id="playlink" class="btn" target="_blank" rel="noopener" hidden>Open the Spotify sign-in</a>
  <button id="forget" hidden onclick="if(confirm('Sign the phone player out?'))post('/setup/playback/forget')">Sign out player</button></div>
  <details><summary class="muted">librespot log</summary><pre id="log"></pre></details>
</section>

<section id="s4"><h2><span class="n"><span>4</span></span> Pair your phone</h2>
  <p>Open Symspot on the phone. It finds this relay on the same WLAN (or type its address) and shows a code. Approve the same code here, and only if it's your phone: check the address it comes from.</p>
  <p id="tlsnote" class="muted" hidden>The phone connects with HTTPS. It also shows a fingerprint: check it reads <b id="tlsfp"></b>. If it doesn't, deny the request: something is between the phone and this relay.</p>
  <div id="pending"></div>
  <div id="phones"></div>
</section>

<script>
const CSRF = {{CSRF}};
let editingCid = false;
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
function editCid() { editingCid = true; refresh(); }
async function startPlayback() {
  document.getElementById("s3status").textContent = "Starting the sign-in…";
  const j = await post("/setup/playback");
  if (j.url) { const a = document.getElementById("playlink"); a.href = j.url; a.hidden = false; }
  else if (j.error) document.getElementById("s3status").textContent = j.error;
}
const STATUS = {
  missing: "librespot is not installed (macOS: brew install librespot; Linux: see relay/deploy/README.md).",
  needs_login: "Not set up yet.",
  logging_in: "Waiting for you to approve in the browser tab that just opened…",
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
  const step = (id, done) => document.getElementById(id).classList.toggle("done", !!done);
  step("s1", s.client_id); step("s2", s.signed_in);
  step("s3", s.playback.status === "ready"); step("s4", s.phones.length > 0);
  document.getElementById("s1body").hidden = !!s.client_id && !editingCid;
  document.getElementById("s1done").hidden = !s.client_id || editingCid;
  document.getElementById("cidshow").textContent = s.client_id;
  document.getElementById("signin").hidden = s.signed_in || !s.client_id;
  document.getElementById("signout").hidden = !s.signed_in;
  document.getElementById("s2text").textContent = s.signed_in
    ? "Signed in" + (s.account ? " as " + s.account : "") + "."
    : (s.client_id ? "Lets Symspot show your library and control playback." : "Save a Client ID first.");
  const p = s.playback;
  document.getElementById("s3status").textContent = (STATUS[p.status] || p.status) + (p.status === "error" ? p.detail : (p.detail ? " (" + p.detail + ")" : ""));
  document.getElementById("playback").hidden = !["needs_login", "error"].includes(p.status) || !s.signed_in;
  document.getElementById("forget").hidden = !["ready", "starting"].includes(p.status);
  const link = document.getElementById("playlink");
  link.hidden = !(p.status === "logging_in" && p.login_url);
  if (p.login_url) link.href = p.login_url;
  document.getElementById("log").textContent = s.log.join("\n");
  document.getElementById("tlsnote").hidden = !s.tls.fingerprint;
  document.getElementById("tlsfp").textContent = s.tls.fingerprint;
  const pend = document.getElementById("pending"); pend.replaceChildren();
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
