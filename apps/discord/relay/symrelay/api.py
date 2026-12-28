"""HTTP API for the phone. Plain HTTP/1.1 + JSON, designed for Qt 4.7/4.8 XHR and PyS60.

Conventions:
  * Snowflake IDs are always strings (JS numbers lose precision past 2^53).
  * JSON is ASCII-only (\\uXXXX escapes) so no client ever trips over encodings.
  * Auth: X-Relay-Key header, or ?key= (QML Image elements cannot set headers).
    With several users (users.py) the header holds the phone's own secret, and pictures
    take ?m= (a media key that opens nothing else).
  * Errors: {"error": "<code>", "detail": "..."} with a matching HTTP status.
"""

from __future__ import annotations

import hmac
import json
import logging
import time
from typing import TYPE_CHECKING

from aiohttp import BodyPartReader, web

from . import __version__
from .core import PROTO_VERSION, BackendError, RateLimited, Relay
from .hub import HubBusy
from .media import MediaCache, allowed_gif_url, allowed_media_url, allowed_url, clamp_size

if TYPE_CHECKING:      # users.py needs `cryptography`, which a demo with one user can do without
    from .users import Users

log = logging.getLogger("symrelay.api")

RELAY = web.AppKey("relay", Relay)
MEDIA = web.AppKey("media", MediaCache)
USERS = web.AppKey("users", object)   # users.Users, or None for a single-user relay
OPEN_PATHS = {"/health"}
MEDIA_PATHS = frozenset("/media /avatar /gif /voice /login/qr.png".split())   # what a media key opens (GET)
LONGPOLL_MAX = 30.0


def jresp(data, status: int = 200, headers: dict | None = None) -> web.Response:
    body = json.dumps(data, ensure_ascii=True, separators=(",", ":"))
    return web.Response(
        text=body,
        status=status,
        content_type="application/json",
        headers={"Cache-Control": "no-store", **(headers or {})},
    )


def err(status: int, code: str, detail: str = "", **extra) -> web.Response:
    payload = {"error": code, **extra}
    if detail:
        payload["detail"] = detail
    return jresp(payload, status)


def _nosniff(resp: web.Response) -> web.Response:
    # every response, including errors and media files: the phone must never
    # content-sniff a relay answer as something else
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    return resp


def _int(request: web.Request, name: str, required: bool = False) -> int | None:
    raw = request.query.get(name)
    if raw in (None, ""):
        if required:
            raise web.HTTPBadRequest(
                text=json.dumps({"error": "missing_param", "detail": name}), content_type="application/json"
            )
        return None
    try:
        return int(raw)
    except ValueError:
        raise web.HTTPBadRequest(
            text=json.dumps({"error": "bad_param", "detail": name}), content_type="application/json"
        )


async def _body(request: web.Request) -> dict:
    """Accept JSON bodies, and form-encoded ones for very old HTTP stacks."""
    if request.content_type == "application/x-www-form-urlencoded":
        return dict(await request.post())
    try:
        data = await request.json(loads=json.loads)
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise web.HTTPBadRequest(text='{"error":"bad_json"}', content_type="application/json")
    if not isinstance(data, dict):
        raise web.HTTPBadRequest(text='{"error":"bad_json"}', content_type="application/json")
    return data


def _body_int(data: dict, name: str, required: bool = False) -> int | None:
    raw = data.get(name)
    if raw in (None, ""):
        if required:
            raise web.HTTPBadRequest(
                text=json.dumps({"error": "missing_param", "detail": name}), content_type="application/json"
            )
        return None
    try:
        return int(raw)
    except (TypeError, ValueError):
        raise web.HTTPBadRequest(
            text=json.dumps({"error": "bad_param", "detail": name}), content_type="application/json"
        )


