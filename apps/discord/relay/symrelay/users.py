"""One relay, several people (RELAY_USERS=2 or more). docs/MULTI-USER.md has the threat model.

The owner prints a single-use invite (`symrelay --invite`). A phone trades it for a random
secret, which it sends as X-Relay-Key from then on. That secret picks the user, and it is the
only key to the user's saved Discord token:

    <RELAY_USERS_DIR>/invites/<hash of a code>   unused invites; the file's age is the invite's
    <RELAY_USERS_DIR>/accounts/<id>/user.json    which invite, and which Discord account (hashed)
    <RELAY_USERS_DIR>/accounts/<id>/session.bin  the token, AES-GCM, key derived from the secret
    <RELAY_USERS_DIR>/accounts/<id>/media/       shrunk pictures, deleted after a day
    <RELAY_USERS_DIR>/audit.log                  time, user id, event

<id> is a hash of the secret, so the disk holds no secret and no readable token. Messages are
cached in memory only. Whoever runs the relay can still read what passes through it.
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

import aiohttp
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from .account import Account, LoggedOut, check_with_discord
from .config import Config
from .core import BackendError, Relay
from .media import MediaCache
from .store import Store

log = logging.getLogger("symrelay.users")

SECRET_RE = re.compile(r"^[A-Za-z0-9_-]{32,64}$")
CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"   # nothing that reads like something else
INVITE_TTL = 24 * 3600
PENDING_TTL = 30 * 60          # a phone has this long to finish signing in
GUESSES, GUESS_WINDOW = 10, 15 * 60
TOUCH_EVERY = 3600
MEDIA_DAYS = 1
REVOKE_WAIT = 6                # seconds; the phone gives up on a sign-out after 15
RECORD, SESSION = "user.json", "session.bin"


def _private_dir(path: Path) -> Path:
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    return path


def _write_private(path: Path, data: bytes) -> None:
    tmp = path.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(data)
    os.replace(tmp, path)


def _hash(*parts: str) -> str:
    return hashlib.sha256("\0".join(parts).encode()).hexdigest()[:32]


def _user_id(secret: str) -> str:
    return _hash("symbiscord user v1", secret)


def unfit(config: Config) -> str:
    """Why this setup can't take several users, or "" if it can."""
    if config.discord_token or config.token_file.exists():
        return ("The single user's token is still here in plain text. Sign out first (from the phone, "
                "or `symrelay --sign-out` with RELAY_USERS=1) and remove DISCORD_TOKEN from .env.")
    if config.host not in ("127.0.0.1", "::1", "localhost") and not config.plain_http:
        return ("Other people's sign-ins must not cross a network unencrypted: set RELAY_HOST=127.0.0.1 and put "
                "nginx with TLS in front (deploy/README.md), or set RELAY_PLAIN_HTTP=1 for a network you trust.")
    folder, here = config.users_dir.resolve(), Path.cwd()
    if folder == here or (here in folder.parents and folder != here / "users"):
        return "RELAY_USERS_DIR must be `users` or outside the relay's folder: deploys replace the rest of it."
    return ""


def _invite_path(root: Path, code: str) -> Path:
    plain = "".join(c for c in code.upper() if c.isalnum())
    return root / "invites" / _hash("symbiscord invite v1", plain)


def make_invite(config: Config) -> str:
    """A new single-use code, good for a day. Also run by `symrelay --invite` beside the relay."""
    code = "".join(secrets.choice(CODE_ALPHABET) for _ in range(8))
    _private_dir(_private_dir(config.users_dir) / "invites")
    _write_private(_invite_path(config.users_dir, code), b"")
    return code[:4] + "-" + code[4:]


def _fresh(invite: Path) -> bool:
    try:
        return time.time() - invite.stat().st_mtime < INVITE_TTL
    except FileNotFoundError:
        return False


def _bad_invite() -> BackendError:
    return BackendError(400, "bad_invite", "That invite code isn't valid any more. Ask for a new one.")


def _discord() -> aiohttp.ClientSession:
    return aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=10),
                                 headers={"User-Agent": "Mozilla/5.0"})


