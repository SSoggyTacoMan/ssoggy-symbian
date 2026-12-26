"""SQLite store: feeds, entries, article text, images, devices and the event log.

One connection, used from the event loop's thread only. Times are Unix seconds; `clock` can be
replaced in tests. Every method that writes commits before it returns.
"""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import time
from collections.abc import Callable, Iterable
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from .images import ICON

AMSTERDAM = ZoneInfo("Europe/Amsterdam")
# Starred entries outlive their feed: deleting a feed moves them to this hidden one.
STARRED_URL = "sympress:starred"
MAX_EVENTS = 500

SCHEMA = """
CREATE TABLE IF NOT EXISTS feeds(
  id INTEGER PRIMARY KEY AUTOINCREMENT, url TEXT UNIQUE NOT NULL, site_url TEXT, title TEXT, custom_title TEXT,
  icon_hash TEXT, icon_checked_at INTEGER, category TEXT, enabled INTEGER NOT NULL DEFAULT 1,
  etag TEXT, last_modified TEXT, last_fetched_at INTEGER, last_ok_at INTEGER, last_parsed_at INTEGER,
  last_error TEXT, error_count INTEGER NOT NULL DEFAULT 0, next_fetch_after INTEGER NOT NULL DEFAULT 0,
  added_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS entries(
  id INTEGER PRIMARY KEY AUTOINCREMENT, feed_id INTEGER NOT NULL REFERENCES feeds(id) ON DELETE CASCADE,
  guid TEXT NOT NULL, url TEXT, title TEXT, author TEXT, published_at INTEGER NOT NULL, summary TEXT,
  content_key TEXT, has_full INTEGER NOT NULL DEFAULT 0, image_url TEXT, origin_title TEXT,
  enclosure_url TEXT, enclosure_type TEXT, enclosure_len INTEGER,
  read INTEGER NOT NULL DEFAULT 0, starred INTEGER NOT NULL DEFAULT 0, read_changed_at INTEGER,
  fetched_at INTEGER NOT NULL, last_seen_at INTEGER NOT NULL, UNIQUE(feed_id, guid));
CREATE INDEX IF NOT EXISTS entries_by_date ON entries(published_at DESC, id DESC);
CREATE INDEX IF NOT EXISTS entries_by_feed ON entries(feed_id, published_at DESC, id DESC);
CREATE TABLE IF NOT EXISTS contents(
  entry_id INTEGER PRIMARY KEY REFERENCES entries(id) ON DELETE CASCADE,
  markup TEXT NOT NULL, images TEXT NOT NULL DEFAULT '[]', word_count INTEGER NOT NULL, extracted_at INTEGER,
  source TEXT NOT NULL, partial INTEGER NOT NULL DEFAULT 0, reason TEXT, truncated INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS images(
  hash TEXT NOT NULL, w INTEGER NOT NULL, content_type TEXT NOT NULL, width INTEGER, height INTEGER,
  bytes BLOB NOT NULL, fetched_at INTEGER NOT NULL, PRIMARY KEY(hash, w));
CREATE TABLE IF NOT EXISTS image_urls(url TEXT PRIMARY KEY, hash TEXT, checked_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS devices(
  id INTEGER PRIMARY KEY, name TEXT, token_hash TEXT UNIQUE NOT NULL, created_at INTEGER NOT NULL,
  last_seen_at INTEGER, revoked INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS events(
  id INTEGER PRIMARY KEY AUTOINCREMENT, type TEXT NOT NULL, payload TEXT NOT NULL, created_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS kv(k TEXT PRIMARY KEY, v TEXT);
CREATE VIRTUAL TABLE IF NOT EXISTS entries_fts USING fts5(title, summary, body, tokenize="unicode61 remove_diacritics 2");
CREATE TRIGGER IF NOT EXISTS entries_fts_delete AFTER DELETE ON entries BEGIN
  DELETE FROM entries_fts WHERE rowid = old.id; END;
"""

