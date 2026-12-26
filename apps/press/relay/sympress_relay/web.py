"""The phone API (docs/PROTOCOL.md) and the relay's own web page.

The phone sends its token as `Authorization: Bearer`. QML's Image and Audio can't send headers, so
their addresses carry `s=`, a signature for that one picture or recording, never the token.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import hmac
import json
import logging
import re
import secrets
import time
import traceback
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime

from aiohttp import ClientError, web

from . import __version__, images, opml
from .accounts import Accounts, Refused
from .admin import add_admin
from .config import Config
from .fetcher import FetchError, Fetcher
from .pairing import Pairing, PairError
from .service import Relay
from .store import Store

log = logging.getLogger("sympress")

API = "/api/v1"
RELAY = web.AppKey("relay", Relay)
PAIRING = web.AppKey("pairing", Pairing)
ACCOUNTS = web.AppKey("accounts", Accounts)
STREAMS = web.AppKey("streams", asyncio.Semaphore)
MAX_LIMIT = 100
MAX_HOLD = 25          # seconds a long-poll is held
ARTICLE_WAIT = 12      # the phone gives up after 15 s: send what we have before that
MAX_IDS = 500
MAX_STREAMS = 8        # podcasts passed on at once, on the public relay
ACCOUNT_STREAMS = 2    # and for one account
MAX_EPISODE_SECONDS = 4 * 3600     # on the public relay: no stream holds its place for ever
AUDIO_HEADERS = ("Content-Type", "Content-Length", "Content-Range", "Accept-Ranges")


def problem(status: int, code: str, message: str) -> web.HTTPException:
    """An error answer: {"error": {code, message}}, the message in Dutch for the phone's screen."""
    kind = {400: web.HTTPBadRequest, 401: web.HTTPUnauthorized, 403: web.HTTPForbidden, 404: web.HTTPNotFound,
            429: web.HTTPTooManyRequests, 500: web.HTTPInternalServerError,
            502: web.HTTPBadGateway}[status]
    return kind(text=web.json_response({"error": {"code": code, "message": message}}).text, content_type="application/json")


def answer(data) -> web.Response:
    return web.json_response(data, headers={"Cache-Control": "no-store"})


def iso(at: int | None) -> str | None:
    return datetime.fromtimestamp(at, UTC).strftime("%Y-%m-%dT%H:%M:%SZ") if at is not None else None


def sign(secret: bytes, what: str) -> str:
    return hmac.new(secret, what.encode(), hashlib.sha256).hexdigest()[:32]


def number(request: web.Request, name: str, default: int, low: int, high: int) -> int:
    raw = request.query.get(name, "")
    if not raw:
        return default
    if not re.fullmatch(r"[0-9]{1,15}", raw):
        raise problem(400, "bad_request", f"Ongeldige waarde voor {name}.")
    return min(max(int(raw), low), high)


def path_id(request: web.Request) -> int:
    return int(request.match_info["id"])


async def body(request: web.Request, **kinds) -> dict:
    """The JSON object in the request, with the given keys checked for type when they are there."""
    try:
        data = await request.json()
    except ValueError:
        data = None
    if not isinstance(data, dict) or any(k in data and type(data[k]) is not t for k, t in kinds.items()):
        raise problem(400, "bad_request", "Ongeldige aanvraag.")
    return data


def relay_of(request: web.Request) -> Relay:
    """Whose data this request is about: the account's on the public relay, else the only one."""
    return request.get("relay") or request.app[RELAY]


def whose(relay: Relay) -> str:
    """What a signed address needs to find its account again."""
    return f"&a={relay.account}" if relay.account else ""


# ---- shapes
def entry_row(request: web.Request, e) -> dict:
    relay = relay_of(request)
    secret = relay.secret
    row = {"id": e["id"], "feed_id": e["feed_id"], "feed_title": e["feed_title"], "title": e["title"],
           "published_at": iso(e["published_at"]), "summary": e["summary"], "unread": not e["read"],
           "starred": bool(e["starred"]), "has_full": bool(e["has_full"]), "image_url": None, "audio": None}
    if e["image_url"]:
        row["image_url"] = f"{API}/entries/{e['id']}/image?w=360&s={sign(secret, 'image:%d' % e['id'])}{whose(relay)}"
    if e["enclosure_url"]:
        row["audio"] = {"url": f"{API}/entries/{e['id']}/audio?s={sign(secret, 'audio:%d' % e['id'])}{whose(relay)}",
                        "type": e["enclosure_type"], "bytes": e["enclosure_len"]}
    return row


