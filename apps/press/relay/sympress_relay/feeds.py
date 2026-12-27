"""RSS, Atom and RDF to entries. feedparser does the reading; this decides what we keep."""

from __future__ import annotations

import calendar
import hashlib
import io
import time
from dataclasses import dataclass, field

import feedparser
import lxml.html

from .sanitize import Content, http_url, plain_text, sanitize

MAX_ENTRIES = 100  # per fetch, newest first: RTL Nieuws lists 750 items, the phone shows 100 per page
FULL_TEXT = 600    # characters of text in the feed that count as the whole article
FEED_TYPES = ("application/rss+xml", "application/atom+xml", "application/rdf+xml", "application/feed+json")


class NotAFeed(ValueError):
    pass


@dataclass
class ParsedEntry:
    guid: str
    url: str | None
    title: str
    author: str | None
    published_at: int | None
    summary: str
    content: Content
    full: bool
    image_url: str | None = None
    enclosure_url: str | None = None
    enclosure_type: str | None = None
    enclosure_len: int | None = None
    content_key: str = ""


@dataclass
class ParsedFeed:
    title: str
    site_url: str | None
    entries: list[ParsedEntry] = field(default_factory=list)
    image_url: str | None = None


def _when(entry, now: float) -> int | None:
    for key in ("published_parsed", "updated_parsed", "created_parsed"):
        stamp = entry.get(key)
        if stamp:
            try:
                at = calendar.timegm(stamp)
            except (OverflowError, ValueError):
                continue
            if at > 0:
                return min(at, int(now))  # a date in the future would stay on top for ever
    return None


def _picture(entry, link: str | None) -> str | None:
    """The entry's own picture: an image enclosure, media:content or media:thumbnail."""
    found = [e.get("href") for e in entry.get("enclosures", []) if (e.get("type") or "").startswith("image/")]
    found += [m.get("url") for m in entry.get("media_content", [])
              if m.get("medium") == "image" or (m.get("type") or "").startswith("image/")]
    found += [m.get("url") for m in entry.get("media_thumbnail", [])]
    return next((url for url in (http_url(u, link) for u in found) if url), None)


def _enclosure(entry, link: str | None) -> dict:
    for e in entry.get("enclosures", []):
        kind = (e.get("type") or "").lower()
        url = http_url(e.get("href"), link)
        if url and kind.startswith(("audio/", "video/")):
            size = str(e.get("length") or "")
            return {"enclosure_url": url, "enclosure_type": kind[:80],
                    "enclosure_len": min(int(size), 2**53) if size.isascii() and size.isdigit() and int(size[:20]) else None}
    return {}


def _entry(entry, now: float, feed_link: str | None) -> ParsedEntry:
    link = http_url(entry.get("link"), feed_link)
    title = plain_text(entry.get("title") or "", 300)
    published = _when(entry, now)
    guid = entry.get("id") or link or hashlib.sha256(f"{title}|{published}".encode()).hexdigest()
    bodies = [c.get("value") or "" for c in entry.get("content", [])]
    summary = entry.get("summary") or ""
    html = max([*bodies, summary], key=len)
    picture = _picture(entry, link)
    content = sanitize(html, link or feed_link, title, picture)
    if picture is None and content.images:  # the first picture in the text becomes the lead picture
        picture = content.images[0]
        content = sanitize(html, link or feed_link, title, picture)
    return ParsedEntry(
        guid=guid[:1000], url=link, title=title or "(zonder titel)", author=plain_text(entry.get("author") or "", 120) or None,
        published_at=published, summary=plain_text(summary or html), content=content, full=len(content.text) >= FULL_TEXT,
        image_url=picture, content_key=hashlib.sha256(f"{title}\0{link}\0{html}".encode("utf-8", "replace")).hexdigest(),
        **_enclosure(entry, link))


def parse(body: bytes, url: str, content_type: str = "", now: float | None = None) -> ParsedFeed:
    """Raises NotAFeed when the body is something else, such as a web page."""
    # A file object on purpose: feedparser would try bytes or a string as a file name or URL first.
    d = feedparser.parse(io.BytesIO(body), response_headers={"content-type": content_type or "application/xml",
                                                             "content-location": url})
    if not d.get("version") and not d.entries:
        raise NotAFeed("Dit is geen RSS- of Atom-feed.")
    now = time.time() if now is None else now
    site = http_url(d.feed.get("link"), url)
    seen: set[str] = set()
    entries = []
    # Newest first before reading them: a feed can list thousands, and reading one costs far more than dating it.
    dated = [(_when(raw, now), raw) for raw in d.entries]
    dated.sort(key=lambda pair: now if pair[0] is None else pair[0], reverse=True)
    for _, raw in dated:
        entry = _entry(raw, now, site or url)
        if entry.guid not in seen:
            seen.add(entry.guid)
            entries.append(entry)
            if len(entries) == MAX_ENTRIES:
                break
    return ParsedFeed(plain_text(d.feed.get("title") or "", 120), site, entries,
                      http_url((d.feed.get("image") or {}).get("href"), site or url))


def discover(body: bytes, url: str) -> str | None:
    """The feed a web page points to with <link rel="alternate">."""
    try:
        root = lxml.html.document_fromstring(body)
    except (lxml.etree.ParserError, ValueError):
        return None
    for link in root.iter("link"):
        if "alternate" in (link.get("rel") or "").lower().split() and (link.get("type") or "").lower() in FEED_TYPES[:3]:
            found = http_url(link.get("href"), url)
            if found and "comments" not in found:
                return found
    return None
