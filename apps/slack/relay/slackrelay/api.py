"""HTTP API for the phone. Plain HTTP/1.1 + JSON, designed for Qt 4.7/4.8 XHR and PyS60.

Conventions (docs/PROTOCOL.md, v2):
  * Slack ids and timestamps are always strings ("1712345678.123456" must never become a
    float: a 32-bit qreal on the N8 can't hold it).
  * JSON is ASCII-only (\\uXXXX escapes) so no client ever trips over encodings.
  * Auth: X-Relay-Key header, or ?key= on GETs (QML Image elements cannot set headers).
  * Errors: {"error": "<code>", "detail": "..."} with a matching HTTP status.
  * The v1 paths of symbian-discord keep their meaning; `guild` is the Slack team
    (or "0" for direct messages), `message` is a message ts.
"""

from __future__ import annotations

import hmac
import html
import json
import logging
import time

from aiohttp import BodyPartReader, web

from . import __version__
from .core import BackendError, RateLimited, Relay, check_channel, check_ts
from .hub import HubBusy
from .media import MediaCache, allowed_url, clamp_size, describe_failure
from .ratelimit import TokenBucket
from .render import EMOJI_NAME_RE
from .slack_auth import CODE_PAGE, CONFIRM_PAGE, DONE_PAGE, HANDOFF_PAGE, SHARED_WARNING, SSO_BLOCK, AuthFailed
from .users import Users

log = logging.getLogger("slackrelay.api")

RELAY = web.AppKey("relay", Relay)
MEDIA = web.AppKey("media", MediaCache)
USERS = web.AppKey("users", Users)
EMAILS = web.AppKey("emails", dict)   # who has asked for sign-in emails lately
JSON_TYPE = "application/json"
PNG_TYPE = "image/png"
OPEN_PATHS = {"/health", "/session", "/", "/auth"}   # the last two: the code box
# Many users: what the picture key in ?key= may open. It is not the phone's secret.
MEDIA_PATHS = {"/media", "/avatar", "/emoji"}
OPEN_PREFIXES = ("/auth/",)   # the sign-in hand-off page: its one-time code is the key
LONGPOLL_MAX = 30.0
UPLOAD_MAX = 1024 * 1024
UPLOAD_FIELDS = ("channel", "content", "nonce", "reply_to", "thread_ts", "filename")


def jresp(data, status: int = 200, headers: dict | None = None) -> web.Response:
    body = json.dumps(data, ensure_ascii=True, separators=(",", ":"))
    return web.Response(text=body, status=status, content_type=JSON_TYPE,
                        headers={"Cache-Control": "no-store", **(headers or {})})


def zresp(data) -> web.Response:
    resp = jresp(data)
    resp.enable_compression()
    return resp


def err(status: int, code: str, detail: str = "", **extra) -> web.Response:
    payload = {"error": code, **extra}
    if detail:
        payload["detail"] = detail
    return jresp(payload, status)


def _bad(code: str, detail: str) -> web.HTTPBadRequest:
    return web.HTTPBadRequest(text=json.dumps({"error": code, "detail": detail}), content_type=JSON_TYPE)


def _nosniff(resp: web.Response) -> web.Response:
    # every response, including errors and media files: the phone must never
    # content-sniff a relay answer as something else
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    return resp


def _q(request: web.Request, name: str, required: bool = False, limit: int = 200) -> str | None:
    raw = request.query.get(name)
    if raw in (None, ""):
        if required:
            raise _bad("missing_param", name)
        return None
    return raw[:limit]


def _qint(request: web.Request, name: str, default: int) -> int:
    raw = request.query.get(name)
    if raw in (None, ""):
        return default
    try:
        return int(raw)
    except ValueError:
        raise _bad("bad_param", name)


def _channel(value, name: str = "channel") -> str:
    if value in (None, ""):
        raise _bad("missing_param", name)
    return check_channel(str(value))


def _ts(value, name: str = "ts", required: bool = True) -> str | None:
    if value in (None, ""):
        if required:
            raise _bad("missing_param", name)
        return None
    return check_ts(str(value), name)


