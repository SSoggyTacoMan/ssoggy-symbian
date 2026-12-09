"""Parse an AO3 work page's metadata block.

VERIFY-LIVE: selectors (dl.work.meta, dd.fandom, div.userstuff ...) are from memory and third-party
scrapers, and the fixture is hand-written. Live HTML has not been fetched (AO3 returned 429 in M0).
"""
import re
from html import unescape


def _between(html, start, end):
    """Text between the first `start` and the next `end` after it, else None (linear, no backtracking)."""
    i = html.find(start)
    if i < 0:
        return None
    i += len(start)
    j = html.find(end, i)
    return html[i:j] if j >= 0 else None


def _dd(html, cls):
    inner = _between(html, '<dd class="%s tags">' % cls, "</dd>")
    if inner is None:
        return []
    return [unescape(t).strip() for t in re.findall(r'<a [^>]*class="tag"[^>]*>(.*?)</a>', inner)]


def _stat(html, cls):
    inner = _between(html, '<dd class="%s">' % cls, "</dd>")
    return unescape(re.sub(r"<[^>]+>", "", inner)).strip() if inner is not None else ""


def parse_work(html):
    title = _between(html, '<h2 class="title heading">', "</h2>")
    author = _between(html, '<a rel="author"', "</a>")
    if author is not None:
        author = author.partition(">")[2]
    module = html.find('<div class="summary module">')
    summary = _between(html[module:], '<blockquote class="userstuff">', "</blockquote>") if module >= 0 else None
    return {
        "title": unescape(title).strip() if title else "",
        "author": unescape(author).strip() if author else "Anonymous",
        "rating": _dd(html, "rating"),
        "fandoms": _dd(html, "fandom"),
        "relationships": _dd(html, "relationship"),
        "tags": _dd(html, "freeform"),
        "summary_html": summary.strip() if summary is not None else "",
        "words": _stat(html, "words"),
        "chapters": _stat(html, "chapters"),
    }


def chapter_html(html):
    """The body of the reading text: every div.userstuff inside #chapters, joined."""
    m = re.search(r'<div id="chapters"[^>]*>(.*)', html, re.S)
    part = m.group(1) if m else html
    part = re.sub(r'<h3 class="landmark[^>]*>.*?</h3>', "", part, flags=re.S)  # "Chapter Text" label
    return "\n".join(re.findall(r'<div class="userstuff[^"]*"[^>]*>(.*?)</div>', part, re.S))
