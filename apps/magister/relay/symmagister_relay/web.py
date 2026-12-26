"""HTTP: the phone's JSON API under /api/v1 and the operator's pages. docs/PROTOCOL.md describes both.

Conventions:
  * the phone sends `Authorization: Bearer <device token>` on everything but /health and /pair;
  * ids are strings, times are ISO 8601 with Amsterdam's offset;
  * JSON is ASCII-only (\\uXXXX escapes), so no client trips over encodings;
  * errors are {"error": {"code", "message"}} with a Dutch message that can be shown as it is.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import secrets
import socket
from datetime import date
from urllib.parse import quote, urlsplit

from aiohttp import web

from . import __version__, pages
from .accounts import Accounts, Entry
from .auth import Auth
from .config import Config
from .errors import RelayError, bad_request
from .pairing import CODE_TTL, SESSION_TTL, Operator, Pairing
from .redact import place
from .service import HOT, MAX_FILE, MAX_PAGE, PAGE, RESOURCES, Relay, too_big

log = logging.getLogger("symmagister.web")

RELAY = web.AppKey("relay", Relay)
AUTH = web.AppKey("auth", Auth)
PAIRING = web.AppKey("pairing", Pairing)
OPERATOR = web.AppKey("operator", Operator)
CONFIG = web.AppKey("config", Config)
ACCOUNTS = web.AppKey("accounts", Accounts)     # only on the public relay
DEVICE = web.RequestKey("device", dict)
ENTRY = web.RequestKey("entry", Entry)

API = "/api/v1"
OPEN = {API + "/health", API + "/pair", API + "/register"}
COOKIE = "symmagister"
LONGPOLL, LONGPOLL_MAX = 25.0, 30.0


# -------------------------------------------------------------------- plumbing
def jresp(data: dict, status: int = 200) -> web.Response:
    return web.Response(text=json.dumps(data, ensure_ascii=True, separators=(",", ":")), status=status,
                        content_type="application/json", headers={"Cache-Control": "no-store"})


def _error(e: RelayError) -> web.Response:
    response = jresp(e.as_dict(), e.status)
    if e.retry_after is not None:
        response.headers["Retry-After"] = str(e.retry_after)
    return response


def _in_body(response: web.Response) -> web.Response:
    """The same error as a 200 with its status in the JSON.

    Qt 4's XMLHttpRequest says status 0 and gives no text for 400, 409, 413, 429 and every 5xx, and no text for the
    others: to the phone each of those would look like a relay that isn't there."""
    wrapped = jresp({"status": response.status, **json.loads(response.text)})
    if "Retry-After" in response.headers:
        wrapped.headers["Retry-After"] = response.headers["Retry-After"]
    return wrapped


def _source(request: web.Request) -> str:
    """The caller's address. A proxy on this machine is believed when it names the real one."""
    remote = request.remote or ""
    if remote in ("127.0.0.1", "::1"):
        return request.headers.get("X-Real-IP") or remote
    return remote


def _secure(request: web.Request) -> bool:
    """HTTPS as the browser sees it, also through a proxy on this machine."""
    local = request.remote in ("127.0.0.1", "::1")
    return request.secure or (local and request.headers.get("X-Forwarded-Proto") == "https")


async def _body(request: web.Request) -> dict:
    """A JSON object, or a form."""
    try:
        if request.content_type == "application/x-www-form-urlencoded":
            return dict(await request.post())
        data = json.loads(await request.text() or "{}")
    except (ValueError, LookupError, RecursionError):       # LookupError: a charset that doesn't exist
        data = None
    if not isinstance(data, dict):
        raise bad_request("De aanvraag is geen geldige JSON.", "bad_json")
    return data


IN_BODY = "X-Status-In-Body"
HTTP_ERRORS = {404: ("not_found", "Dit adres bestaat niet op de relay."),
               405: ("bad_method", "Dit kan niet op dit adres."),
               413: ("too_big", "De aanvraag is te groot.")}


def unpaired() -> RelayError:
    return RelayError(401, "unpaired", "Deze telefoon is niet (meer) gekoppeld.")


def _relay(request: web.Request) -> Relay:
    """Whose data this request is about: the account's on the public relay, else the only one."""
    return request[ENTRY].relay if ENTRY in request else request.app[RELAY]


