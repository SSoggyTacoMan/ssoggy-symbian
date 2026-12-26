"""Scrobbling to ListenBrainz and Last.fm (BitChord plan C4).

After BitChord (GPL-3.0, https://github.com/kushagrasinghx/BitChord):
`data/scrobbling/ScrobbleManager.kt` (when a song counts), `ListenBrainzManager.kt`
(the payload) and `ScrobbleOutbox.kt` (keep a listen until it is delivered).

The relay watches `StateHub`, which follows Spotify whatever device plays, so a song
counts when it is heard on the car stereo too. It counts once, after half of it or four
minutes, whichever is first, and only if it is longer than 30 s (both services' rule).
A listen is written to a file before it is sent, so an hour without internet loses nothing.

Keys and tokens live in the account's config folder (0600), typed on the setup page. The
phone only ever sees a user name.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import re
import time
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlencode

from aiohttp import ClientError, ClientSession, ClientTimeout

from . import __version__
from .lyrics import first_artist
from .state import StateHub
from .store import JsonStore

log = logging.getLogger(__name__)

TICK_S = 5.0
MIN_SONG_MS = 30_000
MAX_WAIT_MS = 4 * 60_000
# A tick that comes much later than this (a laptop that slept) says nothing about what was heard.
MAX_STEP_S = 30.0
KEEP_LISTENS = 1000
# Last.fm refuses anything older than two weeks.
KEEP_S = 14 * 24 * 3600
RETRY_S = (60, 300, 1800, 3600)
TIMEOUT = ClientTimeout(total=15)
SERVICES = ("listenbrainz", "lastfm")

Obj = dict[str, Any]


class Rejected(Exception):
    """The service doesn't accept this account's token any more: only a person can fix it."""


class Unwanted(Exception):
    """The service won't ever take this listen (a name it filters, a bad date)."""


class Unavailable(Exception):
    """No answer, or "not now": try again later."""


class ConnectError(Exception):
    """Connecting an account failed; the text is for the setup page."""


