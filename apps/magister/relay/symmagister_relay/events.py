"""The event log phones long-poll, and what counts as news between two answers from Magister."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable

from .errors import RelayError
from .store import Store

MAX_WAITERS = 32         # open long-polls; a phone has one, plus one it gave up on
SETTLE = 0.4             # seconds: the lists are fetched side by side, so news comes in twos and threes


class EventLog:
    def __init__(self, store: Store):
        self.store = store
        self.waiters = 0
        self._changed = asyncio.Event()

    def publish(self, etype: str, **data) -> int:
        event_id = self.store.add_event(etype, data)
        self.wake()
        return event_id

    def wake(self) -> None:
        """Let every open poll look again (news, or a phone was removed)."""
        self._changed.set()
        self._changed = asyncio.Event()

    async def wait(self, since: int | None, timeout: float, check: Callable[[], None] = lambda: None) -> dict | None:
        """Events after `since` (None: from now), or None when the time is up.

        `reset` means the phone's place in the log is gone: fetch everything again.
        `check` runs after every wake-up and may raise, e.g. when this phone was removed.
        """
        oldest, newest = self.store.event_bounds()
        if since is None:
            since = newest
        elif since > newest or since < oldest - 1:
            return {"events": [], "last_id": newest, "reset": True}
        if self.waiters >= MAX_WAITERS:
            raise RelayError(429, "busy", "Te veel open verbindingen. Probeer het zo opnieuw.", retry_after=5)
        deadline = time.monotonic() + timeout
        self.waiters += 1
        waited = False
        try:
            while True:
                changed = self._changed
                check()
                events = self.store.events_after(since)
                if events and waited:           # what follows at once goes along: one banner on the phone, not three
                    await asyncio.sleep(SETTLE)
                    check()
                    events = self.store.events_after(since)
                if events:
                    return {"events": events, "last_id": events[-1]["id"]}
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return None
                try:
                    await asyncio.wait_for(changed.wait(), remaining)
                    waited = True
                except asyncio.TimeoutError:
                    return None
        finally:
            self.waiters -= 1


# -------------------------------------------------------------------- what changed
def schedule_changes(old: dict, new: dict, today: str) -> list[dict]:
    """From today on: lessons that were added, dropped, moved, or changed place or status."""
    def lessons(days: dict) -> dict[tuple, tuple]:
        return {(day, i["id"]): (i["start"], i["end"], i["location"], i["status"])
                for day, value in days.items() if day >= today for i in value["items"]}
    before, after = lessons(old), lessons(new)
    dates = sorted({key[0] for key in before.keys() | after.keys() if before.get(key) != after.get(key)})
    return [{"dates": dates}] if dates else []


def grade_changes(old: dict, new: dict) -> tuple[list[dict], list[dict]]:
    """(new grades, changed grades) between two grade lists of the same year."""
    before = {g["id"]: (g["value"], g["counts"]) for g in old["grades"]}
    fresh, changed = [], []
    for g in new["grades"]:
        data = {"id": g["id"], "subject_id": g["subject_id"], "subject": g["subject"], "value": g["value"]}
        if g["id"] not in before:
            fresh.append(data)
        elif before[g["id"]] != (g["value"], g["counts"]):
            changed.append(data)
    return fresh, changed


def new_messages(old: list[dict], new: list[dict]) -> list[dict]:
    """Unread messages that weren't in the inbox before. One that only moved up into the page after a
    delete is older than everything that was there, so it isn't news."""
    known = {m["id"] for m in old}
    oldest = min((m["date"] or "" for m in old), default="")
    return [{"id": m["id"], "subject": m["subject"], "from": m["from"]} for m in new
            if m["unread"] and m["id"] not in known and (m["date"] or "") >= oldest]
