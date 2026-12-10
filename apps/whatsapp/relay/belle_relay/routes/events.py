"""Live events: the phone's long-poll."""

from __future__ import annotations

import time

from fastapi import Depends, Query

from ..app import err, log
from ..openwa import OpenWAError

STATE_POLL = 30                 # a waiting phone re-checks a not-ready account at most this often


def register(app, c) -> None:
    # shared state and helpers from create_app() in app.py
    db = c.db
    hub = c.hub
    recheck_pending = c.recheck_pending
    refresh_state = c.refresh_state
    settings = c.settings
    spawn = c.spawn
    state_checked = c.state_checked
    user = c.user

    # -- live events --------------------------------------------------------
    @app.get("/events")
    async def events(since: int = Query(0, ge=0), u=Depends(user)):
        uid = u["id"]
        if (u["state"] == "connecting" and u["session_id"] and uid not in recheck_pending
                and time.monotonic() - state_checked.get(uid, -1e9) > STATE_POLL):
            state_checked[uid] = time.monotonic()

            async def check() -> None:
                try:
                    await refresh_state(db.user(uid))
                except OpenWAError as e:
                    log.info("state check: %s", e)

            spawn(check(), "state check")
        deadline = time.monotonic() + settings.poll_timeout
        while True:
            last = db.last_seq(uid)
            if since > last:  # relay database was reset; tell the phone to resync
                return {"events": [], "seq": last, "reset": True}
            evs = db.events_since(uid, since)
            if evs:
                return {"events": evs, "seq": evs[-1]["seq"]}
            left = deadline - time.monotonic()
            if left <= 0:
                return {"events": [], "seq": since}
            await hub.wait(uid, min(left, 2.0))
            if not db.is_active(uid):  # key revoked while waiting
                raise err(401, "invalid key")
