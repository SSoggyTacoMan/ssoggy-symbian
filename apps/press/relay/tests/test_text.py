"""Article text: sanitiser and extraction (plan 4.6, items 4 and 5)."""

import gzip
import random
import re

import pytest
from fixtures.fake_feeds import LONG, PAGES

from sympress_relay import extract
from sympress_relay.sanitize import MAX_CHARS, MAX_IMAGES, plain_text, sanitize

BASE = "https://krant.example/artikel/1"
TOKEN = re.compile(r'<(?:/?(?:b|i|u)|br|a href="https?://[^"<>]+"|/a)>|&(?:amp|lt|gt|quot);|\[\[img:[1-6]\]\]')


def markup(html, **kw):
    return sanitize(html, BASE, **kw).markup


def assert_safe(text):
    rest = TOKEN.sub("", text)
    assert not re.search(r"[<>&]", rest), rest[:200]
    stack = []
    for tag in re.findall(r"<(/?[a-z]+)", text):
        if tag.startswith("/"):
            assert stack.pop() == tag[1:]
        elif tag != "br":
            stack.append(tag)
    assert not stack


def test_allowed_markup():
    assert markup("<p>Een <strong>vet</strong> en <em>schuin</em> <u>woord</u>.</p><p>Twee<br>regels</p>") == \
        "Een <b>vet</b> en <i>schuin</i> <u>woord</u>.\n\nTwee<br>regels"
    assert markup("<h2>Kop</h2><ul><li>een</li><li><p>twee</p></li></ul><ol><li>a</li><li>b</li></ol>") == \
        "<b>Kop</b>\n\n• een\n\n• twee\n\n1. a\n\n2. b"
    assert markup("<blockquote><p>Citaat</p></blockquote>") == "&gt; Citaat"
    assert markup('<a href="/x?a=1&amp;b=2">link</a>') == '<a href="https://krant.example/x?a=1&amp;b=2">link</a>'


def test_dangerous_html_is_dropped():
    html = """<script>alert(1)</script><style>p{}</style><iframe src="https://x"></iframe><p onclick="x()">Tekst</p>
      <a href="javascript:alert(1)">klik</a><a href="data:text/html,x">data</a><svg><text>s</text></svg><!-- weg --><form>f</form>"""
    out = markup(html)
    assert out == "Tekst\n\nklikdata"
    assert markup("<p>1 &lt; 2 &amp;amp; &lt;b&gt;</p>") == "1 &lt; 2 &amp;amp; &lt;b&gt;"
    assert markup("<p>[[img:1]]</p>") == "[ [img:1]]"


def test_images():
    c = sanitize('<p>a</p><img src="/1.jpg"><img src="https://t.example/pixel.gif" width="1"><img src="x.svg">'
                 '<img src="data:image/gif;base64,R0" data-src="/2.jpg"><img src="/1.jpg?groot">', BASE)
    assert c.markup == "a\n\n[[img:1]]\n\n[[img:2]]"
    assert c.images == ["https://krant.example/1.jpg", "https://krant.example/2.jpg"]
    assert sanitize('<img src="/1.jpg?w=5">', BASE, lead_image="https://krant.example/1.jpg?w=9").images == []
    assert len(sanitize("".join(f'<img src="/{i}.jpg">' for i in range(20)), BASE).images) == MAX_IMAGES


def test_noise_and_title():
    assert markup("<h1>De kop</h1><p>Advertentie</p><p>Tekst</p>", title="De  kop") == "Tekst"


def test_length_cap():
    c = sanitize("<p><b>" + "woord " * 20_000 + "</b></p><p>meer</p>")
    assert c.truncated and len(c.text) <= MAX_CHARS + 1 and c.markup.endswith("…</b>") and "meer" not in c.markup
    assert not sanitize(LONG).truncated


def test_plain_text():
    assert plain_text("<p>Een  <b>twee</b></p><p>drie &amp; vier</p>") == "Een twee drie & vier"
    assert plain_text("woord " * 100, 20) == "woord woord woord…"


def test_fuzz():
    rng = random.Random(8)
    bits = ["<p>", "</p>", "<b>", "</b>", "<i", ">", "<", "&", "&lt;", "&#0;", "&#x1F600;", "<a href='", "http://x/\"><b>", "'>", "</a>", "<li>", "<ol>",
            "<blockquote>", "<img src=/a.jpg>", "<img src='java\nscript:x'>", "<br>", "tekst ", "\x00", "\ud800", "[[img:3]]", "<!--", "-->", "<![CDATA[", "]]>",
            "<script>", "</script>", "<table><tr><td>", "\u200b", "<pre>\n\n x</pre>", "<h1>", "<div hidden>"]
    for _ in range(1500):
        assert_safe(markup("".join(rng.choices(bits, k=rng.randint(1, 25)))))
    assert_safe(markup("<div>" * 3000 + "diep" + "</div>" * 3000))


