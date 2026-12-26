"""Article HTML to the phone's markup.

Nothing of the source HTML is passed through: the text is collected as styled runs and written
out again with our own few tags, so the result is always well formed and safe for Qt's rich text.

The markup is a string of blocks separated by a blank line (docs/PROTOCOL.md):
  text with <b> <i> <u> <br> <a href="http(s)://..."> and the entities &amp; &lt; &gt; &quot;
  "• " or "1. " starts a list item, "&gt; " starts a quote, a heading is one bold line
  [[img:N]] on its own is the Nth picture (1-based) of the entry
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from urllib.parse import urljoin, urlsplit

import lxml.html

MAX_CHARS = 30_000
MAX_IMAGES = 6
MAX_URL = 2000

DROP = frozenset("""script style iframe frame object embed applet form button input select textarea noscript svg math
canvas video audio source track template head title meta link nav dialog""".split())
BLOCK = frozenset("""p div section article header footer main aside figure figcaption table thead tbody tfoot tr caption
ul ol dl dt dd li blockquote address pre hr h1 h2 h3 h4 h5 h6 details summary body html center""".split())
STYLE = {"b": "b", "strong": "b", "i": "i", "em": "i", "cite": "i", "u": "u", "ins": "u",
         "h1": "b", "h2": "b", "h3": "b", "h4": "b", "h5": "b", "h6": "b", "th": "b", "dt": "b"}
# Lines that are page furniture, not article text.
NOISE = frozenset({"advertentie", "advertisement", "lees meer", "lees verder"})
CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\u200b\u2028\u2029\ufeff\ufffe\uffff]|[\ud800-\udfff]")
SPACE = re.compile(r"[ \t\r\n\f\xa0]+")


@dataclass
class Content:
    markup: str = ""
    text: str = ""
    images: list[str] = field(default_factory=list)
    word_count: int = 0
    truncated: bool = False


def escape(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def http_url(value: str | None, base: str | None = None) -> str | None:
    """An absolute http(s) URL, or None."""
    value = CONTROL.sub("", value or "").strip()
    if not value:
        return None  # urljoin would answer with the base address
    try:
        url = urljoin(base or "", value)
        parts = urlsplit(url)
        if parts.scheme.lower() in ("http", "https") and parts.hostname and len(url) <= MAX_URL:
            return url
    except ValueError:
        pass
    return None


def _same_picture(url: str) -> str:
    return url.split("?", 1)[0]


class _Writer:
    def __init__(self, base: str | None, title: str | None, lead_image: str | None):
        self.base = base
        self.title = SPACE.sub(" ", title or "").strip().lower()
        self.seen = {_same_picture(lead_image)} if lead_image else set()
        self.blocks: list[str] = []
        self.texts: list[str] = []
        self.images: list[str] = []
        self.runs: list[tuple[str, tuple[str, ...], str | None]] = []
        self.prefix = ""
        self.quote = 0
        self.size = 0
        self.truncated = False
        self.numbers: dict = {}     # ordered list -> its items so far

    # ---- walking
    def walk(self, node, styles: tuple[str, ...] = (), href: str | None = None, pre: bool = False) -> None:
        if self.truncated:
            return
        tag = node.tag if isinstance(node.tag, str) else None  # comments and processing instructions have no name
        if tag is None or tag in DROP or node.get("hidden") is not None:
            return
        if tag == "br":
            self.runs.append(("\n", (), None))
            return
        if tag == "img":
            self.image(node)
            return
        if tag in BLOCK:
            self.flush()
        if tag in STYLE and STYLE[tag] not in styles:
            styles = (*styles, STYLE[tag])
        if tag == "a":
            href = http_url(node.get("href"), self.base)
        if tag == "li":
            self.prefix = self.bullet(node)
        self.quote += tag == "blockquote"
        pre = pre or tag == "pre"
        self.add(node.text, styles, href, pre)
        for child in node:
            self.walk(child, styles, href, pre)
            self.add(child.tail, styles, href, pre)
        if tag in ("td", "th"):
            self.add(" ", (), None, False)
        if tag in BLOCK:
            self.flush()
        self.quote -= tag == "blockquote"
        if tag == "li":
            self.prefix = ""

    def bullet(self, node) -> str:
        parent = node.getparent()
        if parent is not None and parent.tag == "ol":   # counted, not looked up: a list can have 100,000 items
            self.numbers[parent] = self.numbers.get(parent, 0) + 1
            return "%d. " % self.numbers[parent]
        return "• "

    def add(self, text: str | None, styles: tuple[str, ...], href: str | None, pre: bool) -> None:
        if not text:
            return
        text = CONTROL.sub("", text)
        text = text.replace("\r", "").replace("\t", "    ") if pre else SPACE.sub(" ", text)
        if text:
            self.runs.append((text.replace("[[", "[ ["), styles, href))  # article text can't fake a picture token

    def image(self, node) -> None:
        src = node.get("src") or ""
        if not src or src.startswith("data:"):  # lazy loading keeps the real address elsewhere
            src = node.get("data-src") or node.get("data-original") or (node.get("srcset") or "").split(" ")[0].rstrip(",")
        url = http_url(src, self.base)
        tiny = any((node.get(side) or "").strip().removesuffix("px") in ("0", "1", "2") for side in ("width", "height"))
        if not url or tiny or urlsplit(url).path.lower().endswith(".svg") or _same_picture(url) in self.seen:
            return
        if len(self.images) >= MAX_IMAGES:
            return
        self.flush()
        self.seen.add(_same_picture(url))
        self.images.append(url)
        self.put(f"[[img:{len(self.images)}]]")

    # ---- writing
    def flush(self) -> None:
        runs, self.runs = _tidy(self.runs), []
        if not runs:
            return
        plain = "".join(r[0] for r in runs)
        if plain.strip().lower() in NOISE or (not self.texts and plain.strip().lower() == self.title):
            return
        room = MAX_CHARS - self.size
        if len(plain) > room:
            self.truncated, runs = True, _cut(runs, room)
            plain = "".join(r[0] for r in runs)
            if not plain:
                return
        head = ("&gt; " if self.quote else "") + self.prefix
        self.prefix = ""
        self.texts.append(plain)
        self.put(head + _serialise(runs), len(plain))

    def put(self, block: str, size: int = 0) -> None:
        self.size += size + 2
        self.blocks.append(block)


def _tidy(runs):
    """Collapse spaces across runs and trim the block; merge runs that look the same."""
    out: list[list] = []
    for text, styles, href in runs:
        last = out[-1][0] if out else "\n"
        if last.endswith(("\n", " ")) and not text.startswith("\n"):
            text = text.lstrip(" ") if not text.startswith("    ") else text
        if text == "\n" and out:
            out[-1][0] = out[-1][0].rstrip(" ")
            if last.endswith("\n\n"):
                continue
        if not text:
            continue
        if out and out[-1][1] == styles and out[-1][2] == href:
            out[-1][0] += text
        else:
            out.append([text, styles, href])
    while out and not out[0][0].strip():
        out.pop(0)
    while out and not out[-1][0].strip():
        out.pop()
    if out:
        out[0][0] = out[0][0].lstrip("\n ")
        out[-1][0] = out[-1][0].rstrip()
    return [tuple(r) for r in out if r[0]]


def _cut(runs, room: int):
    out = []
    for text, styles, href in runs:
        if room <= 0:
            break
        if len(text) > room:
            text = text[:room].rsplit(" ", 1)[0] + "…"
        out.append((text, styles, href))
        room -= len(text)
    return out


def _serialise(runs) -> str:
    out = []
    for text, styles, href in runs:
        body = escape(text).replace("\n", "<br>")
        for tag in reversed(styles):
            body = f"<{tag}>{body}</{tag}>"
        if href and text.strip():
            body = f'<a href="{escape(href)}">{body}</a>'
        out.append(body)
    return "".join(out)


def sanitize(html: str, base: str | None = None, title: str | None = None, lead_image: str | None = None) -> Content:
    """Phone markup for article HTML (or plain text). `title` and `lead_image` are not repeated in the body."""
    html = CONTROL.sub("", html)
    if not html.strip():
        return Content()
    try:
        root = lxml.html.fragment_fromstring(html, create_parent="div")
    except (lxml.etree.ParserError, lxml.etree.XMLSyntaxError, ValueError, AssertionError):
        return Content()
    w = _Writer(base, title, lead_image)
    w.walk(root)
    text = "\n".join(w.texts)
    return Content("\n\n".join(w.blocks), text, w.images, len(re.findall(r"\w+", text)), w.truncated)


def plain_text(html: str, limit: int = 300) -> str:
    """One line of text for a list row."""
    text = SPACE.sub(" ", sanitize(html).text).strip()
    if len(text) <= limit:
        return text
    return text[:limit - 1].rsplit(" ", 1)[0].rstrip(" ,.;:") + "…"