async def _tenant(request: web.Request):
    """The multi-user relay's user for this request, or None."""
    users = request.app[USERS]
    given = request.headers.get("X-Relay-Key") or ""
    if given:
        return await users.resolve(given)
    if request.method in ("GET", "HEAD") and request.path in MEDIA_PATHS:
        return users.by_media(request.query.get("m") or "")
    return None


def _single_user_ok(request: web.Request) -> bool:
    key = request.app[RELAY].config.relay_key
    given = request.headers.get("X-Relay-Key") or ""
    if not given and request.method in ("GET", "HEAD"):
        # ?key= exists only because QML Image can't send headers. Never for POSTs:
        # anything that changes state must carry the header.
        given = request.query.get("key") or ""
    return not key or hmac.compare_digest(given.encode(), key.encode())


@web.middleware
async def middleware(request: web.Request, handler):
    try:
        if request.app[USERS] is None:
            if request.path not in OPEN_PATHS and not _single_user_ok(request):
                return _nosniff(err(401, "bad_key", "missing or wrong X-Relay-Key"))
            request["relay"], request["media"] = request.app[RELAY], request.app[MEDIA]
        elif request.path not in OPEN_PATHS | {"/login/session"}:
            tenant = await _tenant(request)
            if tenant is None:
                # Its own code: the phone forgets a session on this answer, and only on this one.
                return _nosniff(err(401, "unknown_session", "this relay doesn't know this phone"))
            request["tenant"] = tenant
            request["relay"], request["media"] = tenant.relay, tenant.media
        return _nosniff(await handler(request))
    except web.HTTPException as e:
        _nosniff(e)
        raise
    except HubBusy:
        return _nosniff(err(429, "busy", "too many open event polls; retry shortly"))
    except RateLimited as e:
        # Body carries the precise float; the header is whole seconds per RFC 9110.
        return _nosniff(jresp(
            {"error": "rate_limited", "retry_after": e.retry_after},
            429,
            {"Retry-After": str(max(1, int(e.retry_after + 0.999)))},
        ))
    except BackendError as e:
        return _nosniff(err(e.status, e.code, e.detail))
    except Exception:
        log.exception("unhandled error on %s", request.path)
        return _nosniff(err(500, "internal"))


# ---------------------------------------------------------------------- handlers
async def health(request: web.Request) -> web.Response:
    data = {"ok": True, "app": "symrelay", "version": __version__}
    if request.app[USERS] is None:
        relay = request["relay"]
        key = relay.config.relay_key
        given = request.headers.get("X-Relay-Key") or request.query.get("key") or ""
        data.update(auth_required=bool(key), authed=not key or hmac.compare_digest(given.encode(), key.encode()))
    else:
        tenant = await _tenant(request)
        if tenant is not None:
            request["relay"] = tenant.relay
        data.update(multi=True, auth_required=True, authed=tenant is not None)
    if data["authed"]:
        import shutil

        relay = request["relay"]
        data.update(
            ready=relay.backend.ready,
            me=relay.backend.me(),
            epoch=relay.hub.epoch,
            seq=relay.hub.seq,
            # D9 hygiene fields
            proto=PROTO_VERSION,
            uptime=round(time.time() - relay.started_at, 1),
            ffmpeg=shutil.which("ffmpeg") is not None,
            gateway_connected=getattr(relay.backend, "gateway_connected", False),
            last_event_age=round(time.time() - relay.hub.last_publish_at, 1),
        )
    return jresp(data)


async def bootstrap(request: web.Request) -> web.Response:
    data = request["relay"].bootstrap()
    if request.app[USERS] is not None:
        data["media_key"] = request["tenant"].media_key
    resp = jresp(data)
    resp.enable_compression()
    return resp


async def guilds(request: web.Request) -> web.Response:
    return jresp({"guilds": request["relay"].guild_list()})


async def channels(request: web.Request) -> web.Response:
    gid = _int(request, "guild", required=True)
    return jresp({"guild": str(gid), "channels": request["relay"].channel_list(gid)})