async def _authorize(request: web.Request) -> None:
    scheme, _, token = request.headers.get("Authorization", "").partition(" ")
    token = token.strip() if scheme.lower() == "bearer" else ""
    if ACCOUNTS in request.app:
        found = await request.app[ACCOUNTS].enter(token)
        if found is None:
            raise unpaired()
        request[ENTRY], request[DEVICE] = found
        return
    device = request.app[RELAY].store.device(token) if token else None
    if device is None:
        raise unpaired()
    request[DEVICE] = device


@web.middleware
async def middleware(request: web.Request, handler) -> web.StreamResponse:
    try:
        return await _answer(request, handler)
    finally:
        if ENTRY in request:
            request.app[ACCOUNTS].leave(request[ENTRY])


async def _answer(request: web.Request, handler) -> web.StreamResponse:
    try:
        if request.path.startswith("/api/") and request.path not in OPEN:
            await _authorize(request)
        response = await handler(request)
    except RelayError as e:
        response = _error(e)
    except web.HTTPException as e:
        response = _error(RelayError(e.status, *HTTP_ERRORS.get(e.status, ("bad_request", "De aanvraag klopt niet."))))
    except Exception as e:
        log.error("unhandled error on %s: %s", request.match_info.route.resource.canonical
                  if request.match_info.route.resource else "an unknown path", place(e))
        response = jresp({"error": {"code": "internal", "message": "Er ging iets mis op de relay."}}, 500)
    if (response.status >= 400 and not response.prepared and request.headers.get(IN_BODY) == "1"
            and response.content_type == "application/json"):       # the operator's pages are HTML
        response = _in_body(response)
    if not response.prepared:
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
    return response


# -------------------------------------------------------------------- query parameters
def _match(request: web.Request, name: str, pattern: str) -> str | None:
    value = request.query.get(name)
    if value in (None, ""):
        return None
    if not re.fullmatch(pattern, value, re.ASCII):
        raise bad_request(f"{name} klopt niet.")
    return value


def _date(request: web.Request, name: str) -> date | None:
    value = _match(request, name, r"20\d{2}-\d{2}-\d{2}")
    try:
        return date.fromisoformat(value) if value else None
    except ValueError:
        raise bad_request(f"{name} is geen datum.")


def _number(request: web.Request, name: str, default: int, low: int, high: int) -> int:
    value = _match(request, name, r"\d{1,9}")
    return default if value is None else max(low, min(high, int(value)))


ID = r"\d{1,18}"


# -------------------------------------------------------------------- the phone
# aiohttp handlers and the operator's actions are awaited, so they are coroutines even without an await; Sonar is told so.
async def health(request: web.Request) -> web.Response:  # NOSONAR
    return jresp({"ok": True, "app": "symmagister-relay", "version": __version__,
                  "demo": request.app[CONFIG].demo, "open": request.app[CONFIG].open})


async def pair(request: web.Request) -> web.Response:
    body = await _body(request)
    token = request.app[PAIRING].redeem(str(body.get("code", "")), str(body.get("name", "")), _source(request))
    log.info("a phone was paired")
    name = "Symmagister (demo)" if _relay(request).config.demo else f"Symmagister op {socket.gethostname()}"
    return jresp({"device_token": token, "relay_name": name})


async def register(request: web.Request) -> web.Response:
    """The public relay: a new phone gets its own account, without a code."""
    name = str((await _body(request)).get("name", ""))
    return jresp({"device_token": await request.app[ACCOUNTS].create(name, _source(request))})


async def link(request: web.Request) -> web.Response:  # NOSONAR
    """The public relay: a code to type on a computer, to sign in to Magister there."""
    return jresp(request.app[ACCOUNTS].link(request[ENTRY]))


async def unpair(request: web.Request) -> web.Response:  # NOSONAR
    if ENTRY in request:
        request.app[ACCOUNTS].remove(request[ENTRY])
        return jresp({"unpaired": True})
    relay = _relay(request)
    relay.store.remove_device(request[DEVICE]["id"])
    relay.events.wake()
    return jresp({"unpaired": True})


async def session(request: web.Request) -> web.Response:  # NOSONAR
    return jresp(_relay(request).session())


async def schedule(request: web.Request) -> web.Response:
    return jresp(await _relay(request).schedule(_date(request, "from"), _date(request, "to"),
                                                   _match(request, "child", ID)))


async def grades(request: web.Request) -> web.Response:
    return jresp(await _relay(request).grades(_match(request, "year", ID), _match(request, "child", ID)))


