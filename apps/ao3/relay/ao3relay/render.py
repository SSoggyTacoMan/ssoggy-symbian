"""HTML -> Qt StyledText subset, and paragraph-aware chunking.

The phone (Qt Quick 1.1 Text, textFormat: StyledText) only understands a few tags,
so everything else is flattened to text. Output tags: <b> <i> <u> <br/>.
"""
import re
from functools import lru_cache
from html import escape, unescape
from html.parser import HTMLParser

_BOLD = {"b", "strong"}
_ITALIC = {"i", "em", "cite"}
_UNDER = {"u", "ins"}
_BLOCK = {"p", "div", "blockquote", "li", "h1", "h2", "h3", "h4", "h5", "h6", "pre"}
_SKIP = {"script", "style", "head", "svg"}  # elements whose content is dropped (never void tags)


class _Renderer(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.paras = []   # finished paragraphs (StyledText strings)
        self.cur = []     # pieces of the paragraph in progress
        self.skip = 0

    def _end_para(self):
        text = "".join(self.cur).strip()
        self.cur = []
        if text:
            self.paras.append(text)

    def handle_starttag(self, tag, attrs):
        if tag in _SKIP:
            self.skip += 1
            return
        if self.skip:
            return
        if tag in _BOLD:
            self.cur.append("<b>")
        elif tag in _ITALIC:
            self.cur.append("<i>")
        elif tag in _UNDER:
            self.cur.append("<u>")
        elif tag == "br":
            self.cur.append("<br/>")
        elif tag == "hr":
            self._end_para()
            self.paras.append("* * *")
        elif tag in _BLOCK:
            self._end_para()

    def handle_endtag(self, tag):
        if tag in _SKIP:
            self.skip = max(0, self.skip - 1)
            return
        if self.skip:
            return
        if tag in _BOLD:
            self.cur.append("</b>")
        elif tag in _ITALIC:
            self.cur.append("</i>")
        elif tag in _UNDER:
            self.cur.append("</u>")
        elif tag in _BLOCK:
            self._end_para()

    def handle_data(self, data):
        if self.skip:
            return
        # collapse HTML whitespace runs to one space, keeping a leading/trailing space
        if not data:
            return
        out = " ".join(data.split())
        if data[0].isspace():
            out = " " + out
        if data[-1].isspace() and len(data) > 1:
            out += " "
        self.cur.append(escape(out, quote=False))


def html_to_paragraphs(html):
    r = _Renderer()
    r.feed(html)
    r.close()
    r._end_para()
    return [_balance(p) for p in r.paras]


def _balance(p):
    """Close any tag left open (bad markup would break the whole Text item)."""
    # Positions of the still-open tags, kept per tag name: a close tag pops the innermost open tag of
    # its own name in O(1), so hostile input (a million nested <b>) stays linear.
    opens = {"b": [], "i": [], "u": []}
    i = 0
    while True:
        j = p.find("<", i)
        if j < 0:
            break
        k = p.find(">", j)
        tag = p[j + 1:k]
        i = k + 1
        if tag in opens:
            opens[tag].append(j)
        elif tag[:1] == "/" and opens.get(tag[1:]):
            opens[tag[1:]].pop()
    left = sorted(((pos, t) for t, ps in opens.items() for pos in ps), reverse=True)
    return p + "".join("</%s>" % t for _, t in left)


def chunk_paragraphs(paras, max_chars=5000):
    """Group paragraphs into chunks of at most ~max_chars, joined by <br/><br/>.

    A paragraph longer than max_chars is kept whole (splitting inside tags is unsafe);
    max_chars is a target, not a hard cap, for that rare case.
    """
    chunks, cur, size = [], [], 0
    for p in paras:
        if cur and size + len(p) > max_chars:
            chunks.append("<br/><br/>".join(cur))
            cur, size = [], 0
        cur.append(p)
        size += len(p) + 10
    if cur:
        chunks.append("<br/><br/>".join(cur))
    return chunks


def render_chunks(html, max_chars=5000):
    return chunk_paragraphs(html_to_paragraphs(html), max_chars)


@lru_cache(maxsize=2048)  # chunks repeat across searches; ~5 KB each, so the cap is ~10 MB
def plain_text(styled):
    """The readable text of a rendered chunk (tags out, entities back): what search matches on.
    Tags become spaces, so words split correctly and snippets don't glue words together."""
    return " ".join(unescape(re.sub(r"<[^>]+>", " ", styled)).split())


def search_book(chapters, q, limit=25, before=40, after=60):
    """Case-insensitive substring search over every page of every chapter.

    Returns up to `limit` hits as {"ch", "page", "snippet"}; the snippet is plain text with an
    ellipsis where it was cut. Overlapping hits on one page are collapsed (one hit per match run).
    """
    ql = q.lower()
    out = []
    for n, ch in enumerate(chapters):
        for page, chunk in enumerate(ch["chunks"]):
            text = plain_text(chunk)
            hay = text.lower()
            i = hay.find(ql)
            while i >= 0 and len(out) < limit:
                lo = max(0, i - before)
                hi = min(len(text), i + len(q) + after)
                snip = text[lo:hi].strip()
                out.append({"ch": n, "page": page,
                            "snippet": ("…" if lo else "") + snip + ("…" if hi < len(text) else "")})
                i = hay.find(ql, i + len(ql))
    return out
