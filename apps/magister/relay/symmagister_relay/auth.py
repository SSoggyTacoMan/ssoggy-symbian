"""Signing in to Magister: OAuth2 Authorization Code + PKCE, with the user's own browser in the middle.

The relay makes the login address, the user opens it and signs in at Magister, and Magister sends the
browser to an `m6loapp://…#code=…` address it can't open. Chrome, Edge and Firefox name that address in
their Console. The user pastes that line here. The relay never sees a password.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import json
import logging
import re
import secrets
import string
import time
from urllib.parse import parse_qs, quote, unquote, urlencode, urlsplit

from .config import Config
from .errors import RelayError, needs_login, no_account, unavailable, upstream_changed
from .magister import TENANT, Http, decode, load_profile
from .store import Store, VaultError

log = logging.getLogger("symmagister.auth")

LOGIN_TTL = 15 * 60
MAX_LOGINS = 5              # logins started but not finished
EARLY = 60                  # refresh this many seconds before the token runs out
ALPHABET = string.ascii_letters + string.digits
CODE = re.compile(r"[A-Za-z0-9._~-]{16,512}")
# The address inside a line of a browser's Console, such as: Failed to launch 'm6loapp://…' because the scheme …
APP_ADDRESS = re.compile(r"m6loapp://[^'\"<>\u2018\u2019\u201c\u201d]*", re.I)


def _random(length: int, alphabet: str = ALPHABET) -> str:
    return "".join(secrets.choice(alphabet) for _ in range(length))


def challenge(verifier: str) -> str:
    return base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()


def login_error(message: str, code: str) -> RelayError:
    return RelayError(400, code, message)


def school_host(school: str) -> str:
    """"Mijnschool", "mijnschool.magister.net" or a pasted https:// address -> "mijnschool.magister.net"."""
    host = school.strip().lower()
    host = re.sub(r"^[a-z]+://", "", host).split("/", 1)[0]
    if host and "." not in host:
        host += ".magister.net"
    if not TENANT.fullmatch(host) or host == "accounts.magister.net":
        raise login_error("Dat is geen Magister-adres. Vul het deel vóór .magister.net in, bijvoorbeeld "
                          "“mijnschool” van mijnschool.magister.net.", "bad_school")
    return host


def authorize_url(config: Config, verifier: str, state: str, nonce: str, tenant: str = "", username: str = "") -> str:
    params = {
        "client_id": config.client_id,
        "redirect_uri": config.redirect_uri,
        "scope": config.scopes,
        "response_type": "code id_token",
        "state": state,
        "nonce": nonce,
        "code_challenge": challenge(verifier),
        "code_challenge_method": "S256",
    }
    if tenant:
        params |= {"acr_values": f"tenant:{tenant}", "prompt": "select_account"}
        if username:
            params["login_hint"] = username
    return f"{config.accounts_url}/connect/authorize?" + urlencode(params, quote_via=quote)


def parse_paste(pasted: str) -> tuple[str, str | None]:
    """(code, state or None) from whatever the user copied: a line of the browser's Console, the whole address,
    HTML-escaped or not, or the code."""
    found = APP_ADDRESS.search(pasted)
    pasted = found.group() if found else pasted
    pasted, cut, _ = pasted.partition("\u2026")      # a Console can shorten what it shows
    if cut:
        pasted = pasted.rpartition("&")[0]          # the last value isn't whole
    text = re.sub(r"&(?:amp;)+", "&", re.sub(r"\s+", "", pasted)).strip("\"'<>")
    if CODE.fullmatch(text):
        return text, None
    if "code=" not in text and "code%3D" in text:
        text = unquote(text)
    fields: dict[str, list[str]] = {}
    # A fragment normally, a query from some browsers; both when someone pastes an odd mix.
    for part in re.split(r"[#?]", text)[1:] or [text]:
        fields.update(parse_qs(part))
    if "error" in fields:
        raise login_error("Magister heeft het inloggen afgebroken. Begin opnieuw.", "login_refused")
    code = fields.get("code", [""])[0]
    if CODE.fullmatch(code):
        return code, fields.get("state", [None])[0]
    if text.lower().startswith("http"):
        raise login_error("Dit is het adres van de inlogpagina. Zoek na het inloggen in de Console (F12) de regel met "
                          "“m6loapp://” en kopieer die.", "bad_paste")
    if cut:
        raise login_error("Dit adres is afgekapt. Klik in de Console met rechts op de regel en kies Kopiëren.", "bad_paste")
    raise login_error("Hier staat geen inlogcode in. Kopieer uit de Console (F12) de hele regel met "
                      "“m6loapp://oauth2redirect/”.", "bad_paste")


