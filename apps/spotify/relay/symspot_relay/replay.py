"""Replay: what you listened to, kept per month, summed up for a period.

After BitChord (GPL-3.0, https://github.com/kushagrasinghx/BitChord):
`data/stats/ListeningStats.kt` (month files, periods, top lists, 36 months
kept) and `ui/replay/ReplayModel.kt` (the summary the cards read).

BitChord samples its own player while audio comes out. The relay can't: most
listening happens with the phone asleep, or on another device altogether, and
librespot only sees what plays on "N8". So the relay reads Spotify's own
"recently played" list (the last 50 songs, each counted once Spotify heard
30 s of it) every so often, and files every song it hasn't seen before into
`replay/<YYYY-MM>.json` under the account's config folder. A song is filed
once, by the time Spotify gives it (`played_at`), so asking twice is harmless.

Minutes are an estimate. Spotify says when a song was played, not for how
long: `played_at` is when it stopped, so a song can't have played for longer
than the gap since the song before it stopped. See `listened_ms`.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import tempfile
import threading
import time
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from . import shapes

log = logging.getLogger(__name__)

# Spotify keeps 50 songs; at ~3 min a song that's 2.5 h, so every 20 min is ample.
SYNC_EVERY_S = 20 * 60
# A Replay page opening re-reads at most this often.
MIN_SYNC_GAP_S = 60
KEEP_MONTHS = 36  # ListeningStats.KEEP_MONTHS
TOP_N = 5
PERIODS = ("week", "month", "year", "all")
MONTH_FILE = re.compile(r"^(\d{4})-(\d{2})\.json$")


def parse_played_at(text: str) -> datetime | None:
    """Spotify's ISO time ("2026-12-07T08:03:00.123Z") as an aware datetime."""
    if not isinstance(text, str) or not text:
        return None
    try:
        when = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    return when if when.tzinfo else when.replace(tzinfo=UTC)


def listened_ms(prev_end: datetime | None, end: datetime, duration_ms: int) -> int:
    """How long a song that stopped at `end` was most likely heard for.

    Never more than the song itself, and never more than the time since the
    song before it stopped (`prev_end`), which catches skips. Spotify only
    lists a song once 30 s of it played, so that is the floor. With no song
    before it to compare with, the song's own length is the best guess.
    """
    length = max(0, int(duration_ms))
    if prev_end is None or end <= prev_end:
        return length
    gap = int((end - prev_end).total_seconds() * 1000)
    return max(min(length, gap), min(length, 30_000))


def _row(item: dict[str, Any]) -> dict[str, Any] | None:
    """One recently-played item as the flat row the month files hold."""
    track = item.get("track") or {}
    shaped = shapes.track(track)
    when = parse_played_at(item.get("played_at") or "")
    if not shaped or not shaped["uri"] or when is None:
        return None
    artists = [
        {"id": a.get("id") or "", "name": a.get("name") or ""}
        for a in track.get("artists") or []
        if isinstance(a, dict) and a.get("name")
    ]
    return {
        "at": when.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z",
        "uri": shaped["uri"],
        "id": shaped["id"],
        "name": shaped["name"],
        "artists": artists[:4],
        "album": shaped["album"],
        "album_id": shaped["album_id"],
        "img": shaped["img"],
        "dur": shaped["ms"],
        "explicit": shaped["explicit"],
    }


