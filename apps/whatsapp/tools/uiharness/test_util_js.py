"""Unit tests for the link and call helpers in client/app/qml/js/Util.js.

Util.js is plain ECMAScript 5 shared by every page, so it is loaded straight into a QJSEngine: no relay,
no QML scene, no screen. Qt 6's engine is not the phone's Qt 4.7 one, but these helpers use nothing that
differs between them (regular expressions, string methods).

  pip install PySide6-Essentials pytest
  python -m pytest -q tools/uiharness/test_util_js.py
"""

import json
from pathlib import Path

import pytest
from PySide6.QtCore import QCoreApplication
from PySide6.QtQml import QJSEngine

UTIL_JS = Path(__file__).resolve().parents[2] / "client" / "app" / "qml" / "js" / "Util.js"
LINK = "#53BDEB"


@pytest.fixture(scope="module")
def util():
    app = QCoreApplication.instance() or QCoreApplication([])  # QJSEngine needs one
    engine = QJSEngine()
    # ".pragma library" is a QML directive, not JavaScript.
    source = UTIL_JS.read_text().replace(".pragma library", "", 1)
    result = engine.evaluate(source, str(UTIL_JS))
    assert not result.isError(), result.toString()

    def call(name, *args):
        value = engine.evaluate(f"{name}({', '.join(json.dumps(a) for a in args)})")
        assert not value.isError(), value.toString()
        return value.toVariant()

    call.keep = (app, engine)  # keep both alive for the whole module
    return call


def a(href, shown=None, color=LINK):
    return f'<a href="{href}" style="color:{color}">{shown if shown is not None else href}</a>'


def rich(inner):
    return f'<span style="white-space:pre-wrap">{inner}</span>'


# ---------------------------------------------------------------- phoneOf

@pytest.mark.parametrize("chat_id, number", [
    ("31611111111@c.us", "+31611111111"),
    ("31611111111@s.whatsapp.net", "+31611111111"),
    ("120363041234@g.us", ""),          # groups have no number to call
    ("12345678901234@lid", ""),         # privacy ids hide the number
    ("12345@c.us", ""),                 # too short to be a phone number
    ("1234567890123456@c.us", ""),      # longer than E.164 allows
    ("abc@c.us", ""),
    ("31611111111@c.us.evil", ""),      # anchored: nothing may trail the domain
    ("", ""),
])
def test_phone_of(util, chat_id, number):
    assert util("phoneOf", chat_id) == number


def test_phone_of_tolerates_missing_id(util):
    assert util("phoneOf", None) == ""


# ---------------------------------------------------------------- looksLikePhone

@pytest.mark.parametrize("raw, ok", [
    ("+31 6 1234 5678", True),
    ("+31612345", True),                # 8 digits: shortest international accepted
    ("+3161234", False),                # 7 digits
    ("+123456789012345", True),         # 15 digits: E.164 maximum
    ("+1234567890123456", False),       # 16 digits
    ("020-1234567", True),              # national, leading 0
    ("0612345678", True),
    ("06123456", False),                # 8 digits: too short for a national number
    ("0123456789012", False),           # 13 digits: too long
    ("612345678", False),               # no leading 0 or +: could be anything
    ("2024 12 07", False),              # a date
    ("12000000", False),                # an amount
])
def test_looks_like_phone(util, raw, ok):
    digits = "".join(c for c in raw if c.isdigit())
    assert util("looksLikePhone", raw, digits) is ok


# ---------------------------------------------------------------- escapeHtml

def test_escape_html(util):
    assert util("escapeHtml", '<b class="x">Tom & Jerry</b>') == "&lt;b class=&quot;x&quot;&gt;Tom &amp; Jerry&lt;/b&gt;"


# ---------------------------------------------------------------- linkify

@pytest.mark.parametrize("text", [
    "", "plain words", "See you at 8", "costs 12000 in 2024", "on 2024-12-07 at 10:30",
    "javascript:alert(1)", "ftp://example.com/file", "file:///c:/data/x.jpg",
    "@someone in the group", "user@localhost",
])
def test_linkify_leaves_text_without_links_alone(util, text):
    assert util("linkify", text, LINK) == ""


def test_linkify_ignores_missing_text(util):
    assert util("linkify", None, LINK) == ""


def test_web_addresses(util):
    assert util("linkify", "https://example.com/a", LINK) == rich(a("https://example.com/a"))
    assert util("linkify", "http://example.com", LINK) == rich(a("http://example.com"))
    # A bare www. address opens over http, but shows as written.
    assert util("linkify", "go to www.nokia.com now", LINK) == rich(
        "go to " + a("http://www.nokia.com", "www.nokia.com") + " now")


