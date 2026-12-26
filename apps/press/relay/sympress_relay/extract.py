"""The article text of a web page: trafilatura first, readability when that finds too little."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from urllib.parse import urlsplit

import lxml.html
import trafilatura
from readability import Document

from .sanitize import Content, http_url, sanitize

MIN_TEXT = 200  # less than this is navigation or a teaser, not an article
# schema.org's paywall flag. NRC sends it, together with text a subscriber paid for.
PAYWALL = re.compile(r'"isAccessibleForFree"\s*:\s*"?false', re.I)
# DPG Media (nu.nl, tweakers, rtl, ad) answers with its consent page. We don't click through it.
CONSENT = re.compile(r"consent|privacy-?gate|privacywall|cookiewall", re.I)

for noisy in ("trafilatura", "readability", "htmldate", "courlan"):
    logging.getLogger(noisy).setLevel(logging.CRITICAL)  # they log article text and addresses


class NoArticle(Exception):
    """`reason` is what the phone shows: paywall, consent, short."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


@dataclass
class Article:
    content: Content
    image_url: str | None


def _og_image(root, url: str) -> str | None:
    for meta in root.iter("meta"):
        if (meta.get("property") or meta.get("name") or "").lower() in ("og:image", "og:image:url", "twitter:image"):
            found = http_url(meta.get("content"), url)
            if found and not urlsplit(found).path.lower().endswith(".svg"):
                return found
    return None


def is_consent_page(asked: str, got: str) -> bool:
    a, g = urlsplit(asked), urlsplit(got)
    return (a.netloc, a.path) != (g.netloc, g.path) and bool(CONSENT.search(g.netloc + g.path))


def extract(body: bytes, url: str, title: str | None = None, lead_image: str | None = None) -> Article:
    """Blocking and CPU-bound (about 40 ms per page): run it in a thread."""
    # Decoded first (this also unpacks a page sent compressed, up to 20 MB), so the paywall flag can't hide.
    page = trafilatura.utils.decode_file(body)
    if PAYWALL.search(page):
        raise NoArticle("paywall")
    try:
        root = lxml.html.document_fromstring(page)
    except (lxml.etree.ParserError, ValueError):
        raise NoArticle("short") from None
    lead_image = lead_image or _og_image(root, url)
    html = trafilatura.extract(page, url=url, output_format="html", include_formatting=True, include_links=True,
                               include_images=True, include_comments=False) or ""
    content = sanitize(html, url, title, lead_image)
    if len(content.text) < MIN_TEXT:
        try:
            content = sanitize(Document(lxml.html.tostring(root, encoding="unicode"), url=url).summary(html_partial=True),
                               url, title, lead_image)
        except Exception:  # noqa: BLE001 - readability raises all sorts on odd pages; it is only the fallback
            raise NoArticle("short") from None
    if len(content.text) < MIN_TEXT:
        raise NoArticle("short")
    return Article(content, lead_image)
