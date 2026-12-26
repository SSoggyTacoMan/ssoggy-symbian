"""The public relay: every phone makes its own account, without a code or password.

A phone's token is `<account>.<secret>`. The account names a file, and the secret opens it: everything in that file
(the Magister login, grades, messages, who it is) is encrypted with a key made from the token. The relay keeps no copy
of the token, so it can read an account only while its phone is in use and for IDLE seconds after.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import logging
import os
import re
import secrets
import time
import zlib
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

from .auth import Auth
from .config import Config
from .errors import RelayError
from .events import EventLog
from .magister import Http, Magister
from .pairing import Failures
from .redact import place
from .sanitize import one_line
from .service import Relay
from .store import Store

log = logging.getLogger("symmagister")

DAY = 86400
IDLE = 20 * 60           # an account nobody used for this long is closed, and its key forgotten; longer than LINK_TTL
UNUSED_DAYS = 1          # made, but nobody signed in to Magister
EMPTY_AFTER = 3600       # such an account may go sooner when the relay is full
LINK_TTL = 15 * 60
ALPHABET = "BCDFGHJKLMNPQRSTVWXZ"       # no vowels (no words) and nothing that looks like a digit
NAME = re.compile(r"[0-9a-f]{16}")
MAGIC = b"SYM1"


class SealedStore(Store):
    """A Store in memory with an encrypted copy on disk.

    The copy is written when something changes that can't be fetched again (the login, a sent message), and on
    closing. After a crash only cached answers are missing.
    """

    def __init__(self, path: Path, token: str, clock=time.time):
        self.path = path
        self.gone = False
        self._writing = False
        self._seal = Fernet(base64.urlsafe_b64encode(hashlib.sha256(b"symmagister account v1\0" + token.encode()).digest()))
        super().__init__(":memory:", clock=clock)
        if path.is_file():
            self._read()
        self._writing = True

    def _read(self) -> None:
        """Raises InvalidToken when this isn't the token the file was made with."""
        data = path_bytes(self.path)
        if not data.startswith(MAGIC):
            raise InvalidToken
        self.db.deserialize(zlib.decompress(self._seal.decrypt(data[len(MAGIC) + 1:])))
        self.prepare()

    def save(self) -> None:
        if self.gone or not self._writing:
            return
        # One readable byte: was anybody signed in? Unused accounts are removed sooner.
        head = MAGIC + (b"1" if self.account() else b"0")
        tmp = self.path.with_suffix(".tmp")
        with open(os.open(tmp, os.O_CREAT | os.O_WRONLY | os.O_TRUNC, 0o600), "wb") as f:
            f.write(head + self._seal.encrypt(zlib.compress(self.db.serialize())))
            f.flush()
            os.fsync(f.fileno())
        os.utime(tmp, (self.now(), self.now()))         # the file's time is when the account was last used
        os.replace(tmp, self.path)
        sync(self.path.parent)

    def save_account(self, **kwargs) -> None:
        super().save_account(**kwargs)
        self.save()

    def save_tokens(self, access_token: str, refresh_token: str, expires_at: int) -> None:
        super().save_tokens(access_token, refresh_token, expires_at)
        self.save()

    def set_state(self, state: str, error: str = "") -> None:
        super().set_state(state, error)
        self.save()

    def forget_account(self) -> None:
        super().forget_account()
        self.save()

    def add_device(self, name: str, token: str = "") -> str:
        token = super().add_device(name, token)
        self.save()
        return token

    def kv_set(self, key: str, value: str) -> None:
        super().kv_set(key, value)
        self.save()

    def kv_delete(self, key: str) -> None:
        super().kv_delete(key)
        self.save()


def sync(folder: Path) -> None:
    """A renamed or removed file stays that way when the power goes."""
    handle = os.open(folder, os.O_RDONLY)
    try:
        os.fsync(handle)
    finally:
        os.close(handle)


def path_bytes(path: Path) -> bytes:
    with open(path, "rb") as f:
        return f.read()


def signed_in(path: Path) -> bool:
    """Has somebody signed in to Magister with this account? The one thing its file says openly."""
    with open(path, "rb") as f:
        return f.read(len(MAGIC) + 1)[-1:] == b"1"


