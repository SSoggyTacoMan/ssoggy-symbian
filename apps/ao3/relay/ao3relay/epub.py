"""Read an EPUB the user downloaded themselves (AO3's own "Download" button) into chapters.

Stdlib only: an EPUB is a zip with META-INF/container.xml -> OPF -> spine of XHTML files.
AO3 EPUBs hold a preface page (title, tags, summary), then one XHTML file per chapter.
"""
import posixpath
import re
import zipfile
from html import unescape

from defusedxml import ElementTree as ET  # EPUBs are untrusted input: no entity expansion

_NS = {
    "c": "urn:oasis:names:tc:opendocument:xmlns:container",
    # "o" is an XML namespace identifier, never fetched (hence NOSONAR)
    "o": "http://www.idpf.org/2007/opf",  # NOSONAR
    "dc": "http://purl.org/dc/elements/1.1/",
}


MAX_UNPACKED = 120 * 1024 * 1024   # total uncompressed bytes
MAX_MEMBER = 30 * 1024 * 1024      # any single file
MAX_CHAPTERS = 2000                # distinct chapter files
MAX_COVER = 8 * 1024 * 1024        # cover image served to the phone
COVER_MIMES = {"image/jpeg", "image/png", "image/gif", "image/webp"}
_COVER_MIN_FALLBACK = 20 * 1024     # a guessed cover should not be a tiny icon/logo


def read_epub(path):
    """Return {"title", "author", "chapters": [{"title", "html"}], "cover": {"mime", "data"} | None}."""
    with zipfile.ZipFile(path) as z:
        # zip-bomb guards: EPUBs come from uploads
        infos = z.infolist()
        if len(infos) > 5000 or sum(i.file_size for i in infos) > MAX_UNPACKED or any(i.file_size > MAX_MEMBER for i in infos):
            raise ValueError("EPUB too large to import")
        container = ET.fromstring(z.read("META-INF/container.xml"))
        opf_path = container.find(".//c:rootfile", _NS).attrib["full-path"]
        opf = ET.fromstring(z.read(opf_path))
        base = posixpath.dirname(opf_path)

        items = opf.findall(".//o:manifest/o:item", _NS)
        manifest = {
            i.attrib["id"]: i.attrib["href"]
            for i in items
            if "html" in i.attrib.get("media-type", "")
        }
        title = _text(opf.find(".//dc:title", _NS))
        author = _text(opf.find(".//dc:creator", _NS))
        cover = _read_cover(opf, items, z, base)

        chapters = []
        seen = set()   # a spine may list one file many times: read each file once
        total = 0      # bytes actually read, checked against the cap as we go
        for ref in opf.findall(".//o:spine/o:itemref", _NS):
            href = manifest.get(ref.attrib.get("idref"))
            if not href:
                continue
            name = posixpath.normpath(posixpath.join(base, href))
            if name in seen:
                continue
            seen.add(name)
            if len(seen) > MAX_CHAPTERS:
                raise ValueError("EPUB has too many chapters")
            raw = z.read(name)
            total += len(raw)
            if total > MAX_UNPACKED:
                raise ValueError("EPUB too large to import")
            html = raw.decode("utf-8", "replace")
            chapters.append({"title": _heading(html) or "Chapter %d" % (len(chapters) + 1), "html": html})
    return {"title": title, "author": author, "chapters": chapters, "cover": cover}


def _read_cover(opf, items, z, base):
    """The cover image as {"mime", "data"}, or None. EPUB2 <meta name="cover">, then the EPUB3
    properties="cover-image" item, then the first image big enough not to be an icon. A cover that
    is missing, the wrong type or too large just means no cover: the book still imports."""
    href = mime = None
    for m in opf.findall(".//o:metadata/o:meta", _NS):
        if m.attrib.get("name") == "cover":
            want = m.attrib.get("content")
            for i in items:
                if i.attrib.get("id") == want:
                    href, mime = i.attrib.get("href"), i.attrib.get("media-type")
                    break
            break
    if href is None:
        for i in items:
            if "cover-image" in (i.attrib.get("properties") or "").split():
                href, mime = i.attrib.get("href"), i.attrib.get("media-type")
                break
    if href is None:
        for i in items:
            if (i.attrib.get("media-type") or "").startswith("image/"):
                try:
                    info = z.getinfo(posixpath.normpath(posixpath.join(base, i.attrib["href"])))
                except KeyError:
                    continue
                if info.file_size >= _COVER_MIN_FALLBACK:
                    href, mime = i.attrib.get("href"), i.attrib.get("media-type")
                    break
    if href is None or mime not in COVER_MIMES:
        return None
    raw = z.read(posixpath.normpath(posixpath.join(base, href)))
    if len(raw) > MAX_COVER:
        return None
    return {"mime": mime, "data": raw}


def _text(el):
    return (el.text or "").strip() if el is not None else ""


# The tempered content (?:(?!<h[1-3]\b).) and the [^<>]* in the open tag stop each attempt at the next heading
# or tag, so a hostile chapter ("<h1>" * 200000, no closing tag) costs linear time, not quadratic.
_HEADING = re.compile(r"<h[1-3](?:\s[^<>]*)?>((?:(?!<h[1-3][\s>]).)*?)</h[1-3]>", re.S | re.I)


def _heading(html):
    m = _HEADING.search(html)
    return unescape(re.sub(r"<[^>]+>", "", m.group(1))).strip() if m else ""
