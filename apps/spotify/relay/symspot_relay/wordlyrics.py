"""Word-timed lyrics: Apple Music's TTML format and three services that serve it.

Ported from BitChord (GPL-3.0, https://github.com/kushagrasinghx/BitChord):
`TtmlLyrics.kt`, `LyricAlignments.kt`, `LyricGaps.kt` (breaks), `BetterLyrics.kt`,
`LyricsPlus.kt`, `BiniLyrics.kt` and the hit matching in `LrcRed.kt`. See NOTICE.md.

These hosts are unofficial mirrors, so none of them is asked unless the relay's owner sets
SYMSPOT_WORD_LYRICS=1 (config.py); after that each person can still switch one off.

A line is `lyrics.py`'s `{"t", "x"}` with, where the source knows them:

    "w":     [[startMs, endMs, "word"], ...]   when each word is sung
    "right": 1                                 the other singer's side of a duet
    "bg":    "ooh"                             the background vocal under this line
"""

from __future__ import annotations

import asyncio
import json
import re
import unicodedata
from collections.abc import Callable, Iterable
from typing import Any
from urllib.parse import urlsplit
from xml.etree.ElementTree import Element, TreeBuilder
from xml.parsers import expat

from aiohttp import ClientError, ClientSession, ClientTimeout

from .lyrics import (
    MIN_GAP_MS,
    USER_AGENT,
    Found,
    LyricsUnavailable,
    Obj,
    Query,
    clean_title,
)

# A lyric that arrives after the second chorus is of no use to anyone.
TIMEOUT = ClientTimeout(total=6, connect=3)
# The longest real document seen is about 100 kB; past this it isn't lyrics.
MAX_BYTES = 1024 * 1024

# Past this share of lines on the right, the whole song is flipped. Not 100 %: a
# chorus or two sung by everyone lands on the left and would otherwise be enough
# to call a solo song a duet.
MOSTLY_RIGHT = 0.85
# Alternate renderings of the same words, which would double the line up.
SKIPPED_ROLES = {"x-translation", "x-roman"}
BACKGROUND_ROLE = "x-bg"
# Apple's two reserved voices, which carry no declaration: everyone, and the other singer.
RESERVED_VOICES = {"v1000": "group", "v2000": "other"}

# A run of text as the source wrote it, with its spacing: that spacing is the only thing
# saying where a word ends ("e" + "nough " is one word). `None` times: text without a stamp.
Piece = tuple[str, int | None, int | None]
Word = tuple[int, int, str]


class _Refused(ValueError):
    """The document asks for something lyrics never need (a DTD)."""


# --- the shared shape ---------------------------------------------------------
def words_from(pieces: Iterable[Piece]) -> list[Word]:
    """Glues syllables into words: a word runs from its first syllable's start to its
    last one's end, and ends at the first whitespace after it."""
    words: list[Word] = []
    text, start, end = "", 0, 0

    def flush() -> None:
        nonlocal text
        if text:
            words.append((start, max(start, end), text))
        text = ""

    for raw, begin, stop in pieces:
        content = raw.strip()
        if not content:
            flush()
            continue
        if begin is None or stop is None:
            # Punctuation hanging off a word. On its own it has no time to be sung at.
            if text and not raw[0].isspace():
                text += content
            if raw[0].isspace() or raw[-1].isspace():
                flush()
            continue
        if raw[0].isspace():
            flush()
        if not text:
            start = begin
        text += content
        end = stop
        if raw[-1].isspace():
            flush()
    flush()
    return words


def sides(singers: list[str], types: dict[str, str]) -> list[bool]:
    """For each line, whether it is drawn on the right.

    Not one side per voice: the sides alternate every time the voice changes, so a
    three-way song still reads as a conversation. A line sung by everyone stays on the
    left without disturbing whose turn it is.
    """
    left, last, placed = True, "", 0
    out = []
    for singer in singers:
        if not singer:
            out.append(False)
            continue
        placed += 1
        kind = types.get(singer) or RESERVED_VOICES.get(singer, "person")
        if kind == "group":
            out.append(False)
            continue
        if not last:
            left = kind != "other"
        elif singer != last:
            left = not left
        last = singer
        out.append(not left)
    if placed and sum(out) / placed >= MOSTLY_RIGHT:
        return [not right for right in out]
    return out


