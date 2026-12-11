"""Word-timed lyrics: Apple Music's TTML, as unofficial mirrors serve it (S7, E1/E3).

Ported from BitChord (GPL-3.0, https://github.com/kushagrasinghx/BitChord, commit
a085ac6): `TtmlLyrics.kt` (the parser), `LyricAlignments.kt` (duet sides),
`ProviderLyrics.kt` (`unwrap`) and `BetterLyrics.kt` (the source). See NOTICE.md.

A document is one `<p>` per sung line, each holding one `<span>` per syllable
with its own `begin`/`end`. Syllables of one word are adjacent spans with no
whitespace between them ("e" + "nough"), so whitespace, not the span boundary,
separates words.

Each line comes out in lyrics.py's shape plus:

    "w": [[startMs, endMs, "word"], ...]   word timings (sent only on ?words=1)
    "side": "end"                          sung from the right (a duet's other voice)
    "bg": "background vocal text"          the answering vocal, shown under the line

**These hosts mirror Apple Music's lyrics without a licence.** The source is
off unless the relay runs with SYMSPOT_WORD_LYRICS=1 (config.word_lyrics).
"""

from __future__ import annotations

import json
import logging
import re
import xml.etree.ElementTree as ET
from collections.abc import Callable
from typing import Any

from aiohttp import ClientSession

from .lyrics import (
    MIN_GAP_MS,
    USER_AGENT,
    Found,
    LyricsUnavailable,
    Query,
    clean_title,
    first_artist,
)

log = logging.getLogger(__name__)

Obj = dict[str, Any]

# Roles that are not this line at all: translations and romanisations.
SKIPPED_ROLES = {"x-translation", "x-roman"}
# The answering vocal: kept apart and shown under its line.
BACKGROUND_ROLE = "x-bg"
# Apple's reserved voices: everyone at once, and the other singer.
GROUP_AGENT, OTHER_AGENT = "v1000", "v2000"
# Past this share of lines on the right, the whole song is flipped.
MOSTLY_RIGHT = 0.85
# A document this big is not lyrics.
MAX_BYTES = 2_000_000
_XML_ID = "{http://www.w3.org/XML/1998/namespace}id"
_DTD = re.compile(r"<!\s*(DOCTYPE|ENTITY)", re.IGNORECASE)


def _local(name: str) -> str:
    """`{namespace}agent` and `ttm:agent` both read as `agent`."""
    return name.rsplit("}", 1)[-1].rsplit(":", 1)[-1]


def _attr(el: ET.Element, name: str) -> str:
    """An attribute by its local name, whatever namespace it was written in."""
    for key, value in el.attrib.items():
        if _local(key) == name:
            return value
    return ""


def time_ms(value: str | None) -> int | None:
    """TTML clock values: `27.395`, `1:05.20`, `1:02:03.4`, `12.5s`, `250ms`."""
    raw = (value or "").strip()
    if not raw:
        return None
    try:
        if raw.endswith("ms"):
            return int(float(raw[:-2]))
        parts = [float(p) for p in raw.removesuffix("s").split(":")]
    except ValueError:
        return None
    if len(parts) > 3:
        return None
    seconds = 0.0
    for p in parts:
        seconds = seconds * 60 + p
    return int(seconds * 1000)


# --- one paragraph -----------------------------------------------------------
def _has_timed_child(el: ET.Element) -> bool:
    return any(_attr(c, "begin") or _has_timed_child(c) for c in el)


def _collect(el: ET.Element, out: list, backing: list) -> None:
    """Flattens a paragraph into ("t", text) and ("s", text, start, end) pieces in
    document order. Nested timed spans recurse to their leaves; spans with the
    background role (and everything under them) go to `backing`."""
    if el.text:
        out.append(("t", el.text))
    for child in el:
        role = _attr(child, "role")
        if role not in SKIPPED_ROLES:
            sink = backing if role == BACKGROUND_ROLE else out
            begin, end = time_ms(_attr(child, "begin")), time_ms(_attr(child, "end"))
            if begin is not None and end is not None and not _has_timed_child(child):
                sink.append(("s", "".join(child.itertext()), begin, end))
            else:
                _collect(child, sink, backing)
        # The text after a child belongs to its parent, even after a skipped one.
        if child.tail:
            out.append(("t", child.tail))


