"""SQLite storage. One connection, used from the event loop; every call is short."""

from __future__ import annotations

import hashlib
import json
import secrets
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any, Iterable

SCHEMA = """
PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS users (
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL UNIQUE,
  key_hash TEXT NOT NULL UNIQUE,
  session_id TEXT,
  hook_secret TEXT NOT NULL,
  state TEXT NOT NULL DEFAULT 'unlinked',
  created INTEGER NOT NULL,
  revoked INTEGER NOT NULL DEFAULT 0,
  cooldown_until INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS chats (
  user_id INTEGER NOT NULL,
  id TEXT NOT NULL,
  name TEXT NOT NULL DEFAULT '',
  kind TEXT NOT NULL DEFAULT 'individual',
  ts INTEGER NOT NULL DEFAULT 0,
  snippet TEXT NOT NULL DEFAULT '',
  snippet_type TEXT NOT NULL DEFAULT 'text',
  snippet_from_me INTEGER NOT NULL DEFAULT 0,
  unread INTEGER NOT NULL DEFAULT 0,
  muted INTEGER NOT NULL DEFAULT 0,
  hidden INTEGER NOT NULL DEFAULT 0,
  history_full INTEGER NOT NULL DEFAULT 0,
  fetched INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY (user_id, id)
);
CREATE TABLE IF NOT EXISTS messages (
  user_id INTEGER NOT NULL,
  id TEXT NOT NULL,
  chat_id TEXT NOT NULL,
  from_me INTEGER NOT NULL,
  author TEXT NOT NULL DEFAULT '',
  author_name TEXT NOT NULL DEFAULT '',
  type TEXT NOT NULL,
  body TEXT NOT NULL DEFAULT '',
  ts INTEGER NOT NULL,
  ack TEXT NOT NULL DEFAULT '',
  client_id TEXT,
  mime TEXT NOT NULL DEFAULT '',
  quoted TEXT NOT NULL DEFAULT '',
  deleted INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY (user_id, id)
);
CREATE INDEX IF NOT EXISTS messages_chat ON messages (user_id, chat_id, ts);
CREATE UNIQUE INDEX IF NOT EXISTS messages_client ON messages (user_id, client_id) WHERE client_id IS NOT NULL;
CREATE TABLE IF NOT EXISTS events (
  seq INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL,
  kind TEXT NOT NULL,
  payload TEXT NOT NULL,
  ts INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS events_user ON events (user_id, seq);
CREATE TABLE IF NOT EXISTS sends (user_id INTEGER NOT NULL, ts REAL NOT NULL);
CREATE INDEX IF NOT EXISTS sends_user ON sends (user_id, ts);
CREATE TABLE IF NOT EXISTS strikes (user_id INTEGER NOT NULL, ts INTEGER NOT NULL, reason TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS deliveries (id TEXT PRIMARY KEY, ts INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS invites (code_hash TEXT PRIMARY KEY, name TEXT NOT NULL, expires INTEGER NOT NULL);
"""

INVITE_TTL = 7 * 86400
INVITE_DIGITS = 9  # digits only: the N8's portrait keypad types them fastest


def hash_key(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


class DB:
    def __init__(self, path: Path | str):
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(path), check_same_thread=False, isolation_level=None)
        self.conn.row_factory = sqlite3.Row
        self.lock = threading.RLock()
        with self.lock:
            self.conn.executescript(SCHEMA)

    # -- low level -------------------------------------------------------
    def q(self, sql: str, args: Iterable[Any] = ()) -> list[sqlite3.Row]:
        with self.lock:
            return self.conn.execute(sql, tuple(args)).fetchall()

    def one(self, sql: str, args: Iterable[Any] = ()) -> sqlite3.Row | None:
        rows = self.q(sql, args)
        return rows[0] if rows else None

    def x(self, sql: str, args: Iterable[Any] = ()) -> int:
        with self.lock:
            cur = self.conn.execute(sql, tuple(args))
            return cur.lastrowid or cur.rowcount

    # -- users -----------------------------------------------------------
    def issue(self, name: str) -> str:
        key = "bc_" + secrets.token_urlsafe(24)
        self.x(
            "INSERT INTO users (name, key_hash, hook_secret, created) VALUES (?,?,?,?)",
            (name, hash_key(key), secrets.token_hex(32), int(time.time())),
        )
        return key

    # -- invites: a short one-time code the admin hands out instead of the long key ---------
    def invite(self, name: str) -> str:
        """For a new name, or an existing user who needs their phone set up again (lost key)."""
        code = "".join(secrets.choice("0123456789") for _ in range(INVITE_DIGITS))
        self.x("DELETE FROM invites WHERE name=?", (name,))  # only the newest code works
        self.x("INSERT INTO invites (code_hash, name, expires) VALUES (?,?,?)",
               (hash_key(code), name, int(time.time()) + INVITE_TTL))
        return code

    def redeem(self, code: str) -> tuple[str, str] | None:
        """One-time: returns (name, key) and deletes the invite. An existing user gets a fresh key
        (the old one stops working); their WhatsApp link stays."""
        code = "".join(ch for ch in code if ch.isdigit())
        if len(code) != INVITE_DIGITS:
            return None
        with self.lock:
            inv = self.one("SELECT * FROM invites WHERE code_hash=? AND expires>?", (hash_key(code), int(time.time())))
            if not inv:
                return None
            self.x("DELETE FROM invites WHERE code_hash=?", (inv["code_hash"],))
            u = self.user_by_name(inv["name"])
            if u is None:
                return inv["name"], self.issue(inv["name"])
            if u["revoked"]:
                return None
            key = "bc_" + secrets.token_urlsafe(24)
            self.x("UPDATE users SET key_hash=? WHERE id=?", (hash_key(key), u["id"]))
            return u["name"], key

    def user_by_key(self, key: str) -> sqlite3.Row | None:
        if not key:
            return None
        return self.one("SELECT * FROM users WHERE key_hash=? AND revoked=0", (hash_key(key),))

    def user(self, uid: int) -> sqlite3.Row | None:
        return self.one("SELECT * FROM users WHERE id=?", (uid,))

    def user_by_name(self, name: str) -> sqlite3.Row | None:
        return self.one("SELECT * FROM users WHERE name=?", (name,))

    def is_active(self, uid: int) -> bool:
        return self.one("SELECT 1 FROM users WHERE id=? AND revoked=0", (uid,)) is not None

    # -- events ----------------------------------------------------------
    def add_event(self, uid: int, kind: str, payload: dict) -> int:
        return self.x(
            "INSERT INTO events (user_id, kind, payload, ts) VALUES (?,?,?,?)",
            (uid, kind, json.dumps(payload, separators=(",", ":")), int(time.time())),
        )

    def events_since(self, uid: int, since: int, limit: int = 200) -> list[dict]:
        rows = self.q(
            "SELECT seq, kind, payload FROM events WHERE user_id=? AND seq>? ORDER BY seq LIMIT ?",
            (uid, since, limit),
        )
        return [{"seq": r["seq"], "kind": r["kind"], "data": json.loads(r["payload"])} for r in rows]

    def last_seq(self, uid: int) -> int:
        r = self.one("SELECT MAX(seq) AS s FROM events WHERE user_id=?", (uid,))
        return int(r["s"] or 0) if r else 0

    def prune(self, now: int) -> None:
        self.x("DELETE FROM events WHERE ts<?", (now - 7 * 86400,))
        self.x("DELETE FROM sends WHERE ts<?", (now - 2 * 86400,))
        self.x("DELETE FROM deliveries WHERE ts<?", (now - 86400,))
