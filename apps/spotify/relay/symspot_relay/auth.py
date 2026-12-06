"""Signing in to Spotify's Web API with your own Client ID (Authorization Code + PKCE).

Same model as Spotifast: you register a developer app, paste its Client ID on
the setup page, and approve access once in a browser on the relay host. Only
the refresh token is kept, in ~/.config/symspot/token.json (mode 0600).
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import re
import secrets
import time
from urllib.parse import urlencode

from aiohttp import ClientError, ClientSession

from .config import Config
from .store import JsonStore

SCOPES = (
    "user-read-playback-state",
    "user-modify-playback-state",
    "user-read-currently-playing",
    "user-read-recently-played",
    "user-top-read",
    "user-library-read",
    "user-library-modify",
    "user-follow-read",
    "playlist-read-private",
    "playlist-read-collaborative",
    # Adding and removing songs, and making playlists, from the phone.
    "playlist-modify-public",
    "playlist-modify-private",
    # Lets the phone player (librespot) sign in with this same login.
    "streaming",
)

_CLIENT_ID = re.compile(r"^[0-9a-f]{32}$")
_PENDING_TTL = 600.0
_REFRESH_MARGIN = 60.0


class AuthError(Exception):
    """Sign-in failed or is needed. `code` is short and safe to show the phone."""

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code


def is_valid_client_id(value: str) -> bool:
    return bool(_CLIENT_ID.match(value))


def pkce_pair() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(64)[:96]
    digest = hashlib.sha256(verifier.encode()).digest()
    challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode()
    return verifier, challenge


class SpotifyAuth:
    def __init__(self, config: Config, session_getter) -> None:
        self.config = config
        self._session_getter = session_getter
        self.settings = JsonStore(config.config_dir / "settings.json")
        self.tokens = JsonStore(config.config_dir / "token.json")
        # state -> (PKCE verifier, expiry, redirect URI used)
        self._pending: dict[str, tuple[str, float, str]] = {}
        self._lock = asyncio.Lock()
        self._access: tuple[str, float] | None = None
        self.account_name: str | None = self.settings.load().get("account_name")

    @property
    def session(self) -> ClientSession:
        return self._session_getter()

    # --- Client ID -------------------------------------------------------
    @property
    def own_client_id(self) -> str | None:
        """The Spotify app this account registered itself, if any."""
        return self.settings.load().get("client_id")

    @property
    def shared_client_id(self) -> str | None:
        """The relay owner's app (SYMSPOT_CLIENT_ID), if it set a valid one."""
        value = self.config.shared_client_id
        return value if is_valid_client_id(value) else None

    @property
    def client_id(self) -> str | None:
        return self.own_client_id or self.shared_client_id

    @property
    def uses_shared_app(self) -> bool:
        return not self.own_client_id and self.shared_client_id is not None

    def set_client_id(self, value: str) -> None:
        value = value.strip().lower()
        if not is_valid_client_id(value):
            raise AuthError("bad_client_id", "a Client ID is 32 letters and digits")
        if value != self.client_id:
            # A new app invalidates the old tokens.
            self.sign_out()
        self.settings.update(client_id=value)

    def use_shared_app(self) -> None:
        """Forget this account's own app and use the relay owner's again."""
        if self.shared_client_id is None:
            raise AuthError("no_shared_app", "this relay has no shared Spotify app")
        if self.own_client_id and self.own_client_id != self.shared_client_id:
            self.sign_out()
        self.settings.update(client_id=None)

    # --- state -----------------------------------------------------------
    @property
    def signed_in(self) -> bool:
        return bool(self.tokens.load().get("refresh_token"))

    def sign_out(self) -> None:
        self._access = None
        self.account_name = None
        self.tokens.save({})
        self.settings.update(account_name=None)

    def set_account_name(self, name: str | None) -> None:
        self.account_name = name
        self.settings.update(account_name=name)

    # --- browser sign-in -----------------------------------------------------
    def has_scope(self, scope: str) -> bool:
        return scope in self.tokens.load().get("scope", "").split()

    def missing_scopes(self) -> list[str]:
        """Permissions Symspot asks for now that this sign-in didn't give
        (it predates them): signing in again adds them."""
        if not self.signed_in:
            return []
        granted = set(self.tokens.load().get("scope", "").split())
        return [s for s in SCOPES if s not in granted]

    def authorize_url(self, redirect_uri: str | None = None) -> str:
        redirect_uri = redirect_uri or self.config.redirect_uri
        client_id = self.client_id
        if not client_id:
            raise AuthError("no_client_id")
        now = time.monotonic()
        self._pending = {k: v for k, v in self._pending.items() if v[1] > now}
        verifier, challenge = pkce_pair()
        state = secrets.token_urlsafe(24)
        self._pending[state] = (verifier, now + _PENDING_TTL, redirect_uri)
        query = urlencode(
            {
                "client_id": client_id,
                "response_type": "code",
                "redirect_uri": redirect_uri,
                "code_challenge_method": "S256",
                "code_challenge": challenge,
                "state": state,
                "scope": " ".join(SCOPES),
            }
        )
        return f"{self.config.accounts_base}/authorize?{query}"

    async def finish(self, code: str, state: str) -> None:
        pending = self._pending.pop(state, None)
        if pending is None or pending[1] < time.monotonic():
            raise AuthError("bad_state", "the sign-in link expired; try again")
        await self._token_request(
            {
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": pending[2],
                "client_id": self.client_id or "",
                "code_verifier": pending[0],
            }
        )

    # --- tokens ----------------------------------------------------------
    async def access_token(self, force_refresh: bool = False) -> str:
        async with self._lock:
            if (
                not force_refresh
                and self._access
                and self._access[1] - _REFRESH_MARGIN > time.time()
            ):
                return self._access[0]
            stored = self.tokens.load()
            if (
                not force_refresh
                and stored.get("access_token")
                and stored.get("expires_at", 0) - _REFRESH_MARGIN > time.time()
            ):
                self._access = (stored["access_token"], stored["expires_at"])
                return stored["access_token"]
            refresh = stored.get("refresh_token")
            if not refresh or not self.client_id:
                raise AuthError("not_signed_in")
            await self._token_request(
                {
                    "grant_type": "refresh_token",
                    "refresh_token": refresh,
                    "client_id": self.client_id,
                }
            )
            assert self._access is not None
            return self._access[0]

    async def _token_request(self, form: dict[str, str]) -> None:
        url = f"{self.config.accounts_base}/api/token"
        try:
            async with self.session.post(url, data=form) as resp:
                body = await resp.json(content_type=None)
                status = resp.status
        except (ClientError, asyncio.TimeoutError, ValueError) as exc:
            raise AuthError("network", str(exc)) from None
        if status != 200 or not isinstance(body, dict) or "access_token" not in body:
            error = body.get("error", "") if isinstance(body, dict) else ""
            if error == "invalid_grant" and form["grant_type"] == "refresh_token":
                # Access was revoked at spotify.com/account/apps.
                self.sign_out()
                raise AuthError("not_signed_in", "Spotify revoked access; sign in again")
            raise AuthError("token_failed", f"HTTP {status} {error}".strip())
        expires_at = time.time() + float(body.get("expires_in", 3600))
        stored = self.tokens.load()
        self.tokens.save(
            {
                "access_token": body["access_token"],
                "expires_at": expires_at,
                # Spotify may or may not rotate the refresh token.
                "refresh_token": body.get("refresh_token") or stored.get("refresh_token"),
                "scope": body.get("scope", stored.get("scope", "")),
            }
        )
        self._access = (body["access_token"], expires_at)
