"""SQLite message cache, read markers, user cache and small key/value settings.

Single-user, single-process: plain synchronous sqlite3 is plenty fast and keeps the code
obvious. A message's key is (channel, ts); `sk` is ids.ts_key(ts), an integer that orders
correctly. Thread replies are cached too (for /thread) but only rows with `in_channel=1`
(top-level messages and replies also sent to the channel) make up a channel's history.
"""

from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path

from .ids import ts_key

SCHEMA = """
CREATE TABLE IF NOT EXISTS messages (
    channel_id  TEXT    NOT NULL,
    ts          TEXT    NOT NULL,
    sk          INTEGER NOT NULL,
    thread_ts   TEXT    NOT NULL DEFAULT '',
    in_channel  INTEGER NOT NULL DEFAULT 1,
    author_id   TEXT    NOT NULL,
    mine        INTEGER NOT NULL DEFAULT 0,
    highlight   INTEGER NOT NULL DEFAULT 0,
    deleted     INTEGER NOT NULL DEFAULT 0,
    data        TEXT    NOT NULL,
    PRIMARY KEY (channel_id, ts)
);
CREATE INDEX IF NOT EXISTS messages_by_channel ON messages(channel_id, in_channel, sk);
CREATE INDEX IF NOT EXISTS messages_by_thread ON messages(channel_id, thread_ts, sk);
CREATE TABLE IF NOT EXISTS read_state (
    channel_id  TEXT PRIMARY KEY,
    last_read   TEXT NOT NULL,
    sk          INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS users (
    id       TEXT PRIMARY KEY,
    data     TEXT NOT NULL,
    updated  REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS kv (
    k TEXT PRIMARY KEY,
    v TEXT NOT NULL
);
"""

KEEP_PER_CHANNEL = 500