def with_breaks(lines: list[tuple[Obj, int | None]]) -> list[Obj]:
    """`lines` (each with when its singing stops, if known) with the instrumental breaks
    put in. Without a known end there is nothing to measure silence against: the time to
    the next line is just how long this one takes."""
    out: list[Obj] = []
    if lines and lines[0][0]["t"] >= MIN_GAP_MS:
        out.append({"t": 0, "gap": 1})
    sung_until = 0   # an earlier, longer line can still be going
    for i, (line, end) in enumerate(lines):
        out.append(line)
        sung_until = max(sung_until, end or 0)
        if i + 1 < len(lines) and end is not None and sung_until > line["t"] \
                and lines[i + 1][0]["t"] - sung_until >= MIN_GAP_MS:
            out.append({"t": sung_until, "gap": 1})
    return out


def _line(words: list[Word], begin: int | None) -> Obj:
    # The line's own stamp can sit a hair before its first syllable (a soft consonant),
    # and that lead-in is when the line should appear.
    start = words[0][0]
    return {"t": start if begin is None else min(begin, start), "x": " ".join(w[2] for w in words),
            "w": [list(w) for w in words]}


def _finish(sung: list[tuple[Obj, int | None, str]], types: dict[str, str],
            marked_right: set[int] | None = None) -> list[Obj]:
    order = sorted(range(len(sung)), key=lambda i: sung[i][0]["t"])
    placed = sides([sung[i][2] for i in order], types)
    for i, right in zip(order, placed, strict=True):
        if right or (marked_right and i in marked_right):
            sung[i][0]["right"] = 1
    return with_breaks([sung[i][:2] for i in order])


# --- TTML ---------------------------------------------------------------------
def clock_ms(value: str | None) -> int | None:
    """`27.395`, `1:05.20`, `1:02:03.4`, or a number with `s` / `ms`."""
    raw = (value or "").strip()
    try:
        if raw.endswith("ms"):
            return int(float(raw[:-2]))
        seconds = 0.0
        parts = raw.removesuffix("s").split(":")
        if len(parts) > 3:
            return None
        for part in parts:
            seconds = seconds * 60 + float(part)
        return round(seconds * 1000)
    except (ValueError, OverflowError):
        return None


def _tree(document: str) -> Element:
    """ElementTree, but with prefixes left as written (`ttm:agent`), since not every host
    declares them, and with DTDs refused: these documents come from strangers."""

    def refuse(*_args: Any) -> None:
        raise _Refused("DTD in a lyrics document")

    builder = TreeBuilder()
    parser = expat.ParserCreate()
    parser.buffer_text = True
    parser.StartElementHandler = builder.start
    parser.EndElementHandler = builder.end
    parser.CharacterDataHandler = builder.data
    parser.StartDoctypeDeclHandler = refuse
    parser.Parse(document, True)
    return builder.close()


def _named(root: Element, name: str) -> list[Element]:
    return [e for e in root.iter() if e.tag.rpartition(":")[2] == name]


def _has_timed_child(element: Element) -> bool:
    return any(child.get("begin") or _has_timed_child(child) for child in element)


def _role(element: Element) -> str:
    return element.get("ttm:role") or element.get("role") or ""


def _text(element: Element, skipped: set[str] = SKIPPED_ROLES) -> str:
    """The words in an element, without translations and romanisations."""
    inner = "".join(("" if _role(c) in skipped else _text(c, skipped)) + (c.tail or "") for c in element)
    return (element.text or "") + inner


