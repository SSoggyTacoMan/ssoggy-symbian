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
from urllib.parse import urlparse

from .core import BackendError, Relay
from .slack_auth import AuthFailed, SignIn, workspace_refused
from .slack_http import AUTH_ERRORS, Session, SlackError, SlackHttp

log = logging.getLogger("slackrelay.account")
RECHECK_PAUSES = (2, 5, 15, 30, 60)   # seconds between tries at asking Slack about a saved session

SESSION_KEYS = ("token", "d", "team_id", "user_id", "domain")


def session_fields(data: dict) -> dict:
    """What a saved session keeps. enterprise_id only when there is one."""
    kept = {k: str(data.get(k) or "") for k in SESSION_KEYS}
    if data.get("enterprise_id"):
        kept["enterprise_id"] = str(data["enterprise_id"])
    return kept


def workspace_ok(allowed: list[str], creds: dict) -> bool:
    names = {str(creds.get(k) or "").lower() for k in ("domain", "team_id", "enterprise_id")}
    return not allowed or not names.isdisjoint(allowed)


def read_session(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return {}
    if not isinstance(data, dict) or not data.get("token") or not data.get("d"):
        return {}
    return session_fields(data)


def write_session(path: Path, creds: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    # Created 0600 from the start: never a moment where the session is world-readable.
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(session_fields(creds), f)
        f.write("\n")
    os.replace(tmp, path)


def forget_session(path: Path) -> None:
    try:
        path.unlink()
    except FileNotFoundError:
        pass


class PlainSession:
    """The single-user store: an owner-only JSON file. users.py has the encrypted one."""

    def __init__(self, path: Path):
        self.path = path

    def read(self) -> dict:
        return read_session(self.path)

    def write(self, creds: dict) -> None:
        write_session(self.path, creds)

    def forget(self) -> None:
        forget_session(self.path)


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
    def __init__(self, relay: Relay, session, make_backend: BackendFactory, api_base: str):
        """`session`: where the Slack session is kept, a path or anything with read/write/forget."""
        self.relay = relay
        self.session = PlainSession(session) if isinstance(session, (str, Path)) else session
        self.make_backend = make_backend
        self.api_base = api_base
        self.login = SignIn(api_base, self.sign_in, relay.config.workspaces, shared=not relay.config.relay_key,
                            vet=self.vet)
        self.last_error = ""
        self._sign_outs = 0   # a sign-in that was already running when one happened is void
        self.before_save: Callable[[], None] = lambda: None
        self.after_sign_out: Callable[[], None] = lambda: None

    @property
    def signed_in(self) -> bool:
        return not isinstance(self.relay.backend, LoggedOut)

    async def start(self) -> None:
        creds = self.session.read()
        if creds and not workspace_ok(self.relay.config.workspaces, creds):
            # SLACK_WORKSPACES got narrower since this session was saved, or the file lacks the
            # detail it now names (an enterprise id): Slack has the last word.
            creds = await self._recheck_saved(creds)
            if not creds:
                return
        if creds:
            await self._switch(creds)
        else:
            log.info("not signed in: sign in from the phone, or run `slackrelay --set-token`")

    async def _recheck_saved(self, creds: dict) -> dict | None:
        """The saved session's workspace, asked of Slack. A refusal ends it; a network error or a rate
        limit is retried with a pause, and the saved session is kept either way."""
        for pause in RECHECK_PAUSES:
            try:
                return await self._check_workspace(creds)
            except AuthFailed as e:
                if e.code == "workspace_not_allowed" or e.code in AUTH_ERRORS:
                    log.warning("a saved session can't be used here any more (%s); not using it", e.code)
                    return None
                log.info("couldn't check the saved session with Slack (%s); trying again in %ds", e.code, pause)
            await asyncio.sleep(pause)
        log.warning("Slack could not be reached to check the saved session; sign in again or restart the relay")
        return None

    async def _check_workspace(self, creds: dict) -> dict:
        """Ask Slack whose session this is: what was typed at sign-in proves nothing."""
        allowed = self.relay.config.workspaces
        if not allowed:
            return creds
        http = SlackHttp(self.api_base, Session(creds["token"], creds["d"]))
        try:
            data = await http.call("auth.test", {})
        except SlackError as e:
            raise AuthFailed(e.error)
        finally:
            await http.close()
        domain = urlparse(data.get("url") or "").netloc.split(".")[0]
        checked = {**creds, "domain": domain, "team_id": data.get("team_id") or "",
                   "enterprise_id": data.get("enterprise_id") or ""}
        if not workspace_ok(allowed, checked):
            raise workspace_refused(allowed)
        return checked

    async def vet(self, creds: dict) -> dict:
        """Whether this session may be used here: its workspace, and room for one more."""
        creds = await self._check_workspace(creds)
        self.before_save()
        return creds

    def _signed_out_since(self, count: int) -> bool:
        """True when a sign-out happened after `count` was read (it changes while vet() awaits)."""
        return count != self._sign_outs

    async def sign_in(self, creds: dict) -> None:
        sign_outs = self._sign_outs
        creds = await self.vet(creds)
        if self._signed_out_since(sign_outs):
            raise AuthFailed("cancelled", "Signed out while signing in. Start again.")
        self.session.write(creds)
        self.last_error = ""
        await self._switch(creds)

    async def sign_out(self, revoke: bool = True) -> None:
        self._sign_outs += 1
        self.login.reset()               # drops a session still waiting for its number
        creds = self.session.read()
        self.session.forget()
        await self._swap(LoggedOut())
        self.relay.store.reset()          # the next account must not see this one's cache
        self.login.reset()
        self.after_sign_out()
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
        self.relay._spawn(self._fail(reason, backend))   # held: a bare create_task can be GC'd mid-run

    async def _fail(self, reason: str, backend) -> None:
        if backend is not None and backend is not self.relay.backend:
            log.info("ignoring a failure from a replaced Slack session (%s)", reason)
            return
        log.warning("Slack session ended (%s); signing out and deleting the session file", reason)
        self.last_error = reason
        await self.sign_out(revoke=False)

    def _login_state(self) -> dict:
        state = self.login.state.public()
        if state["handoff"] and self.relay.config.public_url:
            state["page_url"] = self.relay.config.public_url + "/auth/" + state["handoff"]
        return state

    def status(self) -> dict:
        me = self.relay.backend.me()
        team = self.relay.backend.team()
        return {
            "signed_in": self.signed_in,
            "ready": bool(self.relay.backend.ready),
            "user": me.get("name") if self.signed_in else None,
            "team": team.get("name") if self.signed_in else None,
            "ended": self.last_error,
            "login": self._login_state(),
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
