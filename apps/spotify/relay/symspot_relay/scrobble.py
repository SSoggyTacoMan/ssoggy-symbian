"""ListenBrainz scrobbling, done by the relay (S8, BitChord plan C4).

The relay already knows what plays on any of the account's devices (state.py's
hub), so it counts listening time there and submits a listen once a song has
played for half its length or 4 minutes, whichever comes first: ListenBrainz's
own rule (https://listenbrainz.readthedocs.io/en/latest/users/api/core.html,
`POST /1/submit-listens`). Songs under 30 s and podcast episodes aren't sent.

The user token lives only in the account's `listenbrainz.json` (0600, see
store.py), next to the listens still waiting to go out. The phone never sees
it, and nothing here logs it: errors are logged by status code alone.

Limits, said plainly: listening the relay doesn't hear about isn't counted
(playing on another device while no phone is watching, see PlayerSync's
polling), and a song on repeat counts again only when it restarts from the top.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Callable
from typing import Any

from aiohttp import ClientError, ClientSession, ClientTimeout

from . import __version__
from .store import JsonStore

log = logging.getLogger(__name__)

Obj = dict[str, Any]

FOUR_MINUTES_MS = 240_000
SHORTEST_MS = 30_000
# Look at the hub at least this often, so listening time adds up while
# nothing changes.
TICK_S = 15.0
# A gap longer than this between two looks (the relay was asleep) counts as
# no listening at all, rather than as one long listen.
MAX_STEP_MS = 60_000
# Listens waiting for ListenBrainz (offline, or it said no) are kept up to here.
MAX_PENDING = 200
# ListenBrainz takes up to 1000 per request; smaller is gentler.
BATCH = 50
TOKEN_CHARS = set("0123456789abcdefABCDEF-")


def threshold_ms(duration_ms: int) -> int:
    return min(duration_ms // 2, FOUR_MINUTES_MS)


class ListenTracker:
    """Turns a stream of hub states into listens. Pure: time is passed in."""

    def __init__(self) -> None:
        self.track_id = ""
        self.started_s = 0
        self.heard_ms = 0
        self.last_ms: int | None = None
        self.last_pos = 0
        self.sent = False

    def _reset(self, track_id: str, now_ms: int, playing: bool) -> None:
        self.track_id = track_id
        self.started_s = now_ms // 1000
        self.heard_ms = 0
        self.last_ms = now_ms if playing else None
        self.sent = False

    def observe(self, state: Obj, now_ms: int) -> Obj | None:
        track = state.get("track") or {}
        tid = track.get("id") or ""
        playing = bool(state.get("playing")) and bool(tid)
        pos = int(state.get("pos_ms") or 0)
        if tid != self.track_id:
            self._reset(tid, now_ms, playing)
            self.last_pos = pos
            return None
        # Same song back at the top after a real stretch of it: a new play.
        if self.last_pos - pos > SHORTEST_MS and pos < 10_000:
            self._reset(tid, now_ms, playing)
        self.last_pos = pos
        if playing:
            if self.last_ms is not None:
                self.heard_ms += min(max(0, now_ms - self.last_ms), MAX_STEP_MS)
            self.last_ms = now_ms
        else:
            self.last_ms = None
        dur = int(track.get("ms") or 0)
        if (self.sent or track.get("kind", "track") != "track" or dur < SHORTEST_MS
                or self.heard_ms < threshold_ms(dur)):
            return None
        self.sent = True
        return listen(track, self.started_s)


def listen(track: Obj, listened_at: int) -> Obj:
    info: Obj = {
        "duration_ms": int(track.get("ms") or 0),
        "media_player": "Spotify",
        "submission_client": "Symspot relay",
        "submission_client_version": __version__,
        "music_service": "spotify.com",
    }
    if track.get("id"):
        info["spotify_id"] = f"https://open.spotify.com/track/{track['id']}"
    meta: Obj = {"artist_name": track.get("artists") or "", "track_name": track.get("name") or "",
                 "additional_info": info}
    if track.get("album"):
        meta["release_name"] = track["album"]
    return {"listened_at": int(listened_at), "track_metadata": meta}


class ListenBrainzError(Exception):
    """The token was refused, or ListenBrainz couldn't be reached."""


