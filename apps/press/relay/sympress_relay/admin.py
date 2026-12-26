"""The relay's own page on the LAN: pairing code, phones, feeds and OPML."""

from __future__ import annotations

import base64
import binascii
import hmac
import ipaddress
import secrets
import socket
from html import escape

from aiohttp import web
from yarl import URL

from . import __version__, opml
from .pairing import Pairing
from .service import Relay

STYLE = """body{font:16px/1.5 system-ui,sans-serif;max-width:44rem;margin:2rem auto;padding:0 1rem;color:#1b1b1b;background:#fff}
h1{font-size:1.5rem}h2{font-size:1.1rem;margin-top:2rem}code{font-size:2rem;letter-spacing:.2em}
table{border-collapse:collapse;width:100%}td{border-top:1px solid #ddd;padding:.4rem .5rem .4rem 0;vertical-align:top}
.err{color:#a30000}button{font:inherit;padding:.3rem .8rem}form{display:inline}.note{background:#eef4ff;padding:.6rem .8rem}"""
HEADERS = {"Cache-Control": "no-store", "X-Frame-Options": "DENY", "Referrer-Policy": "no-referrer",
           "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'"}
LOCAL_SUFFIXES = (".local", ".lan", ".home.arpa", ".internal", ".localhost")


def local_name(host: str) -> bool:
    """An address, or a name only your own network knows. A web page elsewhere can point its own name at
    the relay and then read this page (DNS rebinding), so without a relay key other names are refused."""
    try:
        name = (URL("http://" + host).host or "").rstrip(".").lower()
    except ValueError:
        return False
    try:
        ipaddress.ip_address(name)
        return True
    except ValueError:
        return bool(name) and ("." not in name or name.endswith(LOCAL_SUFFIXES) or name == socket.getfqdn().lower())


def add_admin(app: web.Application, relay: Relay, pairing: Pairing) -> None:
    csrf = secrets.token_urlsafe(24)  # new at every start; an old page then has to be reloaded
    key = relay.config.relay_key

    def check_key(request: web.Request) -> None:
        if not key:
            if not local_name(request.host):
                raise web.HTTPForbidden(text="Open deze pagina met het IP-adres van de relay, of stel SYMPRESS_RELAY_KEY in.")
            return
        kind, _, given = request.headers.get("Authorization", "").partition(" ")
        try:
            password = base64.b64decode(given, validate=True).partition(b":")[2] if kind.lower() == "basic" else b""
        except binascii.Error:
            password = b""
        if not hmac.compare_digest(password, key.encode()):
            raise web.HTTPUnauthorized(text="De relaysleutel is nodig (als wachtwoord).",
                                       headers={"WWW-Authenticate": 'Basic realm="Sympress", charset="UTF-8"'})

    def page(note: str = "") -> web.Response:
        store, code = relay.store, pairing.current()
        hidden = f'<input type="hidden" name="csrf" value="{csrf}">'
        phones = "".join(
            f'<tr><td>{escape(d["name"] or "")}</td><td><form method="post" action="/admin/revoke">{hidden}'
            f'<input type="hidden" name="id" value="{d["id"]}"><button>Ontkoppel</button></form></td></tr>'
            for d in store.devices()) or "<tr><td>Nog geen telefoon gekoppeld.</td></tr>"
        rows = "".join(
            f'<tr><td>{escape(f["shown_title"])}<br><small>{escape(f["url"])}</small>'
            + (f'<br><small class="err">{escape(f["last_error"])} ({f["error_count"]}×)</small>' if f["last_error"] else "")
            + f'</td><td>{f["unread"]} ongelezen</td></tr>' for f in store.feeds()) or "<tr><td>Nog geen feeds.</td></tr>"
        shown = (f"<p><code>{code}</code></p><p>Vul deze code op de telefoon in. Hij is 5 minuten geldig en werkt één keer.</p>"
                 if code else "<p>Er is nu geen geldige code.</p>")
        return web.Response(content_type="text/html", headers=HEADERS, text=f"""<!doctype html><html lang="nl"><meta charset="utf-8">
<meta name="viewport" content="width=device-width"><title>Sympress-relay</title><style>{STYLE}</style>
<h1>{escape(relay.config.relay_name)}{" (demo)" if relay.config.demo else ""}</h1>{f'<p class="note">{escape(note)}</p>' if note else ""}
<h2>Telefoon koppelen</h2>{shown}
<form method="post" action="/admin/code">{hidden}<button>Nieuwe koppelcode</button></form>
<h2>Telefoons</h2><table>{phones}</table>
<h2>Feeds</h2><table>{rows}</table>
<h2>OPML</h2><p><a href="/admin/opml">Lijst downloaden</a></p>
<form method="post" action="/admin/opml" enctype="multipart/form-data">{hidden}<input type="file" name="file" accept=".opml,.xml" required>
<button>Lijst toevoegen</button></form><p><small>Sympress-relay {__version__}</small></p></html>""")

    async def form(request: web.Request):
        check_key(request)
        data = await request.post()
        if not hmac.compare_digest(str(data.get("csrf", "")).encode(), csrf.encode()):
            raise web.HTTPForbidden(text="Deze pagina is verlopen. Laad hem opnieuw.")
        return data

    # aiohttp handlers must be coroutines even when nothing is awaited (hence NOSONAR)
    async def show(request: web.Request) -> web.Response:  # NOSONAR
        check_key(request)
        return page()

    async def new_code(request: web.Request) -> web.Response:
        await form(request)
        pairing.new_code()
        raise web.HTTPSeeOther("/")

    async def revoke(request: web.Request) -> web.Response:
        data = await form(request)
        if str(data.get("id", "")).isdecimal():
            relay.store.revoke_device(int(data["id"]))
        raise web.HTTPSeeOther("/")

    async def download(request: web.Request) -> web.Response:  # NOSONAR
        check_key(request)
        return web.Response(body=opml.export(relay.store.feeds()), content_type="text/x-opml", charset="utf-8",
                            headers={"Content-Disposition": 'attachment; filename="sympress.opml"', "Cache-Control": "no-store"})

    async def upload(request: web.Request) -> web.Response:
        data = await form(request)
        file = data.get("file")
        try:
            wanted = opml.read(file.file.read() if isinstance(file, web.FileField) else b"")
        except ValueError as e:
            return page(str(e))
        added, skipped = relay.add_known_feeds(wanted)
        relay.start_refresh(added)
        return page(f"{len(added)} feeds toegevoegd, {skipped} overgeslagen.")

    app.router.add_get("/", show)
    app.router.add_post("/admin/code", new_code)
    app.router.add_post("/admin/revoke", revoke)
    app.router.add_get("/admin/opml", download)
    app.router.add_post("/admin/opml", upload)