class ReplayLog:
    """One account's listening log, on disk, one JSON file per month (UTC)."""

    def __init__(self, folder: Path, api, clock: Callable[[], float] = time.time) -> None:
        self.folder = folder
        self.api = api
        self.clock = clock
        self._lock = asyncio.Lock()
        self._last_sync = 0.0
        self._task: asyncio.Task | None = None
        # The worker thread filing a batch. A cancelled sync stops waiting for
        # it but the thread runs on, so stop() waits for it before the
        # account's folder may be deleted, and _file_lock keeps two batches
        # from reading and writing a month at the same time.
        self._filing: asyncio.Future | None = None
        self._file_lock = threading.Lock()
        # Set by stop(): no sync may file anything after it (the account's
        # folder may be about to go).
        self._closed = False
        self._artist_imgs: dict[str, str] = {}

    # --- files ---------------------------------------------------------------
    def months(self) -> list[str]:
        """"YYYY-MM" of every month on disk, oldest first."""
        try:
            names = os.listdir(self.folder)
        except FileNotFoundError:
            return []
        return sorted(f"{m[1]}-{m[2]}" for m in map(MONTH_FILE.match, names) if m)

    def read_month(self, month: str) -> list[dict[str, Any]]:
        try:
            data = json.loads((self.folder / f"{month}.json").read_text())
        except (OSError, ValueError):
            return []
        plays = data.get("plays") if isinstance(data, dict) else None
        return [p for p in plays or [] if isinstance(p, dict) and p.get("at")]

    def _write_month(self, month: str, plays: list[dict[str, Any]]) -> None:
        self.folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        fd, tmp = tempfile.mkstemp(dir=self.folder, prefix=".", suffix=".tmp")
        try:
            with os.fdopen(fd, "w") as f:
                json.dump({"version": 1, "plays": plays}, f, separators=(",", ":"))
            os.replace(tmp, self.folder / f"{month}.json")
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise

    def _prune(self) -> None:
        months = self.months()
        for month in months[:-KEEP_MONTHS] if len(months) > KEEP_MONTHS else []:
            (self.folder / f"{month}.json").unlink(missing_ok=True)

    def _last_play(self) -> dict[str, Any] | None:
        for month in reversed(self.months()):
            plays = self.read_month(month)
            if plays:
                return plays[-1]
        return None

    # --- filing ----------------------------------------------------------------
    def add(self, items: list[dict[str, Any]]) -> int:
        """File recently-played items not seen before; returns how many were new."""
        with self._file_lock:
            return self._add(items)

    def _add(self, items: list[dict[str, Any]]) -> int:
        rows = sorted((r for r in map(_row, items) if r), key=lambda r: r["at"])
        if not rows:
            return 0
        last = self._last_play()
        # Anything at or before the newest filed play is already in the log
        # (Spotify's list only ever grows at the new end).
        if last:
            rows = [r for r in rows if r["at"] > last["at"]]
        prev_end = parse_played_at(last["at"]) if last else None
        by_month: dict[str, list[dict[str, Any]]] = {}
        seen: set[str] = set()
        for row in rows:
            if row["at"] in seen:
                continue
            seen.add(row["at"])
            end = parse_played_at(row["at"])
            assert end is not None
            row["ms"] = listened_ms(prev_end, end, row["dur"])
            prev_end = end
            by_month.setdefault(row["at"][:7], []).append(row)
        for month, new in by_month.items():
            self._write_month(month, self.read_month(month) + new)
        self._prune()
        return sum(len(v) for v in by_month.values())

    async def sync(self, *, force: bool = False) -> int:
        """Ask Spotify for the latest plays and file the new ones."""
        async with self._lock:
            if self._closed or (not force and self.clock() - self._last_sync < MIN_SYNC_GAP_S):
                return 0
            body = await self.api.get("/me/player/recently-played", limit=50) or {}
            if self._closed:  # stopped while Spotify answered
                return 0
            self._filing = asyncio.ensure_future(asyncio.to_thread(self.add, body.get("items") or []))
            # Shielded: cancelling the sync must not leave a half-done batch
            # behind unseen (stop() waits for it instead).
            added = await asyncio.shield(self._filing)
            # Only once filed: a failed write is retried on the next ask.
            self._last_sync = self.clock()
            return added

    def start(self) -> None:
        self._closed = False
        self._task = asyncio.create_task(self._run(), name="replay-sync")

    async def stop(self) -> None:
        """End the sync loop and wait until nothing can write any more."""
        self._closed = True
        task, self._task = self._task, None
        if task:
            task.cancel()
            # Waits for the loop to end without catching its CancelledError
            # here, so a cancel aimed at stop() itself still gets through.
            await asyncio.gather(task, return_exceptions=True)
        # A sync from a phone request may still be waiting for Spotify: it
        # holds the lock until it's done, and files nothing once it sees
        # _closed. Taking the lock waits it out; then the last batch's
        # worker thread, which a cancelled sync leaves running, is awaited.
        # _filing stays set until the worker is done, so a stop() that is
        # cancelled here and called again still waits for the same worker.
        # The shield keeps a cancel of stop() from cancelling the future
        # (the thread would run on unseen); the cancel itself still raises.
        async with self._lock:
            filing = self._filing
            if filing is not None:
                await asyncio.shield(asyncio.gather(filing, return_exceptions=True))
                if self._filing is filing:
                    self._filing = None

    async def _run(self) -> None:
        while True:
            if self.api.auth.signed_in:
                try:
                    added = await self.sync(force=True)
                    if added:
                        log.info("replay: filed %d new plays", added)
                except asyncio.CancelledError:
                    raise
                except Exception:  # never let the loop die
                    log.warning("replay sync failed", exc_info=True)
            await asyncio.sleep(SYNC_EVERY_S)

    # --- summing up --------------------------------------------------------------
    def summary(self, period: str, tz_minutes: int = 0, today: date | None = None) -> dict[str, Any]:
        """The numbers for one period, in the phone's own time zone."""
        tz = timezone(timedelta(minutes=tz_minutes))
        today = today or datetime.fromtimestamp(self.clock(), tz).date()
        all_months = self.months()
        plays = self._plays_between(all_months, period_start(period, today), today, tz)
        songs, artists, albums = _tally(plays)
        first = self._first_month(all_months, tz)
        return {
            "period": period,
            "label": period_label(period, today),
            "minutes": sum(int(p.get("ms") or 0) for p in plays) // 60_000,
            "plays": len(plays),
            "songs": len(songs),
            "artists": len(artists),
            "albums": len(albums),
            "top_songs": [_song_row(s) for s in _top(songs)],
            "top_artists": [
                {**_named_row("artist", a), "img": self._artist_imgs.get(a["id"], "")} for a in _top(artists)
            ],
            "top_albums": [
                {**_named_row("album", al), "artists": al["artists"], "img": al["img"]} for al in _top(albums)
            ],
            # "MM/YY" of the first month on record (ReplayModel.memberSince).
            "since": f"{first[5:7]}/{first[2:4]}" if first else "",
        }

    def _first_month(self, months: list[str], tz: timezone) -> str:
        """"YYYY-MM" of the earliest play on record, in `tz` (files are UTC)."""
        for month in months:
            for play in self.read_month(month):
                when = parse_played_at(play["at"])
                if when is not None:
                    return when.astimezone(tz).strftime("%Y-%m")
        return ""

    def _plays_between(self, months: list[str], start: date | None, today: date,
                       tz: timezone) -> list[dict[str, Any]]:
        """Every filed play whose day, in `tz`, falls from `start` (None = ever) to `today`."""
        # Month files are UTC; a day before the period catches the zone shift.
        first_month = (start - timedelta(days=1)).strftime("%Y-%m") if start else ""
        plays: list[dict[str, Any]] = []
        for month in months:
            if month < first_month:
                continue
            for play in self.read_month(month):
                when = parse_played_at(play["at"])
                if when is None:
                    continue
                day = when.astimezone(tz).date()
                if (start is None or day >= start) and day <= today:
                    plays.append(play)
        return plays

    async def fill_artist_images(self, summary: dict[str, Any]) -> None:
        """Artist pictures for the top artists (one lookup per artist, kept)."""
        wanted = [a for a in summary["top_artists"] if a["id"] and a["id"] not in self._artist_imgs]

        async def one(artist: dict[str, Any]) -> None:
            try:
                body = await self.api.get(f"/artists/{artist['id']}")
            except Exception:  # a missing picture is fine
                return
            self._artist_imgs[artist["id"]] = shapes.image((body or {}).get("images"))

        await asyncio.gather(*(one(a) for a in wanted))
        for a in summary["top_artists"]:
            a["img"] = self._artist_imgs.get(a["id"], "")