def page(name):
    return PAGES[name].encode()


def test_extract_article():
    a = extract.extract(page("/artikel/pagina"), BASE, "Alleen samenvatting")
    assert "Alinea 0" in a.content.text and "Alinea 4" in a.content.text
    assert "Home" not in a.content.text and "Contact" not in a.content.text
    assert a.image_url == "https://krant.example/og.jpg"
    assert_safe(a.content.markup)


def test_readability_is_the_fallback(monkeypatch):
    monkeypatch.setattr(extract.trafilatura, "extract", lambda *a, **k: None)
    assert "Alinea 3" in extract.extract(page("/artikel/pagina"), BASE).content.text


@pytest.mark.parametrize(("name", "reason"), [("/artikel/betaald", "paywall"), ("/artikel/leeg", "short")])
def test_no_article(name, reason):
    with pytest.raises(extract.NoArticle) as e:
        extract.extract(page(name), BASE)
    assert e.value.reason == reason


async def entry_for(client, sites, path):
    sites.items = f"<item><title>Kop</title><guid>x</guid><link>{sites.base}{path}</link><description>De samenvatting.</description></item>"
    await client.relay.add_feed(sites.base + "/rss")
    return client.store.entries("unread")[0]["id"]


async def test_page_is_read_once(client, sites):
    entry_id = await entry_for(client, sites, "/artikel/pagina")
    entry = await client.relay.article(entry_id)
    assert (entry["source"], entry["partial"], entry["has_full"]) == ("page", 0, 1)
    assert entry["image_url"] == sites.base + "/og.jpg" and entry["word_count"] > 100
    await client.relay.article(entry_id)
    assert sites.hits["/artikel/pagina"] == 1


@pytest.mark.parametrize(("path", "reason"), [("/artikel/betaald", "paywall"), ("/artikel/leeg", "short"), ("/artikel/verboden", "robots"),
                                              ("/artikel/naar-consent", "consent"), ("/bestaat-niet", "gone")])
async def test_falls_back_to_the_feed(client, sites, path, reason):
    entry_id = await entry_for(client, sites, path)
    entry = await client.relay.article(entry_id)
    assert (entry["source"], entry["partial"], entry["reason"], entry["markup"]) == ("feed", 1, reason, "De samenvatting.")


async def test_final_and_temporary_reasons(client, sites, clock):
    entry_id = await entry_for(client, sites, "/artikel/pagina")
    sites.status["/artikel/pagina"] = 503
    await client.relay.article(entry_id)
    del sites.status["/artikel/pagina"]
    await client.relay.article(entry_id)
    assert sites.hits["/artikel/pagina"] == 1
    clock.now += 700
    assert (await client.relay.article(entry_id))["source"] == "page"


async def test_consent_robots_reason(client, sites):
    sites.robots = "User-agent: *\nDisallow: /consent\n"
    entry_id = await entry_for(client, sites, "/artikel/naar-consent")
    assert (await client.relay.article(entry_id))["reason"] == "consent"
    assert "/consent" not in sites.hits


def test_a_compressed_body_still_shows_its_paywall_flag():
    with pytest.raises(extract.NoArticle) as e:
        extract.extract(gzip.compress(page("/artikel/betaald")), BASE)
    assert e.value.reason == "paywall"


@pytest.mark.parametrize("meanwhile", ["delete", "change"])
async def test_a_page_read_late_leaves_newer_things_alone(client, sites, monkeypatch, meanwhile):
    entry_id = await entry_for(client, sites, "/artikel/pagina")
    get = client.relay.fetcher.get

    async def slow(url, *args, **kw):
        resp = await get(url, *args, **kw)
        if url.endswith("/artikel/pagina"):
            if meanwhile == "delete":
                client.store.delete_feed(client.store.feeds()[0]["id"])
            else:
                sites.items = sites.items.replace("De samenvatting.", "Verbeterde samenvatting.")
                await client.relay.refresh_feed(client.store.feeds()[0]["id"])
        return resp

    monkeypatch.setattr(client.relay.fetcher, "get", slow)
    client.relay.store.clock.now += 120
    entry = await client.relay.article(entry_id)
    if meanwhile == "delete":
        assert entry is None
    else:
        assert (entry["source"], entry["markup"]) == ("feed", "Verbeterde samenvatting.")
