"""Song lyrics for the phone, looked up on LRCLIB and kept on disk.

Ported from BitChord (GPL-3.0, https://github.com/kushagrasinghx/BitChord):
`LrcLib.kt` (the client and the LRC parser), `LyricGaps.kt` (instrumental
breaks), `LyricSections.kt` (Genius headers) and `LyricsRepository.kt` (how
several sources are asked). See NOTICE.md.

The phone gets a small, flat shape it can put straight into a ListView:

    {"id": "<track id>", "source": "lrclib", "synced": true, "instrumental": false,
     "lines": [{"t": 0, "gap": 1}, {"t": 12340, "x": "First line"}, ...]}

`t` is when the line starts, in song milliseconds. A `gap` row is an
instrumental break. Unsynced lyrics have `synced: false` and no `t`. Word-timed
sources (`wordlyrics.py`) add `w`, `right` and `bg` to a line.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import tempfile
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from aiohttp import ClientError, ClientSession

from .store import JsonStore

log = logging.getLogger(__name__)

# Shorter instrumental breaks aren't worth interrupting the line for.
MIN_GAP_MS = 4_000
# A lookup that found nothing is asked again after this long: LRCLIB is
# community-written and a missing song can turn up later.
MISS_TTL_S = 24 * 3600
# Generic on purpose: LRCLIB asks clients to name themselves, but this one
# shouldn't carry anything about whoever runs the relay.
USER_AGENT = "LAN-music-relay/1.0 (lyrics lookup)"

Obj = dict[str, Any]

# `[mm:ss.xx]`, `[mm:ss:xx]`, `[mm:ss.xxx]` and the rarer bare `[mm:ss]`.
STAMP = re.compile(r"\[(\d{1,3}):(\d{2})(?:[.:](\d{1,3}))?\]")
# The `<mm:ss.xx>` word stamps of "enhanced" (A2) LRC.
WORD_STAMP = re.compile(r"<(\d{1,3}):(\d{2})[.:](\d{2,3})>")
# Spotify titles carry edition noise that LRCLIB's exact match won't see past.
TITLE_NOISE = re.compile(
    r"\s*[(\[](?:feat\.?|ft\.?|with|from|remaster(?:ed)?|\d{4} remaster(?:ed)?)[^)\]]*[)\]]"
    r"|\s+-\s+(?:\d{4}\s+)?(?:remaster(?:ed)?|mono|stereo|single version|radio edit|"
    r"album version|bonus track|deluxe(?: edition)?)\b.*$",
    re.IGNORECASE,
)


class LyricsUnavailable(Exception):
    """Every source failed (rather than answered "no lyrics"): not cached."""


# --- parsing ------------------------------------------------------------------
def _ms(minutes: str, seconds: str, fraction: str | None) -> int:
    # Two digits mean centiseconds, three mean milliseconds, one tenths.
    frac = 0
    if fraction:
        frac = int(fraction) * {1: 100, 2: 10, 3: 1}[len(fraction)]
    return int(minutes) * 60_000 + int(seconds) * 1_000 + frac


def parse_lrc(lrc: str) -> list[Obj]:
    """`[mm:ss.xx] words` into `[{"t", "x"}]`, with breaks as `{"t", "gap": 1}`.

    Metadata tags (`[ar:...]`) carry no timestamp and fall out on their own. A
    stamp with no words marks an instrumental break; those are kept, but only
    where the silence is long enough to be worth showing, otherwise the line
    would blink out between two sung phrases. A stamp with nothing after it at
    the very end closes the final line, so it always survives.
    """
    timed: list[tuple[int, str]] = []
    for raw in lrc.splitlines():
        # `[00:12.00][00:45.00]Chorus` is one line sung at each stamp: the
        # compressed form many LRC files use for a repeated chorus. Some
        # writers put a space between the stamps; only words end the run.
        stamps: list[re.Match[str]] = []
        pos = 0
        while True:
            m = STAMP.match(raw, pos) if stamps else STAMP.search(raw, pos)
            if not m or (stamps and raw[pos:m.start()].strip()):
                break
            stamps.append(m)
            pos = m.end()
            # Allow whitespace between stamps.
            while pos < len(raw) and raw[pos] in " \t":
                pos += 1
        if not stamps:
            continue
        body = raw[stamps[-1].end():]
        # Word stamps are stripped rather than the words rebuilt from them:
        # the spacing and punctuation between words belong to the line.
        text = WORD_STAMP.sub("", body).strip()
        for m in stamps:
            timed.append((_ms(*m.groups()), text))
    timed.sort(key=lambda item: item[0])

    kept: list[tuple[int, str]] = []
    for i, (t, text) in enumerate(timed):
        if not text:
            nxt = timed[i + 1] if i + 1 < len(timed) else None
            # A trailing stamp closes off the last line: that's the outro.
            if nxt is not None and nxt[0] - t < MIN_GAP_MS:
                continue
            if kept and not kept[-1][1]:
                continue  # two breaks in a row are one break
        kept.append((t, text))

    # Nothing stands for the intro (LRC files start at the first sung
    # word), so give the run-up its own break when it's long enough.
    if kept and kept[0][1] and kept[0][0] >= MIN_GAP_MS:
        kept.insert(0, (0, ""))
    return [{"t": t, "x": text} if text else {"t": t, "gap": 1} for t, text in kept]


def is_section_header(text: str) -> bool:
    """A Genius-style section marker (`[Chorus]`, `[Verse 2: Artist]`), not words to sing."""
    s = text.strip()
    return s.startswith("[") and s.endswith("]") and 3 <= len(s) <= 60


def parse_plain(text: str) -> list[Obj]:
    """Unsynced lyrics, one row per line. Blank lines stay (they are verse breaks),
    but never more than one in a row, and never at either end."""
    rows: list[Obj] = []
    for raw in text.splitlines():
        line = raw.strip()
        if is_section_header(line):
            continue
        if not line and (not rows or not rows[-1]["x"]):
            continue
        rows.append({"x": line})
    while rows and not rows[-1]["x"]:
        rows.pop()
    return rows


def clean_title(title: str) -> str:
    """"Song (feat. X) - Remastered 2011" -> "Song"."""
    cleaned = TITLE_NOISE.sub("", title)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned or title.strip()


def first_artist(track: dict[str, Any]) -> str:
    """The first artist of a `shapes.track`, which joins their names with ", "."""
    return track.get("artist") or (track.get("artists") or "").split(", ")[0].strip()


# --- sources ------------------------------------------------------------------
@dataclass
class Query:
    title: str
    artists: str
    album: str
    duration_ms: int
    artist: str = ""  # the first one, if `artists` doesn't start with it and a ", "

    @property
    def first_artist(self) -> str:
        return first_artist({"artist": self.artist, "artists": self.artists})


@dataclass
class Found:
    source: str
    synced: list[Obj] | None = None  # parsed LRC lines
    plain: list[Obj] | None = None
    instrumental: bool = False

    @property
    def word_timed(self) -> bool:
        return any("w" in line for line in self.synced or ())


class Source(Protocol):
    name: str        # in the answer, the cache and the settings
    label: str       # for people
    detail: str
    word_timed: bool  # can it say when each word is sung?

    async def find(self, q: Query) -> Found | None:
        """Lyrics for `q`; None if this source has none.
        Raises (ClientError, TimeoutError, ...) if it couldn't be asked."""
        ...


