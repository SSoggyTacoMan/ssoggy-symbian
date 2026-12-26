"""Untrusted Magister HTML -> the tiny markup the phone's Qt 4.7 `Text` may render.

A whitelist, not a blacklist: the output is rebuilt from scratch and can only contain
<b> <i> <u> <br> and <a href="http(s)/mailto…">, always balanced and escaped. Lists become
"• " lines, table rows become "a | b" lines, everything else is dropped.

The tokenizer is our own because html.parser takes quadratic time on input like `<a href='` repeated,
and anyone who can send this pupil a message could stall the relay with that. Here every construct
that isn't finished drops the rest of the text, as a browser does, so nothing is scanned twice.
"""

from __future__ import annotations

import re
import unicodedata
from html import escape, unescape
from urllib.parse import urlsplit

MAX_HTML = 400_000        # characters of input looked at
MAX_BODY = 20_000         # visible characters per message
MAX_MARKUP = 80_000       # and with the tags around them
MAX_LINKS = 50
MAX_URL = 2000

INLINE = {"b": "b", "strong": "b", "i": "i", "em": "i", "u": "u", "ins": "u"}
BLOCKS = {"p", "div", "ul", "ol", "table", "blockquote", "h1", "h2", "h3", "h4", "h5", "h6", "section", "article",
          "header", "footer", "pre", "hr", "dl", "dt", "dd", "address", "figure"}
SPACED = {"p", "h1", "h2", "h3", "h4", "h5", "h6", "table", "blockquote"}     # an empty line around these
# Their text is not content.
DROPPED = {"script", "style", "head", "title", "template", "noscript", "svg", "math", "iframe", "object", "select",
           "textarea", "audio", "video", "canvas"}
RAW = {"script", "style", "title", "textarea", "iframe", "noscript"}      # no tags inside, only their own end tag
_CONTROL = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\u200b-\u200f\u202a-\u202e\u2060-\u2069\ufeff\ufffc-\uffff]")
_SPACE = re.compile(r"[ \t\r\n\xa0\u2000-\u200a\u2028\u2029\u202f\u3000]+")


def _astral(match: re.Match) -> str:
    """Symbian's fonts stop at U+FFFF: styled letters become plain ones, emoji their name."""
    char = match.group()
    plain = unicodedata.normalize("NFKC", char)
    if all(ord(c) < 0x10000 for c in plain):
        return plain
    if 0x1F3FB <= ord(char) <= 0x1F3FF or ord(char) >= 0xE0000:      # skin tones, tag characters
        return ""
    name = unicodedata.name(char, "")
    return f":{name.lower()}:" if name else "\u25a1"


def clean(text: str) -> str:
    """Text the phone can draw: no control or direction characters, no lone surrogates, nothing beyond U+FFFF."""
    text = _CONTROL.sub("", text.replace("\ufe0f", "").replace("\ufe0e", ""))
    text = re.sub("[\ud800-\udfff]", "", text)
    return re.sub("[\U00010000-\U0010ffff]", _astral, text)


def one_line(value: object, limit: int = 200) -> str:
    """A name, subject or place: entities decoded, one line, bounded."""
    text = _SPACE.sub(" ", clean(unescape(str(value or "")[:5000]))).strip()
    return text if len(text) <= limit else text[:limit - 1].rstrip() + "\u2026"


def safe_url(url: str | None) -> str | None:
    """The link if a phone may open it, else None."""
    url = re.sub(r"[\x00-\x20\x7f-\x9f]", "", clean(url or ""))
    if not url or len(url) > MAX_URL:
        return None
    try:
        parts = urlsplit(url)
        if parts.scheme.lower() in ("http", "https"):
            return url if parts.hostname and "@" not in parts.netloc else None
        return url if parts.scheme.lower() == "mailto" and "@" in parts.path else None
    except ValueError:
        return None


_TAG = re.compile(r"<(/?)([a-zA-Z][a-zA-Z0-9:-]{0,30})")
_ATTRIBUTE = re.compile(r"[\s/]*(?:(>)|([^\s/>][^\s/>=]*)\s*(=?)\s*)")
_UNQUOTED = re.compile(r"[^\s>]*")


def _tokens(html: str):
    """("text", str), ("start", tag, href) and ("end", tag), in one pass."""
    pos, size = 0, len(html)
    while pos < size:
        at = html.find("<", pos)
        if at < 0:
            yield "text", html[pos:]
            return
        if at > pos:
            yield "text", html[pos:at]
        tag = _TAG.match(html, at)
        if not tag:
            if html[at + 1:at + 2] not in ("!", "?", "/"):
                yield "text", "<"
                pos = at + 1
                continue
            close = "-->" if html.startswith("<!--", at) else ">"
            pos = html.find(close, at + 2) + len(close)
            if pos < len(close):
                return
            continue
        name, href = tag.group(2).lower(), None
        pos = tag.end()
        while True:                     # attributes; a ">" inside quotes doesn't end the tag
            attribute = _ATTRIBUTE.match(html, pos)
            if not attribute:
                return
            pos = attribute.end()
            if attribute.group(1):
                break
            value = ""
            if attribute.group(3):
                quote = html[pos:pos + 1]
                if quote in ("'", '"') and quote:
                    end = html.find(quote, pos + 1)
                    if end < 0:
                        return
                    value, pos = html[pos + 1:end], end + 1
                else:
                    value = _UNQUOTED.match(html, pos).group()
                    pos += len(value)
            if attribute.group(2).lower() == "href" and href is None:
                href = value
        if tag.group(1):
            yield "end", name
            continue
        yield "start", name, href
        if name in RAW:
            end = re.compile(f"</{name}", re.I).search(html, pos)
            if not end:
                return
            pos = end.start()


