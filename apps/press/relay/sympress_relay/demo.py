"""Demo mode: made-up feeds, pictures and a podcast, with no network at all.

DemoFetcher stands in for Fetcher and answers with RSS, JPEG and WAV made here, so everything
after the download (parsing, cleaning, pictures, events) is the real code. All text is invented.
"""

from __future__ import annotations

import asyncio
import io
import math
import struct
import time
import wave
from contextlib import asynccontextmanager
from email.utils import formatdate
from html import escape
from urllib.parse import urlsplit

from PIL import Image, ImageDraw

from .fetcher import FetchError, Fetcher, Response
from .service import Relay
from .store import day_start

NOS, NU, TWEAKERS, RTL, BLOG = (
    "https://feeds.nos.nl/nosnieuwsalgemeen", "https://www.nu.nl/rss/Algemeen", "https://tweakers.net/feeds/nieuws.xml",
    "https://www.rtl.nl/rss.xml", "https://blog.example/feed.xml")
PICTURES = "https://demo.example/pictures/"
EPISODE = "https://demo.example/podcast/aflevering-12.wav"

# (title, first sentence); newest first. An "@" in front gives the entry a picture.
ITEMS = {
    NOS: ("NOS Nieuws", "https://nos.nl/", True, [
        ("@Kamer debatteert vandaag over onderwijsbegroting", "De Tweede Kamer spreekt vandaag verder over het geld voor scholen."),
        ("Treinverkeer rond Utrecht weer op gang na storing", "Na een seinstoring van twee uur rijden de treinen rond Utrecht weer."),
        ("@Eerste schaatsers op natuurijs in Haaksbergen", "Op de ijsbaan van Haaksbergen konden vanochtend de eerste rondjes worden gereden."),
        ("Waterschappen houden peil in rivieren in de gaten", "Door smeltwater stijgt het water in de Rijn en de Maas de komende dagen."),
        ("Museum in Leiden vindt verloren gewaande landkaart", "In een la van het depot lag een kaart uit de zeventiende eeuw."),
        ("Gemeenten zoeken vrijwilligers voor stembureaus", "Voor de verkiezingen van maart zijn nog duizenden vrijwilligers nodig."),
        ("Recordaantal vogels geteld tijdens tuintelling", "Ruim tachtigduizend mensen telden dit weekend de vogels in hun tuin."),
        ("Veerboot naar Vlieland vaart weer volgens dienstregeling", "De harde wind is gaan liggen, dus de boot vaart weer."),
        ("Brug bij Zwolle drie weekenden dicht voor onderhoud", "Automobilisten moeten rekening houden met een omweg van een kwartier.")]),
    NU: ("NU.nl", "https://www.nu.nl/", False, [
        ("@Weerbericht: droge dag met af en toe zon", "Het blijft vandaag overal droog en het wordt een graad of zes."),
        ("Bibliotheken lenen vaker gereedschap uit", "Naast boeken kun je in steeds meer plaatsen ook een boormachine lenen."),
        ("Nieuwe fietsroute verbindt Arnhem en Nijmegen", "De route van achttien kilometer is vanaf vandaag helemaal open."),
        ("Supermarkten verkopen minder plastic tasjes", "Klanten nemen vaker hun eigen tas mee, zeggen de winkels."),
        ("Dierentuin verwelkomt jonge rode panda", "Het jong is gezond en laat zich na drie maanden voor het eerst zien."),
        ("Oliebollen dit jaar iets duurder", "Een oliebol kost gemiddeld tien cent meer dan vorig jaar."),
        ("Zwembad in Almere open na verbouwing", "Bezoekers kunnen vanaf zaterdag weer baantjes trekken."),
        ("Postbode redt egel uit put", "De egel wordt nu verzorgd bij de opvang.")]),
    TWEAKERS: ("Tweakers", "https://tweakers.net/", False, [
        ("@Oude Nokia-telefoons krijgen tweede leven als nieuwslezer", "Een hobbyproject brengt nieuws naar toestellen uit 2010."),
        ("Kernel 7.4 verbetert ondersteuning voor zuinige chips", "De nieuwe versie gebruikt minder stroom op kleine computers."),
        ("Browserbouwer stopt met ondersteuning voor oude systemen", "Vanaf april komen er geen updates meer voor de oudste versies."),
        ("Onderzoekers maken e-inkscherm dat sneller ververst", "Het scherm toont twintig beelden per seconde."),
        ("Fabrikant roept oplaadkabels terug", "Een kleine partij kabels kan te warm worden."),
        ("Opensourceproject viert twintigste verjaardag", "De makers kijken terug op ruim zevenduizend bijdragen."),
        ("Nieuwe wifi-router past in een lucifersdoosje", "Het apparaatje is bedoeld voor op reis."),
        ("Handleiding: zelf een kleine server bouwen", "Met een oude laptop kom je al een heel eind.")]),
    RTL: ("RTL Nieuws", "https://www.rtl.nl/", False, [
        ("@Zo maak je zelf appelflappen", "Met bladerdeeg en vijf appels sta je binnen een uur klaar."),
        ("Bakker uit Den Bosch wint prijs voor beste brood", "De jury prees de knapperige korst."),
        ("Kringloopwinkels hebben topmaand", "Vooral oude speelgoedtreinen zijn in trek."),
        ("Zoveel bespaar je met een graadje lager", "Eén graad minder scheelt al snel enkele tientjes per winter."),
        ("Buurt richt eigen klusdienst op", "Wie een lekkende kraan heeft, belt voortaan de buren."),
        ("@Vuurtoren op Texel tijdelijk ingepakt", "De toren krijgt een nieuwe laag verf."),
        ("Schaatsenslijper heeft het drukker dan ooit", "In een week kwamen er driehonderd paar schaatsen binnen."),
        ("Kaasmarkt trekt bezoekers uit heel Europa", "Ook in de winter blijft de markt populair.")]),
    BLOG: ("Kladblok over oude telefoons", "https://blog.example/", True, [
        ("Podcast #12: waarom de N8 nog steeds leuk is", "In deze aflevering praten we over de camera, de luidspreker en het toetsenbord."),
        ("@Een RSS-lezer voor Symbian: de eerste stappen", "Deze week kreeg ik de eerste lijst met koppen op het scherm."),
        ("Accu vervangen zonder speciaal gereedschap", "Twee schroefjes en wat geduld, meer heb je niet nodig."),
        ("@De mooiste foto's met een camera uit 2010", "Twaalf megapixels zijn nog altijd genoeg voor een mooie afdruk."),
        ("Wat ik leerde van Qt 4.7", "Kleine lijsten, weinig animaties en alles op tijd weer opruimen."),
        ("Tip: kaarten offline bewaren", "Zo heb je onderweg geen verbinding nodig."),
        ("Lezersvraag: welke geheugenkaart past?", "Tot 32 gigabyte werkt in elk toestel dat ik heb geprobeerd.")])}