def _bool(value, default: bool = True) -> bool:
    if value is None or value == "":
        return default
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() not in ("false", "0", "no", "off")


async def _body(request: web.Request) -> dict:
    """JSON bodies, and form-encoded ones for very old HTTP stacks."""
    if request.content_type == "application/x-www-form-urlencoded":
        return dict(await request.post())
    try:
        data = await request.json(loads=json.loads)
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise web.HTTPBadRequest(text='{"error":"bad_json"}', content_type=JSON_TYPE)
    if not isinstance(data, dict):
        raise web.HTTPBadRequest(text='{"error":"bad_json"}', content_type=JSON_TYPE)
    return data


def _authed(request: web.Request) -> bool:
    key = request.app[RELAY].config.relay_key
    if not key:
        return True
    given = request.headers.get("X-Relay-Key") or ""
    if not given and request.method in ("GET", "HEAD"):
        # ?key= exists only because QML Image can't send headers. Never for POSTs.
        given = request.query.get("key") or ""
    return hmac.compare_digest(given.encode(), key.encode())


async def _tenant(request: web.Request):
    """Many users: whose request this is, from the phone's secret or its picture key."""
    users = request.app[USERS]
    secret = request.headers.get("X-Relay-Key")
    if secret:
        return await users.resolve(secret)
    if request.method in ("GET", "HEAD") and request.path in MEDIA_PATHS:
        return users.by_media(request.query.get("key") or "")
    return None


def _bind(request: web.Request, tenant) -> None:
    request["relay"], request["media"] = tenant.relay, tenant.media


@web.middleware
async def middleware(request: web.Request, handler):
    try:
        refused = await _admit(request)
        return _nosniff(refused if refused is not None else await handler(request))
    except web.HTTPException as e:
        _nosniff(e)
        raise
    except HubBusy:
        return _nosniff(err(429, "busy", "too many open event polls; retry shortly"))
    except RateLimited as e:
        return _nosniff(jresp({"error": "rate_limited", "retry_after": e.retry_after}, 429,
                     {"Retry-After": str(max(1, int(e.retry_after + 0.999)))}))
    except BackendError as e:
        if e.code == "slack_rate_limited":
            return _nosniff(jresp({"error": "rate_limited", "retry_after": 5, "detail": e.detail}, 429, {"Retry-After": "5"}))
        return _nosniff(err(e.status, e.code, e.detail))
    except AuthFailed as e:
        return _nosniff(err(400, e.code, e.message))
    except Exception:
        log.exception("unhandled error on %s", request.path)
        return _nosniff(err(500, "internal"))


async def _admit(request: web.Request) -> web.Response | None:
    """Whose request this is: binds the relay it is for, or answers 401."""
    open_path = request.path in OPEN_PATHS or request.path.startswith(OPEN_PREFIXES)
    if USERS in request.app:
        if open_path:
            return None
        tenant = await _tenant(request)
        if tenant is None:
            return err(401, "bad_key", "this phone isn't known here any more")
        _bind(request, tenant)
        return None
    if not open_path and not _authed(request):
        return err(401, "bad_key", "missing or wrong X-Relay-Key")
    request["relay"], request["media"] = request.app[RELAY], request.app[MEDIA]
    return None


# ---------------------------------------------------------------------- state
async def health(request: web.Request) -> web.Response:
    data = {"ok": True, "app": "slackrelay", "version": __version__, "proto": 2, "mode": "key"}
    if USERS in request.app:
        tenant = await request.app[USERS].resolve(request.headers.get("X-Relay-Key") or "")
        data.update(mode="users", auth_required=True, authed=tenant is not None, demo=False)
        if tenant is None:
            return jresp(data)
        _bind(request, tenant)
        data["media_key"] = tenant.media_key
        relay = tenant.relay
    else:
        relay = request.app[RELAY]
        key = relay.config.relay_key
        given = request.headers.get("X-Relay-Key") or request.query.get("key") or ""
        authed = not key or hmac.compare_digest(given.encode(), key.encode())
        data.update(auth_required=bool(key), authed=authed, demo=relay.config.demo)
        if not authed:
            return jresp(data)
    data.update(ready=bool(relay.backend.ready), me=relay.backend.me(), epoch=relay.hub.epoch,
                seq=relay.hub.seq, signed_in=relay.account is None or relay.account.signed_in)
    return jresp(data)


