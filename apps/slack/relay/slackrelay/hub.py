"""Event hub: a numbered, bounded event log that long-poll clients wait on.

Every event gets a monotonically increasing `seq`. A client asks for "everything after seq
N" and either gets it right away or waits until something arrives (or the timeout passes).
If N has fallen out of the buffer, or the relay restarted (different `epoch`), the client is
told to `reset`, meaning: re-fetch state with /bootstrap and /messages.

The hub also knows which channels phones are looking at right now (the `channel` of open
long-polls, kept for a short while after each poll ends): Slack's polling fallback only
fetches history for those, and the poll interval stretches when no phone is waiting.
"""

from __future__ import annotations

import asyncio
import secrets
import time
from collections import deque

# Event types that only matter to a client watching that channel.
CHANNEL_SCOPED = {"msg", "edit", "del", "typing", "thread"}
WATCH_GRACE = 40.0  # seconds a channel counts as watched after its last poll


class HubBusy(Exception):
    """Too many long-polls waiting at once; the caller answers 429."""


MAX_WAITERS = 64    # concurrent /events long-polls per relay process


class Hub:
    def __init__(self, maxlen: int = 2000, clock=time.monotonic):
        self.epoch = secrets.token_hex(4)
        self.seq = 0
        self._log: deque[dict] = deque(maxlen=maxlen)
        self._changed = asyncio.Event()
        self._clock = clock
        self._watch: dict[str, float] = {}     # channel -> last seen
        self._threads: dict[tuple[str, str], float] = {}
        self.waiters = 0

    def publish(self, etype: str, **fields) -> dict:
        self.seq += 1
        event = {"seq": self.seq, "type": etype, **fields}
        self._log.append(event)
        self._changed.set()
        self._changed = asyncio.Event()
        return event

    # ---- who is looking at what -----------------------------------------
    def touch(self, channel: str | None, thread: str | None = None) -> None:
        now = self._clock()
        if channel:
            self._watch[channel] = now
            if thread:
                self._threads[(channel, thread)] = now

    def watched(self) -> list[str]:
        now = self._clock()
        for k in [k for k, t in self._watch.items() if now - t > WATCH_GRACE]:
            del self._watch[k]
        return list(self._watch)

    def watched_threads(self) -> list[tuple[str, str]]:
        now = self._clock()
        for k in [k for k, t in self._threads.items() if now - t > WATCH_GRACE]:
            del self._threads[k]
        return list(self._threads)

    @property
    def idle(self) -> bool:
        """No phone is polling right now (the polling fallback slows down)."""
        return self.waiters == 0 and not self.watched()

    # ---- long-poll -----------------------------------------------------
    def _oldest_seq(self) -> int:
        return self._log[0]["seq"] if self._log else self.seq + 1

    def _collect(self, since: int, channel: str | None) -> list[dict]:
        out = []
        for ev in self._log:
            if ev["seq"] <= since:
                continue
            if ev["type"] in CHANNEL_SCOPED and ev.get("channel") != channel:
                continue
            out.append(ev)
        return out

    async def wait(self, since: int, epoch: str | None, channel: str | None, timeout: float,  # NOSONAR
                   thread: str | None = None) -> dict:
        """Long-poll. Returns {"epoch", "seq", "events": [...]} or {"reset": True, ...}."""
        self.touch(channel, thread)
        if epoch != self.epoch or since > self.seq or (since < self._oldest_seq() - 1 and self._log):
            return {"epoch": self.epoch, "seq": self.seq, "reset": True, "events": []}

        if self.waiters >= MAX_WAITERS:
            raise HubBusy()
        deadline = time.monotonic() + timeout
        self.waiters += 1
        try:
            while True:
                events = self._collect(since, channel)
                if events:
                    return {"epoch": self.epoch, "seq": events[-1]["seq"], "events": events}
                since = self.seq
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return {"epoch": self.epoch, "seq": since, "events": []}
                changed = self._changed
                try:
                    await asyncio.wait_for(changed.wait(), remaining)
                except asyncio.TimeoutError:
                    return {"epoch": self.epoch, "seq": since, "events": []}
        finally:
            self.waiters -= 1
            self.touch(channel, thread)
