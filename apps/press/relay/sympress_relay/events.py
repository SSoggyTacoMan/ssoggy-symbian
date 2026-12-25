"""The event log and the long-polls waiting on it."""

from __future__ import annotations

import asyncio
import json

from .store import Store


class Events:
    def __init__(self, store: Store):
        self.store = store
        self._waiters: set[asyncio.Future] = set()
        self._closed = False

    @property
    def waiting(self) -> int:
        return len(self._waiters)

    def add(self, kind: str, **payload) -> int:
        event_id = self.store.add_event(kind, payload)
        self._wake()
        return event_id

    def _wake(self) -> None:
        for waiter in self._waiters:
            if not waiter.done():
                waiter.set_result(None)

    def close(self) -> None:
        """Answer every waiting phone, so stopping the relay doesn't take as long as a long-poll."""
        self._closed = True
        self._wake()

    def after(self, since: int, device_id: int) -> list[dict]:
        """Events newer than `since`, without the changes this phone made itself."""
        found = [{"id": r["id"], "type": r["type"], **json.loads(r["payload"])} for r in self.store.events_after(since)]
        return [{k: v for k, v in e.items() if k != "by"} for e in found if e.get("by") != device_id]

    async def wait(self, since: int, device_id: int, timeout: float) -> list[dict]:
        """Hold until there is something for this phone; an empty list when the time is up."""
        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout
        while True:
            found = self.after(since, device_id)
            left = deadline - loop.time()
            if found or left <= 0 or self._closed:
                return found
            waiter = loop.create_future()
            self._waiters.add(waiter)
            try:
                await asyncio.wait_for(waiter, left)
            except TimeoutError:
                return []
            finally:
                self._waiters.discard(waiter)
