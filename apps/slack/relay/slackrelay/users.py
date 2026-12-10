"""One relay, many people (used when RELAY_KEY is empty).

Nothing is typed: the relay hands each phone a random secret, the phone saves it and sends it
as X-Relay-Key. That secret picks the user, and it is the only key to that user's saved Slack
session:

    users/<id>/session.bin   the session, AES-GCM, key derived from the phone's secret
    users/<id>/media/        shrunk pictures, deleted on sign-out and on every start

<id> is a hash of the secret, so the relay's disk holds no secret and no readable token. The
message cache is in memory. Whoever runs the relay can still read what passes through it.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import shutil
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from .account import Account, LoggedOut, session_fields
from .config import Config
from .core import BackendError, Relay
from .media import MediaCache
from .slack_auth import AuthFailed
from .store import Store

log = logging.getLogger("slackrelay.users")

SECRET_RE = re.compile(r"^[A-Za-z0-9_-]{32,64}$")
SESSION_FILE = "session.bin"
PENDING_TTL = 30 * 60        # a phone that asked for a secret has this long to sign in
PENDING_MAX = 50             # anyone can ask for one, so they are capped
PENDING_PER_SOURCE = 5       # ... and one address can't take everyone's place
IDLE_TTL = 30 * 86400        # a saved session no phone has used for this long is deleted
TOUCH_EVERY = 3600


class SealedSession:
    """account.PlainSession's interface, encrypted with a key only the phone's secret gives."""

    def __init__(self, path: Path, secret: str):
        self.path = path
        self._aad = path.parent.name.encode()
        key = HKDF(algorithm=SHA256(), length=32, salt=None, info=b"symbslack session v1").derive(secret.encode())
        self._aead = AESGCM(key)

    def read(self) -> dict:
        try:
            raw = self.path.read_bytes()
            data = json.loads(self._aead.decrypt(raw[:12], raw[12:], self._aad))
        except (FileNotFoundError, InvalidTag, ValueError):
            return {}
        return session_fields(data)

    def write(self, creds: dict) -> None:
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        nonce = os.urandom(12)
        plain = json.dumps(session_fields(creds)).encode()
        tmp = self.path.with_suffix(".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(nonce + self._aead.encrypt(nonce, plain, self._aad))
        os.replace(tmp, self.path)

    def forget(self) -> None:
        self.path.unlink(missing_ok=True)


@dataclass
class Tenant:
    uid: str
    relay: Relay
    media: MediaCache
    media_key: str               # opens this user's picture routes: QML Image sends no headers
    session: SealedSession
    seen: float = 0.0
    task: asyncio.Task | None = None
    source: str = ""             # the address that asked for it

    @property
    def signed_in(self) -> bool:
        return self.relay.account.signed_in

    @property
    def idle(self) -> bool:
        """Nothing started yet: dropping it costs the phone only a new secret."""
        state = self.relay.account.login.state
        return state.step == "idle" and not state.handoff and self.task is None


def user_id(secret: str) -> str:
    return hashlib.sha256(b"symbslack user v1\0" + secret.encode()).hexdigest()[:32]


class Users:
    def __init__(self, config: Config, make_backend: Callable[[dict, Config, Store], object]):
        self.config = config
        self.make_backend = make_backend
        self.root = config.users_dir
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        self._tenants: dict[str, Tenant] = {}
        self._lock = asyncio.Lock()
        self._closing: set[asyncio.Task] = set()
        for folder in self.root.iterdir():          # left behind by a crash
            self._tidy(folder)
        self.expire_idle()

    # ---------------------------------------------------------------- lookup
    async def create(self, source: str = "") -> tuple[str, Tenant]:
        """A new phone: its secret, and a signed-out user to sign in with."""
        async with self._lock:
            await self._make_room(source)
            secret = secrets.token_urlsafe(32)
            tenant = self._build(secret)
            tenant.source = source
            return secret, tenant

    async def resolve(self, secret: str) -> Tenant | None:
        if not SECRET_RE.match(secret or ""):
            return None
        uid = user_id(secret)
        async with self._lock:
            tenant = self._tenants.get(uid)
            if tenant is None:
                if not (self.root / uid / SESSION_FILE).is_file():
                    return None
                tenant = self._build(secret)        # saved before the relay restarted
                if not tenant.session.read():
                    await self._drop(tenant)
                    return None
                # In the background: Slack's boot takes seconds, and the phone re-reads when it's done.
                tenant.task = asyncio.get_running_loop().create_task(tenant.relay.account.start())
                await asyncio.sleep(0)
            self._touch(tenant)
            return tenant

    def by_media(self, key: str) -> Tenant | None:
        for tenant in self._tenants.values():
            if key and hmac.compare_digest(tenant.media_key.encode(), key.encode()):
                return tenant
        return None

    def by_handoff(self, code: str) -> Tenant | None:
        for tenant in self._tenants.values():
            if not tenant.signed_in and tenant.relay.account.login.handoff_ok(code):
                return tenant
        return None

    # ---------------------------------------------------------------- lifecycle
    def _build(self, secret: str) -> Tenant:
        uid = user_id(secret)
        folder = self.root / uid
        store = Store(":memory:")
        relay = Relay(self.config, store, LoggedOut())
        session = SealedSession(folder / SESSION_FILE, secret)
        media = MediaCache(folder / "media", self.config.emoji_dir, self.config.emoji_font)
        media.session_headers = lambda: getattr(relay.backend, "session_headers", dict)()
        account = relay.account = Account(relay, session,
                                          lambda creds: self.make_backend(creds, self.config, store),
                                          self.config.api_base)
        account.before_save = lambda: self._check_room(uid)
        account.after_sign_out = lambda: shutil.rmtree(folder, ignore_errors=True)
        media_key = hmac.new(secret.encode(), b"symbslack media v1", hashlib.sha256).hexdigest()[:32]
        tenant = self._tenants[uid] = Tenant(uid, relay, media, media_key, session, time.time())
        return tenant

    def _check_room(self, uid: str) -> None:
        self.expire_idle()
        others = [p for p in self.root.glob("*/" + SESSION_FILE) if p.parent.name != uid]
        if len(others) >= self.config.max_users:
            raise AuthFailed("relay_full", "This relay is full. Ask whoever runs it, or run your own.")

    def _touch(self, tenant: Tenant) -> None:
        now = time.time()
        path = tenant.session.path
        # Against the file's own time: a phone that polls all day is never "an hour since last seen".
        if path.is_file() and now - path.stat().st_mtime > TOUCH_EVERY:
            os.utime(path)
        tenant.seen = now

    def expire_idle(self) -> None:
        old = time.time() - IDLE_TTL
        for tenant in [t for t in self._tenants.values() if t.seen < old]:
            # Loaded, but no phone has asked for it in all that time: unload it and delete it.
            self._tenants.pop(tenant.uid)
            shutil.rmtree(self.root / tenant.uid, ignore_errors=True)
            task = asyncio.get_running_loop().create_task(self._close(tenant))
            self._closing.add(task)
            task.add_done_callback(self._closing.discard)
        for path in self.root.glob("*/" + SESSION_FILE):
            tenant = self._tenants.get(path.parent.name)
            used = max(path.stat().st_mtime, tenant.seen if tenant else 0)
            if tenant is None and time.time() - used > IDLE_TTL:
                log.info("deleting a saved session unused for %d days", IDLE_TTL // 86400)
                shutil.rmtree(path.parent, ignore_errors=True)

    async def _make_room(self, source: str) -> None:
        """Room for one more signed-out user. A sign-in somebody else has begun is never dropped."""
        old = time.time() - PENDING_TTL
        for tenant in [t for t in self._tenants.values() if not t.signed_in and t.seen < old]:
            await self._drop(tenant)
        pending = sorted((t for t in self._tenants.values() if not t.signed_in), key=lambda t: t.seen)
        mine = [t for t in pending if t.source == source]
        if len(mine) >= PENDING_PER_SOURCE:         # this address replaces its own
            await self._drop_idle(mine)
        elif len(pending) >= PENDING_MAX:
            await self._drop_idle(pending)

    async def _drop_idle(self, tenants: list[Tenant]) -> None:
        idle = next((t for t in tenants if t.idle), None)
        if idle is None:
            raise BackendError(503, "busy", "Too many people are signing in. Try again in a few minutes.")
        await self._drop(idle)

    async def _drop(self, tenant: Tenant) -> None:
        self._tenants.pop(tenant.uid, None)
        await self._close(tenant)

    async def _close(self, tenant: Tenant) -> None:
        if tenant.task:
            tenant.task.cancel()
            await asyncio.gather(tenant.task, return_exceptions=True)
        await tenant.relay.backend.stop()
        await tenant.relay.account.login.close()
        await tenant.media.close()
        tenant.relay.store.close()
        self._tidy(self.root / tenant.uid)

    @staticmethod
    def _tidy(folder: Path) -> None:
        """Pictures go; the folder too, unless it holds a saved session."""
        keep = (folder / SESSION_FILE).is_file()
        shutil.rmtree(folder / "media" if keep else folder, ignore_errors=True)

    async def close(self) -> None:
        for tenant in list(self._tenants.values()):
            await self._drop(tenant)
        await asyncio.gather(*self._closing, return_exceptions=True)
