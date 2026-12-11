"""The one shared picture of "what's playing", and how it reaches the phone.

`StateHub` holds a dict with a revision number. The phone long-polls
`GET /v1/state?since=<rev>`: the request is held until the revision moves
past `since` or 25 s pass. `PlayerSync` keeps the dict current by polling
Spotify's `GET /me/player`, faster while a phone is watching and something
is playing, and immediately after a command or a librespot event.
"""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any

from . import shapes
from .webapi import ApiError, WebApi, backoff_seconds, phone_error

log = logging.getLogger(__name__)

# A position report within this many ms of where the clock says we should be
# is not news, so it doesn't wake the phone.
POSITION_SLACK_MS = 1500
WATCHER_WINDOW = 90.0


def now_ms() -> int:
    return int(time.time() * 1000)


class StateHub:
    def __init__(self) -> None:
        self.rev = 1
        self.state: dict[str, Any] = {
            "playing": False,
            "track": None,
            "pos_ms": 0,
            "at_ms": now_ms(),
            "device": None,
            "shuffle": False,
            "repeat": "off",
            "context_uri": "",
            "epoch": 0,
            "phone": {"status": "off", "detail": ""},
            "signed_in": False,
            "error": "",
            # The sleep timer, if one runs: see sleep.SleepTimer.snapshot().
            "sleep": None,
        }
        self._cond = asyncio.Condition()
        self.last_watch = 0.0

    def snapshot(self) -> dict[str, Any]:
        return {"rev": self.rev, "server_ms": now_ms(), **self.state}

    def extrapolated_pos(self) -> int:
        s = self.state
        if not s["playing"]:
            return int(s["pos_ms"])
        return int(s["pos_ms"] + max(0, now_ms() - s["at_ms"]))

    async def update(self, **fields: Any) -> bool:
        changed = {k: v for k, v in fields.items() if self.state.get(k) != v}
        if not changed:
            return False
        self.state.update(changed)
        self.rev += 1
        async with self._cond:
            self._cond.notify_all()
        return True

    async def wait(self, since: int, timeout: float) -> dict[str, Any]:
        self.last_watch = time.monotonic()
        if self.rev > since or since > self.rev:
            # since > rev: the relay restarted; answer at once so the phone resyncs.
            return self.snapshot()
        try:
            async with self._cond:
                await asyncio.wait_for(self._cond.wait_for(lambda: self.rev > since), timeout)
        except TimeoutError:
            pass
        self.last_watch = time.monotonic()
        return self.snapshot()

    async def wait_quietly(self, since: int, timeout: float) -> int:
        """Like wait(), for the relay's own listeners (the scrobbler): doesn't
        count as a phone watching, so it never speeds up PlayerSync's polling."""
        if self.rev == since:
            try:
                async with self._cond:
                    await asyncio.wait_for(self._cond.wait_for(lambda: self.rev != since), timeout)
            except TimeoutError:
                pass
        return self.rev

    @property
    def watched(self) -> bool:
        return time.monotonic() - self.last_watch < WATCHER_WINDOW


class PlayerSync:
    def __init__(self, hub: StateHub, api: WebApi, n8_name: str) -> None:
        self.hub = hub
        self.api = api
        self.n8_name = n8_name
        self._nudge = asyncio.Event()
        self._task: asyncio.Task | None = None
        # After a 429 the poller waits this long (monotonic time) before the
        # next timed poll: Spotify's Retry-After, or longer when the quota is
        # used up (S5). A command's nudge still polls at once.
        self.backoff_until = 0.0

    def start(self) -> None:
        self._task = asyncio.create_task(self._run(), name="player-sync")

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass

    def nudge(self) -> None:
        """Poll now (after a command or a librespot event)."""
        self._nudge.set()

    def interval(self) -> float:
        wait = self.backoff_until - time.monotonic()
        if not self.hub.state["signed_in"]:
            base = 10.0
        elif not self.hub.watched:
            base = 20.0
        elif self.hub.state["playing"] and not (self.hub.state.get("device") or {}).get("is_phone"):
            base = 2.0
        else:
            # Paused, or playing on the phone: librespot's events already
            # report play, pause, seek and song changes, so a slower poll
            # spends less of the account's Web API quota.
            base = 5.0
        return max(base, wait)

    async def _run(self) -> None:
        while True:
            try:
                await self.poll()
            except asyncio.CancelledError:
                raise
            except Exception:  # never let the poller die
                log.exception("player poll failed")
            try:
                await asyncio.wait_for(self._nudge.wait(), self.interval())
                # Spotify needs a moment before /me/player reflects a command.
                await asyncio.sleep(0.35)
            except TimeoutError:
                pass
            self._nudge.clear()

    async def poll(self) -> None:
        if not self.api.auth.signed_in:
            await self.hub.update(signed_in=False)
            return
        try:
            body = await self.api.player()
        except ApiError as exc:
            if exc.status == 401:
                await self.hub.update(signed_in=False, error=phone_error(exc)[0])
            elif exc.status == 429:
                self.backoff_until = time.monotonic() + backoff_seconds(exc)
                await self.hub.update(error=phone_error(exc)[0])
            return
        self.backoff_until = 0.0
        await self.apply(body)

    async def apply(self, body: dict[str, Any] | None) -> None:
        """Fold a /me/player response into the hub."""
        hub = self.hub
        if not body:
            await hub.update(signed_in=True, error="", playing=False, device=None)
            return
        track = shapes.playable(body.get("item"))
        device = shapes.device(body.get("device"), self.n8_name)
        playing = bool(body.get("is_playing"))
        pos = int(body.get("progress_ms") or 0)
        fields: dict[str, Any] = {
            "signed_in": True,
            "error": "",
            "playing": playing,
            "track": track,
            "device": device,
            "shuffle": bool(body.get("shuffle_state")),
            "repeat": body.get("repeat_state") or "off",
            "context_uri": (body.get("context") or {}).get("uri") or "",
        }
        same_track = (hub.state.get("track") or {}).get("uri") == (track or {}).get("uri")
        drift = abs(hub.extrapolated_pos() - pos)
        if not same_track or drift > POSITION_SLACK_MS or playing != hub.state["playing"]:
            fields["pos_ms"] = pos
            fields["at_ms"] = now_ms()
        await hub.update(**fields)