class SharedHttp(Http):
    """One connection pool for every account; closing an account leaves it open."""

    async def close(self) -> None:
        """See `shut`."""

    async def shut(self) -> None:
        await super().close()


@dataclass
class Entry:
    """An account that is open."""
    account: str
    store: SealedStore
    relay: Relay
    auth: Auth
    users: int = 0                  # requests that are using it now
    touched: float = 0.0
    poller: asyncio.Task | None = field(default=None, repr=False)


class Accounts:
    def __init__(self, config: Config, clock: Callable[[], float] = time.time, background: bool = True):
        self.config, self.clock, self.background = config, clock, background
        self.folder = config.data_dir / "accounts"
        self.folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        for left in self.folder.glob("*.tmp"):
            left.unlink()
        self.http = SharedHttp(config)
        self.loaded: dict[str, Entry] = {}
        self._closing: dict[str, asyncio.Task] = {}
        self._asked: dict[str, list[float]] = {}        # address -> when it made accounts; in memory only
        self._links: dict[str, tuple[str, float]] = {}  # code -> (account, valid until)
        self.failures = Failures(per_source=10, total=2000)        # 20^8 codes: a crowd can't guess one, nor lock others out

    def _path(self, account: str) -> Path:
        return self.folder / f"{account}.sym"

    # ---------------------------------------------------------------- opening and closing
    def _start(self, account: str, store: SealedStore) -> Entry:
        events = EventLog(store)
        auth = Auth(self.config, store, self.http, on_expired=lambda: events.publish("auth.expired"), clock=self.clock,
                    on_signed_in=lambda: relay.account_changed())
        relay = Relay(self.config, store, Magister(self.http, auth), events)
        entry = self.loaded[account] = Entry(account, store, relay, auth, touched=time.monotonic())
        if self.background:
            entry.poller = asyncio.get_running_loop().create_task(relay.poll())
        return entry

    async def enter(self, token: str) -> tuple[Entry, dict] | None:
        """The account and phone of this token, or None. Give it back with `leave`."""
        account = token.partition(".")[0]
        if not NAME.fullmatch(account):
            return None
        await self._settled(account)
        entry = self.loaded.get(account)
        if entry is None:
            if not self._path(account).is_file():
                return None
            try:
                entry = self._start(account, SealedStore(self._path(account), token, self.clock))
            except InvalidToken:
                return None
        device = None if entry.store.gone else entry.store.device(token)
        if device is None:
            return None
        return self._use(entry), device

    async def _settled(self, account: str) -> None:
        """Never two copies of one account: the old one may still be saving a new token."""
        while account in self._closing:
            await asyncio.wait({self._closing[account]})

    @staticmethod
    def _use(entry: Entry) -> Entry:
        entry.users += 1
        entry.touched = time.monotonic()
        return entry

    def leave(self, entry: Entry) -> None:
        entry.users -= 1
        entry.touched = time.monotonic()
        if entry.store.gone and not entry.users:
            self._close(entry)

    def _close(self, entry: Entry) -> asyncio.Task:
        self.loaded.pop(entry.account, None)
        task = self._closing[entry.account] = asyncio.get_running_loop().create_task(self._finish(entry))
        task.add_done_callback(lambda _: self._closing.pop(entry.account, None))
        return task

    async def _finish(self, entry: Entry) -> None:
        if entry.poller:
            entry.poller.cancel()
            await asyncio.gather(entry.poller, return_exceptions=True)
        try:
            await entry.relay.close()
        except Exception as e:
            log.error("an account didn't close well: %s", place(e))
        try:
            if entry.store.gone:
                self._path(entry.account).unlink(missing_ok=True)
            entry.store.save()
        except OSError as e:            # a full disk: what was saved before stays
            log.error("an account couldn't be saved: %s", place(e))
        finally:
            entry.store.close()

    def remove(self, entry: Entry) -> None:
        """The phone was uncoupled. Nobody else can reach this data, so it goes."""
        entry.store.gone = True
        self._path(entry.account).unlink(missing_ok=True)
        sync(self.folder)
        self._links = {c: v for c, v in self._links.items() if v[0] != entry.account}
        entry.relay.events.wake()
        log.info("an account was removed")

    # ---------------------------------------------------------------- new accounts
    async def create(self, name: str, source: str) -> str:
        """A new account; its token is told once."""
        now = self.clock()
        self._asked = {a: kept for a, times in self._asked.items() if (kept := [t for t in times if t > now - DAY])}
        if len(self._asked.get(source, [])) >= self.config.register_per_day:
            raise RelayError(429, "too_many_accounts", "Te veel nieuwe telefoons vanaf dit netwerk. Probeer het morgen weer.")
        room = self.config.max_accounts - sum(1 for _ in self.folder.glob("*.sym"))
        if room < 0 or (room == 0 and not self._make_room()):
            raise RelayError(403, "relay_full", "Deze relay zit vol. Probeer het later nog eens.")
        self._asked.setdefault(source, []).append(now)
        account = secrets.token_hex(8)
        token = f"{account}.{secrets.token_urlsafe(32)}"
        store = SealedStore(self._path(account), token, self.clock)
        store.add_device(one_line(name, 40) or "Telefoon", token)
        self._start(account, store)
        log.info("an account was made")
        return token

    def _make_room(self) -> bool:
        """Drop the oldest account that nobody signed in with, so that made-up phones can't keep the relay full."""
        empty = [p for p in self._unopened() if not signed_in(p) and p.stat().st_mtime < self.clock() - EMPTY_AFTER]
        if not empty:
            return False
        min(empty, key=lambda p: p.stat().st_mtime).unlink()
        return True

    def _unopened(self) -> list[Path]:
        return [p for p in self.folder.glob("*.sym") if p.stem not in self.loaded and p.stem not in self._closing]

    # ---------------------------------------------------------------- signing in on a computer
    def link(self, entry: Entry) -> dict:
        """The code that ties a browser to this phone. The same one while it is still good for a while."""
        now = time.monotonic()
        self._links = {c: v for c, v in self._links.items() if v[1] > now}
        code = next((c for c, (a, until) in self._links.items() if a == entry.account and until > now + LINK_TTL / 3), None)
        if code is None:
            self._links = {c: v for c, v in self._links.items() if v[0] != entry.account}
            code = "".join(secrets.choice(ALPHABET) for _ in range(8))
            self._links[code] = entry.account, now + LINK_TTL
        return {"code": f"{code[:4]}-{code[4:]}", "url": self.config.public_url,
                "expires_in": int(self._links[code][1] - now)}

    def claim(self, typed: str, source: str) -> str:
        """The account of a code; it works once."""
        self.failures.check(source)
        code = re.sub(r"[^A-Z]", "", typed.upper()[:40])
        account, until = self._links.pop(code, ("", 0.0))
        if until <= time.monotonic() or account not in self.loaded:
            self.failures.note(source)
            raise RelayError(403, "link_invalid", "Deze code klopt niet of is verlopen. Kijk op je telefoon voor de juiste.")
        return account

    def borrow(self, account: str) -> Entry | None:
        """For a browser that claimed a code: the account, if its phone was here recently. Give it back with `leave`."""
        entry = self.loaded.get(account)
        return self._use(entry) if entry and not entry.store.gone else None

    # ---------------------------------------------------------------- keeping house
    def tidy(self) -> None:
        since = time.monotonic() - IDLE
        for entry in [e for e in self.loaded.values() if not e.users and e.touched < since]:
            self._close(entry)

    def expire(self) -> int:
        """Remove accounts nobody uses any more. Their file says when they were last used."""
        gone = 0
        for path in self._unopened():
            days = self.config.idle_days if signed_in(path) else UNUSED_DAYS
            if path.stat().st_mtime < self.clock() - days * DAY:
                path.unlink()
                gone += 1
        if gone:
            log.info("%d unused accounts removed", gone)
        return gone

    async def keep_house(self) -> None:
        rounds = 0
        while True:
            try:
                self.tidy()
                if rounds % 60 == 0:
                    self.expire()
            except Exception as e:
                log.error("keeping house failed: %s", place(e))
            rounds += 1
            await asyncio.sleep(60)

    async def close(self) -> None:
        for entry in list(self.loaded.values()):
            self._close(entry)
        if self._closing:
            await asyncio.wait(set(self._closing.values()))
        await self.http.shut()