def _words(pieces: list) -> list[list]:
    """Glues syllables back into words: a word ends at the first whitespace after
    it, and runs from its first syllable's start to its last one's end."""
    words: list[list] = []
    current: list[str] = []
    start = end = 0
    timed = False

    def flush() -> None:
        nonlocal timed
        text = "".join(current).strip()
        current.clear()
        if text and timed:
            words.append([start, end, text])
        timed = False

    for piece in pieces:
        if piece[0] == "t":
            if not piece[1].strip():
                flush()
            elif timed:
                current.append(piece[1])  # trailing punctuation joins its word
            continue
        _, text, s, e = piece
        if not text.strip():
            continue
        if text[0].isspace():
            flush()
        if not current:
            start = s
        current.append(text.strip())
        end = e
        timed = True
        if text[-1].isspace():
            flush()
    flush()
    return words


def _line(p: ET.Element) -> Obj | None:
    pieces: list = []
    backing: list = []
    _collect(p, pieces, backing)
    words = _words(pieces)
    begin = time_ms(_attr(p, "begin"))
    if not words:
        # Line-synced TTML: a stamp and bare text, no spans.
        text = " ".join("".join(p.itertext()).split())
        if begin is None or not text:
            return None
        end = time_ms(_attr(p, "end"))
        line: Obj = {"t": begin, "x": text}
        if end is not None and end > begin:
            line["until"] = end
        return line
    # Prefer the paragraph's own stamp: Apple sets it a hair before a soft
    # first consonant, and that lead-in is when the line should appear.
    first = words[0][0]
    line = {
        "t": min(begin, first) if begin is not None else first,
        "x": " ".join(w[2] for w in words),
        "w": words,
        "until": words[-1][1],
    }
    bg = _words(backing)
    if bg:
        line["bg"] = " ".join(w[2] for w in bg)
    return line


# --- duets (LyricAlignments.kt) ---------------------------------------------------
def line_sides(singers: list[str | None], types: dict[str, str]) -> list[str]:
    """"start" or "end" per line. Sides alternate every time the voice changes; a
    line sung by everyone stays left without changing whose turn it is. Flipped
    when nearly every line came out on the right."""
    left = True
    last: str | None = None
    rightward = placed = 0
    sides: list[str] = []
    for singer in singers:
        if not singer:
            sides.append("start")
            continue
        kind = types.get(singer) or {GROUP_AGENT: "group", OTHER_AGENT: "other"}.get(singer, "person")
        placed += 1
        if kind == "group":
            sides.append("start")
            continue
        if last is None:
            left = kind != "other"
        elif singer != last:
            left = not left
        last = singer
        rightward += 0 if left else 1
        sides.append("start" if left else "end")
    if placed and rightward / placed >= MOSTLY_RIGHT:
        return ["end" if s == "start" else "start" for s in sides]
    return sides


def _with_gaps(lines: list[Obj]) -> list[Obj]:
    """Instrumental breaks where the singing stops for MIN_GAP_MS or more, and
    for a long intro (as lyrics.parse_lrc does for LRC)."""
    out: list[Obj] = []
    if lines and lines[0]["t"] >= MIN_GAP_MS:
        out.append({"t": 0, "gap": 1})
    for i, line in enumerate(lines):
        until = line.pop("until", None)
        out.append(line)
        nxt = lines[i + 1]["t"] if i + 1 < len(lines) else None
        if until is not None and nxt is not None and nxt - until >= MIN_GAP_MS:
            out.append({"t": until, "gap": 1})
    return out