def feed_row(request: web.Request, f) -> dict:
    icon = f["icon_hash"]
    return {"id": f["id"], "title": f["shown_title"], "url": f["url"], "site_url": f["site_url"], "category": f["category"],
            "enabled": bool(f["enabled"]), "unread": f["unread"],
            "icon_url": f"{API}/icons/{icon}?s={sign(relay_of(request).secret, 'icon:' + icon)}{whose(relay_of(request))}" if icon else None,
            "last_ok_at": iso(f["last_ok_at"]), "last_error": f["last_error"], "error_count": f["error_count"]}


def one_feed(request: web.Request, feed_id: int) -> dict:
    row = next((f for f in relay_of(request).store.feeds() if f["id"] == feed_id), None)
    if row is None:
        raise problem(404, "not_found", "Deze feed bestaat niet meer.")
    return feed_row(request, row)


def one_entry(request: web.Request):
    entry = relay_of(request).store.entry(path_id(request))
    if entry is None:
        raise problem(404, "not_found", "Dit artikel is er niet meer.")
    return entry


# ---- middleware
@web.middleware
async def guard(request: web.Request, handler):
    """Every API path needs a paired phone, except /health, /pair and signed picture/audio addresses."""
    path = request.path
    if not path.startswith(API + "/") or path in (API + "/health", API + "/pair", API + "/register"):
        return await handler(request)
    accounts = request.app.get(ACCOUNTS)
    unauthorized = problem(401, "unauthorized", "Deze telefoon is niet (meer) gekoppeld.")
    signed = {"image": "image:{id}", "audio": "audio:{id}", "icon": "icon:{hash}"}.get(request.match_info.route.name or "")
    if signed and request.query.get("s"):
        relay = accounts.get(request.query.get("a", "")) if accounts else request.app[RELAY]
        if relay and hmac.compare_digest(request.query["s"].encode(),
                                         sign(relay.secret, signed.format(**request.match_info)).encode()):
            return await answered_by(relay, request, handler)
    scheme, _, token = request.headers.get("Authorization", "").partition(" ")
    token = token.strip() if scheme.lower() == "bearer" else ""
    relay = accounts.get(token.partition(".")[0]) if accounts else request.app[RELAY]
    device = relay.store.device(token) if relay and token else None
    if device is None:
        raise unauthorized
    if (device["last_seen_at"] or 0) < relay.store.now() - 30:
        relay.store.touch_device(device["id"])
    request["device"] = device["id"]
    return await answered_by(relay, request, handler)


async def answered_by(relay: Relay, request: web.Request, handler):
    """An account's database stays open while a request uses it, also when the account is being deleted."""
    request["relay"] = relay
    if not relay.account:
        return await handler(request)
    relay.users += 1
    try:
        return await handler(request)
    finally:
        Accounts.leave(relay)


@web.middleware
async def safe_errors(request: web.Request, handler):
    try:
        return await handler(request)
    except web.HTTPException as e:
        if e.status in (404, 405) and e.content_type != "application/json" and request.path.startswith(API):
            return web.json_response({"error": {"code": "not_found", "message": "Onbekend adres."}}, status=e.status)
        raise
    except FetchError as e:
        raise problem(400, e.code, str(e)) from None
    except Exception as e:  # noqa: BLE001 - its message can quote an address or a title: log the type and the place only
        log.error("a request failed: %s\n%s", type(e).__name__, "".join(traceback.format_tb(e.__traceback__)))
        raise problem(500, "server", "De relay had een fout.") from None


# ---- handlers
# aiohttp handlers must be coroutines even when nothing is awaited (hence NOSONAR)
async def health(request: web.Request) -> web.Response:  # NOSONAR
    config = request.app[RELAY].config
    return answer({"ok": True, "version": __version__, "demo": config.demo, "open": config.open})