async def discord_identity(token: str) -> str:
    """The id of the account a token belongs to, asked before the token is kept: sign-out has
    to know at once which phones share an account, not when the gateway gets round to it."""
    try:
        async with _discord() as s, s.get("https://discord.com/api/v9/users/@me",
                                          headers={"Authorization": token}) as r:
            if r.status == 200:
                return str((await r.json())["id"])
    except (aiohttp.ClientError, asyncio.TimeoutError, KeyError, ValueError):
        pass
    raise BackendError(502, "discord_unreachable", "The relay couldn't check the sign-in with Discord. Try again.")


async def revoke_at_discord(token: str) -> bool:
    """End the token at Discord, as the app's Log Out does. False if Discord couldn't be told."""
    try:
        async with _discord() as s, s.post("https://discord.com/api/v9/auth/logout",
                                           json={"provider": None, "voip_provider": None},
                                           headers={"Authorization": token}) as r:
            return r.status < 300 or r.status == 401   # 401: it was dead already
    except (aiohttp.ClientError, asyncio.TimeoutError):
        return False


class SealedToken:
    """account.PlainToken's interface, encrypted with a key only the phone's secret gives."""

    def __init__(self, path: Path, secret: str):
        self.path = path
        self._aad = path.parent.name.encode()
        key = HKDF(algorithm=SHA256(), length=32, salt=None, info=b"symbiscord token v1").derive(secret.encode())
        self._aead = AESGCM(key)

    def read(self) -> str:
        try:
            raw = self.path.read_bytes()
            return self._aead.decrypt(raw[:12], raw[12:], self._aad).decode()
        except (FileNotFoundError, InvalidTag, ValueError):
            return ""

    def write(self, token: str) -> None:
        nonce = os.urandom(12)
        _write_private(self.path, nonce + self._aead.encrypt(nonce, token.strip().encode(), self._aad))

    def forget(self) -> None:
        self.path.unlink(missing_ok=True)


class TenantAccount(Account):
    """An Account whose sign-in first needs the user's invite and a free place."""

    def __init__(self, users: "Users", uid: str, relay: Relay, token: SealedToken, make_backend):
        super().__init__(relay, token, make_backend)
        self.users, self.uid = users, uid
        if not users.qr_sign_in:     # demo and tests: never open a connection to Discord
            self.qr.start = lambda: self.qr._set(state="failed", error="No QR codes without Discord (demo).")

    async def sign_in(self, token: str) -> None:
        owner = await self.users.identify(token)
        await self.users.sign_in(self.uid, owner, lambda: super(TenantAccount, self).sign_in(token), self.sign_out)


@dataclass
class Tenant:
    uid: str
    relay: Relay
    media: MediaCache
    media_key: str       # opens this user's picture routes: QML Image sends no headers
    token: SealedToken
    seen: float