def _collect(node: Element, out: list[Piece], backing: list[Piece]) -> None:
    """Flattens a paragraph into its innermost timed spans and the text between them.
    A background-vocal span and everything under it goes to `backing` instead."""
    if node.text:
        out.append((node.text, None, None))
    for child in node:
        role = _role(child)
        if role not in SKIPPED_ROLES:
            sink = backing if role == BACKGROUND_ROLE else out
            begin, end = clock_ms(child.get("begin")), clock_ms(child.get("end"))
            if begin is not None and end is not None and not _has_timed_child(child):
                sink.append((_text(child), begin, end))
            else:
                _collect(child, sink, backing)
        if child.tail:
            out.append((child.tail, None, None))


def parse_ttml(document: str) -> list[Obj]:
    """`<p>` per sung line, a `<span begin end>` per syllable. [] if it isn't that."""
    try:
        root = _tree(document)
    except (expat.ExpatError, _Refused, AssertionError):
        return []
    types = {}
    for agent in _named(root, "agent"):
        if agent.get("xml:id") and agent.get("type"):
            types[agent.get("xml:id")] = agent.get("type")

    sung: list[tuple[Obj, int | None, str]] = []
    for p in _named(root, "p"):
        pieces: list[Piece] = []
        backing: list[Piece] = []
        _collect(p, pieces, backing)
        begin, end = clock_ms(p.get("begin")), clock_ms(p.get("end"))
        words, under = words_from(pieces), words_from(backing)
        if words:
            line = _line(words, begin)
            end = max(w[1] for w in words + under)
            if under:
                line["bg"] = " ".join(w[2] for w in under)
        else:
            # Line-timed TTML: a stamp and bare text.
            text = " ".join(_text(p, SKIPPED_ROLES | {BACKGROUND_ROLE}).split())
            if begin is None or not text:
                continue
            line = {"t": begin, "x": text}
        sung.append((line, end, p.get("ttm:agent") or p.get("agent") or ""))
    return _finish(sung, types)