async def register(request: web.Request) -> web.Response:
    """The public relay: a new phone gets its own account, without a code."""
    data = await body(request, name=str)
    address = request.remote or ""
    if address in ("127.0.0.1", "::1"):     # behind our own proxy, which says who asked
        address = request.headers.get("X-Real-IP", address)
    try:
        token = await request.app[ACCOUNTS].create(data.get("name", "").strip()[:60] or "Nokia N8", address)
    except Refused as e:
        raise problem(e.status, e.code, str(e)) from None
    return answer({"device_token": token, "relay_name": request.app[RELAY].config.relay_name})


async def pair(request: web.Request) -> web.Response:
    relay = relay_of(request)
    data = await body(request, code=str, name=str)
    try:
        request.app[PAIRING].redeem(re.sub(r"\s", "", data.get("code", "")))
    except PairError as e:
        raise problem(429 if e.code == "locked" else 403, e.code, str(e)) from None
    token = secrets.token_urlsafe(32)
    relay.store.add_device(data.get("name", "").strip()[:60] or "Nokia N8", token)
    log.info("a phone was paired")
    return answer({"device_token": token, "relay_name": relay.config.relay_name})


async def unpair(request: web.Request) -> web.Response:
    relay = relay_of(request)
    if relay.account:       # nobody else can reach this data again, so it goes
        await request.app[ACCOUNTS].delete(relay.account)
    else:
        relay.store.revoke_device(request["device"])
    return answer({"ok": True})


async def session(request: web.Request) -> web.Response:  # NOSONAR
    relay = relay_of(request)
    have = {f["url"] for f in relay.store.feeds()}
    return answer({
        "relay_name": relay.config.relay_name, "demo": relay.config.demo, "counts": relay.store.counts(),
        "last_event_id": relay.store.last_event_id(),
        "presets": [{"id": p.id, "name": p.name, "count": len(p.feeds), "missing": sum(f["url"] not in have for f in p.feeds)}
                    for p in relay.presets.values()]})


async def list_feeds(request: web.Request) -> web.Response:  # NOSONAR
    return answer([feed_row(request, f) for f in relay_of(request).store.feeds()])


async def add_feed(request: web.Request) -> web.Response:
    data = await body(request, url=str)
    if not data.get("url", "").strip():
        raise problem(400, "bad_url", "Vul het adres van een feed in.")
    feed_id, added = await relay_of(request).add_feed(data["url"])
    return answer({"added": added, "feed": one_feed(request, feed_id)})


async def change_feed(request: web.Request) -> web.Response:
    relay, feed_id = relay_of(request), path_id(request)
    data = await body(request, custom_title=str, enabled=bool)
    one_feed(request, feed_id)
    if "custom_title" in data:
        relay.store.update_feed(feed_id, custom_title=data["custom_title"].strip()[:120] or None)
    if "enabled" in data:
        relay.store.update_feed(feed_id, enabled=int(data["enabled"]))
    return answer(one_feed(request, feed_id))


async def delete_feed(request: web.Request) -> web.Response:  # NOSONAR
    relay, feed_id = relay_of(request), path_id(request)
    one_feed(request, feed_id)
    relay.store.delete_feed(feed_id)
    relay.counts_changed(by=request["device"])
    return answer({"ok": True, "counts": relay.store.counts()})


async def refresh(request: web.Request) -> web.Response:
    data = await body(request, ids=list) if request.can_read_body else {}
    ids = data.get("ids")
    if ids is not None and not all(type(i) is int for i in ids):
        raise problem(400, "bad_request", "Ongeldige aanvraag.")
    return answer({"started": relay_of(request).start_refresh(ids)})


async def install_preset(request: web.Request) -> web.Response:  # NOSONAR
    relay = relay_of(request)
    preset = relay.presets.get(request.match_info["name"])
    if preset is None:
        raise problem(404, "not_found", "Dit pakket bestaat niet.")
    added, skipped = relay.add_known_feeds(preset.feeds)
    relay.start_refresh(added)
    return answer({"added": len(added), "skipped": skipped, "ids": added})


