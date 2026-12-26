"""A small web server that stands in for the sites the relay reads: feeds, article pages, pictures."""

from __future__ import annotations

import asyncio
import gzip
import io

from aiohttp import web
from PIL import Image

PARA = "De gemeente heeft dinsdag besloten om het plan door te zetten, en bewoners kunnen tot maart reageren op het voorstel. "
LONG = "".join(f"<p>{PARA * 3}Alinea {i}.</p>" for i in range(5))

RSS = """<?xml version="1.0" encoding="utf-8"?>
<rss version="2.0" xmlns:content="http://purl.org/rss/1.0/modules/content/" xmlns:media="http://search.yahoo.com/mrss/">
<channel><title>Testkrant</title><link>{base}/</link>
<item><title>Vol artikel &amp; meer</title><link>{base}/artikel/vol</link><guid>g1</guid>
 <pubDate>Fri, 25 Dec 2026 10:00:00 +0100</pubDate><description>Korte tekst</description>
 <content:encoded><![CDATA[<h1>Vol artikel &amp; meer</h1><img src="/plaatje.jpg">""" + LONG + """]]></content:encoded></item>
<item><title>Alleen samenvatting</title><link>/artikel/pagina</link><guid>g2</guid>
 <pubDate>Fri, 25 Dec 2026 09:00:00 +0100</pubDate><description>&lt;p&gt;Een &lt;b&gt;korte&lt;/b&gt; samenvatting.&lt;/p&gt;</description>
 <media:content url="{base}/lead.png" type="image/png"/></item>
<item><title>Podcast</title><guid>g3</guid><pubDate>Thu, 24 Dec 2026 09:00:00 +0100</pubDate>
 <enclosure url="{base}/audio.mp3" type="audio/mpeg" length="20000"/><description>Aflevering</description></item>
<item><title>Zonder guid</title><pubDate>Wed, 23 Dec 2026 09:00:00 +0100</pubDate><description>x</description></item>
</channel></rss>"""

ATOM = """<?xml version="1.0"?><feed xmlns="http://www.w3.org/2005/Atom"><title>Atoomblog</title><link href="{base}/blog"/>
<entry><id>tag:a1</id><title type="html">Eerste &lt;i&gt;post&lt;/i&gt;</title><link href="{base}/blog/1"/>
<updated>2026-12-20T12:00:00Z</updated><author><name>An</name></author><content type="html">&lt;p&gt;Hallo&lt;/p&gt;</content></entry></feed>"""

RDF = """<?xml version="1.0"?><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#" xmlns="http://purl.org/rss/1.0/"
xmlns:dc="http://purl.org/dc/elements/1.1/"><channel rdf:about="{base}"><title>Oude site</title><link>{base}/</link></channel>
<item rdf:about="{base}/r1"><title>Bericht</title><link>{base}/r1</link><dc:date>2026-12-19T08:00:00+01:00</dc:date></item></rdf:RDF>"""

MALFORMED = """<rss version="2.0"><channel><title>Kapot & scheef</title><item><title>Toch gelezen</title><guid>m1</guid>
<description>Tekst met &nbsp; en een <b>open tag</description></item>"""


def _page(body: str, head: str = "") -> str:
    return (f'<!doctype html><html lang="nl"><head><title>T</title>{head}</head><body><nav><a href="/">Home</a> <a href="/x">Menu</a></nav>'
            f"<article>{body}</article><footer>Contact</footer></body></html>")


def picture(fmt: str, size=(900, 500), colour="teal") -> bytes:
    out = io.BytesIO()
    Image.new("RGB", size, colour).save(out, fmt)
    return out.getvalue()


PAGES = {
    "/artikel/pagina": _page(f'<h1>Alleen samenvatting</h1>{LONG}<img src="/binnen.jpg" width="600">',
                             '<meta property="og:image" content="/og.jpg">'),
    "/artikel/betaald": _page(LONG, '<script type="application/ld+json">{"isAccessibleForFree": false}</script>'),
    "/artikel/leeg": _page('<div id="app"></div><script>render()</script>'),
    "/artikel/verboden": _page(LONG),
    "/consent": _page(LONG),
}