class Users:
    def __init__(self, config: Config, make_backend: Callable[[str], object]):
        self.config = config
        self.make_backend = make_backend
        self.check_token = check_with_discord   # tests and demo mode swap these two
        self.revoke = revoke_at_discord
        self.identify = discord_identity
        self.qr_sign_in = True
        self._revoking: set[asyncio.Task] = set()
        self.root = _private_dir(config.users_dir)
        self.accounts = _private_dir(self.root / "accounts")
        _private_dir(self.root / "invites")
        for media in self.accounts.glob("*/media"):     # left behind by a crash
            shutil.rmtree(media, ignore_errors=True)
        self._tenants: dict[str, Tenant] = {}
        self._guesses: dict[str, list[float]] = {}
        self._lock = asyncio.Lock()

    def offline(self) -> None:
        """Demo mode and the UI harness: nothing here may open a connection to Discord."""

        async def yes(_token: str) -> bool:
            await asyncio.sleep(0)
            return True

        async def someone(token: str) -> str:
            await asyncio.sleep(0)
            return token[:5]

        self.check_token = self.revoke = yes
        self.identify = someone
        self.qr_sign_in = False

    # ---------------------------------------------------------------- records
    def _record(self, uid: str) -> dict:
        try:
            return json.loads((self.accounts / uid / RECORD).read_text())
        except (FileNotFoundError, ValueError):
            return {}

    def _save(self, uid: str, **changes) -> None:
        folder = _private_dir(self.accounts / uid)
        _write_private(folder / RECORD, json.dumps({**self._record(uid), **changes}).encode())

    def audit(self, uid: str, event: str) -> None:
        line = f"{time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())} {uid} {event}\n"
        fd = os.open(self.root / "audit.log", os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(line)

    def _signed_in(self, but: str = "") -> int:
        return sum(1 for p in self.accounts.glob("*/" + SESSION) if p.parent.name != but)

    def _full(self) -> BackendError:
        return BackendError(503, "relay_full", "This relay is full. Ask its owner, or run your own.")

    def _admit(self, uid: str) -> dict:
        """The user's record, if they may store a token now: room, not signed in already (one
        phone never changes accounts under a sign-out), and an invite that is still good."""
        record = self._record(uid)
        if not record:
            raise _bad_invite()
        if (self.accounts / uid / SESSION).is_file():
            raise BackendError(409, "already_signed_in", "This phone is signed in already. Sign out first.")
        if self._signed_in(but=uid) >= self.config.users:
            raise self._full()
        if record.get("invite") and not _fresh(self.root / "invites" / record["invite"]):
            raise _bad_invite()
        return record

    async def sign_in(self, uid: str, owner: str, store, undo) -> None:
        """Under the same lock as sign-out. `store` keeps the token and connects; only once it
        has is the invite spent. If it fails, `undo` drops the token and the record is as it was."""
        async with self._lock:
            record = self._admit(uid)
            self._save(uid, owner=_hash("symbiscord owner v1", owner))
            try:
                await store()
            except BaseException:
                self._save(uid, owner=record.get("owner", ""))
                await undo()         # the token may have been written before the connection failed
                raise
            if record.get("invite"):
                (self.root / "invites" / record["invite"]).unlink(missing_ok=True)
                self._save(uid, invite="")
                self.audit(uid, "invite used")
            self.audit(uid, "sign-in")

    # ---------------------------------------------------------------- lookup
    def _guard(self, source: str) -> list[float]:
        now = time.monotonic()
        if len(self._guesses) > 1000:
            self._guesses = {k: v for k, v in self._guesses.items() if v and now - v[-1] < GUESS_WINDOW}
        tries = self._guesses[source] = [t for t in self._guesses.get(source, []) if now - t < GUESS_WINDOW]
        if len(tries) >= GUESSES:
            raise BackendError(429, "too_many", "Too many wrong codes. Wait a while.")
        return tries

    async def create(self, code: str, source: str) -> tuple[str, Tenant]:
        """Trade an invite for a new phone's secret. The invite is spent at sign-in, not here,
        so a phone that gave up halfway can use it again (replacing its earlier try)."""
        async with self._lock:
            tries = self._guard(source)
            invite = _invite_path(self.root, code)
            if not _fresh(invite):
                tries.append(time.monotonic())
                raise _bad_invite()
            if self._signed_in() >= self.config.users:
                raise self._full()
            for path in sorted(self.accounts.iterdir()):
                if self._record(path.name).get("invite") == invite.name:
                    await self._delete(path.name)
            secret = secrets.token_urlsafe(32)
            self._save(_user_id(secret), invite=invite.name)
            tenant = self._build(secret)
            self._tenants[tenant.uid] = tenant
            return secret, tenant

    async def resolve(self, secret: str) -> Tenant | None:
        if not SECRET_RE.match(secret or ""):
            return None
        uid = _user_id(secret)
        tenant = self._tenants.get(uid)
        if tenant is None:
            async with self._lock:
                tenant = self._tenants.get(uid)
                if tenant is None:
                    if not self._record(uid):
                        return None
                    tenant = self._build(secret)        # saved before the relay restarted
                    await tenant.relay.account.start()
                    self._tenants[uid] = tenant         # only now: others must not see it half started
        self._touch(tenant)
        return tenant

    def by_media(self, key: str) -> Tenant | None:
        for tenant in self._tenants.values():
            if key and hmac.compare_digest(tenant.media_key.encode(), key.encode()):
                return tenant
        return None

    # ---------------------------------------------------------------- lifecycle
    def _build(self, secret: str) -> Tenant:
        uid = _user_id(secret)
        folder = self.accounts / uid
        relay = Relay(self.config, Store(":memory:"), LoggedOut())
        token = SealedToken(folder / SESSION, secret)
        relay.account = TenantAccount(self, uid, relay, token, self.make_backend)
        relay.account.check_token = self.check_token
        media_key = hmac.new(secret.encode(), b"symbiscord media v1", hashlib.sha256).hexdigest()[:32]
        media = MediaCache(_private_dir(folder) / "media")
        return Tenant(uid, relay, media, media_key, token, time.time())

    def _touch(self, tenant: Tenant) -> None:
        tenant.seen = now = time.time()
        record = self.accounts / tenant.uid / RECORD
        # Against the file's own time: a phone that polls all day is never "an hour since last seen".
        if record.is_file() and now - record.stat().st_mtime > TOUCH_EVERY:
            os.utime(record)

    async def _unload(self, uid: str) -> None:
        tenant = self._tenants.pop(uid, None)
        if tenant is None:
            return
        tenant.relay.tree_changed()          # wakes its long-polls
        await tenant.relay.account.qr.stop()
        await tenant.relay.backend.stop()
        await tenant.media.close()
        tenant.relay.store.close()

    async def _delete(self, uid: str) -> None:
        await self._unload(uid)
        # These two are what a phone's secret opens. They go first, and failing to remove them
        # is an error: the rest of the folder is only tidying.
        for name in (SESSION, RECORD):
            (self.accounts / uid / name).unlink(missing_ok=True)
        shutil.rmtree(self.accounts / uid, ignore_errors=True)

    def _same_owner(self, uid: str) -> list[str]:
        """This user and every other phone signed in to the same Discord account."""
        owner = self._record(uid).get("owner")
        return [uid] + [p.name for p in sorted(self.accounts.iterdir())
                        if owner and p.name != uid and self._record(p.name).get("owner") == owner]

    async def _end(self, uid: str) -> tuple[str, bool]:
        """Remove one phone's account. Its token, and whether one was left that can't be read."""
        other = self._tenants.get(uid)
        token = other.token.read() if other else ""
        if other:
            await other.relay.account.sign_out()     # stop using it before it is revoked
        # Sealed with a secret no one has shown since the relay restarted.
        unread = not other and (self.accounts / uid / SESSION).is_file()
        await self._delete(uid)
        self.audit(uid, "sign-out")
        return token, unread

    async def _revoke_all(self, tokens: list[str]) -> bool:
        """True if Discord ended every token in time. A slow one carries on in the background."""
        if not tokens:
            return True
        tasks = [asyncio.ensure_future(self.revoke(token)) for token in tokens]
        for task in tasks:
            self._revoking.add(task)
            task.add_done_callback(self._revoking.discard)
        done, late = await asyncio.wait(tasks, timeout=REVOKE_WAIT)
        return not late and all(task.result() for task in done)

    async def sign_out(self, tenant: Tenant) -> dict:
        """Ends the whole Discord account on this relay: every phone signed in to it, so that a
        phone that was lost or a secret that leaked can be stopped from any other."""
        async with self._lock:
            ended = [await self._end(uid) for uid in self._same_owner(tenant.uid)]
        # Outside the lock: a slow Discord must not stall everyone else.
        revoked = await self._revoke_all([token for token, _ in ended if token])
        return {"signed_in": False, "session_ended": True, "revoked": revoked and not any(u for _, u in ended)}

    async def _sweep_account(self, folder: Path, now: float) -> None:
        uid = folder.name
        tenant = self._tenants.get(uid)
        record = folder / RECORD
        saved = record.stat().st_mtime if record.is_file() else 0
        if not (folder / SESSION).is_file():
            if now - (tenant.seen if tenant else saved) > PENDING_TTL:
                await self._delete(uid)
        elif now - max(saved, tenant.seen if tenant else 0) > self.config.idle_days * 86400:
            await self._delete(uid)
            self.audit(uid, "account forgotten")
        elif (folder / "media").is_dir():
            MediaCache(folder / "media").sweep(MEDIA_DAYS)

    async def sweep(self) -> None:
        """Hourly: forget idle accounts, abandoned sign-ins, old invites and old pictures."""
        async with self._lock:
            now = time.time()
            for folder in sorted(self.accounts.iterdir()):
                await self._sweep_account(folder, now)
            for invite in (self.root / "invites").iterdir():
                if not _fresh(invite):
                    invite.unlink(missing_ok=True)

    async def close(self) -> None:
        async with self._lock:
            for uid in list(self._tenants):
                await self._unload(uid)
                shutil.rmtree(self.accounts / uid / "media", ignore_errors=True)
