"""SQLite: the Magister account, paired phones, cached answers, the event log and small settings.

Single-process and small, so plain synchronous sqlite3 keeps the code obvious. The file is
0600 in a 0700 directory. Tokens and pending logins go through the Vault, which encrypts
them when SYMMAGISTER_SECRET_KEY is set.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import secrets
import sqlite3
import time
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

SCHEMA = """
CREATE TABLE IF NOT EXISTS accounts (
    id                  INTEGER PRIMARY KEY,
    label               TEXT NOT NULL DEFAULT '',
    tenant              TEXT NOT NULL,
    api_base            TEXT NOT NULL,
    person_id           INTEGER NOT NULL,
    person_name         TEXT NOT NULL DEFAULT '',
    children_json       TEXT NOT NULL DEFAULT '[]',
    permissions_json    TEXT NOT NULL DEFAULT '{}',
    access_token        TEXT NOT NULL,
    expires_at          INTEGER NOT NULL,
    refresh_token       TEXT NOT NULL,
    refresh_obtained_at INTEGER NOT NULL,
    state               TEXT NOT NULL CHECK (state IN ('ok', 'needs_login', 'error')),
    last_error          TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS devices (
    id           INTEGER PRIMARY KEY,
    name         TEXT NOT NULL,
    token_hash   TEXT NOT NULL UNIQUE,
    created_at   INTEGER NOT NULL,
    last_seen_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS cache (
    key        TEXT PRIMARY KEY,
    payload    TEXT NOT NULL,
    fetched_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS events (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    type       TEXT NOT NULL,
    payload    TEXT NOT NULL,
    created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS kv (
    k TEXT PRIMARY KEY,
    v TEXT NOT NULL
);
"""

KEEP_EVENTS = 500
CACHE_DAYS = 30            # an answer nobody refreshed for this long is dropped
MAX_CACHED = 400           # answers kept; every search is one. Grade weights don't count: those take a call each
ACCOUNT_ID = 1             # one Magister account per relay; signing in again replaces it


class VaultError(Exception):
    """A stored secret can't be read: the key is missing or isn't the one it was written with."""


class Vault:
    """Seals short secrets for the database. Without a key it only marks them as plain text."""

    def __init__(self, secret_key: str, salt: bytes):
        self._fernet = None
        if secret_key:
            key = hashlib.scrypt(secret_key.encode(), salt=salt, n=2 ** 14, r=8, p=1, dklen=32)
            self._fernet = Fernet(base64.urlsafe_b64encode(key))

    def seal(self, text: str) -> str:
        if self._fernet:
            return "enc:" + self._fernet.encrypt(text.encode()).decode()
        return "raw:" + text

    def open(self, sealed: str) -> str:
        kind, _, body = sealed.partition(":")
        if kind == "raw":
            return body
        if not self._fernet:
            raise VaultError("SYMMAGISTER_SECRET_KEY is needed to read the stored login")
        try:
            return self._fernet.decrypt(body.encode()).decode()
        except InvalidToken:
            raise VaultError("SYMMAGISTER_SECRET_KEY is not the key the stored login was saved with") from None


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class Store:
    def __init__(self, path: Path | str, secret_key: str = "", clock=time.time):
        self.clock = clock
        if str(path) != ":memory:":
            path = Path(path)
            path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            # Created owner-only before SQLite opens it; its -wal and -shm files copy the mode.
            os.close(os.open(path, os.O_CREAT | os.O_RDWR, 0o600))
            os.chmod(path, 0o600)
        self.db = sqlite3.connect(str(path))
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=NORMAL")
        self.db.execute("PRAGMA secure_delete=ON")      # a forgotten token is overwritten, not just unlinked
        self.prepare(secret_key)

    def prepare(self, secret_key: str = "") -> None:
        self.db.executescript(SCHEMA)
        salt = self.kv_get("vault_salt")
        if salt is None:
            salt = secrets.token_hex(16)
            self.kv_set("vault_salt", salt)
        self.vault = Vault(secret_key, bytes.fromhex(salt))
        self.db.commit()

    def close(self) -> None:
        self.db.close()

    def now(self) -> int:
        return int(self.clock())

    # ---------------------------------------------------------------- account
    def account(self) -> dict | None:
        """The signed-in account without its tokens (see `tokens`)."""
        row = self.db.execute(
            "SELECT label, tenant, api_base, person_id, person_name, children_json, permissions_json, expires_at,"
            " state, last_error FROM accounts WHERE id=?", (ACCOUNT_ID,)).fetchone()
        if row is None:
            return None
        acc = dict(row)
        acc["children"] = json.loads(acc.pop("children_json"))
        acc["permissions"] = json.loads(acc.pop("permissions_json"))
        return acc

    def tokens(self) -> tuple[str, str, int] | None:
        """(access token, refresh token, expires_at). Raises VaultError if they can't be decrypted."""
        row = self.db.execute("SELECT access_token, refresh_token, expires_at FROM accounts WHERE id=?",
                              (ACCOUNT_ID,)).fetchone()
        if row is None:
            return None
        return self.vault.open(row[0]), self.vault.open(row[1]), row[2]

    def save_account(self, *, tenant: str, api_base: str, person_id: int, person_name: str, children: list[dict],
                     permissions: dict, access_token: str, refresh_token: str, expires_at: int) -> None:
        """Sign in. Another person's (or school's) cached answers go away first."""
        old = self.account()
        with self.db:
            if old and (old["tenant"], old["person_id"]) != (tenant, person_id):
                self.db.execute("DELETE FROM cache")
                self.db.execute("DELETE FROM events")
            self.db.execute(
                "INSERT OR REPLACE INTO accounts (id, label, tenant, api_base, person_id, person_name, children_json,"
                " permissions_json, access_token, expires_at, refresh_token, refresh_obtained_at, state)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'ok')",
                (ACCOUNT_ID, person_name, tenant, api_base, person_id, person_name, json.dumps(children),
                 json.dumps(permissions), self.vault.seal(access_token), expires_at, self.vault.seal(refresh_token),
                 self.now()))

    def save_profile(self, person_name: str, children: list[dict], permissions: dict) -> None:
        with self.db:
            self.db.execute("UPDATE accounts SET person_name=?, children_json=?, permissions_json=? WHERE id=?",
                            (person_name, json.dumps(children), json.dumps(permissions), ACCOUNT_ID))

    def save_tokens(self, access_token: str, refresh_token: str, expires_at: int) -> None:
        """One transaction: a rotated refresh token is never lost next to a new access token."""
        with self.db:
            self.db.execute(
                "UPDATE accounts SET access_token=?, refresh_token=?, expires_at=?, refresh_obtained_at=?, state='ok',"
                " last_error='' WHERE id=?",
                (self.vault.seal(access_token), self.vault.seal(refresh_token), expires_at, self.now(), ACCOUNT_ID))

    def set_state(self, state: str, error: str = "") -> None:
        with self.db:
            self.db.execute("UPDATE accounts SET state=?, last_error=? WHERE id=?", (state, error, ACCOUNT_ID))

    def forget_account(self) -> None:
        with self.db:
            for table in ("accounts", "cache", "events"):
                self.db.execute(f"DELETE FROM {table}")
        self.db.execute("PRAGMA wal_checkpoint(TRUNCATE)")

    # ---------------------------------------------------------------- phones
    def add_device(self, name: str, token: str = "") -> str:
        """A new phone. Its token is returned once and only its hash is kept."""
        token = token or secrets.token_urlsafe(32)
        with self.db:
            self.db.execute("INSERT INTO devices (name, token_hash, created_at, last_seen_at) VALUES (?, ?, ?, ?)",
                            (name, token_hash(token), self.now(), self.now()))
        return token

    def device(self, token: str) -> dict | None:
        """The phone this token belongs to, marked as seen now."""
        row = self.db.execute("SELECT id, name, last_seen_at FROM devices WHERE token_hash=?",
                              (token_hash(token),)).fetchone()
        if row is None:
            return None
        if self.now() - row["last_seen_at"] >= 60:      # once a minute is plenty; a write per poll is not
            with self.db:
                self.db.execute("UPDATE devices SET last_seen_at=? WHERE id=?", (self.now(), row["id"]))
        return dict(row)

    def devices(self) -> list[dict]:
        return [dict(r) for r in self.db.execute(
            "SELECT id, name, created_at, last_seen_at FROM devices ORDER BY created_at, id")]

    def remove_device(self, device_id: int) -> bool:
        with self.db:
            return self.db.execute("DELETE FROM devices WHERE id=?", (device_id,)).rowcount > 0

    def device_exists(self, device_id: int) -> bool:
        return self.db.execute("SELECT 1 FROM devices WHERE id=?", (device_id,)).fetchone() is not None

    def seen_since(self, seconds: int) -> bool:
        """Has any phone talked to the relay in the last `seconds`?"""
        row = self.db.execute("SELECT MAX(last_seen_at) FROM devices").fetchone()
        return row[0] is not None and self.now() - row[0] <= seconds

    # ---------------------------------------------------------------- cache
    def cache_get(self, key: str) -> tuple[dict, int] | None:
        row = self.db.execute("SELECT payload, fetched_at FROM cache WHERE key=?", (key,)).fetchone()
        return (json.loads(row[0]), row[1]) if row else None

    def cache_put(self, key: str, payload: dict, fetched_at: int | None = None) -> None:
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO cache (key, payload, fetched_at) VALUES (?, ?, ?)",
                            (key, json.dumps(payload, separators=(",", ":")),
                             self.now() if fetched_at is None else fetched_at))
            self.db.execute("DELETE FROM cache WHERE key NOT LIKE 'columns:%' AND rowid NOT IN (SELECT rowid FROM cache "
                            "WHERE key NOT LIKE 'columns:%' ORDER BY fetched_at DESC, rowid DESC LIMIT ?)", (MAX_CACHED,))

    def cache_keys(self, prefix: str) -> list[str]:
        return [r[0] for r in self.db.execute("SELECT key FROM cache WHERE substr(key, 1, ?)=?",
                                              (len(prefix), prefix))]

    def cache_drop(self, prefix: str) -> None:
        """Forget every cached answer whose key starts with `prefix`."""
        with self.db:
            self.db.execute("DELETE FROM cache WHERE substr(key, 1, ?)=?", (len(prefix), prefix))

    def sweep(self) -> None:
        """Drop old cached answers and all but the newest events."""
        with self.db:
            self.db.execute("DELETE FROM cache WHERE fetched_at<?", (self.now() - CACHE_DAYS * 86400,))
            self.db.execute("DELETE FROM events WHERE id<=(SELECT MAX(id) FROM events)-?", (KEEP_EVENTS,))
            self.db.execute("DELETE FROM kv WHERE k LIKE 'sent:%' AND CAST(substr(v, instr(v, ' ') + 1) AS INTEGER)<?",
                            (self.now() - 86400,))

    # ---------------------------------------------------------------- events
    def add_event(self, etype: str, payload: dict) -> int:
        with self.db:
            return self.db.execute("INSERT INTO events (type, payload, created_at) VALUES (?, ?, ?)",
                                   (etype, json.dumps(payload, separators=(",", ":")), self.now())).lastrowid

    def events_after(self, since: int, limit: int = 100) -> list[dict]:
        return [{"id": r[0], "type": r[1], "data": json.loads(r[2]), "created_at": r[3]} for r in self.db.execute(
            "SELECT id, type, payload, created_at FROM events WHERE id>? ORDER BY id LIMIT ?", (since, limit))]

    def event_bounds(self) -> tuple[int, int]:
        """(oldest id still kept, newest id ever given out). AUTOINCREMENT never reuses an id."""
        oldest = self.db.execute("SELECT MIN(id) FROM events").fetchone()[0]
        row = self.db.execute("SELECT seq FROM sqlite_sequence WHERE name='events'").fetchone()
        newest = row[0] if row else 0
        return (newest + 1 if oldest is None else oldest), newest

    # ---------------------------------------------------------------- settings
    def kv_get(self, key: str) -> str | None:
        row = self.db.execute("SELECT v FROM kv WHERE k=?", (key,)).fetchone()
        return row[0] if row else None

    def kv_set(self, key: str, value: str) -> None:
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO kv (k, v) VALUES (?, ?)", (key, value))

    def kv_delete(self, key: str) -> None:
        with self.db:
            self.db.execute("DELETE FROM kv WHERE k=?", (key,))

    def kv_items(self, prefix: str) -> list[tuple[str, str]]:
        return [(r[0], r[1]) for r in self.db.execute("SELECT k, v FROM kv WHERE substr(k, 1, ?)=?",
                                                      (len(prefix), prefix))]