def _source(request: web.Request) -> str:
    """The caller's address. A proxy on this machine is believed when it names the real one."""
    remote = getattr(request, "remote", "") or ""
    if remote in ("127.0.0.1", "::1"):
        return (request.headers.get("X-Real-IP") if hasattr(request, "headers") else None) or remote
    return remote


async def new_session(request: web.Request) -> web.Response:
    """A phone with no secret yet asks for one. Signing in to Slack is what makes it worth anything."""
    if USERS not in request.app:
        return err(404, "not_found", "this relay uses its RELAY_KEY")
    secret, tenant = await request.app[USERS].create(_source(request))
    return jresp({"key": secret, "media_key": tenant.media_key})


# why: aiohttp handlers must be coroutines
async def bootstrap(request: web.Request) -> web.Response:  # NOSONAR
    data = request["relay"].bootstrap()
    if USERS in request.app:
        data["media_key"] = (await _tenant(request)).media_key
    return zresp(data)


# why: aiohttp handlers must be coroutines
async def guilds(request: web.Request) -> web.Response:  # NOSONAR
    return jresp({"guilds": request["relay"].guild_list()})


async def channels(request: web.Request) -> web.Response:
    gid = _q(request, "guild", required=True, limit=32)
    return zresp({"guild": gid, "channels": request["relay"].channel_list(gid)})


# why: aiohttp handlers must be coroutines
async def sections(request: web.Request) -> web.Response:  # NOSONAR
    return jresp({"sections": request["relay"].backend.sections()})


# ---------------------------------------------------------------------- messages
async def get_messages(request: web.Request) -> web.Response:
    ch = _channel(request.query.get("channel"))
    result = await request["relay"].messages(
        ch, after=_ts(request.query.get("after"), "after", False), before=_ts(request.query.get("before"), "before", False),
        limit=max(1, min(100, _qint(request, "limit", 50))))
    return zresp({"channel": ch, **result})


async def get_around(request: web.Request) -> web.Response:
    ch = _channel(request.query.get("channel"))
    result = await request["relay"].around(ch, _ts(request.query.get("ts")),
                                             max(10, min(100, _qint(request, "limit", 40))))
    return zresp({"channel": ch, **result})


async def get_thread(request: web.Request) -> web.Response:
    ch = _channel(request.query.get("channel"))
    result = await request["relay"].thread(ch, _ts(request.query.get("ts")), _q(request, "cursor"))
    return zresp(result)