class LrcLib:
    """LRCLIB: free, no key, line-synced LRC (no word timing).

    Two calls: an exact `get` keyed on artist + title + album + duration, and
    a fuzzy `search` when that misses. The search prefers whichever hit is
    closest in length to what is playing: the same song in a different edit
    would drift otherwise.
    """

    name = "lrclib"
    label = "LRCLIB"
    detail = "Whole lines, open data"
    word_timed = False

    def __init__(self, base: str, session: Callable[[], ClientSession | None]) -> None:
        self.base = base.rstrip("/")
        self._session = session

    async def _get(self, path: str, params: dict[str, str]) -> Any:
        session = self._session()
        if session is None:
            raise LyricsUnavailable("no HTTP session")
        async with session.get(
            self.base + path,
            params=params,
            headers={"User-Agent": USER_AGENT},
            allow_redirects=False,
        ) as resp:
            if resp.status == 404:
                return None
            if resp.status != 200:
                raise LyricsUnavailable(f"LRCLIB answered HTTP {resp.status}")
            return await resp.json(content_type=None)

    async def find(self, q: Query) -> Found | None:
        title = clean_title(q.title)
        artist = q.first_artist
        seconds = round(q.duration_ms / 1000)
        hit: Obj | None = None
        if title and artist and seconds:
            params = {"track_name": title, "artist_name": artist, "duration": str(seconds)}
            if q.album:
                params["album_name"] = q.album
            body = await self._get("/get", params)
            if isinstance(body, dict) and (body.get("syncedLyrics") or body.get("plainLyrics")
                                           or body.get("instrumental")):
                hit = body
        if hit is None and title:
            params = {"track_name": title}
            if artist:
                params["artist_name"] = artist
            hits = await self._get("/search", params)
            hit = best_hit(hits if isinstance(hits, list) else [], seconds)
        if hit is None:
            return None
        return found_from(self.name, hit)


