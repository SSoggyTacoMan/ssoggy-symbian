"""Sleep timer: pause after a while, or at the end of this song.

Ported from BitChord (GPL-3.0, https://github.com/kushagrasinghx/BitChord):
`playback/SleepTimer.kt` and its fade (`calculateFadeVolume`). See NOTICE.md.

It runs on the relay, not the phone, so it works whichever device is
playing and keeps time while the N8 sleeps. It holds a *deadline* rather
than a countdown: nothing has to tick for it to stay right, and the phone
works out how long is left from `sleep.ends_at_ms` in the player state. The
deadline is on the monotonic clock, so changing the system time can't cut
it short.

Over the last FADE_MS the volume of the playing device falls linearly to
zero; then playback pauses and the volume is put back where it was.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Callable
from typing import Any

from .state import StateHub, now_ms

log = logging.getLogger(__name__)

FADE_MS = 30_000
# "End of this song" pauses this long before Spotify would start the next
# one: late enough to lose only the tail of the silence, early enough that
# the next song isn't heard starting.
END_LEAD_MS = 400
STEP_MINUTES = 5
MAX_MINUTES = 720
# Volume calls during the fade only when it moved at least this much
# (each one is a Web API request).
VOLUME_STEP = 3
TICK_S = 1.0


def fade_volume(start: int, remaining_ms: float, fade_ms: int = FADE_MS) -> int:
    """Full volume until the last `fade_ms`, then a straight line down to 0."""
    if remaining_ms >= fade_ms:
        return start
    if remaining_ms <= 0:
        return 0
    return round(start * remaining_ms / fade_ms)


class SleepTimer:
    def __init__(self, hub: StateHub, commands, clock: Callable[[], float] = time.monotonic) -> None:
        self.hub = hub
        self.commands = commands
        self.clock = clock
        self.mode: str | None = None  # "timer" | "track"
        self.deadline = 0.0           # clock() seconds, for "timer"
        self.track_uri = ""           # for "track"
        self.minutes = 0
        self.start_volume: int | None = None  # set once the fade begins
        self.faded_to: int | None = None
        self._task: asyncio.Task | None = None

    # --- control ------------------------------------------------------------------
    async def start(self, minutes: int) -> None:
        minutes = max(1, min(MAX_MINUTES, int(minutes)))
        await self._reset_volume()
        self.mode = "timer"
        self.minutes = minutes
        self.deadline = self.clock() + minutes * 60
        await self._publish()
        self._run()

    async def start_after_track(self) -> bool:
        track = self.hub.state.get("track") or {}
        if not track.get("uri"):
            return False
        await self._reset_volume()
        self.mode = "track"
        self.minutes = 0
        self.track_uri = track["uri"]
        await self._publish()
        self._run()
        return True

    async def cancel(self) -> None:
        await self._reset_volume()
        self._clear()
        await self._publish()
        if self._task and self._task is not asyncio.current_task():
            self._task.cancel()
        self._task = None

    # --- clock --------------------------------------------------------------------
    def remaining_ms(self) -> float | None:
        if self.mode == "timer":
            return (self.deadline - self.clock()) * 1000
        if self.mode == "track":
            track = self.hub.state.get("track") or {}
            if track.get("uri") != self.track_uri:
                return 0  # the song already changed: stop now
            duration = int(track.get("ms") or 0)
            if not duration:
                return None
            return duration - self.hub.extrapolated_pos() - END_LEAD_MS
        return None

    async def tick(self) -> None:
        """One step: fade, or pause once the time is up."""
        remaining = self.remaining_ms()
        if self.mode is None or remaining is None:
            return
        playing = bool(self.hub.state.get("playing"))
        if remaining <= 0:
            if playing:
                try:
                    # Through run(), not op_pause(): run() also nudges the poller,
                    # so every screen sees the pause at once.
                    await self.commands.run("pause", {})
                except Exception as exc:  # noqa: BLE001 - keep going: restore the volume
                    log.info("sleep timer couldn't pause: %s", exc)
            await self.cancel()
            return
        # While paused the timer still runs (a deadline), but there's nothing to fade.
        if playing and remaining < FADE_MS:
            device = self.hub.state.get("device") or {}
            if self.start_volume is None:
                if device.get("volume") is None:
                    return  # this device's volume can't be set: no fade
                self.start_volume = int(device["volume"])
                self.faded_to = self.start_volume
            target = fade_volume(self.start_volume, remaining)
            moved = self.faded_to is None or abs(target - self.faded_to) >= VOLUME_STEP or target == 0
            if moved and target != self.faded_to:
                self.faded_to = target
                await self._set_volume(target)

    # --- internals --------------------------------------------------------------
    def _run(self) -> None:
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self._loop())

    async def _loop(self) -> None:
        try:
            while self.mode is not None:
                await self.tick()
                # Wake right at the deadline rather than up to a tick late: in
                # "end of this song" mode a late wake lets the next song start.
                remaining = self.remaining_ms()
                if remaining is None or not self.hub.state.get("playing"):
                    await asyncio.sleep(TICK_S)
                else:
                    await asyncio.sleep(min(TICK_S, max(0.05, remaining / 1000)))
        except asyncio.CancelledError:
            pass

    async def _set_volume(self, pct: int) -> None:
        try:
            await self.commands.run("volume", {"pct": pct})
        except Exception as exc:  # noqa: BLE001 - a missed step only makes the fade coarser
            log.info("sleep timer couldn't set the volume: %s", exc)

    async def _reset_volume(self) -> None:
        """Put back the volume a fade took away."""
        if self.start_volume is not None and self.faded_to != self.start_volume:
            await self._set_volume(self.start_volume)
        self.start_volume = None
        self.faded_to = None

    def _clear(self) -> None:
        self.mode = None
        self.minutes = 0
        self.track_uri = ""

    def snapshot(self) -> dict[str, Any] | None:
        if self.mode == "timer":
            return {"mode": "timer", "minutes": self.minutes,
                    "ends_at_ms": now_ms() + int(self.remaining_ms() or 0)}
        if self.mode == "track":
            return {"mode": "track"}
        return None

    async def _publish(self) -> None:
        await self.hub.update(sleep=self.snapshot())
