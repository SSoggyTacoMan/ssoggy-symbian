"""The public relay's accounts: one private database per phone, made without a code or password.

A token is `<account>.<secret>`: the account says which database to look in, and that database holds the
hash of the whole token. Nothing is shared between accounts but the fetcher.
"""

from __future__ import annotations

import logging
import re
import secrets
import shutil
import sqlite3
from collections.abc import Awaitable, Callable
from pathlib import Path

from .config import Config
from .service import Relay
from .store import Store

log = logging.getLogger("sympress")

DAY = 86400
UNUSED_DAYS = 1      # registered and never used
GRACE = 10 * 60      # a full relay takes a never used account away after this long
SWEEP_EVERY = 60     # and looks for one at most this often
NAME = re.compile(r"[0-9a-f]{16}")


class Refused(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status, self.code = status, code


class Accounts:
    def __init__(self, config: Config, open_relay: Callable[[Store, str], Relay], clock: Callable[[], float],
                 welcome: Callable[[Relay], Awaitable] | None = None, background: bool = True):
        self.config, self.open_relay, self.clock = config, open_relay, clock
        self.welcome, self.background = welcome, background
        self.folder = config.data_dir / "accounts"
        self.folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.loaded: dict[str, Relay] = {}
        self._going: set[str] = set()                # being deleted: nothing may open them again
        self._asked: dict[str, list[float]] = {}     # address -> times of its registrations, in memory only
        self._swept = 0.0

    def _load(self, account: str) -> Relay:
        store = Store(self.folder / f"{account}.db", self.clock, self.config.account_picture_mb * 1_000_000)
        relay = self.loaded[account] = self.open_relay(store, account)
        if self.background:
            relay.spawn(relay.run_ticks())
        return relay

    def get(self, account: str) -> Relay | None:
        if account in self._going:
            return None
        if account in self.loaded:
            return self.loaded[account]
        if not NAME.fullmatch(account) or not (self.folder / f"{account}.db").is_file():
            return None
        return self._load(account)

    async def create(self, name: str, address: str) -> str:
        """A new account and its token."""
        now = self.clock()
        self._asked = {a: kept for a, times in self._asked.items() if (kept := [t for t in times if t > now - DAY])}
        if self._count() >= self.config.max_accounts:
            await self._make_room()
        # After the wait above, with no other between here and the append: one address can't slip in twice.
        if len(self._asked.get(address, [])) >= self.config.register_per_day:
            raise Refused(429, "too_many", "Te veel nieuwe accounts vanaf dit adres. Probeer het morgen weer.")
        if self._count() >= self.config.max_accounts or shutil.disk_usage(self.folder).free < self.config.min_free_mb * 1_000_000:
            raise Refused(403, "full", "Deze relay zit vol. Probeer het later weer.")
        self._asked.setdefault(address, []).append(now)
        account = secrets.token_hex(8)
        relay = self._load(account)
        token = f"{account}.{secrets.token_urlsafe(32)}"
        relay.store.add_device(name, token)
        if self.welcome:
            await self.welcome(relay)
        log.info("an account was made")
        return token

    async def delete(self, account: str) -> None:
        self._going.add(account)
        try:
            relay = self.loaded.pop(account, None)
            if relay:
                relay.retired = True
                relay.events.close()
                await relay.close()
                if not relay.users:     # else the last request closes it: see leave()
                    relay.store.close()
            for path in self.folder.glob(f"{account}.db*"):
                path.unlink(missing_ok=True)
        finally:
            self._going.discard(account)

    @staticmethod
    def leave(relay: Relay) -> None:
        """A request is done with its account."""
        relay.users -= 1
        if relay.retired and not relay.users:
            relay.store.close()

    def _count(self) -> int:
        return sum(1 for _ in self.folder.glob("*.db"))

    def _used(self, path: Path) -> tuple[float, float] | None:
        """(last request, made) of an account; 0 for never. None when its database can't be read."""
        relay = self.loaded.get(path.stem)
        try:
            store = relay.store if relay else Store(path, self.clock)
            devices = store.devices()
            if not relay:
                store.close()
        except (sqlite3.Error, OSError) as e:
            log.error("an account can't be read: %s", type(e).__name__)
            return None
        return (max((d["last_seen_at"] or 0 for d in devices), default=0), min((d["created_at"] for d in devices), default=0))

    async def _remove_if(self, unwanted: Callable[[float, float], bool]) -> int:
        gone = 0
        for path in sorted(self.folder.glob("*.db")):
            used = self._used(path)
            if used and unwanted(*used):
                await self.delete(path.stem)
                gone += 1
        return gone

    async def _make_room(self) -> None:
        """Signing up without using it must not keep others out until the daily cleanup."""
        now = self.clock()
        if now - self._swept < SWEEP_EVERY:
            return
        self._swept = now
        await self._remove_if(lambda seen, made: not seen and made < now - GRACE)

    async def expire(self) -> int:
        """Remove accounts nobody uses any more. Returns how many."""
        now = self.clock()
        idle, unused = now - self.config.idle_days * DAY, now - UNUSED_DAYS * DAY
        gone = await self._remove_if(lambda seen, made: seen < idle if seen else made < unused)
        if gone:
            log.info("%d idle accounts removed", gone)
        return gone

    def close_events(self) -> None:
        for relay in self.loaded.values():
            relay.events.close()

    async def close(self) -> None:
        while self.loaded:
            _, relay = self.loaded.popitem()
            await relay.close()
            relay.store.close()