MORE = [
    ("Eerste krokussen gezien in Zeeland", "Een wandelaar zag ze vanochtend langs de dijk."),
    ("Fietsenmaker opent werkplaats op het station", "Reizigers krijgen hun fiets dezelfde dag terug."),
    ("Koor zoekt nieuwe tenoren", "De repetities zijn op dinsdagavond."),
    ("Stadsbos krijgt duizend nieuwe bomen", "Schoolkinderen helpen mee met planten."),
]
PARAGRAPHS = [
    "Volgens een woordvoerder is er lang aan gewerkt. \"We zijn blij dat het nu zover is\", zegt ze. \"Dit laat zien wat je met "
    "een kleine groep en genoeg tijd voor elkaar krijgt.\"",
    "Niet iedereen is even enthousiast. Een deel van de betrokkenen had liever nog een jaar gewacht. Toch verwachten zij dat het "
    "meevalt, omdat er de afgelopen maanden veel is getest en verbeterd.",
    "De kosten vallen lager uit dan verwacht. Dat komt vooral doordat materiaal opnieuw is gebruikt. Wat er overblijft, gaat naar "
    "onderhoud in de komende jaren.",
    "Wie meer wil weten, kan volgende week terecht op een open avond. Daar is ook ruimte voor vragen en ideeën. Aanmelden is niet nodig.",
    "Een vergelijkbaar plan in Groningen leverde eerder goede ervaringen op. Daar deden in het eerste jaar ruim vierhonderd mensen mee, "
    "twee keer zoveel als van tevoren gedacht.",
]


