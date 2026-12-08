"""Which Slack account the relay is signed in as, and how it gets signed in.

Symbslack signs in the way Slack's own web client does (an `xoxc-` token plus the `d`
cookie), like slacklet. Slack's terms do not allow third-party clients to use that
session; the account owner chose to accept the risk (README, "Terms of Service").

The session is the whole account. It lives only here, in a 0600 JSON file on the relay
(RELAY_TOKEN_FILE), never on the phone, never in git, never in a log line.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
from pathlib import Path
from typing import Callable

from .core import BackendError, Relay
from .slack_auth import SignIn
from .slack_http import Session, SlackError, SlackHttp

log = logging.getLogger("slackrelay.account")

SESSION_KEYS = ("token", "d", "team_id", "user_id", "domain")


def read_session(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return {}
    if not isinstance(data, dict) or not data.get("token") or not data.get("d"):
        return {}
    return {k: str(data.get(k) or "") for k in SESSION_KEYS}


def write_session(path: Path, creds: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    # Created 0600 from the start: never a moment where the session is world-readable.
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump({k: str(creds.get(k) or "") for k in SESSION_KEYS}, f)
        f.write("\n")
    os.replace(tmp, path)


def forget_session(path: Path) -> None:
    try:
        path.unlink()
    except FileNotFoundError:
        pass


class LoggedOut:
    """Backend stand-in while nobody is signed in: an empty Slack."""

    ready = False

    async def start(self, relay) -> None: ...
    async def stop(self) -> None: ...
    def session_headers(self) -> dict: return {}
    def me(self) -> dict: return {"id": None, "name": "(signed out)", "avatar": None, "status": "away"}
    def team(self) -> dict: return {"id": "", "name": "", "domain": "", "icon": None}
    def guilds(self) -> list[dict]: return []
    def channels(self, guild_id: str) -> list[dict]: return []  # NOSONAR
    # why: interface stub, backends use the parameter
    def channel_info(self, channel_id: str): return None  # NOSONAR
    def sections(self) -> list[dict]: return []
    def dnd_state(self) -> dict: return {"active": False, "until": "", "snoozed": False}
    def top_emoji(self) -> list[str]: return []
    # why: interface stub, backends use the parameters
    def following(self, channel_id: str, thread_ts: str) -> bool: return False  # NOSONAR
    # why: interface stub, backends use the parameters
    def emoji_url(self, name: str): return None  # NOSONAR

    async def _no(self, *a, **k):
        raise BackendError(409, "signed_out", "The relay isn't signed in to Slack")

    history = replies = send = edit = delete = react = ack = send_photo = set_presence = _no
    threads = thread_mark = thread_follow = activity = activity_views = activity_mark = _no
    search = emoji_list = set_dnd = lookup = pins = close_dm = set_muted = _no

    async def typing(self, *a, **k): ...


BackendFactory = Callable[[dict], object]   # creds -> backend


class Account:
    def __init__(self, relay: Relay, session_file: Path, make_backend: BackendFactory, api_base: str):
        self.relay = relay
        self.session_file = session_file
        self.make_backend = make_backend
        self.api_base = api_base
        self.login = SignIn(api_base, self.sign_in)
        self.last_error = ""

    @property
    def signed_in(self) -> bool:
        return not isinstance(self.relay.backend, LoggedOut)

    async def start(self) -> None:
        creds = read_session(self.session_file)
        if creds:
            await self._switch(creds)
        else:
            log.info("not signed in: sign in from the phone, or run `slackrelay --set-token`")

    async def sign_in(self, creds: dict) -> None:
        write_session(self.session_file, creds)
        self.last_error = ""
        await self._switch(creds)

    async def sign_out(self, revoke: bool = True) -> None:
        creds = read_session(self.session_file)
        forget_session(self.session_file)
        await self._swap(LoggedOut())
        self.relay.store.reset()          # the next account must not see this one's cache
        self.login.reset()
        if revoke and creds:
            # auth.signout(token, reason): ends the session at Slack too (best effort).
            http = SlackHttp(self.api_base, Session(creds["token"], creds["d"]))
            try:
                await http.call("auth.signout", {"token": creds["token"], "reason": "symbslack_sign_out"})
            except SlackError as e:
                log.info("Slack sign-out call failed (%s); the local session is gone anyway", e.error)
            finally:
                await http.close()
        log.info("signed out; session file removed")

    def bridge_failed(self, reason: str, backend=None) -> None:
        """Slack refused the session (invalid_auth, token_revoked, ...): it is dead, so it is
        deleted. A late failure from a backend that is no longer current is ignored."""
        asyncio.get_running_loop().create_task(self._fail(reason, backend))

    async def _fail(self, reason: str, backend) -> None:
        if backend is not None and backend is not self.relay.backend:
            log.info("ignoring a failure from a replaced Slack session (%s)", reason)
            return
        log.warning("Slack session ended (%s); signing out and deleting the session file", reason)
        self.last_error = reason
        await self.sign_out(revoke=False)

    def status(self) -> dict:
        me = self.relay.backend.me()
        team = self.relay.backend.team()
        return {
            "signed_in": self.signed_in,
            "ready": bool(self.relay.backend.ready),
            "user": me.get("name") if self.signed_in else None,
            "team": team.get("name") if self.signed_in else None,
            "ended": self.last_error,
            "login": self.login.state.public(),
        }

    async def _switch(self, creds: dict) -> None:
        backend = self.make_backend(creds)
        if hasattr(backend, "on_fatal"):
            backend.on_fatal = lambda reason, b=backend: self.bridge_failed(reason, b)
        await self._swap(backend)

    async def _swap(self, backend) -> None:
        old = self.relay.backend
        self.relay.backend = backend
        self.relay.reset_session()
        try:
            await old.stop()
        except Exception:
            log.exception("stopping the previous backend failed")
        await backend.start(self.relay)
        self.relay.set_ready(bool(backend.ready))
        self.relay.tree_changed()  # phones re-bootstrap and learn the new state