async def list_entries(request: web.Request) -> web.Response:  # NOSONAR
    store = relay_of(request).store
    view = request.query.get("view", "unread")
    if view not in ("today", "unread", "starred", "feed"):
        raise problem(400, "bad_request", "Onbekende weergave.")
    feed_id = number(request, "feed", -1, 0, 2**53)
    if view == "feed" and feed_id < 0:
        raise problem(400, "bad_request", "Geef aan welke feed.")
    limit = number(request, "limit", 50, 1, MAX_LIMIT)
    cursor = None
    if request.query.get("cursor"):
        m = re.fullmatch(r"(\d{1,15})_(\d{1,15})", request.query["cursor"])
        if not m:
            raise problem(400, "bad_request", "Ongeldige cursor.")
        cursor = int(m[1]), int(m[2])
    rows = store.entries(view, None if feed_id < 0 else feed_id, limit + 1, cursor)
    more, rows = len(rows) > limit, rows[:limit]
    return answer({"entries": [entry_row(request, e) for e in rows], "counts": store.counts(),
                   "next_cursor": f"{rows[-1]['published_at']}_{rows[-1]['id']}" if more else None})


async def get_entry(request: web.Request) -> web.Response:
    relay, entry = relay_of(request), one_entry(request)
    pending = False
    try:
        entry = await asyncio.wait_for(relay.article(entry["id"]), ARTICLE_WAIT) or entry
    except TimeoutError:
        pending = True  # the page is still being read: the phone gets the summary now
    row = entry_row(request, entry)
    signature = sign(relay_of(request).secret, f"image:{entry['id']}")
    return answer({
        "id": entry["id"], "feed_id": entry["feed_id"], "title": entry["title"], "feed": entry["feed_title"], "url": entry["url"],
        "published_at": row["published_at"], "author": entry["author"], "markup": entry["markup"] or "",
        "summary": entry["summary"], "source": entry["source"] or "feed", "partial": bool(entry["partial"]),
        "reason": entry["reason"], "pending": pending, "truncated": bool(entry["truncated"]), "word_count": entry["word_count"] or 0,
        "image_url": row["image_url"], "read": bool(entry["read"]), "starred": bool(entry["starred"]), "enclosure": row["audio"],
        "images": [f"{API}/entries/{entry['id']}/image?n={n}&w=360&s={signature}{whose(relay)}"
                   for n in range(1, len(json.loads(entry["images"] or "[]")) + 1)]})


def after_change(request: web.Request, changed: int) -> web.Response:
    relay = relay_of(request)
    if changed:
        relay.counts_changed(by=request["device"])
    return answer({"ok": True, "changed": changed, "counts": relay.store.counts()})


async def mark_read(request: web.Request) -> web.Response:
    data = await body(request, read=bool)
    return after_change(request, relay_of(request).store.set_read([one_entry(request)["id"]], data.get("read", True)))


async def mark_many(request: web.Request) -> web.Response:
    store = relay_of(request).store
    data = await body(request, view=str, feed=int, before=str, ids=list, read=bool)
    read = data.get("read", True)
    if "ids" in data:  # reads the phone kept while it was offline
        if len(data["ids"]) > MAX_IDS or not all(type(i) is int and abs(i) < 2**53 for i in data["ids"]):
            raise problem(400, "bad_request", "Ongeldige aanvraag.")
        return after_change(request, store.set_read(data["ids"], read))
    view, before = data.get("view"), None
    if view not in ("today", "unread", "feed") or (view == "feed" and "feed" not in data) or not 0 <= data.get("feed", 0) < 2**53:
        raise problem(400, "bad_request", "Onbekende weergave.")
    if data.get("before"):
        try:
            when = datetime.fromisoformat(data["before"])
            before = int((when if when.tzinfo else when.replace(tzinfo=UTC)).timestamp())
        except (ValueError, OverflowError):
            raise problem(400, "bad_request", "Ongeldige datum.") from None
    return after_change(request, store.set_view_read(view, data.get("feed"), before, read))


async def star(request: web.Request) -> web.Response:
    data = await body(request, starred=bool)
    return after_change(request, relay_of(request).store.set_starred(one_entry(request)["id"], data.get("starred", True)))