def best_hit(hits: list[Any], seconds: int) -> Obj | None:
    """Synced over plain over instrumental, then the closest in length (within
    10 s; further off is a different recording, and its timing would be
    useless)."""

    def distance(h: Obj) -> float:
        try:
            return abs(float(h.get("duration") or 0) - seconds)
        except (TypeError, ValueError):
            return float("inf")

    usable = [
        h for h in hits
        if isinstance(h, dict)
        and (h.get("syncedLyrics") or h.get("plainLyrics") or h.get("instrumental"))
        and (not seconds or distance(h) <= 10)
    ]
    if not usable:
        return None

    def rank(h: Obj) -> int:
        return 0 if h.get("syncedLyrics") else 1 if h.get("plainLyrics") else 2

    return min(usable, key=lambda h: (rank(h), distance(h)))


def found_from(source: str, hit: Obj) -> Found | None:
    if hit.get("instrumental"):
        return Found(source, instrumental=True)
    synced = parse_lrc(hit["syncedLyrics"]) if hit.get("syncedLyrics") else None
    if synced and not any("x" in line for line in synced):
        synced = None
    plain = parse_plain(hit["plainLyrics"]) if hit.get("plainLyrics") else None
    if not synced and not plain:
        return None
    return Found(source, synced=synced or None, plain=plain or None)


async def ask_all(sources: list[Source], q: Query) -> Found | None:
    """Every source is asked at the same time, but answers are taken in list
    order: a lower-priority source finishing first never preempts one still
    pending ahead of it. Asked one after another, each miss would cost its own
    round trip before the next was even tried.

    Word-timed lyrics win; then line-timed ones, then plain ones, each from the
    highest-priority source that had them; then "instrumental". If nobody had
    anything and any source failed, raises LyricsUnavailable so the miss isn't
    cached.
    """
    tasks = [asyncio.ensure_future(s.find(q)) for s in sources]
    answers: list[Found | None] = []
    failed = False
    try:
        for i, task in enumerate(tasks):
            try:
                found = await task
            except (TimeoutError, ClientError, LyricsUnavailable, ValueError) as exc:
                log.info("lyrics source failed: %s", exc)
                failed = True
                found = None
            answers.append(found)
            if found is not None and found.word_timed:
                return found
            # Lines are the best there will be once nobody left can time words.
            if any(a is not None and a.synced for a in answers) \
                    and not any(getattr(s, "word_timed", False) for s in sources[i + 1:]):
                break
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
    for want in ("synced", "plain", "instrumental"):
        for found in answers:
            if found is not None and getattr(found, want):
                return found
    if failed:
        raise LyricsUnavailable("no lyrics source answered")
    return None


# --- cache and service -------------------------------------------------------------
def shape(track_id: str, found: Found | None) -> Obj:
    if found is None:
        return {"id": track_id, "source": "", "synced": False, "instrumental": False, "lines": []}
    if found.synced:
        lines, synced = found.synced, True
    else:
        lines, synced = found.plain or [], False
    return {
        "id": track_id,
        "source": found.source,
        "synced": synced,
        "instrumental": found.instrumental,
        "lines": lines,
    }