@pytest.mark.parametrize("trail", [".", ",", "!", "?", ":", ";", ")", "'", '"', "...", "!)"])
def test_sentence_punctuation_is_not_part_of_the_address(util, trail):
    shown = trail.replace('"', "&quot;").replace("'", "'")
    assert util("linkify", f"see https://example.com/x{trail} ok", LINK) == rich(
        "see " + a("https://example.com/x") + shown + " ok")


def test_text_after_stripped_punctuation_is_still_scanned(util):
    assert util("linkify", "www.a.com, then mail x@y.org.", LINK) == rich(
        a("http://www.a.com", "www.a.com") + ", then mail " + a("mailto:x@y.org", "x@y.org") + ".")


def test_email_addresses(util):
    assert util("linkify", "mail me: a.b+tag@mail.example.org!", LINK) == rich(
        "mail me: " + a("mailto:a.b+tag@mail.example.org", "a.b+tag@mail.example.org") + "!")


def test_phone_numbers_dial_digits_only(util):
    assert util("linkify", "call +31 6 1234 5678 now", LINK) == rich(
        "call " + a("tel:+31612345678", "+31 6 1234 5678") + " now")
    assert util("linkify", "home (020) 123-4567", LINK) == rich(
        "home " + a("tel:0201234567", "(020) 123-4567"))
    assert util("linkify", "(+31) 6 1234 5678", LINK) == rich(a("tel:+31612345678", "(+31) 6 1234 5678"))
    # Brackets around a whole number stay outside the link.
    assert util("linkify", "ring me (0612345678)", LINK) == rich(
        "ring me (" + a("tel:0612345678", "0612345678") + ")")


def test_short_numbers_are_not_linked_but_later_links_are(util):
    assert util("linkify", "order 123456789 or +31612345678", LINK) == rich(
        "order 123456789 or " + a("tel:+31612345678", "+31612345678"))


def test_digits_inside_an_address_belong_to_the_address(util):
    assert util("linkify", "https://shop.example/0612345678", LINK) == rich(a("https://shop.example/0612345678"))


def test_several_links_keep_their_order(util):
    out = util("linkify", "web www.x.org mail a@b.cd tel +3161234567", LINK)
    assert out == rich("web " + a("http://www.x.org", "www.x.org") + " mail " + a("mailto:a@b.cd", "a@b.cd")
                       + " tel " + a("tel:+3161234567", "+3161234567"))


def test_markup_in_the_message_is_shown_not_rendered(util):
    out = util("linkify", '<b>hi</b> & "you" www.x.org/?a=1&b=<2>', LINK)
    assert "<b>" not in out
    assert out == rich("&lt;b&gt;hi&lt;/b&gt; &amp; &quot;you&quot; "
                       + a("http://www.x.org/?a=1&amp;b=", "www.x.org/?a=1&amp;b=") + "&lt;2&gt;")


def test_a_quote_cannot_break_out_of_href(util):
    out = util("linkify", 'https://x.org/"onclick="evil', LINK)
    assert 'href="https://x.org/"' in out          # the address stops at the quote
    assert 'onclick="evil' not in out                # and the rest stays escaped text
    assert "&quot;onclick=&quot;evil" in out


def test_line_breaks_and_spaces_are_kept(util):
    assert util("linkify", "line one\n\nline  two www.x.org", LINK) == rich(
        "line one\n\nline  two " + a("http://www.x.org", "www.x.org"))


def test_link_color_is_applied(util):
    assert util("linkify", "www.x.org", "#9DE1FE") == rich(a("http://www.x.org", "www.x.org", color="#9DE1FE"))


def test_very_long_messages_stay_plain(util):
    assert util("linkify", "x" * 3991 + " www.x.org", LINK) == ""     # 4001 chars: over the limit
    assert util("linkify", "x" * 3990 + " www.x.org", LINK) != ""     # 4000 chars: still linked


def test_repeated_calls_do_not_share_regex_state(util):
    # LINK_RE is global (/g): a call left mid-scan must not make the next one skip its first link.
    first = util("linkify", "www.a.org and www.b.org", LINK)
    assert util("linkify", "www.c.org", LINK) == rich(a("http://www.c.org", "www.c.org"))
    assert util("linkify", "www.a.org and www.b.org", LINK) == first
