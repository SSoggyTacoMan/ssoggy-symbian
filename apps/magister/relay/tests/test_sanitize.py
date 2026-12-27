"""Untrusted HTML -> the phone's whitelist markup. Plan §6.5, §6.8 item 5 and the B5 fuzz corpus."""

import random
import re
import time
from html.parser import HTMLParser

import pytest

from symmagister_relay.sanitize import MAX_BODY, MAX_HTML, MAX_LINKS, MAX_MARKUP, one_line, safe_url, to_markup, to_text


class Checker(HTMLParser):
    """Fails on anything but balanced b/i/u/br/a with one http(s)/mailto href."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack = []

    def handle_starttag(self, tag, attrs):
        if tag == "br":
            assert attrs == []
            return
        assert tag in ("b", "i", "u", "a"), tag
        if tag == "a":
            assert [k for k, _ in attrs] == ["href"] and re.match(r"(https?://|mailto:)", attrs[0][1], re.I), attrs
        else:
            assert attrs == []
        self.stack.append(tag)

    def handle_endtag(self, tag):
        assert self.stack and self.stack.pop() == tag

    def handle_comment(self, data):
        raise AssertionError("comment")

    handle_decl = handle_pi = unknown_decl = handle_comment


def check(markup):
    c = Checker()
    c.feed(markup)
    c.close()
    assert c.stack == [], markup
    # Every "<" is one of ours: nothing half-open is left for a sloppier parser to finish.
    assert re.sub(r'</?[biu]>|<br>|<a href="[^"<>]*">|</a>', "", markup).count("<") == 0
    assert not re.search(r"[\x00-\x09\x0b-\x1f\u202a-\u202e]", markup) and all(ord(c) < 0x10000 for c in markup)


def markup(html):
    out = to_markup(html)["markup"]
    check(out)
    return out


@pytest.mark.parametrize("html, out", [
    ("<p>Hoi</p><p>Dag</p>", "Hoi<br><br>Dag"),
    ("a<br>b<br/>c<br><br>d", "a<br>b<br>c<br><br>d"),
    ("<div>een</div><div>twee</div>", "een<br>twee"),
    ("<strong>vet</strong> en <em>schuin</em>, <u>lijn</u>", "<b>vet</b> en <i>schuin</i>, <u>lijn</u>"),
    ("  veel \n\t ruimte&nbsp;&nbsp;hier ", "veel ruimte hier"),
    ("<ul><li>een</li><li>twee</li></ul>na", "\u2022 een<br>\u2022 twee<br>na"),
    ("<table><tr><td>a</td><td>b</td></tr><tr><td>c</td><td>d</td></tr></table>", "a | b<br>c | d"),
    ("1 &lt; 2 &amp; 3 &gt; 2 &eacute;", "1 &lt; 2 &amp; 3 &gt; 2 \u00e9"),
    ("'s morgens, \"foto&#39;s\" &quot;x&quot;", "'s morgens, \"foto's\" \"x\""),
    ("plat\nte tekst", "plat te tekst"),
    ("<b>open", "<b>open</b>"),
    ("<b></b><a href='https://a.example'></a><i> </i>x", "x"),
    ("<b><b>a</b>b</b>c", "<b>ab</b>c"),
    ("<b>a</b> <b>b</b> c", "<b>a b</b> c"),
    ("<p><b>Kop</b></p><p>tekst</p>", "<b>Kop</b><br><br>tekst"),
    ("a <b> b</b>", "a <b>b</b>"),
    ("een < twee <3 en <> dan", "een &lt; twee &lt;3 en &lt;&gt; dan"),
    ('<p title="a > b">x</p>', "x"),
    ("tekst <b", "tekst"),
    ("<b>x<i>y</b>z</i>", "<b>x<i>y</i></b><i>z</i>"),
    ("<i>x<b>y</i>z</b>", "<i>x</i><b><i>y</i>z</b>"),
    ("dicht</b></i></a>", "dicht"),
    ("<p></p><p> </p>x", "x"),
    ("<span style='color:red'>x</span><font size=7>y</font>", "xy"),
    (None, ""), ("", ""), (12, "12"),
])
def test_markup(html, out):
    assert markup(html) == out


@pytest.mark.parametrize("html", [
    "<script>alert(1)</script>ok", "<SCRIPT SRC=//evil.example/x.js></SCRIPT>ok", "<style>*{color:red}</style>ok",
    "<!-- <b>weg</b> -->ok", "<title>weg</title>ok", "<iframe src='https://evil.example'>weg</iframe>ok",
    "<svg><a xlink:href='javascript:x'><text>weg</text></a></svg>ok", "<img src=x onerror=alert(1)>ok",
    "<object data=x>weg</object>ok", "<template><b>weg</b></template>ok", "<noscript>weg</noscript>ok",
    "<select><option>weg</option></select>ok", "<!DOCTYPE html><meta http-equiv=refresh content=0>ok", "<?php weg ?>ok",
    "<script>if (a < b) { document.write('<script>') }</script>ok", "<script>'</scr' + 'ipt>'</script >ok",
    "<svg><svg>weg</svg>weg</svg>ok", "ok<script>weg", "ok<!-- weg", "ok<svg>weg", "ok<a href='weg",
    "<style><b></style>ok", "<title><script></title>ok",
])
def test_dropped(html):
    assert markup(html) == "ok"


def test_event_handlers_never_survive():
    assert markup('<b onclick="x()" style="y">a</b>') == "<b>a</b>"
    assert markup('<a href="https://a.example" onclick="x()" target=_blank>a</a>') == '<a href="https://a.example">a</a>'


@pytest.mark.parametrize("url", [
    "javascript:alert(1)", "JaVaScRiPt:alert(1)", "java\nscript:alert(1)", "java&#x09;script:alert(1)", "\x01javascript:alert(1)",
    "data:text/html,x", "vbscript:x", "file:///C:/", "ftp://a.example", "//evil.example", "/api/x", "x.html", "", "http://",
    "https://user:pw@evil.example/", "https://magister.net@evil.example/", "m6loapp://x", "sms:123", "tel:123", "mailto:",
    "http://[::1", "https://a.example/" + "x" * 3000])
def test_bad_links_keep_only_their_text(url):
    out = to_markup(f'<a href="{url}">klik</a>')
    assert out == {"markup": "klik", "links": [], "truncated": False}


def test_good_links():
    out = to_markup('<p>Zie <a href="https://a.example/?a=1&amp;b=%22x%22">de <b>site</b></a> of '
                    '<a href="mailto:info@school.example">mail<b>adres</b></a> <a href="http://b.example"></a></p>')
    check(out["markup"])
    assert out["markup"] == ('Zie <a href="https://a.example/?a=1&amp;b=%22x%22">de <b>site</b></a> of '
                             '<a href="mailto:info@school.example">mail<b>adres</b></a>')
    assert out["links"] == [{"text": "de site", "url": 'https://a.example/?a=1&b=%22x%22'},
                            {"text": "mailadres", "url": "mailto:info@school.example"}]


def test_a_quote_cannot_leave_the_attribute():
    out = markup("""<a href='https://a.example/"onmouseover="x'>a</a>""")
    assert '"onmouseover' not in out and out.count('"') == 2


def test_link_in_a_link_and_many_links():
    assert markup('<a href="https://a.example">a<a href="https://b.example">b</a>c') == (
        '<a href="https://a.example">a</a><a href="https://b.example">b</a>c')
    out = to_markup('<a href="https://a.example">x</a> ' * 80)
    assert len(out["links"]) == MAX_LINKS and out["markup"].count("<a ") == MAX_LINKS


def test_long_bodies_are_cut_and_say_so():
    out = to_markup("<b>" + "woord " * 10_000)
    check(out["markup"])
    assert out["truncated"] and out["markup"].endswith("\u2026</b>") and len(out["markup"]) <= MAX_BODY + 10
    assert to_markup("x" * MAX_BODY)["truncated"] is False
    assert to_markup("<p>x</p>" + " " * 500_000)["truncated"] is True       # there may have been more


def test_tag_floods_are_bounded():
    assert markup("<b><i>" * 5000 + "x" + "</i></b>" * 5000) == "<b><i>x</i></b>"
    assert markup("<div>" * 20_000 + "x") == "x"
    out = to_markup("<b>x</b><i>y</i>" * 20_000)
    assert out["truncated"] and len(out["markup"]) <= MAX_MARKUP + 100


def test_text_a_symbian_font_can_draw():
    assert one_line("Succes! \U0001f340") == "Succes! :four leaf clover:"
    assert one_line("\U0001d5e7\U0001d5f2\U0001d5fa\U0001d5fd") == "Temp"           # mathematical bold
    assert one_line("\U0001f44d\U0001f3fd\ufe0f") == ":thumbs up sign:"
    assert one_line("a\u202eb\u200bc\x00d\ud800e") == "abcde"
    assert one_line("a\r\nb\tc") == "a b c" and one_line("x" * 300, 10) == "x" * 9 + "\u2026"


def test_plain_text():
    assert to_text("<p>Maak <b>1</b></p><ul><li>a</li><li>b &lt; c</li></ul>") == "Maak 1\n\n\u2022 a\n\u2022 b < c"
    assert to_text('<a href="https://a.example">x</a><script>y</script>') == "x"
    assert len(to_text("woord " * 1000)) <= 1501


def test_safe_url_strips_what_browsers_ignore():
    assert safe_url(" https://a.\nexample/x ") == "https://a.example/x"


PIECES = ["<b>", "</b>", "<i", ">", "<", "</", "<a href='", "'", '"', "javascript:", "https://a.example", "<script>",
          "</script>", "<!--", "-->", "<![CDATA[", "]]>", "&lt;", "&#60;", "&#x3c;script&#x3e;", "&", ";", "<br", "/>", "<li>",
          "<td>", "</table>", "<style>", "</style", "\x00", "\u202e", "\U0001f340", "\ud800", "tekst ", "\n", "<svg", " onload=x",
          "<p>", "</p>", "<?", "<!", "=", "`", "<a href=\"mailto:a@b.example\">", "</a>", "<u>", "</u>", "<iframe>", "\\", "%3C"]


def test_fuzz():
    rng = random.Random(20261225)
    for _ in range(4000):
        html = "".join(rng.choice(PIECES) for _ in range(rng.randrange(1, 60)))
        check(to_markup(html)["markup"])
        text = to_text(html)
        assert len(text) <= 1501


@pytest.mark.parametrize("piece", ["<", "<!", "<![CDATA[", "</", "<a href='", "&", "<b ", "<!--", "<script", "<b>x</i>",
                                   '<a href="https://a.example">', "<script>", "<b a=\"", " ", "\x00", "<b =", "<td>"])
def test_hostile_sizes_finish_quickly(piece):
    """html.parser took minutes on some of these; the relay has one event loop for everybody."""
    start = time.process_time()         # its own work, however busy the machine is
    to_markup(piece * (MAX_HTML // len(piece)))
    assert time.process_time() - start < 3