def picture_response(row, seconds: int) -> web.Response:
    return web.Response(body=row["bytes"], content_type=row["content_type"],
                        headers={"Cache-Control": f"private, max-age={seconds}", "X-Content-Type-Options": "nosniff"})


async def entry_image(request: web.Request) -> web.Response:
    width = number(request, "w", 360, 0, 10**6)
    if width not in images.WIDTHS:
        raise problem(400, "bad_request", "Onbekende breedte.")
    row = await relay_of(request).picture(path_id(request), number(request, "n", 0, 0, 100), width)
    if row is None:
        raise problem(404, "no_image", "Geen afbeelding.")
    return picture_response(row, 7 * 86400)


async def icon(request: web.Request) -> web.Response:  # NOSONAR
    row = relay_of(request).store.image(request.match_info["hash"], images.ICON)
    if row is None:
        raise problem(404, "no_image", "Geen pictogram.")
    return picture_response(row, 30 * 86400)


@contextlib.asynccontextmanager
async def playing(relay: Relay):
    relay.streams += 1
    try:
        yield
    finally:
        relay.streams -= 1


async def audio(request: web.Request) -> web.StreamResponse:
    """The podcast episode, passed on as it comes in: the phone can't do the site's HTTPS itself."""
    entry = one_entry(request)
    if not entry["enclosure_url"]:
        raise problem(404, "no_audio", "Bij dit artikel hoort geen audio.")
    headers = {"Accept-Encoding": "identity"}
    if re.fullmatch(r"bytes=\d*-\d*", request.headers.get("Range", "")):
        headers["Range"] = request.headers["Range"]
    streams = request.app[STREAMS]
    relay = relay_of(request)
    if relay.account and (streams.locked() or relay.streams >= ACCOUNT_STREAMS):
        raise problem(429, "busy", "De relay is druk. Probeer het zo weer.")
    async with streams, playing(relay), relay.fetcher.stream(entry["enclosure_url"], headers) as source:
        if source.status not in (200, 206):
            raise problem(502, "http", f"De site gaf een fout ({source.status}).")
        out = web.StreamResponse(status=source.status, headers={
            **{k: source.headers[k] for k in AUDIO_HEADERS if k in source.headers}, "Cache-Control": "private, no-store"})
        kind = out.content_type
        if relay_of(request).account and not kind.startswith(("audio/", "video/")) and kind != "application/octet-stream":
            raise problem(502, "http", "Dit is geen audiobestand.")     # not a proxy for anything else
        if not out.content_type.startswith(("audio/", "video/")):  # never pass a web page on under our address
            out.content_type = entry["enclosure_type"]
        await out.prepare(request)
        whole = False
        with contextlib.suppress(ConnectionError, ClientError, TimeoutError, FetchError):  # either side may hang up
            async with asyncio.timeout(MAX_EPISODE_SECONDS if relay.account else None):
                async for chunk in source.content.iter_chunked(32768):
                    await out.write(chunk)
                whole = True
        if not whole and request.transport:
            request.transport.close()   # the length was announced: left open, the player would wait for the rest
        return out


async def events(request: web.Request) -> web.Response:
    hub = relay_of(request).events
    last = hub.store.last_event_id()
    since = number(request, "since", last, 0, 2**53)
    if since > last:  # the relay's database was replaced: the phone starts over
        return answer({"events": [], "last_id": last, "reset": True})
    found = await hub.wait(since, request["device"], number(request, "timeout", MAX_HOLD, 0, MAX_HOLD))
    if not found:
        return web.Response(status=204, headers={"Cache-Control": "no-store"})
    return answer({"events": found, "last_id": found[-1]["id"]})


async def export_opml(request: web.Request) -> web.Response:  # NOSONAR
    return web.Response(body=opml.export(relay_of(request).store.feeds()), content_type="text/x-opml", charset="utf-8",
                        headers={"Content-Disposition": 'attachment; filename="sympress.opml"', "Cache-Control": "no-store"})


async def import_opml(request: web.Request) -> web.Response:
    relay = relay_of(request)
    try:
        wanted = opml.read(await request.read())
    except ValueError as e:
        raise problem(400, "bad_opml", str(e)) from None
    added, skipped = relay.add_known_feeds(wanted)
    relay.start_refresh(added)
    return answer({"added": len(added), "skipped": skipped})