ENTRY_COLUMNS = """e.id, e.feed_id, COALESCE(e.origin_title, f.custom_title, f.title, f.url) AS feed_title, e.url, e.title,
 e.author, e.published_at, e.summary, e.has_full, e.image_url, e.read, e.starred,
 e.enclosure_url, e.enclosure_type, e.enclosure_len"""


def day_start(now: float) -> int:
    """Midnight in Amsterdam, where "today" is read."""
    day = datetime.fromtimestamp(now, AMSTERDAM)
    return int(day.replace(hour=0, minute=0, second=0, microsecond=0).timestamp())


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class Store:
    def __init__(self, path: Path | str, clock: Callable[[], float] = time.time, max_picture_bytes: int = 0):
        self.clock, self.max_picture_bytes = clock, max_picture_bytes
        if path != ":memory:":
            path = Path(path)
            path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            os.close(os.open(path, os.O_CREAT | os.O_RDWR, 0o600))  # owner-only from the first byte
            os.chmod(path, 0o600)
        self.db = sqlite3.connect(str(path))
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys = ON")
        self.db.execute("PRAGMA journal_mode = WAL")
        self.db.executescript(SCHEMA)

    def close(self) -> None:
        self.db.close()

    def now(self) -> int:
        return int(self.clock())

    def one(self, sql: str, *args) -> sqlite3.Row | None:
        return self.db.execute(sql, args).fetchone()

    def all(self, sql: str, *args) -> list[sqlite3.Row]:
        return self.db.execute(sql, args).fetchall()

    def write(self, sql: str, *args) -> sqlite3.Cursor:
        with self.db:
            return self.db.execute(sql, args)

    # ---- kv
    def get(self, key: str, default: str = "") -> str:
        row = self.one("SELECT v FROM kv WHERE k = ?", key)
        return row["v"] if row else default

    def set(self, key: str, value: str) -> None:
        self.write("INSERT OR REPLACE INTO kv(k, v) VALUES(?, ?)", key, value)

    # ---- feeds
    def feeds(self) -> list[sqlite3.Row]:
        return self.all(
            """SELECT f.*, COALESCE(f.custom_title, f.title, f.url) AS shown_title,
                 (SELECT COUNT(*) FROM entries e WHERE e.feed_id = f.id AND e.read = 0) AS unread
               FROM feeds f WHERE f.url != ? ORDER BY shown_title COLLATE NOCASE""", STARRED_URL)

    def feed(self, feed_id: int) -> sqlite3.Row | None:
        return self.one("SELECT * FROM feeds WHERE id = ? AND url != ?", feed_id, STARRED_URL)

    def feed_by_url(self, url: str) -> sqlite3.Row | None:
        return self.one("SELECT * FROM feeds WHERE url = ?", url)

    def add_feed(self, url: str, title: str | None = None, site_url: str | None = None,
                 category: str | None = None, custom_title: str | None = None) -> int:
        cur = self.write("INSERT INTO feeds(url, title, site_url, category, custom_title, added_at) VALUES(?,?,?,?,?,?)",
                         url, title, site_url, category, custom_title, self.now())
        return cur.lastrowid

    def update_feed(self, feed_id: int, **columns) -> None:
        # Column names come from our own keyword arguments, never from a request.
        sets = ", ".join(f"{name} = ?" for name in columns)
        self.write(f"UPDATE feeds SET {sets} WHERE id = ?", *columns.values(), feed_id)

    def delete_feed(self, feed_id: int) -> None:
        """Remove a feed and its entries. Starred ones move to the hidden "starred" feed."""
        with self.db:
            if self.one("SELECT 1 FROM entries WHERE feed_id = ? AND starred = 1 LIMIT 1", feed_id):
                self.db.execute("INSERT OR IGNORE INTO feeds(url, title, enabled, added_at) VALUES(?, 'Bewaard', 0, ?)",
                                (STARRED_URL, self.now()))
                keep = self.one("SELECT id FROM feeds WHERE url = ?", STARRED_URL)["id"]
                self.db.execute(
                    """UPDATE OR REPLACE entries SET feed_id = ?, guid = feed_id || ':' || guid, read = 1, origin_title = COALESCE(
                         origin_title, (SELECT COALESCE(custom_title, title, url) FROM feeds WHERE id = ?))
                       WHERE feed_id = ? AND starred = 1""", (keep, feed_id, feed_id))
            self.db.execute("DELETE FROM feeds WHERE id = ?", (feed_id,))

    # ---- entries
    def upsert_entries(self, feed_id: int, entries: Iterable) -> list[int]:
        """Store parsed entries (feeds.ParsedEntry). Returns the ids that are new.

        A changed entry gets its new text, but stays read or starred. Text already extracted from
        the article page wins over the feed's text, unless the feed's own text changed.
        """
        now, new = self.now(), []
        with self.db:
            for e in entries:
                old = self.one("SELECT id, content_key FROM entries WHERE feed_id = ? AND guid = ?", feed_id, e.guid)
                if old is None:
                    entry_id = self.db.execute(
                        """INSERT INTO entries(feed_id, guid, url, title, author, published_at, summary, content_key,
                             has_full, image_url, enclosure_url, enclosure_type, enclosure_len, fetched_at, last_seen_at)
                           VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                        (feed_id, e.guid, e.url, e.title, e.author, e.published_at or now, e.summary, e.content_key,
                         e.full, e.image_url, e.enclosure_url, e.enclosure_type, e.enclosure_len, now, now)).lastrowid
                    new.append(entry_id)
                else:
                    entry_id = old["id"]
                    self.db.execute("UPDATE entries SET last_seen_at = ? WHERE id = ?", (now, entry_id))
                    if old["content_key"] == e.content_key:
                        continue
                    self.db.execute(
                        """UPDATE entries SET url=?, title=?, author=?, summary=?, content_key=?, has_full=?,
                             image_url=COALESCE(?, image_url), enclosure_url=?, enclosure_type=?, enclosure_len=? WHERE id=?""",
                        (e.url, e.title, e.author, e.summary, e.content_key, e.full, e.image_url,
                         e.enclosure_url, e.enclosure_type, e.enclosure_len, entry_id))
                self._put_content(entry_id, e.content, "feed", partial=not e.full)
            self.db.execute("UPDATE feeds SET last_parsed_at = ? WHERE id = ?", (now, feed_id))
        return new

    def _put_content(self, entry_id: int, content, source: str, partial: bool, reason: str | None = None,
                     extracted_at: int | None = None) -> None:
        self.db.execute(
            """INSERT OR REPLACE INTO contents(entry_id, markup, images, word_count, extracted_at, source, partial, reason, truncated)
               VALUES(?,?,?,?,?,?,?,?,?)""",
            (entry_id, content.markup, json.dumps(content.images), content.word_count, extracted_at, source, partial, reason,
             content.truncated))
        self.db.execute("DELETE FROM entries_fts WHERE rowid = ?", (entry_id,))
        self.db.execute("INSERT INTO entries_fts(rowid, title, summary, body) SELECT id, title, summary, ? FROM entries WHERE id = ?",
                        (content.text, entry_id))

    # Reading a page takes a while. `content_key` is the entry as it was then: when the entry has
    # changed or gone meanwhile, the page is dropped.
    def set_page_content(self, entry_id: int, content_key: str, content, image_url: str | None) -> None:
        with self.db:
            if self.db.execute("UPDATE entries SET has_full = 1, image_url = COALESCE(image_url, ?) WHERE id = ? AND content_key = ?",
                               (image_url, entry_id, content_key)).rowcount:
                self._put_content(entry_id, content, "page", partial=False, extracted_at=self.now())

    def set_partial(self, entry_id: int, content_key: str, reason: str) -> None:
        """The article page gave nothing usable: keep the feed's text and remember why."""
        self.write("""UPDATE contents SET partial = 1, reason = ?, extracted_at = ?
                      WHERE entry_id = (SELECT id FROM entries WHERE id = ? AND content_key = ?)""",
                   reason, self.now(), entry_id, content_key)

    def entry(self, entry_id: int) -> sqlite3.Row | None:
        return self.one(
            f"""SELECT {ENTRY_COLUMNS}, e.content_key, f.site_url, c.markup, c.images, c.word_count, c.extracted_at, c.source, c.partial,
                  c.reason, c.truncated
                FROM entries e JOIN feeds f ON f.id = e.feed_id LEFT JOIN contents c ON c.entry_id = e.id WHERE e.id = ?""",
            entry_id)

    def _view(self, view: str, feed_id: int | None) -> tuple[str, list]:
        where, args = {"today": ("e.published_at >= ?", [day_start(self.now())]), "unread": ("e.read = 0", []),
                       "starred": ("e.starred = 1", []), "feed": ("1", [])}[view]
        if feed_id is not None:
            where, args = where + " AND e.feed_id = ?", [*args, feed_id]
        return where, args

    def entries(self, view: str, feed_id: int | None = None, limit: int = 50,
                cursor: tuple[int, int] | None = None) -> list[sqlite3.Row]:
        """One page of a view, newest first. Ask for one more than you show to know if there is a next page."""
        where, args = self._view(view, feed_id)
        if cursor:
            where += " AND (e.published_at, e.id) < (?, ?)"
            args += cursor
        return self.all(f"""SELECT {ENTRY_COLUMNS} FROM entries e JOIN feeds f ON f.id = e.feed_id
                            WHERE {where} ORDER BY e.published_at DESC, e.id DESC LIMIT ?""", *args, limit)

    def search(self, words: list[str], limit: int = 50) -> list[sqlite3.Row]:
        query = " ".join('"%s"*' % w.replace('"', '""') for w in words)
        return self.all(f"""SELECT {ENTRY_COLUMNS} FROM entries_fts s JOIN entries e ON e.id = s.rowid
                            JOIN feeds f ON f.id = e.feed_id WHERE entries_fts MATCH ?
                            ORDER BY e.published_at DESC, e.id DESC LIMIT ?""", query, limit)

    def set_read(self, ids: list[int], read: bool) -> int:
        marks = ",".join("?" * len(ids))
        return self.write(f"UPDATE entries SET read = ?, read_changed_at = ? WHERE read != ? AND id IN ({marks})",
                          read, self.now(), read, *ids).rowcount

    def set_view_read(self, view: str, feed_id: int | None, before: int | None, read: bool) -> int:
        where, args = self._view(view, feed_id)
        if before is not None:
            where, args = where + " AND e.published_at <= ?", [*args, before]
        return self.write(f"UPDATE entries AS e SET read = ?, read_changed_at = ? WHERE read != ? AND {where}",
                          read, self.now(), read, *args).rowcount

    def set_starred(self, entry_id: int, starred: bool) -> int:
        return self.write("UPDATE entries SET starred = ? WHERE id = ? AND starred != ?", starred, entry_id, starred).rowcount

    def counts(self) -> dict:
        row = self.one("""SELECT (SELECT COUNT(*) FROM entries WHERE read = 0) AS unread,
                            (SELECT COUNT(*) FROM entries WHERE starred = 1) AS starred,
                            (SELECT COUNT(*) FROM feeds WHERE url != ?) AS feeds""", STARRED_URL)
        return dict(row)

    # ---- images: `w` is the width asked for; 1024 is the kept original, icons use 48
    def image_hash(self, url: str) -> sqlite3.Row | None:
        return self.one("SELECT hash, checked_at FROM image_urls WHERE url = ?", url)

    def set_image_hash(self, url: str, digest: str | None) -> None:
        self.write("INSERT OR REPLACE INTO image_urls(url, hash, checked_at) VALUES(?,?,?)", url, digest, self.now())

    def image(self, digest: str, w: int) -> sqlite3.Row | None:
        return self.one("SELECT * FROM images WHERE hash = ? AND w = ?", digest, w)

    def put_image(self, digest: str, w: int, img) -> None:
        self.write("INSERT OR REPLACE INTO images(hash, w, content_type, width, height, bytes, fetched_at) VALUES(?,?,?,?,?,?,?)",
                   digest, w, img.content_type, img.width, img.height, img.data, self.now())
        if self.max_picture_bytes and w != ICON:
            self._trim_pictures(digest)

    def _trim_pictures(self, keep: str) -> None:
        """Drop the oldest pictures above the ceiling. Their addresses are forgotten, so they can be fetched again."""
        total = self.one("SELECT COALESCE(SUM(LENGTH(bytes)), 0) AS n FROM images WHERE w != ?", ICON)["n"]
        if total <= self.max_picture_bytes:
            return
        oldest = self.all("""SELECT hash, SUM(LENGTH(bytes)) AS size FROM images WHERE w != ? AND hash != ?
                             GROUP BY hash ORDER BY MIN(fetched_at)""", ICON, keep)
        with self.db:
            for row in oldest:
                if total <= self.max_picture_bytes:
                    break
                total -= row["size"]
                self.db.execute("DELETE FROM images WHERE hash = ? AND w != ?", (row["hash"], ICON))
                self.db.execute("DELETE FROM image_urls WHERE hash = ?", (row["hash"],))

    # ---- devices
    def add_device(self, name: str, token: str) -> int:
        return self.write("INSERT INTO devices(name, token_hash, created_at) VALUES(?,?,?)",
                          name, token_hash(token), self.now()).lastrowid

    def device(self, token: str) -> sqlite3.Row | None:
        return self.one("SELECT * FROM devices WHERE token_hash = ? AND revoked = 0", token_hash(token))

    def devices(self) -> list[sqlite3.Row]:
        return self.all("SELECT * FROM devices WHERE revoked = 0 ORDER BY created_at")

    def touch_device(self, device_id: int) -> None:
        self.write("UPDATE devices SET last_seen_at = ? WHERE id = ?", self.now(), device_id)

    def revoke_device(self, device_id: int) -> None:
        self.write("UPDATE devices SET revoked = 1 WHERE id = ?", device_id)

    # ---- events
    def add_event(self, kind: str, payload: dict) -> int:
        with self.db:
            event_id = self.db.execute("INSERT INTO events(type, payload, created_at) VALUES(?,?,?)",
                                       (kind, json.dumps(payload), self.now())).lastrowid
            self.db.execute("DELETE FROM events WHERE id <= ?", (event_id - MAX_EVENTS,))
        return event_id

    def events_after(self, event_id: int) -> list[sqlite3.Row]:
        return self.all("SELECT id, type, payload FROM events WHERE id > ? ORDER BY id", event_id)

    def last_event_id(self) -> int:
        return self.one("SELECT COALESCE(MAX(id), 0) AS n FROM events")["n"]

    # ---- upkeep
    def prune(self, days: int, items: int) -> int:
        """Drop old unstarred entries, and images nothing points to any more.

        An entry the feed still lists is never dropped: the next fetch would bring it back as unread.
        """
        cutoff = self.now() - days * 86400
        with self.db:
            gone = self.db.execute(
                """DELETE FROM entries WHERE id IN (
                     SELECT id FROM (
                       SELECT e.id, e.starred, e.last_seen_at, f.last_parsed_at,
                         ROW_NUMBER() OVER (PARTITION BY e.feed_id ORDER BY e.published_at DESC, e.id DESC) AS place
                       FROM entries e JOIN feeds f ON f.id = e.feed_id)
                     WHERE starred = 0 AND last_seen_at < COALESCE(last_parsed_at, 0)
                       AND (last_seen_at < ? OR place > ?))""", (cutoff, items)).rowcount
            used = {r["image_url"] for r in self.all("SELECT image_url FROM entries WHERE image_url IS NOT NULL")}
            used.update(url for row in self.all("SELECT images FROM contents WHERE images != '[]'") for url in json.loads(row["images"]))
            stale = [(r["url"],) for r in self.all("SELECT url FROM image_urls") if r["url"] not in used]
            self.db.executemany("DELETE FROM image_urls WHERE url = ?", stale)
            self.db.execute("""DELETE FROM images WHERE hash NOT IN (SELECT hash FROM image_urls WHERE hash IS NOT NULL)
                                 AND hash NOT IN (SELECT icon_hash FROM feeds WHERE icon_hash IS NOT NULL)""")
        return gone

    def vacuum(self) -> None:
        self.db.execute("VACUUM")
