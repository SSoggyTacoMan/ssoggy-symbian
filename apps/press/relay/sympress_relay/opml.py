"""OPML: the subscription list other readers import and export."""

from __future__ import annotations

from xml.etree import ElementTree as ET

import defusedxml.ElementTree as SafeET
from defusedxml import DefusedXmlException

from .sanitize import CONTROL, http_url

MAX_BYTES = 1_000_000
MAX_FEEDS = 500


def export(feeds) -> bytes:
    root = ET.Element("opml", version="2.0")
    ET.SubElement(ET.SubElement(root, "head"), "title").text = "Sympress"
    body = ET.SubElement(root, "body")
    for f in feeds:
        title = CONTROL.sub("", f["shown_title"])
        attrs = {"type": "rss", "text": title, "title": title, "xmlUrl": f["url"]}
        if f["site_url"]:
            attrs["htmlUrl"] = f["site_url"]
        if f["category"]:
            attrs["category"] = f["category"]
        ET.SubElement(body, "outline", attrs)
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def read(data: bytes) -> list[dict]:
    """The feeds in an OPML file, folders flattened. Raises ValueError when it isn't one."""
    try:
        root = SafeET.fromstring(data)
    except (ET.ParseError, DefusedXmlException, ValueError) as e:
        raise ValueError("Dit is geen geldig OPML-bestand.") from e
    if root.tag.lower() != "opml":
        raise ValueError("Dit is geen geldig OPML-bestand.")
    found: dict[str, dict] = {}
    for node in root.iter("outline"):
        url = http_url(node.get("xmlUrl") or node.get("xmlurl"))
        if url and len(found) < MAX_FEEDS:
            found.setdefault(url, {"url": url, "title": (node.get("title") or node.get("text") or "").strip()[:120] or None,
                                   "site": http_url(node.get("htmlUrl")), "category": (node.get("category") or "")[:60] or None})
    return list(found.values())