# --- LyricsPlus' JSON -----------------------------------------------------------
def _num(value: Any) -> int | None:
    return round(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def parse_lyricsplus(body: Any) -> list[Obj]:
    """`{"lyrics": [{"time", "duration", "text", "syllabus": [{"time", "duration", "text"}],
    "element": {"singer"}}], "metadata": {"agents"}}`; [] if it isn't that."""
    rows = body.get("lyrics") if isinstance(body, dict) else None
    metadata = body.get("metadata") if isinstance(body, dict) else None
    agents = metadata.get("agents") if isinstance(metadata, dict) else None
    types = {}
    for key, agent in (agents.items() if isinstance(agents, dict) else ()):
        if isinstance(agent, dict) and agent.get("type"):
            types[str(agent.get("alias") or key)] = str(agent["type"])

    sung: list[tuple[Obj, int | None, str]] = []
    marked: set[int] = set()
    for row in rows if isinstance(rows, list) else ():
        start = _num(row.get("time")) if isinstance(row, dict) else None
        if start is None:
            continue
        syllables = row.get("syllabus")
        words = words_from(
            (str(s["text"]), _num(s["time"]), _num(s["time"]) + (_num(s.get("duration")) or 0))
            for s in (syllables if isinstance(syllables, list) else ())
            if isinstance(s, dict) and s.get("text") and _num(s.get("time")) is not None
        )
        text = " ".join(str(row.get("text") or "").split())
        if words:
            line, end = _line(words, start), max(w[1] for w in words)
        elif text:
            duration = _num(row.get("duration")) or 0
            line, end = {"t": start, "x": text}, start + duration if duration > 0 else None
        else:
            continue
        element = row.get("element")
        # The older shape of the API marks the side itself, in a list of tags.
        if isinstance(element, list) and {"opposite", "right"} & {t for t in element if isinstance(t, str)}:
            marked.add(len(sung))
        singer = element.get("singer") if isinstance(element, dict) else ""
        sung.append((line, end, singer if isinstance(singer, str) else ""))
    return _finish(sung, types, marked)


# --- is it this recording? -----------------------------------------------------------
_BRACKETED = re.compile(r"[(\[][^)\]]*[)\]]")
_ARTIST_SEPARATORS = re.compile(r"\s*(?:,|&|;|/|\s+and\s+|\s+x\s+|\s+with\s+|\s+feat\.?\s+|\s+ft\.?\s+)\s*", re.IGNORECASE)
# Words that make it a different recording, not a different label.
_VERSION_WORDS = {
    "live", "remix", "remixed", "mix", "acoustic", "unplugged", "instrumental", "karaoke", "cappella",
    "acapella", "demo", "edit", "version", "cover", "sped", "slowed", "reverb", "nightcore", "lofi",
    "orchestral", "extended",
}
DURATION_TOLERANCE_S = 3.0


def _normal(value: str) -> str:
    plain = "".join(c for c in unicodedata.normalize("NFD", value) if not unicodedata.combining(c))
    return " ".join("".join(c if c.isalnum() else " " for c in plain.lower()).split())


def _core(title: str) -> str:
    return _normal(_BRACKETED.sub(" ", title).split(" - ")[0]) or _normal(title)


def _version(title: str) -> set[str]:
    extras = " ".join(_BRACKETED.findall(title)) + " " + title.partition(" - ")[2]
    return set(_normal(extras).split()) & _VERSION_WORDS


def _artists(names: str) -> set[str]:
    return {n for n in map(_normal, _ARTIST_SEPARATORS.split(names)) if n}


def same_recording(hits: list[Any], q: Query) -> Obj | None:
    """The hit that is this recording, or None if none is sure to be. The wrong words
    scrolling in time with the right song are worse than no words, so every test is a
    requirement: title, version (live, remix, ...), one shared artist, length within 3 s."""
    wanted = _artists(q.artists)

    def distance(hit: Obj) -> float:
        length = hit.get("duration")
        return abs(length - q.duration_ms / 1000) if q.duration_ms and isinstance(length, (int, float)) else 0.0

    fits = [
        h for h in hits
        if isinstance(h, dict)
        and _core(str(h.get("track_name") or "")) == _core(q.title)
        and _version(str(h.get("track_name") or "")) == _version(q.title)
        and (not wanted or wanted & _artists(str(h.get("artist_name") or "")))
        and distance(h) <= DURATION_TOLERANCE_S
    ]
    return min(fits, key=distance, default=None)


# --- the services ---------------------------------------------------------------------
class _WordSource:
    """What the three have in common: a GET that is short, small and never redirected."""

    name = ""
    label = ""
    detail = ""
    word_timed = True

    def __init__(self, session: Callable[[], ClientSession | None]) -> None:
        self._session = session

    async def _get(self, url: str, params: dict[str, str] | None = None) -> str | None:
        session = self._session()
        if session is None:
            raise LyricsUnavailable("no HTTP session")
        async with session.get(url, params=params, headers={"User-Agent": USER_AGENT},
                               allow_redirects=False, timeout=TIMEOUT) as resp:
            if resp.status == 404:
                return None
            if resp.status != 200:
                raise LyricsUnavailable(f"{self.label} answered HTTP {resp.status}")
            data = await resp.content.read(MAX_BYTES + 1)
            while len(data) <= MAX_BYTES and (more := await resp.content.read(MAX_BYTES + 1 - len(data))):
                data += more
            if len(data) > MAX_BYTES:
                raise LyricsUnavailable(f"{self.label} sent too much")
            return data.decode("utf-8", "replace")

    def _found(self, lines: list[Obj]) -> Found | None:
        return Found(self.name, synced=lines) if any("x" in line for line in lines) else None


def _loads(text: str | None) -> Any:
    return json.loads(text) if text else None


class BetterLyrics(_WordSource):
    """The backend of the browser extension of the same name: one call, Apple's TTML."""

    name = "betterlyrics"
    label = "BetterLyrics"
    detail = "Word by word"

    def __init__(self, base: str, session: Callable[[], ClientSession | None]) -> None:
        super().__init__(session)
        self.base = base.rstrip("/")

    async def find(self, q: Query) -> Found | None:
        params = {"s": clean_title(q.title), "a": q.first_artist}
        if q.duration_ms >= 1000:
            params["d"] = str(q.duration_ms // 1000)
        if q.album:
            params["al"] = q.album
        body = await self._get(self.base + "/getLyrics", params)
        if body and not body.lstrip().startswith("<"):
            answer = _loads(body)
            body = answer.get("ttml") if isinstance(answer, dict) else None
        return self._found(parse_ttml(body)) if isinstance(body, str) else None


class BiniLyrics(_WordSource):
    """The same catalogue behind another matcher. The search answers with an address, so
    the document is a second request, to one of these hosts only."""

    name = "binilyrics"
    label = "BiniLyrics"
    detail = "Word by word, exact recording"
    DOCUMENT_HOSTS = frozenset({"lyrics-storage.binimum.org", "lrc.red"})

    def __init__(self, base: str, session: Callable[[], ClientSession | None]) -> None:
        super().__init__(session)
        self.base = base.rstrip("/")

    def _may_fetch(self, url: Any) -> bool:
        if not isinstance(url, str):
            return False
        there, home = urlsplit(url), urlsplit(self.base)
        return (there.scheme == "https" and there.netloc in self.DOCUMENT_HOSTS
                or (there.scheme, there.netloc) == (home.scheme, home.netloc))

    async def find(self, q: Query) -> Found | None:
        params = {"track": clean_title(q.title), "artist": q.first_artist}
        if q.album:
            params["album"] = q.album
        if q.duration_ms >= 1000:
            params["duration"] = str(q.duration_ms // 1000)
        answer = _loads(await self._get(self.base + "/", params))
        results = answer.get("results") if isinstance(answer, dict) else None
        hit = same_recording(results if isinstance(results, list) else [], q)
        url = hit.get("lyricsUrl") if hit else None
        if not self._may_fetch(url):
            return None
        document = await self._get(url)
        return self._found(parse_ttml(document)) if document else None


class LyricsPlus(_WordSource):
    """The backend of the YouLy+ extension, on volunteer mirrors that come and go. All are
    asked at once and the first real answer wins."""

    name = "lyricsplus"
    label = "LyricsPlus"
    detail = "Word by word, often down"

    def __init__(self, mirrors: Iterable[str], session: Callable[[], ClientSession | None]) -> None:
        super().__init__(session)
        self.mirrors = [m.rstrip("/") for m in mirrors]

    async def _ask(self, mirror: str, params: dict[str, str]) -> Found | None:
        return self._found(parse_lyricsplus(_loads(await self._get(mirror + "/v2/lyrics/get", params))))

    async def find(self, q: Query) -> Found | None:
        params = {"title": clean_title(q.title), "artist": q.first_artist}
        if q.duration_ms >= 1000:
            params["duration"] = str(q.duration_ms // 1000)
        if q.album:
            params["album"] = q.album
        answered = False
        tasks = [asyncio.ensure_future(self._ask(mirror, params)) for mirror in self.mirrors]
        try:
            for next_done in asyncio.as_completed(tasks):
                try:
                    found = await next_done
                except (TimeoutError, ClientError, LyricsUnavailable, ValueError):
                    continue
                answered = True
                if found:
                    return found
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
        if not answered:
            raise LyricsUnavailable("no LyricsPlus mirror answered")
        return None


def without_words(body: Obj) -> Obj:
    """The answer with each line's word timings (`w`) dropped: the phone doesn't
    light words up yet (E2 waits for N8 frame numbers), so it needn't parse them."""
    lines = body.get("lines") or []
    if not any("w" in line for line in lines):
        return body
    return dict(body, lines=[{k: v for k, v in line.items() if k != "w"} for line in lines])