async def messages(request: web.Request) -> web.Response:
    query = request.query.get("q", "").strip()
    if query and not 2 <= len(query) <= 100:
        raise bad_request("Zoek op 2 tot 100 tekens.")
    return jresp(await _relay(request).messages(
        _match(request, "folder", ID), query, _number(request, "skip", 0, 0, 5000),
        _number(request, "limit", PAGE, 1, MAX_PAGE), _match(request, "since", ID)))


async def message(request: web.Request) -> web.Response:
    return jresp(await _relay(request).message(request.match_info["id"]))


async def message_read(request: web.Request) -> web.Response:
    return jresp(await _relay(request).mark_read(request.match_info["id"]))


async def attachment(request: web.Request) -> web.StreamResponse:
    found, download = await _relay(request).attachment(request.match_info["id"], request.match_info["file"])
    return await _stream(request, found, download)


async def _stream(request: web.Request, found: dict, download) -> web.StreamResponse:
    async with download as (length, chunks):
        if length is None:
            # Qt 4 takes a cut chunked answer for a whole one, so the phone must always be told the length first.
            data = bytearray()
            async for chunk in chunks:
                data += chunk
                if len(data) > MAX_FILE:
                    raise too_big()
            length, chunks = len(data), _whole(bytes(data))
        if length > MAX_FILE:
            raise too_big()
        plain = re.sub(r"[^A-Za-z0-9._ -]", "_", found["name"])
        response = web.StreamResponse(headers={
            "Content-Type": found["mime"], "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "sandbox; default-src 'none'",
            "Content-Disposition": f"attachment; filename=\"{plain}\"; filename*=UTF-8''{quote(found['name'], safe='')}"})
        response.content_length = length
        await response.prepare(request)
        try:
            sent = 0
            async for chunk in chunks:
                sent += len(chunk)
                if sent > MAX_FILE:
                    raise too_big()
                await response.write(chunk)
            await response.write_eof()
        except Exception as e:
            # The headers are out, so the only honest ending is a cut connection: the phone sees a failed download.
            log.warning("an attachment stopped halfway: %s", type(e).__name__)
            if request.transport:
                request.transport.abort()
    return response


async def _whole(data: bytes):
    yield data


async def assignments(request: web.Request) -> web.Response:
    return jresp(await _relay(request).assignments(_date(request, "from"), _date(request, "to"),
                                                      _match(request, "child", ID)))


async def studiewijzers(request: web.Request) -> web.Response:
    return jresp(await _relay(request).study_guides(_match(request, "child", ID)))


async def studiewijzer(request: web.Request) -> web.Response:
    return jresp(await _relay(request).study_guide(request.match_info["id"], _match(request, "child", ID)))


async def studiewijzer_onderdeel(request: web.Request) -> web.Response:
    return jresp(await _relay(request).study_section(
        request.match_info["id"], request.match_info["section"], _match(request, "child", ID)))


async def studiewijzer_bijlage(request: web.Request) -> web.StreamResponse:
    found, download = await _relay(request).study_attachment(
        request.match_info["id"], request.match_info["section"], request.match_info["file"],
        _match(request, "child", ID))
    return await _stream(request, found, download)


async def contacts(request: web.Request) -> web.Response:
    query = request.query.get("q", "").strip()
    if not 2 <= len(query) <= 50:
        raise bad_request("Zoek op 2 tot 50 tekens.")
    return jresp(await _relay(request).contacts(query))


def _plain(text: str) -> str:
    """Without what JSON can carry and a message can't: control characters and halves of a character."""
    return re.sub("[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ud800-\udfff]", "", text)


async def message_send(request: web.Request) -> web.Response:
    body = await _body(request)
    nonce, to, reply_to = body.get("nonce"), body.get("to", []), body.get("reply_to")
    ids = [*(to if isinstance(to, list) else [None]), *([] if reply_to is None else [reply_to])]
    if (not all(isinstance(i, str) and re.fullmatch(ID, i, re.ASCII) for i in ids)
            or not (isinstance(nonce, str) and re.fullmatch(r"[A-Za-z0-9-]{8,64}", nonce))
            or not all(isinstance(body.get(k, ""), str) for k in ("subject", "body"))):
        raise bad_request("Het bericht klopt niet.")
    return jresp(await _relay(request).send_message(
        request[DEVICE]["id"], nonce, _plain(body.get("body", "")), to, _plain(body.get("subject", "")), reply_to))


async def activiteiten(request: web.Request) -> web.Response:
    return jresp(await _relay(request).activities(_match(request, "child", ID)))


async def activiteit(request: web.Request) -> web.Response:
    return jresp(await _relay(request).activity(request.match_info["id"], _match(request, "child", ID)))