async def post_message(request: web.Request) -> web.Response:
    data = await _body(request)
    ch = _channel(data.get("channel"))
    thread_ts = _ts(data.get("thread_ts") or data.get("reply_to"), "thread_ts", False)
    msg = await request["relay"].send(
        ch, str(data.get("content", "")), str(data["nonce"])[:64] if data.get("nonce") else None,
        thread_ts, _bool(data.get("broadcast"), False) and bool(thread_ts))
    return jresp({"message": msg})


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
    thread_ts (or reply_to) and file, read as a stream with its own limits."""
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
        _channel(fields.get("channel")), fields.get("content", ""),
        fields["nonce"][:64] if fields.get("nonce") else None,
        _ts(fields.get("thread_ts") or fields.get("reply_to"), "thread_ts", False), data)
    return jresp({"message": msg})


async def post_edit(request: web.Request) -> web.Response:
    data = await _body(request)
    msg = await request["relay"].edit(_channel(data.get("channel")), _ts(data.get("message") or data.get("ts")),
                                        str(data.get("content", "")))
    return jresp({"message": msg})


async def post_delete(request: web.Request) -> web.Response:
    data = await _body(request)
    await request["relay"].delete(_channel(data.get("channel")), _ts(data.get("message") or data.get("ts")))
    return jresp({"ok": True})


async def post_react(request: web.Request) -> web.Response:
    data = await _body(request)
    await request["relay"].react(_channel(data.get("channel")), _ts(data.get("message") or data.get("ts")),
                                   str(data.get("emoji", ""))[:80], _bool(data.get("on"), True))
    return jresp({"ok": True})


async def post_typing(request: web.Request) -> web.Response:
    data = await _body(request)
    await request["relay"].typing(_channel(data.get("channel")))
    return jresp({"ok": True})


async def post_read(request: web.Request) -> web.Response:
    data = await _body(request)
    ch = _channel(data.get("channel"))
    state = request["relay"].mark_read(ch, _ts(data.get("ts") or data.get("message_id"), "ts", False))
    return jresp({"channel": ch, **state})


async def post_unread_from(request: web.Request) -> web.Response:
    data = await _body(request)
    ch = _channel(data.get("channel"))
    state = await request["relay"].unread_from(ch, _ts(data.get("ts")))
    return jresp({"channel": ch, **state})


async def post_status(request: web.Request) -> web.Response:
    data = await _body(request)
    return jresp({"status": await request["relay"].set_status(str(data.get("status", ""))[:16])})


async def get_pins(request: web.Request) -> web.Response:
    return zresp(await request["relay"].pins(_channel(request.query.get("channel"))))


async def post_close(request: web.Request) -> web.Response:
    data = await _body(request)
    await request["relay"].close_dm(_channel(data.get("channel")))
    return jresp({"ok": True})


async def post_mute(request: web.Request) -> web.Response:
    data = await _body(request)
    await request["relay"].set_muted(_channel(data.get("channel")), _bool(data.get("on"), True))
    return jresp({"ok": True})


async def get_permalink(request: web.Request) -> web.Response:
    url = _q(request, "url", required=True, limit=400)
    quote = await request["relay"].resolve_permalink(url)
    if quote is None:
        return err(404, "unknown_message", "not a message this account can see")
    return jresp({"quote": quote})


# ---------------------------------------------------------------------- threads, activity, search
async def get_threads(request: web.Request) -> web.Response:
    return zresp(await request["relay"].threads(_q(request, "cursor")))


async def post_threads_read(request: web.Request) -> web.Response:
    data = await _body(request)
    await request["relay"].thread_read(_channel(data.get("channel")), _ts(data.get("thread_ts"), "thread_ts"),
                                         _ts(data.get("ts"), "ts", False))
    return jresp({"ok": True})


async def post_threads_follow(request: web.Request) -> web.Response:
    data = await _body(request)
    on = _bool(data.get("on"), True) if not request.path.endswith("unfollow") else False
    await request["relay"].thread_follow(_channel(data.get("channel")), _ts(data.get("thread_ts"), "thread_ts"), on)
    return jresp({"ok": True, "following": on})


async def get_activity(request: web.Request) -> web.Response:
    return zresp(await request["relay"].activity(_q(request, "cursor", limit=400), _q(request, "view", limit=64)))


async def get_mentions(request: web.Request) -> web.Response:
    """v1 path: the Activity feed's Mentions view."""
    return zresp(await request["relay"].activity(_q(request, "cursor", limit=400), "mentions"))


async def get_activity_views(request: web.Request) -> web.Response:
    return jresp({"views": await request["relay"].activity_views()})


async def post_activity_mark(request: web.Request) -> web.Response:
    data = await _body(request)
    entries = data.get("entries")
    if isinstance(entries, str):
        try:
            entries = json.loads(entries)
        except ValueError:
            raise _bad("bad_param", "entries")
    if not isinstance(entries, list):
        raise _bad("missing_param", "entries")
    await request["relay"].activity_mark(entries, not request.path.endswith("unread"))
    return jresp({"ok": True})


async def get_search(request: web.Request) -> web.Response:
    return zresp(await request["relay"].search(
        _q(request, "q", required=True), _q(request, "module") or "messages", _q(request, "sort") or "score",
        _q(request, "cursor", limit=400)))


# ---------------------------------------------------------------------- dnd, emoji
async def get_dnd(request: web.Request) -> web.Response:
    return jresp(request["relay"].dnd())