class Scrobbler:
    def __init__(self, store: JsonStore, hub, session: Callable[[], ClientSession | None], base: str,
                 clock: Callable[[], float] = time.time) -> None:
        self.store = store
        self.hub = hub
        self._session = session
        self.base = base.rstrip("/")
        self.clock = clock
        self.tracker = ListenTracker()
        self.error = ""
        self.sent = 0
        self._task: asyncio.Task | None = None
        data = store.load()
        self.pending: list[Obj] = [p for p in data.get("pending", []) if isinstance(p, dict)][-MAX_PENDING:]

    # --- settings ---------------------------------------------------------------
    @property
    def token(self) -> str:
        return str(self.store.load().get("token") or "")

    @property
    def user(self) -> str:
        return str(self.store.load().get("user") or "")

    def snapshot(self) -> Obj:
        """What the setup page shows: never the token."""
        return {"on": bool(self.token), "user": self.user, "pending": len(self.pending),
                "sent": self.sent, "error": self.error}

    async def set_token(self, token: str) -> str:
        """Checks the token with ListenBrainz and keeps it; returns the user name."""
        token = token.strip()
        if not token or len(token) > 100 or set(token) - TOKEN_CHARS:
            raise ListenBrainzError("That doesn't look like a ListenBrainz user token.")
        body = await self._request("GET", "/1/validate-token", token)
        if not body.get("valid"):
            raise ListenBrainzError("ListenBrainz doesn't know that token.")
        user = str(body.get("user_name") or "")
        self.store.update(token=token, user=user)
        self.error = ""
        return user

    def forget(self) -> None:
        self.store.update(token=None, user=None, pending=None)
        self.pending = []
        self.error = ""

    # --- sending ----------------------------------------------------------------
    async def _request(self, method: str, path: str, token: str, body: Obj | None = None) -> Obj:
        session = self._session()
        if session is None:
            raise ListenBrainzError("no HTTP session")
        try:
            async with session.request(
                method, self.base + path, json=body, allow_redirects=False,
                headers={"Authorization": f"Token {token}"}, timeout=ClientTimeout(total=15),
            ) as resp:
                if resp.status == 401:
                    raise ListenBrainzError("ListenBrainz refused the token (HTTP 401).")
                if resp.status != 200:
                    raise ListenBrainzError(f"ListenBrainz answered HTTP {resp.status}.")
                answer = await resp.json(content_type=None)
        except (ClientError, TimeoutError, ValueError) as exc:
            # The exception's text can carry the URL, never the header; still,
            # only its kind is kept.
            raise ListenBrainzError(f"ListenBrainz couldn't be reached ({type(exc).__name__}).") from None
        return answer if isinstance(answer, dict) else {}

    def _queue(self, item: Obj) -> None:
        self.pending.append(item)
        del self.pending[:-MAX_PENDING]
        self.store.update(pending=self.pending)

    async def flush(self) -> int:
        token = self.token
        if not token or not self.pending:
            return 0
        sent = 0
        while self.pending:
            batch = self.pending[:BATCH]
            body = {"listen_type": "single" if len(batch) == 1 else "import", "payload": batch}
            try:
                await self._request("POST", "/1/submit-listens", token, body)
            except ListenBrainzError as exc:
                self.error = str(exc)
                log.info("scrobble: %s (%d waiting)", exc, len(self.pending))
                break
            del self.pending[:len(batch)]
            sent += len(batch)
        if sent:
            self.sent += sent
            self.error = ""
            self.store.update(pending=self.pending)
        return sent

    def observe(self) -> Obj | None:
        """Feeds the hub's state to the tracker; queues a listen when one is due."""
        item = self.tracker.observe(self.hub.state, int(self.clock() * 1000))
        if item is not None and self.token:
            self._queue(item)
        return item

    async def _run(self) -> None:
        rev = 0
        while True:
            rev = await self.hub.wait_quietly(rev, TICK_S)
            if self.observe() is not None or (self.pending and not self.error):
                await self.flush()
            elif self.pending and int(self.clock()) % 300 < TICK_S:
                await self.flush()  # retry a failed send now and then

    def start(self) -> None:
        self._task = asyncio.create_task(self._run(), name="scrobble")

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None