async def activiteit_inschrijven(request: web.Request) -> web.Response:
    return jresp(await _relay(request).activity_signup(
        request.match_info["id"], request.match_info["element"], True, _match(request, "child", ID)))


async def activiteit_uitschrijven(request: web.Request) -> web.Response:
    return jresp(await _relay(request).activity_signup(
        request.match_info["id"], request.match_info["element"], False, _match(request, "child", ID)))


async def absences(request: web.Request) -> web.Response:
    return jresp(await _relay(request).absences(_date(request, "from"), _date(request, "to"),
                                                   _match(request, "child", ID)))


async def events(request: web.Request) -> web.Response:
    relay, device = _relay(request), request[DEVICE]
    since = _match(request, "since", ID)
    timeout = float(_number(request, "timeout", int(LONGPOLL), 0, int(LONGPOLL_MAX)))

    def check() -> None:
        if getattr(relay.store, "gone", False) or not relay.store.device_exists(device["id"]):
            raise unpaired()

    news = await relay.events.wait(int(since) if since else None, timeout, check)
    return web.Response(status=204) if news is None else jresp(news)


async def refresh(request: web.Request) -> web.Response:
    wanted = (await _body(request)).get("resources", list(HOT))
    if not isinstance(wanted, list) or any(r not in RESOURCES for r in wanted):
        raise bad_request("Kies uit: " + ", ".join(RESOURCES) + ".")
    return jresp(await _relay(request).refresh(request[DEVICE]["id"], list(dict.fromkeys(wanted))))


# -------------------------------------------------------------------- the operator
def _html(text: str, status: int = 200) -> web.Response:
    return web.Response(text=text, status=status, content_type="text/html", headers=pages.HEADERS)


def _back() -> web.Response:
    """After a form: a fresh GET of the page, so a reload never repeats the action."""
    return web.Response(status=303, headers={"Location": "/", "Cache-Control": "no-store"})


async def home(request: web.Request) -> web.Response:  # NOSONAR
    relay = request.app[RELAY]
    opened = request.app[OPERATOR].session(request.cookies.get(COOKIE))
    if opened is None:
        return _html(pages.unlock())
    return _html(pages.home(opened, relay.store.account(), relay.store.devices(), relay.config.demo))


async def unlock(request: web.Request) -> web.Response:
    operator = request.app[OPERATOR]
    try:
        operator.check_key(str((await _body(request)).get("key", "")), _source(request))
    except RelayError as e:
        return _html(pages.unlock(e.message), e.status)
    response = _back()
    response.set_cookie(COOKIE, operator.unlock(), max_age=SESSION_TTL, httponly=True, samesite="Strict",
                        secure=_secure(request))
    return response


def operator_action(action):
    """A form on the page (cookie + csrf, answered with a redirect back) or a curl call (X-Relay-Key, JSON)."""
    async def handler(request: web.Request) -> web.Response:
        operator, body = request.app[OPERATOR], await _body(request)
        key = request.headers.get("X-Relay-Key")
        if key is not None:
            operator.check_key(key, _source(request))
            return jresp((await action(request, body))[1])
        opened = operator.session(request.cookies.get(COOKIE))
        if opened is None:
            return _back()
        if str(body.get("csrf", "")) != opened["csrf"]:
            raise RelayError(403, "bad_csrf", "Dit formulier is verouderd. Open de pagina opnieuw.")
        try:
            shown, result = await action(request, body)
            opened.update({"login": None} if action is login_complete else {}, **{shown: result.get("text", result)})
        except RelayError as e:
            opened["error"] = e.message
        return _back()
    return handler


# An action answers (what the page shows it as, the JSON answer).
async def login_start(request: web.Request, body: dict) -> tuple[str, dict]:  # NOSONAR
    if AUTH not in request.app:
        raise RelayError(409, "demo", "In de demo hoef je niet in te loggen.")
    return "login", request.app[AUTH].start_login(str(body.get("school", "")), str(body.get("username", "")))


async def login_complete(request: web.Request, body: dict) -> tuple[str, dict]:
    if AUTH not in request.app:
        raise RelayError(409, "demo", "In de demo hoef je niet in te loggen.")
    await request.app[AUTH].complete_login(str(body.get("login_id", "")), str(body.get("redirect", "")))
    return "notice", {**request.app[RELAY].session(), "text": "Gelukt: de relay is ingelogd bij Magister."}