async def post_dnd(request: web.Request) -> web.Response:
    data = await _body(request)
    raw = data.get("minutes")
    if raw in (None, "", "off", 0, "0"):
        minutes = None
    else:
        try:
            minutes = int(raw)
        except (TypeError, ValueError):
            raise _bad("bad_param", "minutes")
    return jresp(await request["relay"].set_dnd(minutes))


def _image(data: bytes, ctype: str = "image/jpeg") -> web.Response:
    return web.Response(body=data, content_type=ctype, headers={"Cache-Control": "public, max-age=604800"})


async def emoji(request: web.Request) -> web.Response:
    """/emoji?name=smile&s=20 -> PNG. Custom workspace emoji first, then the standard set
    (RELAY_EMOJI_DIR PNGs, else RELAY_EMOJI_FONT, else a lettered tile)."""
    name = (request.query.get("name") or "").strip(":")[:80]
    if not EMOJI_NAME_RE.match(name):
        return err(400, "bad_param", "name")
    size = clamp_size(request.query.get("s"), 20)
    media_cache = request["media"]
    url = request["relay"].backend.emoji_url(name)
    try:
        if url:
            return _image(await media_cache.custom_emoji(url, size), PNG_TYPE)
        data = await media_cache.standard_emoji(name, size)
        if data is not None:
            return _image(data, PNG_TYPE)
    except Exception as e:  # noqa: BLE001
        log.info("emoji %s failed: %s", name, describe_failure(url or name, e))
    return _image(await media_cache.emoji_fallback(name, size), PNG_TYPE)


EMOJI_LIST_MAX = 400   # what the phone's picker keeps; a big workspace has tens of thousands


async def emoji_list(request: web.Request) -> web.Response:
    """The picker's custom emoji. Aliases are left out and the list is capped: a phone that
    parsed every emoji of a big workspace (Hack Club has tens of thousands) ran out of memory."""
    limit = max(1, min(EMOJI_LIST_MAX, _qint(request, "limit", EMOJI_LIST_MAX)))
    out = []
    for e in await request["relay"].backend.emoji_list():
        if e.get("alias_for"):
            continue
        out.append(e)
        if len(out) >= limit:
            break
    return zresp({"emoji": out})


async def emoji_top(request: web.Request) -> web.Response:
    return jresp({"emoji": request["relay"].backend.top_emoji()})


async def media(request: web.Request) -> web.Response:
    url = request.query.get("u", "")
    if not allowed_url(url):
        return err(400, "bad_url", "only Slack file and avatar hosts are proxied")
    size = clamp_size(request.query.get("s"))
    try:
        data = await request["media"].image(url, size, request.query.get("shape") == "circle")
    except Exception as e:  # noqa: BLE001
        log.warning("media fetch failed: %s", describe_failure(url, e))
        return err(502, "media_failed")
    return _image(data)


async def avatar(request: web.Request) -> web.Response:
    name = request.query.get("name", "?")[:32]
    uid = request.query.get("id", "")[:32]
    return _image(await request["media"].avatar(name, clamp_size(request.query.get("s"), 40), uid))


# ---------------------------------------------------------------------- events
async def events(request: web.Request) -> web.Response:
    relay = request["relay"]
    timeout = request.query.get("timeout")
    try:
        t = max(0.0, min(LONGPOLL_MAX, float(timeout))) if timeout else 25.0
    except ValueError:
        t = 25.0
    channel = request.query.get("channel") or None
    if channel:
        channel = check_channel(channel)
    thread = request.query.get("thread") or None
    if thread:
        thread = check_ts(thread, "thread")
    return jresp(await relay.hub.wait(since=_qint(request, "since", 0), epoch=request.query.get("epoch"),
                                      channel=channel, timeout=t, thread=thread))


# ---------------------------------------------------------------------- sign-in
# The session itself never crosses this API towards the phone. The phone drives the
# email-code and SSO steps; the SSO redirect and a pasted token go through /auth/<code>,
# a page meant for a computer's browser.
def _account(request: web.Request):
    acc = request["relay"].account
    if acc is None:
        raise web.HTTPNotFound(text='{"error":"no_sign_in","detail":"demo mode"}', content_type=JSON_TYPE)
    return acc