class Auth:
    """The login in progress and the token of the signed-in account."""

    def __init__(self, config: Config, store: Store, http: Http, on_expired=lambda: None, clock=time.time,
                 on_signed_in=lambda: None):
        self.config = config
        self.store = store
        self.http = http
        self.on_expired = on_expired
        self.on_signed_in = on_signed_in
        self.clock = clock
        self._refreshing: asyncio.Task | None = None
        self._completing: dict[str, asyncio.Task] = {}
        self._completed = ""                    # the login that was finished last

    async def close(self) -> None:
        # A refresh may already have used up the old refresh token: let it save the new one.
        # The same goes for a login: its code works once.
        busy = {*self._completing.values(), *([self._refreshing] if self._refreshing else [])}
        if busy:
            await asyncio.wait(busy, timeout=15)

    # ---------------------------------------------------------------- signing in
    def start_login(self, school: str = "", username: str = "") -> dict:
        username = username.strip()[:200]
        tenant = school_host(school) if school.strip() else ""
        if username and not tenant:
            raise login_error("Vul bij een gebruikersnaam ook je school in.", "bad_school")
        self._tidy_logins()
        login_id, verifier, state = secrets.token_urlsafe(16), _random(50), _random(50)
        nonce = _random(32, "0123456789abcdef")
        pending = {"verifier": verifier, "state": state, "expires": int(self.clock()) + LOGIN_TTL}
        self.store.kv_set("login:" + login_id, self.store.vault.seal(json.dumps(pending)))
        return {"login_id": login_id, "expires_in": LOGIN_TTL,
                "url": authorize_url(self.config, verifier, state, nonce, tenant, username)}

    def _pending(self, login_id: str) -> dict | None:
        sealed = self.store.kv_get("login:" + login_id)
        try:
            pending = json.loads(self.store.vault.open(sealed)) if sealed else None
        except VaultError:
            pending = None
        return pending if pending and pending["expires"] > self.clock() else None

    def _tidy_logins(self) -> None:
        alive = []
        for key, _ in self.store.kv_items("login:"):
            pending = self._pending(key.partition(":")[2])
            if pending:
                alive.append((pending["expires"], key))
            else:
                self.store.kv_delete(key)
        for _, key in sorted(alive)[:max(0, len(alive) - MAX_LOGINS + 1)]:
            self.store.kv_delete(key)

    async def complete_login(self, login_id: str, pasted: str) -> None:
        """Finish a login. Clicking twice makes the browser drop its first request, but the code in the address works
        once: so the login is its own task, and the second click joins it."""
        if login_id and login_id == self._completed and (self.store.account() or {}).get("state") == "ok":
            return
        task = self._completing.get(login_id)
        if task is None:
            task = self._completing[login_id] = asyncio.get_running_loop().create_task(self._complete(login_id, pasted))
            task.add_done_callback(lambda t: (self._completing.pop(login_id, None), t.cancelled() or t.exception()))
        await asyncio.shield(task)

    async def _complete(self, login_id: str, pasted: str) -> None:
        pending = self._pending(login_id)
        if pending is None:
            raise login_error("Deze inlogpoging is verlopen. Begin opnieuw.", "login_expired")
        code, state = parse_paste(pasted[:20_000])
        if state is not None and not hmac.compare_digest(state.encode(), pending["state"].encode()):
            raise login_error("Dit adres hoort bij een andere inlogpoging. Begin opnieuw.", "bad_state")
        tokens = await self._token({"grant_type": "authorization_code", "code": code,
                                    "redirect_uri": self.config.redirect_uri, "code_verifier": pending["verifier"]})
        if tokens is None:
            raise login_error("Deze code is al gebruikt of verlopen. Open de inloglink nog een keer.", "code_used")
        if not tokens["refresh_token"]:
            log.warning("the token answer had no refresh token")
            raise upstream_changed()
        base = await self._discover(tokens["access_token"])
        profile = await load_profile(lambda path, params: self._fetch(base + path, tokens["access_token"], params))
        self.store.kv_delete("login:" + login_id)
        self.store.save_account(tenant=urlsplit(base).netloc, api_base=base, person_id=profile["person_id"],
                                person_name=profile["name"], children=profile["children"],
                                permissions=profile["permissions"], **tokens)
        self._completed = login_id
        log.info("signed in to Magister")
        self.on_signed_in()

    async def _discover(self, token: str) -> str:
        status, data = await self.http.send(
            "GET", f"{self.config.discovery_url}/.well-known/host-meta.json", token=token,
            params={"rel": "magister-api"})
        links = (decode(data) or {}).get("links") if status == 200 else None
        if not isinstance(links, list) or not links or not isinstance(links[0], dict):
            log.warning("host-meta answered %d without a link", status)
            raise unavailable() if status >= 500 else upstream_changed()
        return self.http.api_base(links[0].get("href"))

    async def _fetch(self, url: str, token: str, params: dict):
        status, data = await self.http.send("GET", url, token=token, params=params)
        if status != 200:
            log.warning("Magister answered %d while signing in", status)
            raise unavailable() if status >= 500 or status == 429 else upstream_changed()
        return decode(data)

    # ---------------------------------------------------------------- tokens
    async def _token(self, form: dict) -> dict | None:
        """Ask for tokens. None = invalid_grant: this code or refresh token is no good any more."""
        status, data = await self.http.send("POST", f"{self.config.accounts_url}/connect/token",
                                            data={**form, "client_id": self.config.client_id})
        if status >= 500 or status == 429:
            log.warning("the token service answered %d", status)
            raise unavailable()
        answer = decode(data)
        answer = answer if isinstance(answer, dict) else {}
        if status == 200 and answer.get("access_token"):
            try:
                lifetime = max(0, int(answer.get("expires_in", 3600)))
            except (TypeError, ValueError):
                lifetime = 3600
            return {"access_token": str(answer["access_token"]), "refresh_token": str(answer.get("refresh_token") or ""),
                    "expires_at": int(self.clock()) + lifetime}
        if answer.get("error") == "invalid_grant":
            return None
        log.warning("the token service answered %d", status)
        raise upstream_changed()

    def api_base(self) -> str:
        account = self.store.account()
        if account is None:
            raise no_account()
        return account["api_base"]

    def _stored(self) -> tuple[str, str, int]:
        account = self.store.account()
        if account is None:
            raise no_account()
        if account["state"] == "needs_login":
            raise needs_login()
        try:
            return self.store.tokens()
        except VaultError as e:
            log.error("%s; sign in again on the relay page", e)
            self._expire("vault")
            raise needs_login()

    def _expire(self, reason: str) -> None:
        self.store.set_state("needs_login", reason)
        self.on_expired()

    async def access_token(self) -> str:
        access, _, expires_at = self._stored()
        return access if self.clock() < expires_at - EARLY else await self.refresh(access)

    async def refresh(self, used: str) -> str:
        """A newer token than `used`. Callers share one refresh: a second one could void the first's result."""
        if self._refreshing is None:
            self._refreshing = asyncio.get_running_loop().create_task(self._refresh(used))
            self._refreshing.add_done_callback(self._refreshed)
        return await asyncio.shield(self._refreshing)

    def _refreshed(self, task: asyncio.Task) -> None:
        self._refreshing = None
        if not task.cancelled():
            task.exception()            # seen, even when every waiting phone has gone

    async def _refresh(self, used: str) -> str:
        access, refresh, _ = self._stored()
        if access != used:              # somebody else refreshed between that request and now
            return access
        tokens = await self._token({"grant_type": "refresh_token", "refresh_token": refresh})
        if self.store.account() is None or self._stored()[1] != refresh:
            raise unavailable()         # signed out, or signed in again, while Magister was answering
        if tokens is None:
            log.warning("Magister refused the refresh token; a new login is needed")
            self._expire("invalid_grant")
            raise needs_login()
        self.store.save_tokens(tokens["access_token"], tokens["refresh_token"] or refresh, tokens["expires_at"])
        return tokens["access_token"]