async def get_messages(request: web.Request) -> web.Response:
    relay = request["relay"]
    ch = _int(request, "channel", required=True)
    result = await relay.messages(
        ch,
        after=_int(request, "after"),
        before=_int(request, "before"),
        limit=_int(request, "limit") or 50,
    )
    resp = jresp({"channel": str(ch), **result})
    resp.enable_compression()
    return resp


async def post_message(request: web.Request) -> web.Response:
    data = await _body(request)
    ch = _body_int(data, "channel", required=True)
    msg = await request["relay"].send(
        ch,
        str(data.get("content", "")),
        str(data["nonce"])[:64] if data.get("nonce") else None,
        _body_int(data, "reply_to"),
    )
    return jresp({"message": msg})


async def post_forward(request: web.Request) -> web.Response:
    data = await _body(request)
    msg = await request["relay"].forward(
        _body_int(data, "channel", required=True),
        _body_int(data, "message", required=True),
        _body_int(data, "to", required=True),
        str(data["nonce"])[:64] if data.get("nonce") else None,
    )
    return jresp({"message": msg})


async def post_thread_new(request: web.Request) -> web.Response:
    """A forum post ({channel, name, content, tag?}) or a thread on a message
    ({channel, message, name}) → {thread: thread row}. Send-rate-limited."""
    data = await _body(request)
    return jresp(await request["relay"].new_thread(
        _body_int(data, "channel", required=True),
        str(data.get("name", "")),
        str(data.get("content", "")),
        _body_int(data, "message"),
        str(data["tag"])[:32] if data.get("tag") else None,
        str(data["nonce"])[:64] if data.get("nonce") else None,
    ))


UPLOAD_MAX = 1024 * 1024        # the app sends at most ~900 KB (photos.h PHOTO_MAX_BYTES)
UPLOAD_FIELDS = ("channel", "content", "nonce", "reply_to")