def _not_signed_in(acc) -> None:
    if acc.signed_in:
        raise web.HTTPConflict(text='{"error":"already_signed_in"}', content_type=JSON_TYPE)


async def login_status(request: web.Request) -> web.Response:
    return jresp(_account(request).status())


async def login_team(request: web.Request) -> web.Response:
    acc = _account(request)
    _not_signed_in(acc)
    data = await _body(request)
    await acc.login.find_team(str(data.get("domain", ""))[:120])
    return jresp(acc.status())


def _email_budget(request: web.Request, team: str, email: str) -> None:
    """Each request makes Slack send an email, so they are counted here, across all phones:
    three at once per caller and per address, then one every two minutes."""
    buckets = request.app[EMAILS]
    if len(buckets) > 1000:                       # forget the ones that have refilled
        refilled = []
        for key, bucket in buckets.items():
            bucket._refill()
            if bucket.tokens >= bucket.capacity:
                refilled.append(key)
        for key in refilled:
            del buckets[key]
    for key in (("from", _source(request)), ("to", team, email.strip().lower())):
        wait = buckets.setdefault(key, TokenBucket(3, 120.0)).take()
        if wait:
            raise RateLimited(wait)


async def login_email(request: web.Request) -> web.Response:
    acc = _account(request)
    _not_signed_in(acc)
    data = await _body(request)
    email = str(data.get("email", ""))[:200]
    _email_budget(request, acc.login.state.team_id, email)
    await acc.login.send_email(email)
    return jresp(acc.status())


async def login_code(request: web.Request) -> web.Response:
    acc = _account(request)
    _not_signed_in(acc)
    data = await _body(request)
    await acc.login.redeem(str(data.get("link", ""))[:2000], str(data.get("pin", ""))[:12] or None)
    return jresp(acc.status())


async def login_confirm(request: web.Request) -> web.Response:
    """Many users: the number the computer page showed, typed on the phone."""
    acc = _account(request)
    _not_signed_in(acc)
    data = await _body(request)
    await acc.login.confirm(str(data.get("code", ""))[:12])
    return jresp(acc.status())


async def login_sso(request: web.Request) -> web.Response:
    acc = _account(request)
    _not_signed_in(acc)
    await acc.login.sso_start()
    return jresp(acc.status())


async def login_handoff(request: web.Request) -> web.Response:  # NOSONAR
    """A fresh one-time code for the hand-off page (token paste, or SSO from a computer)."""
    acc = _account(request)
    _not_signed_in(acc)
    acc.login.new_handoff()
    return jresp(acc.status())


# why: aiohttp handlers must be coroutines
async def login_reset(request: web.Request) -> web.Response:  # NOSONAR
    acc = _account(request)
    acc.login.reset()
    return jresp(acc.status())


def _page(text: str, status: int = 200) -> web.Response:
    return web.Response(text=text, status=status, content_type="text/html",
                        headers={"Cache-Control": "no-store", "X-Frame-Options": "DENY",
                                 "Referrer-Policy": "no-referrer",
                                 "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'"})


def _handoff_html(acc, error: str = "") -> str:
    st = acc.login.state
    # Not the stored address: the link asks for a new one on each click (auth_sso).
    sso = SSO_BLOCK.format(url=html.escape(st.handoff + "/sso", quote=True)) if st.sso_url else ""
    warning = SHARED_WARNING if acc.login.shared else ""
    return HANDOFF_PAGE.format(team=html.escape(st.team_name or "Slack"), error=html.escape(error), sso=sso,
                               warning=warning)


# Wrong handoff codes are capped per IP and in total (like belle_relay's /invite): the
# code is 6+ chars, so guessing is already hopeless — the cap just keeps the code box
# from being a free oracle and the logs clean.
CODE_FAILS_PER_IP = 5      # wrong codes per IP per 10 minutes
CODE_FAILS_GLOBAL = 30     # wrong codes per hour from everyone
_code_fails: list[tuple[float, str]] = []


