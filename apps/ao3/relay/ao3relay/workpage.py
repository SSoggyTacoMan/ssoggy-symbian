"""Parse an AO3 work page's metadata block.

VERIFY-LIVE: selectors (dl.work.meta, dd.fandom, div.userstuff ...) are from memory and third-party
scrapers, and the fixture is hand-written. Live HTML has not been fetched (AO3 returned 429 in M0).
"""
import re
from html import unescape


def _dd(html, cls):
    m = re.search(r'<dd class="%s tags">(.*?)</dd>' % cls, html, re.S)
    return [unescape(t).strip() for t in re.findall(r'<a [^>]*class="tag"[^>]*>(.*?)</a>', m.group(1))] if m else []


def _stat(html, cls):
    m = re.search(r'<dd class="%s">(.*?)</dd>' % cls, html, re.S)
    return unescape(re.sub(r"<[^>]+>", "", m.group(1))).strip() if m else ""


def parse_work(html):
    title = re.search(r'<h2 class="title heading">\s*(.*?)\s*</h2>', html, re.S)
    author = re.search(r'<a rel="author"[^>]*>(.*?)</a>', html)
    summary = re.search(r'<div class="summary module">.*?<blockquote class="userstuff">(.*?)</blockquote>', html, re.S)
    return {
        "title": unescape(title.group(1)).strip() if title else "",
        "author": unescape(author.group(1)).strip() if author else "Anonymous",
        "rating": _dd(html, "rating"),
        "fandoms": _dd(html, "fandom"),
        "relationships": _dd(html, "relationship"),
        "tags": _dd(html, "freeform"),
        "summary_html": summary.group(1).strip() if summary else "",
        "words": _stat(html, "words"),
        "chapters": _stat(html, "chapters"),
    }


def chapter_html(html):
    """The body of the reading text: every div.userstuff inside #chapters, joined."""
    m = re.search(r'<div id="chapters"[^>]*>(.*)', html, re.S)
    part = m.group(1) if m else html
    part = re.sub(r'<h3 class="landmark[^>]*>.*?</h3>', "", part, flags=re.S)  # "Chapter Text" label
    return "\n".join(re.findall(r'<div class="userstuff[^"]*"[^>]*>(.*?)</div>', part, re.S))