class FakeSites:
    """`hits` counts requests per path; `items` adds RSS items; `status` overrides a path's answer."""

    def __init__(self):
        self.hits: dict[str, int] = {}
        self.seen_headers: dict[str, dict] = {}
        self.items = ""
        self.status: dict[str, int] = {}
        self.robots = "User-agent: *\nDisallow: /artikel/verboden\n"
        self.base = ""

    def app(self) -> web.Application:
        app = web.Application()
        app.router.add_route("GET", "/{path:.*}", self.serve)
        return app

    async def serve(self, request: web.Request) -> web.StreamResponse:
        path = request.path
        self.hits[path] = self.hits.get(path, 0) + 1
        self.seen_headers[path] = dict(request.headers)
        if path in self.status:
            return web.Response(status=self.status[path], text="nee")
        if path == "/rss":
            etag = f'"v{len(self.items)}"'
            if request.headers.get("If-None-Match") == etag:
                return web.Response(status=304)
            text = RSS.replace("{base}", self.base).replace("<item><title>Vol", self.items + "<item><title>Vol", 1)
            return web.Response(text=text, content_type="application/rss+xml", headers={"ETag": etag})
        simple = {"/atom": ATOM, "/rdf": RDF, "/kapot": MALFORMED}
        if path in simple:
            return web.Response(text=simple[path].replace("{base}", self.base), content_type="text/xml")
        if path == "/robots.txt":
            return web.Response(text=self.robots)
        if path == "/site":
            return web.Response(text='<html><head><link rel="alternate" type="application/rss+xml" href="/rss"></head></html>',
                                content_type="text/html")
        if path in PAGES:
            return web.Response(text=PAGES[path], content_type="text/html")
        if path == "/artikel/naar-consent":
            raise web.HTTPFound("/consent?terug=1")
        if path.startswith("/rondje/"):
            n = int(path.rsplit("/", 1)[1])
            raise web.HTTPFound(f"/rondje/{n - 1}" if n else "/atom")
        if path == "/naar-prive":
            raise web.HTTPFound("http://10.0.0.1/geheim")
        if path == "/gzip":
            return web.Response(body=gzip.compress(ATOM.replace("{base}", self.base).encode()),
                                headers={"Content-Encoding": "gzip", "Content-Type": "text/xml"})
        if path == "/gzip-bom":
            return web.Response(body=gzip.compress(b"x" * 30_000_000), headers={"Content-Encoding": "gzip"})
        if path == "/traag":
            await asyncio.sleep(30)
        if path in ("/plaatje.jpg", "/og.jpg", "/kopie.jpg"):
            return web.Response(body=picture("JPEG"), content_type="image/jpeg")
        if path == "/binnen.jpg":
            return web.Response(body=picture("JPEG", (300, 200), "navy"), content_type="image/jpeg")
        if path == "/lead.png":
            return web.Response(body=picture("PNG", (1600, 900), "olive"), content_type="image/png")
        if path == "/favicon.ico":
            return web.Response(body=picture("ICO", (32, 32)), content_type="image/x-icon")
        if path == "/tekening.svg":
            return web.Response(text="<svg xmlns='http://www.w3.org/2000/svg'/>", content_type="image/svg+xml")
        if path == "/enorm.jpg":
            return web.Response(body=b"\xff\xd8" + b"\0" * 6_000_000, content_type="image/jpeg")
        if path == "/audio.mp3":
            data = bytes(i % 251 for i in range(20000))
            wanted = request.http_range
            if wanted.start is not None:
                part = data[wanted]
                return web.Response(status=206, body=part, content_type="audio/mpeg", headers={
                    "Content-Range": f"bytes {wanted.start}-{wanted.start + len(part) - 1}/{len(data)}"})
            return web.Response(body=data, content_type="audio/mpeg", headers={"Accept-Ranges": "bytes"})
        return web.Response(status=404, text="weg")