async def search(request: web.Request) -> web.Response:  # NOSONAR
    words = re.findall(r"\w+", request.query.get("q", "")[:200])
    if not words:
        raise problem(400, "bad_request", "Typ een zoekwoord.")
    rows = relay_of(request).store.search(words[:8], number(request, "limit", 50, 1, MAX_LIMIT))
    return answer({"entries": [entry_row(request, e) for e in rows]})


def make_app(config: Config, store: Store | None = None, fetcher: Fetcher | None = None,
             background: bool = True, clock: Callable[[], float] = time.time,
             welcome: Callable[[Relay], Awaitable] | None = None) -> web.Application:
    own_store = store is None
    store = store or Store(config.data_dir / "sympress.db", clock)
    fetcher = fetcher or Fetcher(config.allow_private)
    app = web.Application(middlewares=[safe_errors, guard], client_max_size=opml.MAX_BYTES)
    app[PAIRING] = Pairing(store.clock, fixed="123456" if config.demo else "")
    app[RELAY] = relay = Relay(config, store, fetcher)
    app[STREAMS] = asyncio.Semaphore(MAX_STREAMS)
    accounts = None
    if config.open:
        preset = relay.presets.get(config.default_preset)

        async def start_with_preset(new: Relay) -> None:  # NOSONAR: `welcome` is awaited
            if preset:
                added, _ = new.add_known_feeds(preset.feeds)
                new.start_refresh(added)

        app[ACCOUNTS] = accounts = Accounts(config, lambda s, name: Relay(config, s, fetcher, name), clock,
                                            welcome or start_with_preset, background)

    async def expire_daily() -> None:
        while True:
            try:
                await accounts.expire()
            except Exception as e:  # noqa: BLE001 - tomorrow is another chance
                log.error("the cleanup failed: %s", type(e).__name__)
            await asyncio.sleep(86400)

    async def life(_: web.Application):
        if background:
            relay.spawn(expire_daily() if accounts else relay.run_ticks())
        yield
        if accounts:
            await accounts.close()
        await relay.close()
        if own_store:
            store.close()

    async def shutdown(_: web.Application):  # NOSONAR
        relay.events.close()
        if accounts:
            accounts.close_events()

    app.cleanup_ctx.append(life)
    app.on_shutdown.append(shutdown)
    r = app.router
    r.add_get(API + "/health", health)
    r.add_post(API + ("/register" if config.open else "/pair"), register if config.open else pair)
    r.add_post(API + "/unpair", unpair)
    r.add_get(API + "/session", session)
    r.add_get(API + "/feeds", list_feeds)
    r.add_post(API + "/feeds", add_feed)
    r.add_post(API + "/feeds/refresh", refresh)
    r.add_patch(API + r"/feeds/{id:\d{1,15}}", change_feed)
    r.add_post(API + r"/feeds/{id:\d{1,15}}", change_feed)  # Qt 4.7's XMLHttpRequest has no PATCH
    r.add_delete(API + r"/feeds/{id:\d{1,15}}", delete_feed)
    r.add_post(API + "/presets/{name}/install", install_preset)
    r.add_get(API + "/entries", list_entries)
    r.add_post(API + "/entries/read", mark_many)
    r.add_get(API + r"/entries/{id:\d{1,15}}", get_entry)
    r.add_post(API + r"/entries/{id:\d{1,15}}/read", mark_read)
    r.add_post(API + r"/entries/{id:\d{1,15}}/star", star)
    r.add_get(API + r"/entries/{id:\d{1,15}}/image", entry_image, name="image")
    r.add_get(API + r"/entries/{id:\d{1,15}}/audio", audio, name="audio")
    r.add_get(API + "/icons/{hash:[0-9a-f]{64}}", icon, name="icon")
    r.add_get(API + "/events", events)
    r.add_get(API + "/opml", export_opml)
    r.add_post(API + "/opml", import_opml)
    r.add_get(API + "/search", search)
    if not config.open:     # its page shows one owner's phones and feeds: there is no such owner here
        add_admin(app, relay, app[PAIRING])
    return app