def _code_fail_check(request: web.Request) -> web.Response | None:
    """429 page when this address (or everyone) has tried too many wrong codes."""
    now = time.time()
    _code_fails[:] = [(t, ip) for t, ip in _code_fails if t > now - 3600]
    ip = _source(request)  # proxy-aware: behind nginx every remote is 127.0.0.1
    if (len(_code_fails) >= CODE_FAILS_GLOBAL
            or sum(1 for t, i in _code_fails if i == ip and t > now - 600) >= CODE_FAILS_PER_IP):
        action = "../auth" if request.path.startswith("/auth/") else "auth"
        return _code_page(action, "Too many wrong codes, wait a while.", 429)
    return None


def _code_fail_note(request: web.Request) -> None:
    _code_fails.append((time.time(), _source(request)))


def _handoff_account(request: web.Request):
    code = request.match_info.get("code", "")
    if USERS in request.app:
        tenant = request.app[USERS].by_handoff(code)
        return (tenant.relay.account if tenant else None), code
    acc = request.app[RELAY].account
    if acc is None or acc.signed_in or not acc.login.handoff_ok(code):
        return None, code
    return acc, code


def _code_page(action: str, error: str = "", status: int = 200) -> web.Response:
    """The box for the phone's code. `action` is relative, so a path prefix in front of the relay keeps working."""
    return _page(CODE_PAGE.format(action=action, error=html.escape(error)), status)


BAD_CODE = "That code is wrong or has expired. Check the phone, or ask it for a new code."