class LyricsCache:
    """One JSON file per track. Hits are kept for good (lyrics don't change);
    a miss is kept for MISS_TTL_S, and either only answers for the sources that
    were asked (`asked`): switching one on asks again. Bounded: past MAX_FILES the oldest files
    are deleted (LRU by mtime), so the cache cannot grow forever."""

    MAX_FILES = 5000
    TRIM_EVERY = 50

    def __init__(self, root: Path) -> None:
        self.root = root
        self._puts = 0

    def _path(self, track_id: str) -> Path:
        return self.root / f"{track_id}.json"

    def trim(self) -> int:
        """Delete oldest cache files past MAX_FILES; returns how many went."""
        try:
            files = [(p.stat().st_mtime, p) for p in self.root.glob("*.json")]
        except OSError:
            return 0
        removed = 0
        for _, path in sorted(files)[:-self.MAX_FILES] if len(files) > self.MAX_FILES else []:
            try:
                path.unlink()
                removed += 1
            except OSError:
                pass
        return removed

    def get(self, track_id: str, asked: str = "lrclib") -> Obj | None:
        try:
            entry = json.loads(self._path(track_id).read_text())
        except (OSError, ValueError):
            return None
        # Files from before there was a choice were all LRCLIB's.
        if not isinstance(entry, dict) or not isinstance(entry.get("body"), dict) \
                or entry.get("asked", "lrclib") != asked:
            return None
        body = entry["body"]
        is_miss = not body.get("lines") and not body.get("instrumental")
        if is_miss and time.time() - float(entry.get("at", 0)) > MISS_TTL_S:
            return None
        return entry["body"]

    def put(self, track_id: str, body: Obj, asked: str = "lrclib") -> None:
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)  # cached lyrics files
        fd, tmp = tempfile.mkstemp(dir=self.root, suffix=".tmp")
        try:
            with os.fdopen(fd, "w") as f:
                json.dump({"at": time.time(), "asked": asked, "body": body}, f, ensure_ascii=False)
            os.replace(tmp, self._path(track_id))
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise
        self._puts += 1
        if self._puts % self.TRIM_EVERY == 0:
            self.trim()


class LyricsChoice:
    """Which of the relay's sources one account asks, and in what order (lyrics.json).
    Everything the relay offers is on until it is switched off."""

    def __init__(self, store: JsonStore) -> None:
        self.store = store

    def ordered(self, sources: list[Source]) -> list[tuple[Source, bool]]:
        """Every source, in this account's order, with whether it is on. One the relay
        gained since the order was saved comes after the ones before it by default."""
        saved = self.store.load()
        order = saved.get("order") if isinstance(saved.get("order"), list) else []
        off = saved.get("off") if isinstance(saved.get("off"), list) else []
        by_name = {s.name: s for s in sources}
        result = [by_name[n] for n in dict.fromkeys(n for n in order if isinstance(n, str)) if n in by_name]
        for i, source in enumerate(sources):
            if source not in result:
                before = next((s for s in reversed(sources[:i]) if s in result), None)
                result.insert(result.index(before) + 1 if before else 0, source)
        return [(s, s.name not in off) for s in result]

    def save(self, order: list[str], off: list[str]) -> None:
        self.store.save({"order": order, "off": off})


class Lyrics:
    """Cached lookups, with requests for the same track sharing one lookup."""

    def __init__(self, cache: LyricsCache, sources: list[Source]) -> None:
        self.cache = cache
        self.sources = sources
        self._inflight: dict[tuple[str, str], asyncio.Future[Obj]] = {}

    async def get(self, track_id: str, query: Callable[[], Awaitable[Query | None]],
                  sources: list[Source] | None = None) -> Obj:
        if sources is None:
            sources = self.sources
        asked = ",".join(s.name for s in sources)
        cached = await asyncio.to_thread(self.cache.get, track_id, asked)
        if cached is not None:
            return cached
        key = (track_id, asked)
        pending = self._inflight.get(key)
        if pending is not None:
            return await asyncio.shield(pending)
        fut: asyncio.Future[Obj] = asyncio.get_running_loop().create_future()
        self._inflight[key] = fut
        try:
            q = await query() if sources else None
            found = await ask_all(sources, q) if q is not None else None
            body = shape(track_id, found)
            if sources:
                await asyncio.to_thread(self.cache.put, track_id, body, asked)
            fut.set_result(body)
            return body
        except BaseException as exc:
            fut.set_exception(exc)
            fut.exception()  # mark retrieved: nobody else may be waiting
            raise
        finally:
            del self._inflight[key]