async def account_forget(request: web.Request, _: dict) -> tuple[str, dict]:  # NOSONAR
    relay = request.app[RELAY]
    if relay.config.demo:
        raise RelayError(409, "demo", "De demo heeft geen echt account.")
    relay.store.forget_account()
    relay.account_changed()
    return "notice", {"forgotten": True, "text": "Het account en de bewaarde gegevens zijn van deze relay gewist."}


async def pair_new(request: web.Request, _: dict) -> tuple[str, dict]:  # NOSONAR
    return "code", {"code": request.app[PAIRING].new_code(), "expires_in": CODE_TTL}


async def device_revoke(request: web.Request, body: dict) -> tuple[str, dict]:  # NOSONAR
    relay = request.app[RELAY]
    device_id = str(body.get("id", ""))
    if not re.fullmatch(r"\d{1,9}", device_id, re.ASCII) or not relay.store.remove_device(int(device_id)):
        raise RelayError(404, "not_found", "Deze telefoon was al ontkoppeld.")
    relay.events.wake()
    return "notice", {"revoked": True, "text": "De telefoon is ontkoppeld."}


async def demo_news(request: web.Request, _: dict) -> tuple[str, dict]:
    relay = request.app[RELAY]
    if not relay.config.demo:
        raise RelayError(409, "not_demo", "Dit kan alleen in de demo.")
    relay.upstream.school.make_news()
    await relay.look_for_news()
    return "notice", {"made": True, "text": "Er is een nieuw bericht, een nieuw cijfer en een roosterwijziging."}


async def lock(request: web.Request, _: dict) -> tuple[str, dict]:  # NOSONAR
    request.app[OPERATOR].lock(request.cookies.get(COOKIE))
    return "notice", {"locked": True, "text": ""}


def phone_routes(r: web.UrlDispatcher) -> None:
    r.add_get("/api/v1/health", health)
    r.add_post("/api/v1/unpair", unpair)
    r.add_get("/api/v1/session", session)
    r.add_get("/api/v1/schedule", schedule)
    r.add_get("/api/v1/grades", grades)
    r.add_get("/api/v1/messages", messages)
    r.add_post("/api/v1/messages", message_send)
    r.add_get("/api/v1/contacts", contacts)
    r.add_get(r"/api/v1/messages/{id:\d{1,18}}", message)
    r.add_post(r"/api/v1/messages/{id:\d{1,18}}/read", message_read)
    r.add_get(r"/api/v1/messages/{id:\d{1,18}}/attachments/{file:\d{1,18}}", attachment)
    r.add_get("/api/v1/assignments", assignments)
    r.add_get("/api/v1/studiewijzers", studiewijzers)
    r.add_get(r"/api/v1/studiewijzers/{id:\d{1,18}}", studiewijzer)
    r.add_get(r"/api/v1/studiewijzers/{id:\d{1,18}}/sections/{section:\d{1,18}}", studiewijzer_onderdeel)
    r.add_get(r"/api/v1/studiewijzers/{id:\d{1,18}}/sections/{section:\d{1,18}}/attachments/{file:\d{1,18}}",
              studiewijzer_bijlage)
    r.add_get("/api/v1/activities", activiteiten)
    r.add_get(r"/api/v1/activities/{id:\d{1,18}}", activiteit)
    r.add_post(r"/api/v1/activities/{id:\d{1,18}}/elements/{element:\d{1,18}}/subscribe", activiteit_inschrijven)
    r.add_post(r"/api/v1/activities/{id:\d{1,18}}/elements/{element:\d{1,18}}/unsubscribe", activiteit_uitschrijven)
    r.add_get("/api/v1/absences", absences)
    r.add_get("/api/v1/events", events)
    r.add_post("/api/v1/refresh", refresh)


# -------------------------------------------------------------------- a computer, on the public relay
def _own_page(request: web.Request) -> None:
    """A form another site sent here on somebody's behalf is refused."""
    site = request.headers.get("Sec-Fetch-Site")
    if site is None:                # an older browser; it does say where the form was
        own = urlsplit(request.headers.get("Origin", "")).netloc == request.host
    else:
        own = site == "same-origin"
    if not own:
        raise RelayError(403, "bad_csrf", "Dit formulier is verouderd. Open de pagina opnieuw.")


async def visit(request: web.Request) -> web.Response:  # NOSONAR
    opened = request.app[OPERATOR].session(request.cookies.get(COOKIE))
    entry = request.app[ACCOUNTS].borrow(opened["account"]) if opened else None
    if entry is None:
        return _html(pages.join(request.app[CONFIG].idle_days, opened.pop("done", "") if opened else ""))
    try:
        return _html(pages.connect(opened, entry.store.account(), entry.store.devices()[0]["name"]))
    finally:
        request.app[ACCOUNTS].leave(entry)