def _article(title: str, first: str, n: int, picture_inside: bool) -> str:
    parts = [f"<p><b>{escape(first)}</b></p>"] + [f"<p>{escape(PARAGRAPHS[(n + i) % 5])}</p>" for i in range(2)]
    parts.append("<h2>Wat verandert er?</h2><ul><li>De eerste fase begint meteen.</li><li>In het voorjaar volgt een <i>korte</i> "
                 "evaluatie.</li><li>Alle uitkomsten zijn openbaar.</li></ul>")
    if picture_inside:
        parts.append(f'<p><img src="{PICTURES}binnen-{n}.jpg" width="640"></p>')
    parts.append(f"<p>{escape(PARAGRAPHS[(n + 2) % 5])}</p><blockquote>Het begint klein, maar het blijft wel staan.</blockquote>")
    parts.append(f'<p>{escape(PARAGRAPHS[(n + 3) % 5])} Lees ook <a href="https://blog.example/achtergrond">het achtergrondverhaal</a>.</p>')
    return "".join(parts)


class DemoFetcher(Fetcher):
    def __init__(self, clock=time.time):
        super().__init__()
        self.clock = clock
        self.start = clock()
        self.extra: list[tuple[float, int]] = []

    def add_item(self) -> None:
        """One more article in the NOS feed, for the "new articles" banner."""
        self.extra.append((self.clock(), len(self.extra)))

    def rss(self, url: str) -> bytes:
        name, site, full, items = ITEMS.get(url) or (urlsplit(url).hostname, f"https://{urlsplit(url).hostname}/", False, MORE[:2])
        out = []
        if url == NOS:
            for at, n in reversed(self.extra):
                title, first = MORE[n % len(MORE)]
                out.append(self._item(site, f"extra-{n}", title, first, n, full, at))
        for n, (title, first) in enumerate(items):
            # Spread over about two days, so the list shows today, yesterday and an older date. The first one of
            # each feed stays in today, also just after midnight.
            at = self.start - 600 - n * 5.5 * 3600 - len(name) * 60
            out.append(self._item(site, str(n), title, first, n, full, max(at, day_start(self.start)) if n == 0 else at))
        return (f'<?xml version="1.0" encoding="utf-8"?><rss version="2.0"><channel><title>{escape(name)}</title>'
                f"<link>{site}</link>{''.join(out)}</channel></rss>").encode()

    @staticmethod
    def _item(site: str, slug: str, title: str, first: str, n: int, full: bool, at: float) -> str:
        picture, title = title.startswith("@"), title.lstrip("@")
        body = _article(title, first, n, picture) if full else f"<p>{escape(first)}</p>"
        media = f'<enclosure url="{PICTURES}{n % 3}.jpg" type="image/jpeg" length="0"/>' if picture else ""
        if title.startswith("Podcast"):
            media = f'<enclosure url="{EPISODE}" type="audio/wav" length="{len(_tone())}"/>'
        return (f'<item><title>{escape(title)}</title><link>{site}artikel/{slug}</link><guid isPermaLink="false">{slug}</guid>'
                f"<pubDate>{formatdate(at)}</pubDate><description>{escape(body)}</description>{media}</item>")

    async def get(self, url: str, max_bytes: int, headers: dict | None = None, robots: bool = False) -> Response:
        self.check_url(url)
        if url.startswith(PICTURES):
            return Response(200, url, _picture(sum(url.encode())), {"Content-Type": "image/jpeg"})
        if url.endswith("/favicon.ico"):
            return Response(200, url, _icon(urlsplit(url).hostname or "?"), {"Content-Type": "image/png"})
        if robots:  # article pages: the summary-only feeds show the reader's "Samenvatting" note
            raise FetchError("consent" if "nu.nl" in url else "robots", "Demo: geen artikelpagina's.")
        if "geen-feed" in url:
            return Response(200, url, b"<html><title>Geen feed</title></html>", {"Content-Type": "text/html"})
        return Response(200, url, self.rss(url), {"Content-Type": "application/rss+xml"})

    @asynccontextmanager
    async def stream(self, url: str, headers: dict | None = None):
        yield _DemoStream(_tone(), (headers or {}).get("Range"))