def threshold_ms(duration_ms: int) -> int | None:
    """How much of a song has to be heard, or None if it is too short to count."""
    return min(duration_ms // 2, MAX_WAIT_MS) if duration_ms > MIN_SONG_MS else None


# --- the two services ------------------------------------------------------------------
class ListenBrainz:
    name = "listenbrainz"

    def __init__(self, base: str, session: Callable[[], ClientSession | None], saved: Callable[[], Obj]) -> None:
        self.base = base.rstrip("/")
        self._session = session
        self._saved = saved

    async def _call(self, method: str, path: str, token: str, body: Obj | None = None) -> Obj:
        session = self._session()
        if session is None:
            raise Unavailable("no HTTP session")
        try:
            async with session.request(method, self.base + path, json=body, timeout=TIMEOUT, allow_redirects=False,
                                       headers={"Authorization": f"Token {token}"}) as resp:
                if resp.status == 401:
                    raise Rejected
                if resp.status == 400:
                    raise Unwanted
                if resp.status != 200:
                    raise Unavailable(f"HTTP {resp.status}")
                answer = await resp.json(content_type=None)
        except (ClientError, TimeoutError, ValueError) as exc:
            raise Unavailable(type(exc).__name__) from None
        return answer if isinstance(answer, dict) else {}

    async def check(self, token: str) -> str:
        """The token's user name."""
        answer = await self._call("GET", "/1/validate-token", token)
        if not answer.get("valid") or not answer.get("user_name"):
            raise Rejected
        return str(answer["user_name"])

    async def _submit(self, kind: str, listen: Obj) -> None:
        payload: Obj = {"track_metadata": {
            "artist_name": listen["artist"], "track_name": listen["track"],
            "additional_info": {"duration_ms": listen["ms"], "music_service": "spotify.com",
                                "media_player": "Symspot", "submission_client": "Symspot",
                                "submission_client_version": __version__},
        }}
        if listen["album"]:
            payload["track_metadata"]["release_name"] = listen["album"]
        if kind == "single":
            payload["listened_at"] = listen["at"]
        await self._call("POST", "/1/submit-listens", self._saved()["token"], {"listen_type": kind, "payload": [payload]})

    async def now_playing(self, listen: Obj) -> None:
        await self._submit("playing_now", listen)

    async def scrobble(self, listen: Obj) -> None:
        await self._submit("single", listen)


class LastFm:
    name = "lastfm"
    # https://www.last.fm/api/errorcodes
    ACCOUNT_ERRORS = frozenset({4, 9, 10, 14, 15, 17, 26})
    TEMPORARY_ERRORS = frozenset({2, 8, 11, 16, 29})

    def __init__(self, base: str, session: Callable[[], ClientSession | None], saved: Callable[[], Obj]) -> None:
        self.base = base
        self._session = session
        self._saved = saved

    async def call(self, method: str, app: Obj, **params: Any) -> Obj:
        """One signed call. Everything is POSTed: a query string would end up in logs."""
        session = self._session()
        if session is None:
            raise Unavailable("no HTTP session")
        form = {k: str(v) for k, v in params.items() if v not in (None, "")}
        form |= {"method": method, "api_key": app["key"]}
        signed = "".join(k + form[k] for k in sorted(form)) + app["secret"]
        # MD5 is what Last.fm's signature is, not a choice made here.
        form |= {"api_sig": hashlib.md5(signed.encode(), usedforsecurity=False).hexdigest(), "format": "json"}
        try:
            async with session.post(self.base, data=form, timeout=TIMEOUT, allow_redirects=False) as resp:
                status = resp.status
                answer = await resp.json(content_type=None)
        except (ClientError, TimeoutError, ValueError) as exc:
            raise Unavailable(type(exc).__name__) from None
        code = answer.get("error") if isinstance(answer, dict) else None
        if code in self.ACCOUNT_ERRORS:
            raise Rejected
        if code in self.TEMPORARY_ERRORS or status >= 500 or status == 429:
            raise Unavailable(f"error {code}")
        if code is not None:
            raise Unwanted
        if status != 200 or not isinstance(answer, dict):
            raise Unavailable(f"HTTP {status}")
        return answer

    async def _track(self, method: str, listen: Obj, **more: Any) -> None:
        saved = self._saved()
        await self.call(method, saved, sk=saved["session"], artist=listen["artist"], track=listen["track"],
                        album=listen["album"], duration=listen["ms"] // 1000, **more)

    async def now_playing(self, listen: Obj) -> None:
        await self._track("track.updateNowPlaying", listen)

    async def scrobble(self, listen: Obj) -> None:
        await self._track("track.scrobble", listen, timestamp=listen["at"])


# --- when a song counts -------------------------------------------------------------------
@dataclass
class _Play:
    uri: str
    listen: Obj
    pos_ms: int
    heard_s: float = 0.0
    announced: bool = False
    counted: bool = False


class Scrobbler:
    def __init__(self, hub: StateHub, store: JsonStore, queue: JsonStore, config: Any,
                 session: Callable[[], ClientSession | None], clock: Callable[[], float] = time.time) -> None:
        self.hub = hub
        self.store = store
        self.queue = queue
        self.config = config
        self.clock = clock
        self.services: dict[str, ListenBrainz | LastFm] = {
            "listenbrainz": ListenBrainz(config.listenbrainz_base, session, lambda: self._account("listenbrainz")),
            "lastfm": LastFm(config.lastfm_base, session, lambda: self._account("lastfm")),
        }
        self._play: _Play | None = None
        self._last: tuple[float, bool] = (0.0, False)
        # Per service: failed rounds in a row, and when to try again.
        self._waits: dict[str, tuple[int, float]] = {}
        # Per service, counts account changes: a late answer about an old account is ignored.
        self._changes = dict.fromkeys(SERVICES, 0)
        self._delivering = asyncio.Lock()
        self._tasks: set[asyncio.Task] = set()
        self._loop_task: asyncio.Task | None = None

    # --- accounts --------------------------------------------------------------------
    def _account(self, name: str) -> Obj:
        saved = self.store.load().get(name)
        return saved if isinstance(saved, dict) else {}

    def connected(self) -> list[str]:
        saved = self.store.load()
        return [n for n in SERVICES if (saved.get(n) or {}).get("user") and not saved[n].get("rejected")]

    def _listens(self) -> list[Obj]:
        listens = self.queue.load().get("listens")
        oldest = self.clock() - KEEP_S
        return [x for x in listens if isinstance(x, dict) and x.get("at", 0) > oldest] if isinstance(listens, list) else []

    def status(self) -> list[Obj]:
        """For the setup page and the phone: no keys or tokens."""
        waiting = [x.get("to") for x in self._listens()]
        rows = []
        for name in SERVICES:
            a = self._account(name)
            rows.append({"name": name, "user": a.get("user", ""), "rejected": bool(a.get("rejected")),
                         "approving": bool(a.get("pending")), "waiting": waiting.count(name)})
        return rows

    async def connect_listenbrainz(self, token: str) -> None:
        if not re.fullmatch(r"[0-9A-Za-z-]{20,64}", token):
            raise ConnectError("That doesn't look like a ListenBrainz user token.")
        before = self._changes["listenbrainz"]
        try:
            user = await self.services["listenbrainz"].check(token)
        except (Rejected, Unwanted):
            raise ConnectError("ListenBrainz doesn't know that token.") from None
        except Unavailable:
            raise ConnectError("ListenBrainz didn't answer. Try again in a minute.") from None
        self._change("listenbrainz", before, {"token": token, "user": user})

    async def begin_lastfm(self, key: str, secret: str) -> str:
        """Step one: Last.fm's page where the person allows this app. Returns its address."""
        if not re.fullmatch(r"[0-9a-f]{32}", key) or not re.fullmatch(r"[0-9a-f]{32}", secret):
            raise ConnectError("The API key and shared secret are 32 characters each (0-9, a-f).")
        app = {"key": key, "secret": secret}
        before = self._changes["lastfm"]
        try:
            pending = (await self.services["lastfm"].call("auth.getToken", app)).get("token")
        except (Rejected, Unwanted):
            raise ConnectError("Last.fm doesn't accept that API key and secret.") from None
        except Unavailable:
            raise ConnectError("Last.fm didn't answer. Try again in a minute.") from None
        if not isinstance(pending, str) or not pending:
            raise ConnectError("Last.fm didn't answer. Try again in a minute.")
        self._change("lastfm", before, {**self._account("lastfm"), **app, "pending": pending})
        return self.config.lastfm_auth_url + "?" + urlencode({"api_key": key, "token": pending})

    async def finish_lastfm(self) -> None:
        """Step two, once they pressed "Yes, allow access" there."""
        a = self._account("lastfm")
        if not a.get("pending"):
            raise ConnectError("Start with the API key and secret.")
        before = self._changes["lastfm"]
        try:
            answer = (await self.services["lastfm"].call("auth.getSession", a, token=a["pending"])).get("session")
        except (Rejected, Unwanted):
            raise ConnectError("Last.fm says you haven't allowed it yet. Do that in the other tab first.") from None
        except Unavailable:
            raise ConnectError("Last.fm didn't answer. Try again in a minute.") from None
        if not isinstance(answer, dict) or not answer.get("key") or not answer.get("name"):
            raise ConnectError("Last.fm didn't answer. Try again in a minute.")
        self._change("lastfm", before,
                     {"key": a["key"], "secret": a["secret"], "session": answer["key"], "user": answer["name"]})

    def _change(self, name: str, before: int, account: Obj) -> None:
        """Store what an answer said about an account, unless the account changed while it was on its way."""
        if self._changes[name] != before:
            raise ConnectError("The account was changed while that was being checked. Try again.")
        self._changes[name] += 1
        self.store.update(**{name: account})
        self._waits.pop(name, None)

    def disconnect(self, name: str) -> None:
        self._changes[name] += 1
        self.store.update(**{name: None})
        self._save([x for x in self._listens() if x.get("to") != name])

    # --- watching ---------------------------------------------------------------------
    def start(self) -> None:
        self._loop_task = asyncio.create_task(self._run(), name="scrobbler")

    async def stop(self) -> None:
        tasks = [t for t in (self._loop_task, *self._tasks) if t]
        self._loop_task = None
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    async def _run(self) -> None:
        while True:
            try:
                self.step()
                # On its own: a slow service or a long queue must not stop the watching.
                if not self._delivering.locked():
                    self._spawn(self.deliver())
            except Exception:  # never let the loop die
                log.warning("scrobbling failed", exc_info=True)
            await asyncio.sleep(TICK_S)

    def step(self) -> None:
        """One look at what is playing."""
        now = self.clock()
        before, was_playing = self._last
        s = self.hub.state
        track, playing = s.get("track"), bool(s.get("playing"))
        self._last = (now, playing)
        if not self.connected() or not isinstance(track, dict) or track.get("kind") != "track" or not track.get("name"):
            self._play = None
            return
        pos, play = self.hub.extrapolated_pos(), self._play
        # The same song again (repeat) starts over well before where it had got to.
        again = play is not None and play.counted and pos < play.pos_ms // 2
        if play is None or play.uri != track["uri"] or again:
            play = self._play = _Play(track["uri"], {
                "artist": first_artist(track), "track": track["name"], "album": track.get("album") or "",
                "ms": int(track.get("ms") or 0), "at": int(now - pos / 1000)}, pos)
        elif was_playing and now - before <= MAX_STEP_S:
            play.heard_s += max(0.0, now - before)
        play.pos_ms = pos
        if playing and not play.announced:
            play.announced = True
            self._spawn(self._announce(play.listen))
        enough = threshold_ms(play.listen["ms"])
        if not play.counted and enough is not None and play.heard_s * 1000 >= enough and play.listen["artist"]:
            self._save([*self._listens(), *({**play.listen, "to": name} for name in self.connected())])
            play.counted = True   # only once it is written: a full disk is tried again

    def _spawn(self, job: Any) -> None:
        task = asyncio.ensure_future(job)
        self._tasks.add(task)
        task.add_done_callback(self._finished)

    def _finished(self, task: asyncio.Task) -> None:
        self._tasks.discard(task)
        if not task.cancelled() and task.exception():
            log.warning("scrobbling failed", exc_info=task.exception())

    async def _announce(self, listen: Obj) -> None:
        for name in self.connected():
            before = self._changes[name]
            # Only decoration on a profile page: worth one try.
            with suppress(Unwanted, Unavailable):
                try:
                    await self.services[name].now_playing(listen)
                except Rejected:
                    self._reject(name, before)

    # --- delivering --------------------------------------------------------------------
    def _save(self, listens: list[Obj]) -> None:
        self.queue.save({"listens": listens[-KEEP_LISTENS:]})

    def _reject(self, name: str, before: int) -> None:
        if self._changes[name] != before:
            return   # the refusal was about an account that has since been replaced
        log.warning("scrobbling: %s doesn't accept the account any more", name)
        self.store.update(**{name: {**self._account(name), "rejected": True}})

    async def deliver(self) -> None:
        """Send what is waiting, oldest first; what can't be sent now stays."""
        async with self._delivering:
            for listen in self._listens():
                name = listen.get("to")
                tries, not_before = self._waits.get(name, (0, 0.0))
                # Looked up again: it may have been removed while an earlier one was on its way.
                if name not in self.connected() or self.clock() < not_before or listen not in self._listens():
                    continue
                before = self._changes[name]
                try:
                    await self.services[name].scrobble(listen)
                except Rejected:
                    self._reject(name, before)
                    continue
                except Unavailable as exc:
                    log.info("scrobbling: %s is unavailable (%s)", name, exc)
                    self._waits[name] = (tries + 1, self.clock() + RETRY_S[min(tries, len(RETRY_S) - 1)])
                    continue
                except Unwanted:
                    log.info("scrobbling: %s refused a listen", name)
                # Reloaded: a song may have been added while this one was on its way.
                self._save([x for x in self._listens() if x != listen])
                self._waits.pop(name, None)