class _Phone:
    """Writes the output. Breaks, spaces and tags are only owed until there is text to put them before,
    so nothing empty comes out and the tags always nest."""

    def __init__(self, markup: bool, limit: int):
        self.markup = markup
        self.limit = limit
        self.out: list[str] = []
        self.size = 0                                   # characters in `out`
        self.length = 0                                 # the visible ones
        self.links: list[dict] = []
        self.link: int | None = None                    # the link we are in
        self.depth = {"b": 0, "i": 0, "u": 0}
        self.written: list[str] = []                    # tags open in the output: "a:<link>", "b", "i", "u"
        self.skip: list = []                            # [dropped element, how deep in elements of that name]
        self.br = 0
        self.space = False
        self.cells = 0
        self.truncated = False

    def _emit(self, text: str) -> None:
        self.out.append(text)
        self.size += len(text)

    def _breaks(self, n: int) -> None:
        if self.length:
            self.br = max(self.br, n)
        self.space = False

    def _close(self, keep: int) -> None:
        while len(self.written) > keep:
            self._emit(f"</{self.written.pop()[0]}>")

    def _write(self, text: str) -> None:
        wanted = [] if self.link is None else [f"a:{self.link}"]
        wanted += [t for t, depth in self.depth.items() if depth]
        gap = " " if self.br or self.space else ""
        if self.markup:
            same = 0
            while same < min(len(wanted), len(self.written)) and wanted[same] == self.written[same]:
                same += 1
            self._close(same)
        if self.br:
            self._emit(("<br>" if self.markup else "\n") * min(self.br, 2))
            self.length += 1
        elif self.space:
            self._emit(" ")
            self.length += 1
        self.br, self.space = 0, False
        if self.markup:
            for name in wanted[len(self.written):]:
                self._emit(f'<a href="{escape(self.links[int(name[2:])]["url"])}">' if name[0] == "a" else f"<{name}>")
                self.written.append(name)
        room = max(0, self.limit - self.length)
        if len(text) > room or self.size > MAX_MARKUP:
            text = text[:room if self.size <= MAX_MARKUP else 0].rstrip() + "\u2026"
            self.truncated = True
        self.length += len(text)
        # Only < > & are escaped: Qt 4.7's StyledText knows no other entity, and quotes are harmless between tags.
        self._emit(escape(text, quote=False) if self.markup else text)
        if self.link is not None:
            link = self.links[self.link]
            link["text"] = (link["text"] + (gap if link["text"] else "") + text)[:200]

    def start(self, tag: str, href: str | None) -> None:
        if self.skip:
            self.skip[1] += tag == self.skip[0]
        elif tag in DROPPED:
            self.skip = [tag, 1]
        elif tag == "br":
            self.br += bool(self.length)
            self.space = False
        elif tag == "li":
            self._breaks(1)
            self._write("\u2022")
            self.space = True
        elif tag == "tr":
            self._breaks(1)
            self.cells = 0
        elif tag in ("td", "th"):
            if self.cells and not self.br:
                self.space = True
                self._write("|")
                self.space = True
            self.cells += 1
        elif tag in BLOCKS:
            self._breaks(2 if tag in SPACED else 1)
        elif tag in INLINE:
            self.depth[INLINE[tag]] += 1
        elif tag == "a":
            url = safe_url(unescape(href)) if href else None
            self.link = None
            if url and len(self.links) < MAX_LINKS:
                self.links.append({"text": "", "url": url})
                self.link = len(self.links) - 1

    def end(self, tag: str) -> None:
        if self.skip:
            self.skip[1] -= tag == self.skip[0]
            if not self.skip[1]:
                self.skip = []
        elif tag in BLOCKS or tag in ("li", "tr"):
            self._breaks(2 if tag in SPACED else 1)
        elif tag in INLINE:
            self.depth[INLINE[tag]] = max(0, self.depth[INLINE[tag]] - 1)
        elif tag == "a":
            self.link = None

    def text(self, data: str) -> None:
        if self.skip:
            return
        data = _SPACE.sub(" ", clean(unescape(data)))
        if data.startswith(" ") and self.length and not self.br:
            self.space = True
        text = data.strip(" ")
        if text:
            self._write(text)
            self.space = data.endswith(" ")

    def run(self, html: str) -> str:
        for kind, *token in _tokens(html):
            getattr(self, kind)(*token)
            if self.truncated:
                break
        self._close(0)
        return "".join(self.out)


def _run(html: object, markup: bool, limit: int) -> _Phone:
    source = str(html or "")
    phone = _Phone(markup, limit)
    phone.result = phone.run(source[:MAX_HTML])
    phone.truncated = phone.truncated or len(source) > MAX_HTML
    return phone


def to_markup(html: object, limit: int = MAX_BODY) -> dict:
    """{"markup", "links": [{text, url}], "truncated"} for a message body."""
    p = _run(html, True, limit)
    links = [link for link in p.links if link["text"]]
    return {"markup": p.result, "links": links, "truncated": p.truncated}


def to_text(html: object, limit: int = 1500) -> str:
    """Plain text with \\n line breaks (homework, notes). Shown on the phone as PlainText."""
    return _run(html, False, limit).result