def _count(rows: dict[str, dict[str, Any]], key: str, fresh: dict[str, Any], ms: int) -> dict[str, Any]:
    row = rows.setdefault(key, {**fresh, "plays": 0, "ms": 0})
    row["plays"] += 1
    row["ms"] += ms
    return row


def _tally(plays: list[dict[str, Any]]) -> tuple[dict, dict, dict]:
    """Plays and minutes per song, per lead artist and per album."""
    songs: dict[str, dict[str, Any]] = {}
    artists: dict[str, dict[str, Any]] = {}
    albums: dict[str, dict[str, Any]] = {}
    for p in plays:
        ms = int(p.get("ms") or 0)
        song = _count(songs, p["uri"], {}, ms)
        song["play"] = p  # the newest copy's cover and name win
        song["name"] = p["name"]
        names = p.get("artists") or []
        if names:
            lead = names[0]  # BitChord credits the first-named artist
            _count(artists, lead.get("id") or lead["name"].lower(),
                   {"id": lead.get("id") or "", "name": lead["name"]}, ms)
        if p.get("album"):
            _count(albums, p.get("album_id") or p["album"].lower(),
                   {"id": p.get("album_id") or "", "name": p["album"],
                    "artists": names[0]["name"] if names else "", "img": p.get("img") or ""}, ms)
    return songs, artists, albums


def _top(rows: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    """The TOP_N rows with the most minutes (then plays, then name)."""
    return sorted(rows.values(), key=lambda r: (-r["ms"], -r["plays"], r.get("name", "")))[:TOP_N]


def _song_row(song: dict[str, Any]) -> dict[str, Any]:
    """A top song in the phone's track shape, plus its plays and minutes."""
    p = song["play"]
    # A file from the listener's own computer counts, but can't be played.
    local = p["uri"].startswith("spotify:local:")
    artists = p.get("artists") or []
    return {
        "kind": "track", "id": p.get("id") or "", "uri": p["uri"], "name": p["name"],
        "artists": ", ".join(a["name"] for a in artists),
        "artist_id": (artists[0].get("id") or "") if artists else "",
        "album": p.get("album") or "", "album_id": p.get("album_id") or "",
        "img": p.get("img") or "", "ms": int(p.get("dur") or 0),
        "explicit": bool(p.get("explicit")), "playable": not local, "local": local,
        "plays": song["plays"], "listened_ms": song["ms"],
    }


def _named_row(kind: str, row: dict[str, Any]) -> dict[str, Any]:
    """A top artist or album: id, Spotify URI, name, plays and minutes."""
    return {
        "kind": kind, "id": row["id"], "uri": f"spotify:{kind}:{row['id']}" if row["id"] else "",
        "name": row["name"], "plays": row["plays"], "listened_ms": row["ms"],
    }


def period_start(period: str, today: date) -> date | None:
    """First day of the period that holds `today` (weeks start on Monday)."""
    if period == "week":
        return today - timedelta(days=today.weekday())
    if period == "month":
        return today.replace(day=1)
    if period == "year":
        return today.replace(month=1, day=1)
    return None


def period_label(period: str, today: date) -> str:
    if period == "week":
        return "This week"
    if period == "month":
        return today.strftime("%B %Y")
    if period == "year":
        return str(today.year)
    return "All time"