async def _read_part(part, limit: int) -> bytes:
    buf = bytearray()
    while True:
        chunk = await part.read_chunk(64 * 1024)
        if not chunk:
            return bytes(buf)
        buf += chunk
        if len(buf) > limit:
            raise BackendError(413, "too_big", "at most " + str(limit // 1024) + " KB")


async def post_upload(request: web.Request) -> web.Response:
    """A photo from the phone: multipart/form-data with channel, content, nonce,
    reply_to and file. Read as a stream with its own limits (client_max_size only
    covers whole-body reads)."""
    if not request.content_type.startswith("multipart/form-data"):
        return err(400, "bad_upload", "multipart/form-data expected")
    reader = await request.multipart()
    fields: dict[str, str] = {}
    data = None
    parts = 0
    while True:
        part = await reader.next()
        if part is None:
            break
        parts += 1
        if parts > 8 or not isinstance(part, BodyPartReader):
            return err(400, "bad_upload")
        if part.name == "file" and data is None:
            data = await _read_part(part, UPLOAD_MAX)
        elif part.name in UPLOAD_FIELDS and part.name not in fields:
            fields[part.name] = (await _read_part(part, 8 * 1024)).decode("utf-8", "replace")
        else:
            return err(400, "bad_upload", "unexpected part")
    if not data:
        return err(400, "missing_param", "file")
    msg = await request["relay"].send_photo(
        _body_int(fields, "channel", required=True),
        fields.get("content", ""),
        fields["nonce"][:64] if fields.get("nonce") else None,
        _body_int(fields, "reply_to"),
        data,
    )
    return jresp({"message": msg})


VOICE_MAX = 3 * 1024 * 1024      # a 5-minute AAC/AMR recording fits easily


async def post_voice(request: web.Request) -> web.Response:
    """A voice recording from the phone: multipart with channel, nonce, reply_to, file.
    Sent to Discord as a real voice message."""
    if not request.content_type.startswith("multipart/form-data"):
        return err(400, "bad_upload", "multipart/form-data expected")
    reader = await request.multipart()
    fields: dict[str, str] = {}
    data = None
    parts = 0
    while True:
        part = await reader.next()
        if part is None:
            break
        parts += 1
        if parts > 8 or not isinstance(part, BodyPartReader):
            return err(400, "bad_upload")
        if part.name == "file" and data is None:
            data = await _read_part(part, VOICE_MAX)
        elif part.name in UPLOAD_FIELDS and part.name not in fields:
            fields[part.name] = (await _read_part(part, 8 * 1024)).decode("utf-8", "replace")
        else:
            return err(400, "bad_upload", "unexpected part")
    if not data:
        return err(400, "missing_param", "file")
    msg = await request["relay"].send_voice(
        _body_int(fields, "channel", required=True),
        fields["nonce"][:64] if fields.get("nonce") else None,
        _body_int(fields, "reply_to"),
        data,
    )
    return jresp({"message": msg})


async def get_voice(request: web.Request) -> web.Response:
    """A voice message or audio attachment as MP3, which the N8 can play."""
    url = request.query.get("u", "")
    if not allowed_url(url):
        return err(400, "bad_url", "only Discord CDN URLs are proxied")
    try:
        data = await request["media"].voice(url)
    except Exception as e:
        log.warning("voice fetch failed for %s: %s", url, e)
        return err(502, "media_failed")
    return web.Response(body=data, content_type="audio/mpeg", headers={"Cache-Control": "private, max-age=604800"})


async def post_edit(request: web.Request) -> web.Response:
    data = await _body(request)
    msg = await request["relay"].edit(
        _body_int(data, "channel", required=True),
        _body_int(data, "message", required=True),
        str(data.get("content", "")),
    )
    return jresp({"message": msg})


async def post_delete(request: web.Request) -> web.Response:
    data = await _body(request)
    await request["relay"].delete(
        _body_int(data, "channel", required=True), _body_int(data, "message", required=True)
    )
    return jresp({"ok": True})


async def post_react(request: web.Request) -> web.Response:
    data = await _body(request)
    on = data.get("on", True)
    if request.content_type == "application/x-www-form-urlencoded":
        on = str(on).strip().lower() != "false"
    await request["relay"].react(
        _body_int(data, "channel", required=True),
        _body_int(data, "message", required=True),
        str(data.get("emoji", ""))[:80],
        on is not False,
    )
    return jresp({"ok": True})


async def post_status(request: web.Request) -> web.Response:
    data = await _body(request)
    status = await request["relay"].set_status(str(data.get("status", ""))[:16])
    return jresp({"status": status})


async def get_mentions(request: web.Request) -> web.Response:
    result = await request["relay"].mentions(_int(request, "before"), _int(request, "limit") or 25)
    resp = jresp(result)
    resp.enable_compression()
    return resp


async def get_threads(request: web.Request) -> web.Response:
    """Thread rows: ?guild=ID for the channel list (active), ?channel=ID[&archived=1] for one
    channel. Read-rate-limited in Relay.threads (1 per 2 s)."""
    relay = request["relay"]
    resp = jresp(await relay.threads(
        channel_id=_int(request, "channel"),
        guild_id=_int(request, "guild"),
        archived=(request.query.get("archived") or "") in ("1", "true"),
    ))
    resp.enable_compression()
    return resp


async def get_forum(request: web.Request) -> web.Response:
    """A forum channel's posts: ?channel=ID[&sort=0|1][&tag=ID][&cursor=N]. Rate-limited."""
    relay = request["relay"]
    ch = _int(request, "channel", required=True)
    resp = jresp(await relay.forum(
        ch,
        sort=1 if (request.query.get("sort") or "") == "1" else 0,
        tag=request.query.get("tag") or None,
        cursor=_int(request, "cursor") or 0,
    ))
    resp.enable_compression()
    return resp


async def get_thread_messages(request: web.Request) -> web.Response:
    """Same shape as /messages, for a thread id (kept as its own route so both modes answer
    the same paths)."""
    return await get_messages(request)


async def get_attachment(request: web.Request) -> web.Response:
    """Stream one attachment (relay downloads from Discord's CDN, allow-listed, ≤ 25 MiB).
    Binary body; X-File-Name carries the original name. Rate-limited like other new calls."""
    from urllib.parse import quote

    relay = request["relay"]
    ch = _int(request, "channel", required=True)
    msg = _int(request, "msg", required=True)
    idx = _int(request, "idx") or 0
    meta = await relay.attachment(ch, msg, idx)
    if meta.get("content") is not None:          # demo backend supplies the bytes itself
        data = meta["content"]
    else:
        data = await request["media"].file(meta["url"])
    resp = web.Response(body=data, content_type=meta.get("content_type") or "application/octet-stream")
    resp.headers["X-File-Name"] = quote(str(meta.get("name") or "file"))
    resp.headers["Content-Length"] = str(len(data))
    return resp


async def get_search(request: web.Request) -> web.Response:
    """Message search (D6): ?q=…&channel=ID (or guild=ID)[&author=ID][&has=link][&cursor=N].
    Own rate bucket in Relay.search_messages: 1 per 2 s."""
    relay = request["relay"]
    resp = jresp(await relay.search_messages(
        request.query.get("q") or "",
        channel_id=_int(request, "channel"),
        guild_id=_int(request, "guild"),
        author_id=_int(request, "author"),
        has=request.query.get("has") or None,
        offset=_int(request, "cursor") or 0,
    ))
    resp.enable_compression()
    return resp


async def get_user(request: web.Request) -> web.Response:
    """A user's profile card (D6): ?id=USER[&guild=GUILD]. Read-rate-limited."""
    relay = request["relay"]
    resp = jresp(await relay.profile(_int(request, "id", required=True), guild_id=_int(request, "guild")))
    resp.enable_compression()
    return resp


async def post_dm_open(request: web.Request) -> web.Response:
    """Open or create a DM (D6): body {"user": ID} → {channel: channel row}. Send-rate-limited."""
    relay = request["relay"]
    data = await _body(request)
    return jresp(await relay.open_dm(_body_int(data, "user", required=True)))


async def get_mutes(request: web.Request) -> web.Response:
    """Synced notification mutes (D7): {"guilds": {gid: {"muted", "until"}},
    "channels": {cid: {"muted"}}}. Read-rate-limited."""
    relay = request["relay"]
    resp = jresp(await relay.mutes())
    resp.enable_compression()
    return resp


async def post_mute(request: web.Request) -> web.Response:
    """Write a mute back to Discord (D7): {"id": ID, "kind": "guild"|"channel",
    "guild"?: ID, "on": bool} → {"kind", "id", "muted"}. Send-rate-limited."""
    relay = request["relay"]
    data = await _body(request)
    return jresp(await relay.set_mute(
        str(data.get("kind") or ""),
        _body_int(data, "id", required=True),
        guild_id=_body_int(data, "guild"),
        on=bool(data.get("on")),
    ))


async def get_pins(request: web.Request) -> web.Response:
    resp = jresp(await request["relay"].pins(_int(request, "channel", required=True)))
    resp.enable_compression()
    return resp


async def get_emojis(request: web.Request) -> web.Response:
    resp = jresp(await request["relay"].emojis(_int(request, "channel", required=True)))
    resp.enable_compression()
    return resp


async def get_gifs(request: web.Request) -> web.Response:
    resp = jresp(await request["relay"].gifs(request.query.get("q", "")))
    resp.enable_compression()
    return resp


async def post_typing(request: web.Request) -> web.Response:
    data = await _body(request)
    await request["relay"].typing(_body_int(data, "channel", required=True))
    return jresp({"ok": True})


async def post_read(request: web.Request) -> web.Response:
    data = await _body(request)
    ch = _body_int(data, "channel", required=True)
    state = request["relay"].mark_read(ch, _body_int(data, "message_id"))
    return jresp({"channel": str(ch), **state})


async def post_unread_from(request: web.Request) -> web.Response:
    """Mark a channel unread from a message (Discord's own "mark as unread")."""
    data = await _body(request)
    ch = _body_int(data, "channel", required=True)
    state = request["relay"].mark_unread(ch, _body_int(data, "message_id"))
    return jresp({"channel": str(ch), **state})


async def events(request: web.Request) -> web.Response:
    relay = request["relay"]
    timeout = request.query.get("timeout")
    try:
        t = max(0.0, min(LONGPOLL_MAX, float(timeout))) if timeout else 25.0
    except ValueError:
        t = 25.0
    result = await relay.hub.wait(
        since=_int(request, "since") or 0,
        epoch=request.query.get("epoch"),
        channel=request.query.get("channel") or None,
        timeout=t,
    )
    return jresp(result)


def _image(data: bytes) -> web.Response:
    return web.Response(
        body=data, content_type="image/jpeg", headers={"Cache-Control": "public, max-age=604800"}
    )


async def media(request: web.Request) -> web.Response:
    url = request.query.get("u", "")
    if not allowed_media_url(url):
        return err(400, "bad_url", "only Discord CDN (and Tenor/Giphy) URLs are proxied")
    size = clamp_size(request.query.get("s"))
    if getattr(request["relay"].backend, "demo_mode", False) and "/emojis/" in url:
        # Demo mode has no real CDN: draw a placeholder so custom emoji images render
        # in the harness without network access (D5).
        emoji_id = url.rstrip("/").rsplit("/", 1)[-1].split(".")[0]
        return _image(await request["media"].avatar("emoji " + emoji_id, max(size, 32)))
    try:
        data = await request["media"].image(url, size, request.query.get("shape") == "circle")
    except Exception as e:
        log.warning("media fetch failed for %s: %s", url, e)
        # Demo mode has no real upstream in CI/the harness: draw a placeholder instead of
        # failing, so screenshots never depend on network access (D9).
        if getattr(request["relay"].backend, "demo_mode", False):
            return _image(await request["media"].avatar("media", max(size, 32)))
        return err(502, "media_failed")
    return _image(data)


async def gif(request: web.Request) -> web.Response:
    """An animated GIF shrunk for the phone (render.message_gif makes these paths)."""
    url = request.query.get("u", "")
    if not allowed_gif_url(url):
        return err(400, "bad_url", "only Discord, Tenor and Giphy GIFs are proxied")
    size = min(clamp_size(request.query.get("s"), 200), 240)
    try:
        data = await request["media"].gif(url, size)
    except Exception as e:
        log.warning("gif fetch failed for %s: %s", url, e)
        if getattr(request["relay"].backend, "demo_mode", False):
            return _image(await request["media"].avatar("gif", max(size, 32)))  # placeholder still
        return err(502, "media_failed")
    return web.Response(body=data, content_type="image/gif", headers={"Cache-Control": "public, max-age=604800"})


async def avatar(request: web.Request) -> web.Response:
    name = request.query.get("name", "?")[:32]
    return _image(await request["media"].avatar(name, clamp_size(request.query.get("s"), 40)))


# ---------------------------------------------------------------------- sign-in
# The token itself never crosses this API, in either direction: QR sign-in happens
# between the relay and Discord, and the token fallback is a prompt on the server.
def _account(request: web.Request):
    acc = request["relay"].account
    if acc is None:
        raise web.HTTPNotFound(text='{"error":"no_sign_in","detail":"demo mode"}', content_type="application/json")
    return acc


async def login_status(request: web.Request) -> web.Response:
    return jresp(_account(request).status())


async def login_qr_start(request: web.Request) -> web.Response:
    acc = _account(request)
    if acc.signed_in:
        return err(409, "already_signed_in")
    acc.qr.start()
    return jresp(acc.status())


async def login_token(request: web.Request) -> web.Response:
    data = await _body(request)
    acc = _account(request)
    await acc.sign_in_with_token(str(data.get("token", ""))[:200])
    return jresp(acc.status())


async def login_qr_png(request: web.Request) -> web.Response:
    png = _account(request).qr.png()
    if not png:
        return err(404, "no_qr")
    return web.Response(body=png, content_type="image/png", headers={"Cache-Control": "no-store"})


async def login_session(request: web.Request) -> web.Response:
    """Several users only: {"invite"} → {"session", "media_key"}. The session is sent as
    X-Relay-Key from then on; it is shown this once."""
    users = request.app[USERS]
    if users is None:
        return err(404, "single_user", "this relay has one user: enter its key")
    data = await _body(request)
    peer = request.remote or ""
    # Behind the relay's own nginx the phone's address is in X-Real-IP; anyone else's header is ignored.
    source = (request.headers.get("X-Real-IP") or peer) if peer in ("127.0.0.1", "::1") else peer
    secret, tenant = await users.create(str(data.get("invite", ""))[:40], source)
    return jresp({"session": secret, "media_key": tenant.media_key})


async def logout(request: web.Request) -> web.Response:
    data = await _body(request)
    if data.get("confirm") != "yes":
        return err(400, "confirm_required", 'send {"confirm":"yes"}')
    if request.app[USERS] is not None:
        return jresp(await request.app[USERS].sign_out(request["tenant"]))
    acc = _account(request)
    await acc.sign_out()
    return jresp(acc.status())


def make_app(relay: Relay | None, media_cache: MediaCache | None, users: Users | None = None) -> web.Application:
    """One user: `relay` and `media_cache`. Several: `users`, which has one of each per person."""
    app = web.Application(middlewares=[middleware], client_max_size=64 * 1024)
    app[RELAY] = relay
    app[MEDIA] = media_cache
    app[USERS] = users
    r = app.router
    r.add_get("/health", health)
    r.add_get("/bootstrap", bootstrap)
    r.add_get("/guilds", guilds)
    r.add_get("/channels", channels)
    r.add_get("/messages", get_messages)
    r.add_get("/thread/messages", get_thread_messages)
    r.add_get("/threads", get_threads)
    r.add_get("/forum", get_forum)
    r.add_get("/attachment", get_attachment)
    r.add_get("/search", get_search)
    r.add_get("/user", get_user)
    r.add_post("/dm/open", post_dm_open)
    r.add_get("/settings/mutes", get_mutes)
    r.add_post("/settings/mute", post_mute)
    r.add_post("/messages", post_message)
    r.add_post("/upload", post_upload)
    r.add_post("/typing", post_typing)
    r.add_post("/edit", post_edit)
    r.add_post("/delete", post_delete)
    r.add_post("/react", post_react)
    r.add_post("/forward", post_forward)
    r.add_post("/thread/new", post_thread_new)
    r.add_post("/read", post_read)
    r.add_post("/unread-from", post_unread_from)
    r.add_post("/status", post_status)
    r.add_get("/mentions", get_mentions)
    r.add_get("/pins", get_pins)
    r.add_get("/emojis", get_emojis)
    r.add_get("/gifs", get_gifs)
    r.add_get("/events", events)
    r.add_get("/media", media)
    r.add_get("/avatar", avatar)
    r.add_get("/gif", gif)
    r.add_get("/voice", get_voice)
    r.add_post("/voice", post_voice)
    r.add_get("/login", login_status)
    r.add_post("/login/qr", login_qr_start)
    r.add_get("/login/qr.png", login_qr_png)
    r.add_post("/login/token", login_token)
    r.add_post("/login/session", login_session)
    r.add_post("/logout", logout)

    async def on_cleanup(app: web.Application) -> None:
        await (app[USERS] or app[MEDIA]).close()

    app.on_cleanup.append(on_cleanup)
    return app