# why: aiohttp handlers must be coroutines
async def code_page(request: web.Request) -> web.Response:  # NOSONAR
    """/ and /auth: type the phone's code, land on its sign-in page."""
    # As shown on the phone it has a space in it; people add dashes and use small letters.
    code = "".join(c for c in request.query.get("code", "")[:40].upper() if c.isalnum() and c.isascii())
    if "code" not in request.query:
        return _code_page("auth")
    capped = _code_fail_check(request)
    if capped:
        return capped
    request.match_info["code"] = code
    if _handoff_account(request)[0] is None:
        _code_fail_note(request)
        return _code_page("auth", BAD_CODE, 404)
    raise web.HTTPFound("auth/" + code, headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"})


async def auth_page(request: web.Request) -> web.Response:
    capped = _code_fail_check(request)
    if capped:
        return capped
    acc, code = _handoff_account(request)
    if acc is None:
        _code_fail_note(request)
        return _code_page("../auth", BAD_CODE, 404)
    if request.method == "GET":
        return _page(_handoff_html(acc))
    form = await request.post()   # read the body first: the claim is held only while signing in
    if not acc.login.claim_handoff(code):
        # Re-checked here: the code may have been used or expired while the body was read.
        return _page("<!DOCTYPE html><p>A sign-in with this code is already running, or the code was just "
                     "used. Wait a moment, or ask the phone for a new code.</p>", 409)
    try:
        kind = form.get("kind")
        if kind == "sso":
            await acc.login.sso_finish(str(form.get("redirect", ""))[:4000])
        elif kind == "token":
            await acc.login.use_session(str(form.get("token", ""))[:400], str(form.get("d", ""))[:2000])
        else:
            return _page(_handoff_html(acc, "Choose a way in."), 400)
    except AuthFailed as e:
        return _page(_handoff_html(acc, e.message), 400)
    except BackendError as e:
        return _page(_handoff_html(acc, e.detail or e.code), 400)
    finally:
        acc.login.release_handoff()   # a failed attempt can be retried with the same code
    acc.login.end_handoff()
    held = acc.login.state.held
    return _page(CONFIRM_PAGE.format(number=held.number) if held else DONE_PAGE)


async def auth_sso(request: web.Request) -> web.Response:
    capped = _code_fail_check(request)
    if capped:
        return capped
    acc, _ = _handoff_account(request)
    if acc is None:
        _code_fail_note(request)
        return _page("<!DOCTYPE html><p>This sign-in page has expired. Ask the phone for a new code.</p>", 404)
    try:
        url = await acc.login.fresh_sso_url()
    except AuthFailed as e:
        # Not the hand-off page itself: its relative link and form don't work from this deeper address.
        return _page('<!DOCTYPE html><meta charset="utf-8"><p>%s</p><p><a href="../%s">Back to the sign-in page</a></p>'
                     % (html.escape(e.message), html.escape(acc.login.state.handoff)), 502)
    raise web.HTTPFound(url, headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"})


async def logout(request: web.Request) -> web.Response:
    data = await _body(request)
    if data.get("confirm") != "yes":
        return err(400, "confirm_required", 'send {"confirm":"yes"}')
    acc = _account(request)
    await acc.sign_out()
    return jresp(acc.status())


def make_app(relay: Relay | None = None, media_cache: MediaCache | None = None,
             users: Users | None = None) -> web.Application:
    """One account behind RELAY_KEY (relay, media_cache), or many users (users)."""
    app = web.Application(middlewares=[middleware], client_max_size=64 * 1024)
    if users is not None:
        app[USERS] = users
    else:
        app[RELAY] = relay
        app[MEDIA] = media_cache
        media_cache.session_headers = lambda: getattr(relay.backend, "session_headers", dict)()
    app[EMAILS] = {}
    r = app.router
    # v1 (symbian-discord) paths
    r.add_get("/health", health)
    r.add_post("/session", new_session)
    r.add_get("/bootstrap", bootstrap)
    r.add_get("/guilds", guilds)
    r.add_get("/channels", channels)
    r.add_get("/messages", get_messages)
    r.add_post("/messages", post_message)
    r.add_post("/upload", post_upload)
    r.add_post("/typing", post_typing)
    r.add_post("/edit", post_edit)
    r.add_post("/delete", post_delete)
    r.add_post("/react", post_react)
    r.add_post("/read", post_read)
    r.add_post("/status", post_status)
    r.add_get("/mentions", get_mentions)
    r.add_get("/pins", get_pins)
    r.add_get("/events", events)
    r.add_get("/media", media)
    r.add_get("/avatar", avatar)
    r.add_get("/login", login_status)
    r.add_post("/logout", logout)
    # v2 additions
    r.add_get("/sections", sections)
    r.add_get("/around", get_around)
    r.add_get("/thread", get_thread)
    r.add_get("/threads", get_threads)
    r.add_post("/threads/read", post_threads_read)
    r.add_post("/threads/follow", post_threads_follow)
    r.add_post("/threads/unfollow", post_threads_follow)
    r.add_get("/activity", get_activity)
    r.add_get("/activity/views", get_activity_views)
    r.add_post("/activity/read", post_activity_mark)
    r.add_post("/activity/unread", post_activity_mark)
    r.add_get("/search", get_search)
    r.add_get("/emoji", emoji)
    r.add_get("/emoji/list", emoji_list)
    r.add_get("/emoji/top", emoji_top)
    r.add_get("/dnd", get_dnd)
    r.add_post("/dnd", post_dnd)
    r.add_get("/permalink", get_permalink)
    r.add_post("/unread-from", post_unread_from)
    r.add_post("/close", post_close)
    r.add_post("/mute", post_mute)
    r.add_post("/login/team", login_team)
    r.add_post("/login/email", login_email)
    r.add_post("/login/code", login_code)
    r.add_post("/login/confirm", login_confirm)
    r.add_post("/login/sso", login_sso)
    r.add_post("/login/handoff", login_handoff)
    r.add_post("/login/reset", login_reset)
    r.add_get("/", code_page)
    r.add_get("/auth", code_page)
    r.add_get("/auth/{code}", auth_page)
    r.add_post("/auth/{code}", auth_page)
    r.add_get("/auth/{code}/sso", auth_sso)

    async def on_cleanup(app: web.Application) -> None:
        if users is not None:
            await users.close()
            return
        await app[MEDIA].close()
        if relay.account is not None:
            await relay.account.login.close()

    app.on_cleanup.append(on_cleanup)
    return app