class _DemoStream:
    """As much of aiohttp's response as the audio route uses."""

    def __init__(self, data: bytes, wanted: str | None):
        total, first, last = len(data), 0, len(data) - 1
        if wanted:
            a, _, b = wanted.removeprefix("bytes=").partition("-")
            first, last = (int(a), min(int(b or last), last)) if a else (max(0, total - int(b or 0)), last)
        self.status = 206 if wanted else 200
        self.data = data[first:last + 1]
        self.headers = {"Content-Type": "audio/wav", "Content-Length": str(len(self.data)), "Accept-Ranges": "bytes"}
        if wanted:
            self.headers["Content-Range"] = f"bytes {first}-{last}/{total}"
        self.content = self

    async def iter_chunked(self, size: int):
        for i in range(0, len(self.data), size):
            yield self.data[i:i + size]


def _tone(seconds: int = 6, rate: int = 8000) -> bytes:
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"".join(struct.pack("<h", int(6000 * math.sin(2 * math.pi * 440 * i / rate))) for i in range(seconds * rate)))
    return out.getvalue()


def _picture(seed: int) -> bytes:
    """A simple landscape in one of a few colours."""
    sky, land = [("#9cc4e4", "#3a6b35"), ("#f2b880", "#5b3758"), ("#b8c9d9", "#2f4858")][seed % 3]
    img = Image.new("RGB", (800, 450), sky)
    draw = ImageDraw.Draw(img)
    x = 120 + seed * 53 % 500
    draw.ellipse((x, 70, x + 90, 160), fill="#fff3c4")
    draw.polygon([(0, 330), (200, 230), (420, 340), (620, 250), (800, 320), (800, 450), (0, 450)], fill=land)
    out = io.BytesIO()
    img.save(out, "JPEG", quality=80)
    return out.getvalue()


def _icon(host: str) -> bytes:
    colours = ["#c8102e", "#1b3a6b", "#0f7b6c", "#7a3e9d", "#b8560f"]
    img = Image.new("RGB", (48, 48), colours[sum(host.encode()) % len(colours)])
    ImageDraw.Draw(img).text((17, 9), host.removeprefix("www.").removeprefix("feeds.")[0].upper(), fill="white", font_size=26)
    out = io.BytesIO()
    img.save(out, "PNG")
    return out.getvalue()


async def fill(relay: Relay) -> None:
    """The five demo feeds, with some entries already read or starred."""
    store = relay.store
    for url in ITEMS:
        await relay.add_feed(url)
    entries = store.entries("unread", limit=100)
    store.set_read([e["id"] for e in entries[5::4]], True)
    for e in entries[2::11]:
        store.set_starred(e["id"], True)


async def keep_adding(relay: Relay, seconds: float) -> None:
    while seconds > 0:
        await asyncio.sleep(seconds)
        relay.fetcher.add_item()
        nos = relay.store.feed_by_url(NOS)
        if nos:
            await relay.refresh_feed(nos["id"])