async def enter_code(request: web.Request) -> web.Response:
    _own_page(request)
    operator = request.app[OPERATOR]
    try:
        account = request.app[ACCOUNTS].claim(str((await _body(request)).get("code", "")), _source(request))
    except RelayError as e:
        return _html(pages.join(request.app[CONFIG].idle_days, error=e.message), e.status)
    token = operator.unlock()
    operator.session(token)["account"] = account
    response = _back()
    response.set_cookie(COOKIE, token, max_age=SESSION_TTL, httponly=True, samesite="Strict", secure=_secure(request))
    return response


def visitor_action(action):
    """A form on the page of somebody who typed their phone's code."""
    async def handler(request: web.Request) -> web.Response:
        _own_page(request)
        opened, body = request.app[OPERATOR].session(request.cookies.get(COOKIE)), await _body(request)
        entry = request.app[ACCOUNTS].borrow(opened["account"]) if opened else None
        if entry is None:
            return _back()
        try:
            if str(body.get("csrf", "")) != opened["csrf"]:
                raise RelayError(403, "bad_csrf", "Dit formulier is verouderd. Open de pagina opnieuw.")
            await action(entry, opened, body)
        except RelayError as e:
            opened["error"] = e.message
        finally:
            request.app[ACCOUNTS].leave(entry)
        return _back()
    return handler


async def visitor_start(entry: Entry, opened: dict, body: dict) -> None:  # NOSONAR
    opened["login"] = entry.auth.start_login(str(body.get("school", "")), str(body.get("username", "")))


async def visitor_complete(entry: Entry, opened: dict, body: dict) -> None:
    await entry.auth.complete_login(str(body.get("login_id", "")), str(body.get("redirect", "")))
    # Done here: the code was for this one login.
    opened.update(account="", login=None, done="Gelukt! Je telefoon laat nu je rooster en cijfers zien. Je kunt deze pagina sluiten.")


def make_open_app(accounts: Accounts) -> web.Application:
    """The public relay: the phone's API with an account per phone, and one page to sign in on a computer."""
    app = web.Application(middlewares=[middleware], client_max_size=64 * 1024)
    app[CONFIG], app[ACCOUNTS] = accounts.config, accounts
    app[OPERATOR] = Operator(secrets.token_urlsafe(32), max_sessions=500)
    r = app.router
    phone_routes(r)
    r.add_post("/api/v1/register", register)
    r.add_post("/api/v1/link", link)
    r.add_get("/", visit)
    r.add_post("/code", enter_code)
    r.add_post("/login/start", visitor_action(visitor_start))
    r.add_post("/login/complete", visitor_action(visitor_complete))

    async def lifespan(_: web.Application):
        keeper = asyncio.create_task(accounts.keep_house()) if accounts.background else None
        yield
        if keeper:
            keeper.cancel()
            await asyncio.gather(keeper, return_exceptions=True)
        await accounts.close()

    app.cleanup_ctx.append(lifespan)
    return app


# -------------------------------------------------------------------- the app
def make_app(relay: Relay, pairing: Pairing, operator: Operator, auth: Auth | None = None,
             background: bool = True) -> web.Application:
    app = web.Application(middlewares=[middleware], client_max_size=64 * 1024)
    app[CONFIG], app[RELAY], app[PAIRING], app[OPERATOR] = relay.config, relay, pairing, operator
    if auth is not None:
        app[AUTH] = auth
    r = app.router
    phone_routes(r)
    r.add_post("/api/v1/pair", pair)
    r.add_get("/", home)
    r.add_post("/unlock", unlock)
    r.add_post("/lock", operator_action(lock))
    r.add_post("/login/start", operator_action(login_start))
    r.add_post("/login/complete", operator_action(login_complete))
    r.add_post("/account/forget", operator_action(account_forget))
    r.add_post("/pair/new", operator_action(pair_new))
    r.add_post("/devices/revoke", operator_action(device_revoke))
    r.add_post("/demo/news", operator_action(demo_news))

    async def lifespan(_: web.Application):
        poller = asyncio.create_task(relay.poll()) if background and not relay.config.demo else None
        yield
        if poller:
            poller.cancel()
            await asyncio.gather(poller, return_exceptions=True)
        await relay.close()

    app.cleanup_ctx.append(lifespan)
    return app
