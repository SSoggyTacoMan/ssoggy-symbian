"""SQLite storage. One connection, used from the event loop; every call is short."""

from __future__ import annotations

import hashlib
import json
import os

from . import signing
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
CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT NOT NULL);
-- Signs of ban risk, kept 30 days: disconnect, logout, refused (a 429 from our own limits).
CREATE TABLE IF NOT EXISTS watch (user_id INTEGER NOT NULL, ts INTEGER NOT NULL, kind TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS watch_user ON watch (user_id, ts);
"""

# Columns added after the first release: (table, column, definition). Added on start when missing.
MIGRATIONS = [
    ("users", "open_signup", "INTEGER NOT NULL DEFAULT 0"),   # joined without an invite (RELAY_SIGNUP=open)
    ("users", "signup_ip", "TEXT"),
    ("users", "ever_ready", "INTEGER NOT NULL DEFAULT 0"),    # has been linked at least once
    ("chats", "marked_unread", "INTEGER NOT NULL DEFAULT 0"), # "Mark as unread" from the phone
    ("messages", "reactions", "TEXT NOT NULL DEFAULT '{}'"),   # JSON {reactor: emoji}; "me" is this account
    ("messages", "edited", "INTEGER NOT NULL DEFAULT 0"),
    ("messages", "extra", "TEXT NOT NULL DEFAULT ''"),     # JSON: kind/video/file/location/contact/poll/mentions (W5)
    ("messages", "preview", "TEXT NOT NULL DEFAULT ''"),   # JSON link preview {url,title,desc,thumb} (W5)
    ("messages", "starred", "INTEGER NOT NULL DEFAULT 0"),  # when this user starred it (W6); local, never sent to WhatsApp
    ("users", "phone", "TEXT NOT NULL DEFAULT ''"),            # the linked number, digits only
    ("users", "last_hook", "INTEGER NOT NULL DEFAULT 0"),      # when OpenWA last posted a webhook for this user
    ("users", "slow", "INTEGER NOT NULL DEFAULT 0"),           # slow mode: stricter send limits (admin slow)
    ("users", "sign_id", "TEXT"),                              # signing.sign_id(key): names the key in signed requests
    ("users", "sign_key", "TEXT NOT NULL DEFAULT ''"),         # hex signing.sign_secret(key); empty until the key is seen
    ("chats", "archived", "INTEGER NOT NULL DEFAULT 0"),      # archived in WhatsApp: listed apart
]

INVITE_TTL = 7 * 86400
INVITE_DIGITS = 9  # digits only: the N8's portrait keypad types them fastest


def hash_key(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


class DB:
    def __init__(self, path: Path | str):
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
            try:
                os.chmod(Path(path).parent, 0o700)  # the data dir also holds decrypted media
            except OSError:
                pass
        self.conn = sqlite3.connect(str(path), check_same_thread=False, isolation_level=None)
        if str(path) != ":memory:":
            os.chmod(path, 0o600)  # holds hook secrets and key hashes: treat it like .env
        self.conn.row_factory = sqlite3.Row
        self.lock = threading.RLock()
        with self.lock:
            self.conn.executescript(SCHEMA)
            for table, col, definition in MIGRATIONS:
                have = {r["name"] for r in self.conn.execute(f"PRAGMA table_info({table})")}
                if col not in have:
                    self.conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {definition}")
            self.conn.execute("UPDATE users SET ever_ready=1 WHERE state='ready' AND ever_ready=0")
            self.conn.execute("CREATE INDEX IF NOT EXISTS users_sign ON users (sign_id)")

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

    def changed(self, sql: str, args: Iterable[Any] = ()) -> int:
        """Rows an UPDATE/DELETE touched (x() returns lastrowid first, which an UPDATE leaves stale)."""
        with self.lock:
            return self.conn.execute(sql, tuple(args)).rowcount

    # -- users -----------------------------------------------------------
    def issue(self, name: str, open_signup: bool = False, signup_ip: str | None = None) -> str:
        key = "bc_" + secrets.token_urlsafe(24)
        self.x(
            "INSERT INTO users (name, key_hash, hook_secret, created, open_signup, signup_ip, sign_id, sign_key) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (name, hash_key(key), secrets.token_hex(32), int(time.time()), 1 if open_signup else 0, signup_ip,
             signing.sign_id(key), signing.sign_secret(key).hex()),
        )
        return key

    def new_key(self, uid: int) -> str:
        """A fresh key for an existing user (lost phone, invite or pairing again): the old key stops working."""
        key = "bc_" + secrets.token_urlsafe(24)
        self.x("UPDATE users SET key_hash=?, sign_id=?, sign_key=? WHERE id=?",
               (hash_key(key), signing.sign_id(key), signing.sign_secret(key).hex(), uid))
        return key

    def user_by_sign_id(self, sid: str) -> sqlite3.Row | None:
        return self.one("SELECT * FROM users WHERE sign_id=? AND revoked=0", (sid,))

    def signup(self, ip: str) -> tuple[str, str]:
        """A phone joining an open server: a generated name ('phone-3fa9c2') and a fresh key."""
        with self.lock:
            while True:
                name = "phone-" + secrets.token_hex(3)
                if not self.user_by_name(name):
                    return name, self.issue(name, open_signup=True, signup_ip=ip)

    def active_users(self) -> int:
        # revoked=2: being cleaned up, may still be restored, so it keeps its seat until cleanup ends
        return self.one("SELECT COUNT(*) AS n FROM users WHERE revoked IN (0,2)")["n"]

    def recent_signups(self, since: int) -> int:
        return self.one("SELECT COUNT(*) AS n FROM users WHERE open_signup=1 AND created>?", (since,))["n"]

    def recent_signups_from(self, ip: str, since: int) -> int:
        return self.one("SELECT COUNT(*) AS n FROM users WHERE signup_ip=? AND created>?", (ip, since))["n"]

    def stale_signups(self, older_than: int) -> list[sqlite3.Row]:
        """Open sign-ups that never finished linking: they hold a gateway session for nothing."""
        return self.q("SELECT * FROM users WHERE open_signup=1 AND ever_ready=0 AND revoked IN (0,2) AND state!='ready' AND created<?",
                      (older_than,))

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
            return u["name"], self.new_key(u["id"])

    def user_by_key(self, key: str) -> sqlite3.Row | None:
        if not key:
            return None
        u = self.one("SELECT * FROM users WHERE key_hash=? AND revoked=0", (hash_key(key),))
        if u is not None and not u["sign_key"]:
            # A key from before signed requests: learn its signing secret the first time it is used.
            self.x("UPDATE users SET sign_id=?, sign_key=? WHERE id=?",
                   (signing.sign_id(key), signing.sign_secret(key).hex(), u["id"]))
            u = self.user(u["id"])
        return u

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

    # -- meta: small server-wide settings the admin CLI can change while the relay runs ---------
    def meta(self, k: str, default: str = "") -> str:
        r = self.one("SELECT v FROM meta WHERE k=?", (k,))
        return r["v"] if r else default

    def set_meta(self, k: str, v: str) -> None:
        self.x("INSERT INTO meta (k, v) VALUES (?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", (k, v))

    def watch(self, uid: int, kind: str, now: int | None = None) -> None:
        self.x("INSERT INTO watch (user_id, ts, kind) VALUES (?,?,?)", (uid, int(now or time.time()), kind))

    def watch_counts(self, uid: int, since: int) -> dict[str, int]:
        rows = self.q("SELECT kind, COUNT(*) AS n FROM watch WHERE user_id=? AND ts>? GROUP BY kind", (uid, since))
        return {r["kind"]: r["n"] for r in rows}

    def checkpoint(self) -> None:
        """Fold the write-ahead log into the database file: called on shutdown, and before a backup."""
        with self.lock:
            self.conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")

    def backup_to(self, dest: Path | str, slim: bool = False) -> None:
        """A consistent copy while the relay runs (SQLite online backup). slim: without the message
        cache and event log, which the relay can fetch again."""
        dest = Path(dest)
        tmp = dest.with_name(dest.name + ".part")
        tmp.unlink(missing_ok=True)
        out = sqlite3.connect(str(tmp))
        try:
            with self.lock:
                self.conn.backup(out)
            if slim:
                out.executescript("DELETE FROM messages; DELETE FROM events; DELETE FROM deliveries; VACUUM;")
            out.execute("PRAGMA journal_mode=DELETE")
            out.commit()
        finally:
            out.close()
        tmp.chmod(0o600)  # holds hook secrets and key hashes: treat it like .env
        tmp.replace(dest)

    def prune(self, now: int) -> None:
        self.x("UPDATE users SET signup_ip=NULL WHERE signup_ip IS NOT NULL AND created<=?", (now - 86400,))
        self.x("DELETE FROM events WHERE ts<?", (now - 7 * 86400,))
        self.x("DELETE FROM sends WHERE ts<?", (now - 2 * 86400,))
        self.x("DELETE FROM deliveries WHERE ts<?", (now - 86400,))
        self.x("DELETE FROM strikes WHERE ts<?", (now - 7 * 86400,))  # cooldowns only look back 10 min
        self.x("DELETE FROM watch WHERE ts<?", (now - 30 * 86400,))