def parse(ttml: str) -> list[Obj]:
    """Lines in lyrics.py's shape; [] for anything that isn't usable TTML.

    Lyrics come from third-party hosts: documents with a DTD (entity tricks)
    or over MAX_BYTES are refused before parsing."""
    if not ttml or len(ttml) > MAX_BYTES or _DTD.search(ttml):
        return []
    try:
        root = ET.fromstring(ttml)
    except ET.ParseError:
        return []
    types = {}
    for el in root.iter():
        if _local(el.tag) == "agent":
            ident = el.get(_XML_ID) or _attr(el, "id")
            if ident and el.get("type"):
                types[ident] = el.get("type")
    sung: list[tuple[Obj, str | None]] = []
    for p in root.iter():
        if _local(p.tag) != "p":
            continue
        line = _line(p)
        if line is not None:
            sung.append((line, _attr(p, "agent") or None))
    sung.sort(key=lambda pair: pair[0]["t"])
    sides = line_sides([s for _, s in sung], types)
    lines = []
    for (line, _), side in zip(sung, sides, strict=True):
        if side == "end":
            line["side"] = "end"
        lines.append(line)
    return _with_gaps(lines)


# --- provider envelopes (ProviderLyrics.kt) -------------------------------------------
CONTENT_KEYS = ("ttml", "ttmlContent", "lyrics", "lrc", "content", "text", "data", "result", "response")


def _extract(value: Any) -> str | None:
    if isinstance(value, str):
        text = value.strip()
        try:
            nested = json.loads(text)
        except ValueError:
            return text
        return _extract(nested) if isinstance(nested, dict | list) else text
    if isinstance(value, list):
        joined = "\n".join(x for x in map(_extract, value) if x)
        return joined or None
    if isinstance(value, dict):
        if value.get("isError") is True or value.get("ok") is False or value.get("error") not in (None, False, ""):
            return None
        for key in CONTENT_KEYS:
            if key in value:
                found = _extract(value[key])
                if found:
                    return found
    return None


def unwrap(raw: str) -> str | None:
    """The lyric text inside one or two JSON envelopes (or the raw body)."""
    value = raw.replace("﻿", "").strip()
    if not value:
        return None
    try:
        body = json.loads(value)
    except ValueError:
        text = value
    else:
        text = _extract(body) or ""
    if "&lt;tt" in text.lower():
        text = (text.replace("&lt;", "<").replace("&gt;", ">").replace("&quot;", '"')
                .replace("&#39;", "'").replace("&apos;", "'").replace("&amp;", "&"))
    return text.strip() or None


def looks_like_ttml(text: str) -> bool:
    return bool(re.search(r"<tt(?:\s|>)", text, re.IGNORECASE)) or "http://www.w3.org/ns/ttml" in text


class BetterLyrics:
    """Word-timed lyrics from BetterLyrics' original host: one key-less call keyed
    on title, artist and duration, answering with Apple Music TTML.
    Unofficial; asked only when config.word_lyrics is on."""

    name = "betterlyrics"
    BASE = "https://lyrics-api.boidu.dev"

    def __init__(self, base: str, session: Callable[[], ClientSession | None]) -> None:
        self.base = base.rstrip("/")
        self._session = session

    async def find(self, q: Query) -> Found | None:
        session = self._session()
        if session is None:
            raise LyricsUnavailable("no HTTP session")
        params = {"s": clean_title(q.title), "a": first_artist(q.artists)}
        if not params["s"] or not params["a"]:
            return None
        if q.duration_ms >= 1000:
            params["d"] = str(q.duration_ms // 1000)
        if q.album:
            params["al"] = q.album
        async with session.get(
            self.base + "/getLyrics", params=params, headers={"User-Agent": USER_AGENT}, allow_redirects=False
        ) as resp:
            if resp.status == 404:
                return None
            if resp.status != 200:
                raise LyricsUnavailable(f"BetterLyrics answered HTTP {resp.status}")
            raw = await resp.text()
        if len(raw) > MAX_BYTES:
            return None
        text = unwrap(raw)
        if not text or not looks_like_ttml(text):
            return None
        lines = parse(text)
        if not any("x" in line for line in lines):
            return None
        return Found(self.name, synced=lines)


def without_words(body: Obj) -> Obj:
    """The lyrics body with each line's `w` dropped (the phone's default)."""
    lines = body.get("lines") or []
    if not any("w" in line for line in lines):
        return body
    return dict(body, lines=[{k: v for k, v in line.items() if k != "w"} for line in lines])