class Store:
    def __init__(self, path: Path | str):
        self.db = sqlite3.connect(str(path))
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=NORMAL")
        self.db.executescript(SCHEMA)
        self.db.commit()

    def close(self) -> None:
        self.db.close()

    def reset(self) -> None:
        """Forget everything (another account signed in)."""
        self.db.executescript("DELETE FROM messages; DELETE FROM read_state; DELETE FROM users; DELETE FROM kv;")
        self.db.commit()

    # ---- messages -------------------------------------------------------
    def put(self, msg: dict, commit: bool = True) -> None:
        thread = msg.get("thread_ts") or ""
        in_channel = 1 if (not thread or thread == msg["id"] or msg.get("subtype") == "thread_broadcast") else 0
        self.db.execute(
            "INSERT OR REPLACE INTO messages(channel_id, ts, sk, thread_ts, in_channel, author_id, mine, highlight,"
            " deleted, data) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, ?)",
            (
                msg["channel"],
                msg["id"],
                ts_key(msg["id"]),
                thread,
                in_channel,
                msg["author"]["id"] or "",
                1 if msg.get("mine") else 0,
                1 if msg.get("highlight") else 0,
                json.dumps(msg, separators=(",", ":")),
            ),
        )
        if commit:
            self.db.commit()

    def put_many(self, msgs: list[dict]) -> None:
        for m in msgs:
            self.put(m, commit=False)
        self.db.commit()

    def get(self, channel_id: str, ts: str) -> dict | None:
        row = self.db.execute(
            "SELECT data FROM messages WHERE channel_id=? AND ts=? AND deleted=0", (channel_id, ts)
        ).fetchone()
        return json.loads(row[0]) if row else None

    def mark_deleted(self, channel_id: str, ts: str) -> None:
        self.db.execute("UPDATE messages SET deleted=1 WHERE channel_id=? AND ts=?", (channel_id, ts))
        self.db.commit()

    def _rows(self, sql: str, args: tuple) -> list[dict]:
        return [json.loads(r[0]) for r in self.db.execute(sql, args).fetchall()]

    def latest(self, channel_id: str, limit: int) -> list[dict]:
        rows = self._rows(
            "SELECT data FROM messages WHERE channel_id=? AND in_channel=1 AND deleted=0 ORDER BY sk DESC LIMIT ?",
            (channel_id, limit),
        )
        return list(reversed(rows))

    def after(self, channel_id: str, ts: str, limit: int) -> list[dict]:
        return self._rows(
            "SELECT data FROM messages WHERE channel_id=? AND in_channel=1 AND deleted=0 AND sk>? ORDER BY sk ASC LIMIT ?",
            (channel_id, ts_key(ts), limit),
        )

    def before(self, channel_id: str, ts: str, limit: int) -> list[dict]:
        rows = self._rows(
            "SELECT data FROM messages WHERE channel_id=? AND in_channel=1 AND deleted=0 AND sk<? ORDER BY sk DESC LIMIT ?",
            (channel_id, ts_key(ts), limit),
        )
        return list(reversed(rows))

    def thread(self, channel_id: str, thread_ts: str) -> list[dict]:
        return self._rows(
            "SELECT data FROM messages WHERE channel_id=? AND deleted=0 AND (thread_ts=? OR ts=?) ORDER BY sk ASC",
            (channel_id, thread_ts, thread_ts),
        )

    def newest_ts(self, channel_id: str) -> str | None:
        row = self.db.execute(
            "SELECT ts FROM messages WHERE channel_id=? AND in_channel=1 AND deleted=0 ORDER BY sk DESC LIMIT 1",
            (channel_id,),
        ).fetchone()
        return row[0] if row else None

    def recent_authors(self, channel_id: str, limit: int = 200) -> dict[str, str]:
        """Display name (lowercased) -> author id, for turning '@Name' into a real mention."""
        rows = self.db.execute(
            "SELECT author_id, data FROM messages WHERE channel_id=? ORDER BY sk DESC LIMIT ?",
            (channel_id, limit),
        ).fetchall()
        out: dict[str, str] = {}
        for author_id, data in rows:
            name = (json.loads(data)["author"].get("name") or "").lower()
            if name and author_id:
                out.setdefault(name, author_id)
        return out

    def prune(self, channel_id: str) -> None:
        self.db.execute(
            "DELETE FROM messages WHERE channel_id=? AND sk < ("
            " SELECT COALESCE(MIN(sk), 0) FROM ("
            "  SELECT sk FROM messages WHERE channel_id=? ORDER BY sk DESC LIMIT ?))",
            (channel_id, channel_id, KEEP_PER_CHANNEL),
        )
        self.db.commit()

    # ---- read state -----------------------------------------------------
    def last_read(self, channel_id: str) -> str | None:
        row = self.db.execute("SELECT last_read FROM read_state WHERE channel_id=?", (channel_id,)).fetchone()
        return row[0] if row else None

    def set_last_read(self, channel_id: str, ts: str, force: bool = False) -> bool:
        """Move the marker forward (or anywhere with force, for "mark unread"). True if it moved."""
        cur = self.last_read(channel_id)
        if cur is not None and not force and ts_key(ts) <= ts_key(cur):
            return False
        self.db.execute(
            "INSERT OR REPLACE INTO read_state(channel_id, last_read, sk) VALUES (?, ?, ?)",
            (channel_id, ts, ts_key(ts)),
        )
        self.db.commit()
        return True

    def counts_since(self, channel_id: str, ts: str) -> tuple[int, int]:
        """(unread, mentions) among cached channel messages newer than ts, excluding our own."""
        row = self.db.execute(
            "SELECT COUNT(*), COALESCE(SUM(highlight), 0) FROM messages"
            " WHERE channel_id=? AND in_channel=1 AND sk>? AND deleted=0 AND mine=0",
            (channel_id, ts_key(ts)),
        ).fetchone()
        return int(row[0]), int(row[1])

    # ---- users ------------------------------------------------------------
    def user(self, uid: str, max_age: float = 7 * 86400) -> dict | None:
        row = self.db.execute("SELECT data, updated FROM users WHERE id=?", (uid,)).fetchone()
        if not row or time.time() - row[1] > max_age:
            return None
        return json.loads(row[0])

    def put_user(self, user: dict) -> None:
        self.db.execute(
            "INSERT OR REPLACE INTO users(id, data, updated) VALUES (?, ?, ?)",
            (user["id"], json.dumps(user, separators=(",", ":")), time.time()),
        )
        self.db.commit()

    # ---- kv -------------------------------------------------------------
    def kv_get(self, key: str, default: str | None = None) -> str | None:
        row = self.db.execute("SELECT v FROM kv WHERE k=?", (key,)).fetchone()
        return row[0] if row else default

    def kv_set(self, key: str, value: str) -> None:
        self.db.execute("INSERT OR REPLACE INTO kv(k, v) VALUES (?, ?)", (key, value))
        self.db.commit()
