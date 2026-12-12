"""Unit tests for the link and call helpers in client/app/qml/js/Util.js.

Util.js is plain ECMAScript 5 shared by every page, so it is loaded straight into a QJSEngine: no relay,
no QML scene, no screen. Qt 6's engine is not the phone's Qt 4.7 one, but these helpers use nothing that
differs between them (regular expressions, string methods).

  pip install PySide6-Essentials pytest
  python -m pytest -q tools/uiharness/test_util_js.py
"""

import json
import re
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


def a(shown, color=LINK):
    """A link as the bubble shows it: coloured, underlined, and not an anchor (see linkify)."""
    return f'<span style="color:{color};text-decoration:underline">{shown}</span>'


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


# ---------------------------------------------------------------- findLinks targets

@pytest.mark.parametrize("text, targets", [
    ("", []),
    ("plain words", []),
    ("https://example.com/a", ["https://example.com/a"]),
    ("go to www.nokia.com now", ["http://www.nokia.com"]),          # bare www. opens over http
    ("see https://example.com/x!) ok", ["https://example.com/x"]),
    ("(see https://en.wikipedia.org/wiki/Function_(mathematics)).",
     ["https://en.wikipedia.org/wiki/Function_(mathematics)"]),
    ("mail me: a.b+tag@mail.example.org!", ["mailto:a.b+tag@mail.example.org"]),
    ("call +31 6 1234 5678 now", ["tel:+31612345678"]),              # digits only
    ("home (020) 123-4567", ["tel:0201234567"]),
    ("ring me (0612345678)", ["tel:0612345678"]),
    ("order 123456789 or +31612345678", ["tel:+31612345678"]),
    ("web www.x.org mail a@b.cd tel +3161234567", ["http://www.x.org", "mailto:a@b.cd", "tel:+3161234567"]),
    ('www.x.org/?a=1&b=<2>', ["http://www.x.org/?a=1&b="]),
])
def test_find_links_targets(util, text, targets):
    assert [l["target"] for l in util("findLinks", text)] == targets


def test_find_links_gives_where_each_link_is(util):
    assert util("findLinks", "ring me (0612345678) or www.x.org.") == [
        {"start": 9, "shown": "0612345678", "target": "tel:0612345678"},
        {"start": 24, "shown": "www.x.org", "target": "http://www.x.org"},
    ]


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
        "go to " + a("www.nokia.com") + " now")


@pytest.mark.parametrize("trail", [".", ",", "!", "?", ":", ";", ")", "'", '"', "...", "!)"])
def test_sentence_punctuation_is_not_part_of_the_address(util, trail):
    shown = trail.replace('"', "&quot;").replace("'", "'")
    assert util("linkify", f"see https://example.com/x{trail} ok", LINK) == rich(
        "see " + a("https://example.com/x") + shown + " ok")


@pytest.mark.parametrize("text, url, after", [
    ("see https://en.wikipedia.org/wiki/Function_(mathematics) ok",
     "https://en.wikipedia.org/wiki/Function_(mathematics)", " ok"),
    ("see https://en.wikipedia.org/wiki/Function_(mathematics).",
     "https://en.wikipedia.org/wiki/Function_(mathematics)", "."),
    ("(see https://en.wikipedia.org/wiki/Function_(mathematics))",
     "https://en.wikipedia.org/wiki/Function_(mathematics)", ")"),
    ("(at https://example.com/x)", "https://example.com/x", ")"),
    ("https://example.com/a_(b)_c", "https://example.com/a_(b)_c", ""),
])
def test_a_bracket_the_address_opens_is_part_of_it(util, text, url, after):
    before = text[:text.index(url)]
    assert util("linkify", text, LINK) == rich(before + a(url) + after)


def test_text_after_stripped_punctuation_is_still_scanned(util):
    assert util("linkify", "www.a.com, then mail x@y.org.", LINK) == rich(
        a("www.a.com") + ", then mail " + a("x@y.org") + ".")


def test_email_addresses(util):
    assert util("linkify", "mail me: a.b+tag@mail.example.org!", LINK) == rich(
        "mail me: " + a("a.b+tag@mail.example.org") + "!")


def test_phone_numbers_dial_digits_only(util):
    assert util("linkify", "call +31 6 1234 5678 now", LINK) == rich(
        "call " + a("+31 6 1234 5678") + " now")
    assert util("linkify", "home (020) 123-4567", LINK) == rich(
        "home " + a("(020) 123-4567"))
    assert util("linkify", "(+31) 6 1234 5678", LINK) == rich(a("(+31) 6 1234 5678"))
    # Brackets around a whole number stay outside the link.
    assert util("linkify", "ring me (0612345678)", LINK) == rich(
        "ring me (" + a("0612345678") + ")")


def test_short_numbers_are_not_linked_but_later_links_are(util):
    assert util("linkify", "order 123456789 or +31612345678", LINK) == rich(
        "order 123456789 or " + a("+31612345678"))


def test_digits_inside_an_address_belong_to_the_address(util):
    assert util("linkify", "https://shop.example/0612345678", LINK) == rich(a("https://shop.example/0612345678"))


def test_several_links_keep_their_order(util):
    out = util("linkify", "web www.x.org mail a@b.cd tel +3161234567", LINK)
    assert out == rich("web " + a("www.x.org") + " mail " + a("a@b.cd")
                       + " tel " + a("+3161234567"))


def test_markup_in_the_message_is_shown_not_rendered(util):
    out = util("linkify", '<b>hi</b> & "you" www.x.org/?a=1&b=<2>', LINK)
    assert "<b>" not in out
    assert out == rich("&lt;b&gt;hi&lt;/b&gt; &amp; &quot;you&quot; "
                       + a("www.x.org/?a=1&amp;b=") + "&lt;2&gt;")


def test_a_quote_ends_the_address(util):
    out = util("linkify", 'https://x.org/"onclick="evil', LINK)
    assert out == rich(a("https://x.org/") + "&quot;onclick=&quot;evil")
    assert [l["target"] for l in util("findLinks", 'https://x.org/"onclick="evil')] == ["https://x.org/"]


def test_links_are_not_anchors(util):
    # Qt 4.7's Text grabs a press on an anchor, which would take hold and swipe from the bubble.
    assert "<a" not in util("linkify", "www.x.org a@b.cd +31612345678", LINK)


def test_line_breaks_and_spaces_are_kept(util):
    assert util("linkify", "line one\n\nline  two www.x.org", LINK) == rich(
        "line one\n\nline  two " + a("www.x.org"))


def test_link_color_is_applied(util):
    assert util("linkify", "www.x.org", "#9DE1FE") == rich(a("www.x.org", color="#9DE1FE"))


def test_very_long_messages_stay_plain(util):
    assert util("linkify", "x" * 3991 + " www.x.org", LINK) == ""     # 4001 chars: over the limit
    assert util("linkify", "x" * 3990 + " www.x.org", LINK) != ""     # 4000 chars: still linked


def test_repeated_calls_do_not_share_regex_state(util):
    # LINK_RE is global (/g): a call left mid-scan must not make the next one skip its first link.
    first = util("linkify", "www.a.org and www.b.org", LINK)
    assert util("linkify", "www.c.org", LINK) == rich(a("www.c.org"))
    assert util("linkify", "www.a.org and www.b.org", LINK) == first


@pytest.mark.parametrize("current,nxt,ok", [
    ("pending", "sent", True), ("sent", "delivered", True), ("delivered", "read", True),
    ("read", "delivered", False), ("read", "sent", False), ("delivered", "delivered", False),
    ("pending", "failed", True), ("sent", "failed", True), ("delivered", "failed", False), ("read", "failed", False),
    ("failed", "sent", True), ("failed", "read", True), ("failed", "pending", False), ("", "sent", True),
])
def test_ticks_only_move_forward(util, current, nxt, ok):
    assert util("ackAdvances", current, nxt) is ok


def test_every_qml_file_is_packaged():
    """The phone loads qrc:/qml/..., but the harness copies the folder, so only this catches a missing entry."""
    app_dir = UTIL_JS.parents[2]
    packaged = set(re.findall(r"<file>(qml/[^<]+)</file>", (app_dir / "app.qrc").read_text()))
    present = {f.relative_to(app_dir).as_posix() for f in (app_dir / "qml").rglob("*") if f.suffix in (".qml", ".js")}
    assert present - packaged == set()


@pytest.mark.parametrize("seconds,text", [(0, "0 s"), (None, "0 s"), (-3, "0 s"), (5, "5 s"), (59, "59 s"),
                                          (60, "1 min"), (61, "2 min"), (299, "5 min"), (300, "5 min")])
def test_wait_text(util, seconds, text):
    assert util("waitText", seconds) == text


@pytest.mark.parametrize("n,text", [(0, ""), (None, ""), (820, "820 B"), (14_200, "14 kB"), (3_240_000, "3.2 MB"),
                                    (25_000_000, "25 MB")])
def test_size_label(util, n, text):
    assert util("sizeLabel", n) == text


def test_video_and_file_labels(util):
    assert util("videoLabel", 65, 3_240_000) == "1:05 · 3.2 MB"
    assert util("videoLabel", 0, 0) == ""
    assert util("fileLabel", 240_000, "menu.final.pdf") == "PDF · 240 kB"
    assert util("fileLabel", 0, "noext") == "Document"


# ---------------------------------------------------------------- hitExcerpt (W6 search)

def test_hit_excerpt_keeps_short_and_early_matches(util):
    assert util("hitExcerpt", "bring snacks", "snack") == "bring snacks"
    assert util("hitExcerpt", "Pizza after?", "pizza") == "Pizza after?"
    assert util("hitExcerpt", "no match here at all, nothing", "zebra") == "no match here at all, nothing"
    assert util("hitExcerpt", "", "x") == ""


def test_hit_excerpt_starts_a_few_words_before_a_late_match(util):
    text = "That's the view from the venue. Not bad right? It's a bit of a walk from the station, so leave early"
    out = util("hitExcerpt", text, "STATION")
    assert out.startswith("…") and "station" in out
    assert out.index("station") <= 18          # visible at the start of a narrow row
    assert not out[1].isspace() and out[1:].split(" ")[0] in text.split(" ")  # starts on a whole word


def test_hit_excerpt_folds_newlines(util):
    assert util("hitExcerpt", "one\ntwo", "two") == "one two"


# ---------------------------------------------------------------- W7: hold-to-record, quiet hours, reminders

@pytest.mark.parametrize("dx, dy, want", [
    (0, 0, ""),
    (-60, 0, ""),            # not far enough to cancel
    (-110, 0, "cancel"),
    (-150, -90, "cancel"),   # mostly left: cancel wins
    (0, -80, "lock"),
    (-40, -100, "lock"),
    (30, -20, ""),           # right and down do nothing
    (200, 200, ""),
])
def test_hold_gesture(util, dx, dy, want):
    assert util("holdGesture", dx, dy) == want


@pytest.mark.parametrize("hour, frm, to, quiet", [
    (23, 22, 7, True), (3, 22, 7, True), (7, 22, 7, False), (12, 22, 7, False), (22, 22, 7, True),
    (13, 13, 15, True), (15, 13, 15, False), (12, 13, 15, False),
    (5, 0, 0, False),       # equal: off
    (5, -1, 7, False),      # unset
])
def test_quiet_hours(util, hour, frm, to, quiet):
    assert util("inQuietHours", hour, frm, to) is quiet


def test_reminder_due(util):
    first = 1_000_000
    minute = 60_000
    assert util("reminderDue", first + 2 * minute - 1, first, 0, 2, 3) is False
    assert util("reminderDue", first + 2 * minute, first, 0, 2, 3) is True
    assert util("reminderDue", first + 3 * minute, first, 1, 2, 3) is False   # second one at 4 min
    assert util("reminderDue", first + 4 * minute, first, 1, 2, 3) is True
    assert util("reminderDue", first + 99 * minute, first, 3, 2, 3) is False  # at most 3
    assert util("reminderDue", first + 99 * minute, first, 0, 0, 3) is False  # off
    assert util("reminderDue", first + 99 * minute, 0, 0, 5, 3) is False      # nothing notified


def test_count_label(util):
    assert util("countLabel", 0, 1) == ""
    assert util("countLabel", 1, 3) == "2 of 3"


def test_file_url(util):
    assert util("fileUrl", "C:/Private/e0f1a2b3/rec/voice-1.amr") == "file:///C:/Private/e0f1a2b3/rec/voice-1.amr"
    assert util("fileUrl", "/tmp/voice.m4a") == "file:///tmp/voice.m4a"
    assert util("fileUrl", "file:///tmp/a.m4a") == "file:///tmp/a.m4a"


def test_quiet_and_remind_labels(util):
    assert util("quietLabel", -1, -1) == "Off"
    assert util("quietLabel", 7, 7) == "Off"
    assert util("quietLabel", 22, 7) == "22:00 to 07:00, no tone or vibration"
    assert util("quietLabel", 0, 7).startswith("00:00 to 07:00")
    assert util("remindLabel", 0) == "Off"
    assert util("remindLabel", 5) == "Every 5 minutes, at most 3 times"


def test_text_size_label(util):
    assert [util("textSizeLabel", n) for n in (0, 2, 4)] == ["Normal", "Large", "Larger"]


# ---------------------------------------------------------------- trimModel (history cap, D-W4c)

def test_trim_model_caps_both_ends(util):
    # The util fixture calls a function with JSON args; trimModel needs a model with methods,
    # so evaluate a small script that builds a fake ListModel instead.
    engine = util.keep[1]
    script = """
    (function () {
        function fake(n) {
            var rows = [];
            for (var i = 0; i < n; i++) rows.push(i);
            return { rows: rows,
                     get count() { return rows.length; },
                     get: function (i) { return rows[i]; },
                     remove: function (i) { rows.splice(i, 1); } };
        }
        var out = [];
        var m = fake(150);
        out.push(trimModel(m, 100, true));            // live growth: oldest leave first
        out.push(m.count, m.get(0), m.get(m.count - 1));
        m = fake(150);
        out.push(trimModel(m, 100, false));           // scroll-up: newest (off-screen) leave
        out.push(m.count, m.get(0), m.get(m.count - 1));
        out.push(trimModel(m, 100, true));            // already at the cap: no-op
        out.push(trimModel(fake(40), 100, true));     // under the cap: no-op
        return out;
    })()
    """
    value = engine.evaluate(script)
    assert not value.isError(), value.toString()
    assert value.toVariant() == [50, 100, 50, 149, 50, 100, 0, 99, 0, 0]


# ---------------------------------------------------------------- QML source guard: PlainText

QML_DIR = Path(__file__).resolve().parents[2] / "client" / "app" / "qml"
# Bindings that can carry remote text (names, file/location/contact labels, typing lines).
# Specific remote fields (names, poll questions, file/location/contact labels, typing
# lines). Local formatting (Util.listTime(model.ts)) and literal ternaries don't match.
REMOTE_TEXT = re.compile(
    r"text:\s*[^\n]*\b(model\.(name|author|snippet|title|body|text|lastMessage)"
    r"|card\.ex\.(file\.name|location\.label|contact\.name|poll\.q)"
    r"|chatName|typingText|cur\.(name|author)|row\.name|page\.error)\b")
# Pages whose rows are built locally (device check, diagnostics): nothing remote there.
LOCAL_PAGES = {"DeviceCheckPage.qml", "DiagnosticsPage.qml"}


def test_remote_strings_render_as_plain_text():
    """Qt Quick's default is AutoText, which auto-detects rich text — a remote name with
    markup would render styled (and <a> becomes clickable). Only relay-built HTML
    (bodyHtml/linkified text) may use StyledText; everything else is PlainText."""
    bad = []
    for qml in sorted(QML_DIR.glob("*.qml")):
        if qml.name in LOCAL_PAGES:
            continue
        src = qml.read_text()
        for m in re.finditer(r"\b(?:ListItemText|Text|Label|Button)\s*\{", src):
            start = m.end()
            depth, i = 1, start
            while i < len(src) and depth:
                if src[i] == "{":
                    depth += 1
                elif src[i] == "}":
                    depth -= 1
                i += 1
            block = src[start:i]
            if "textFormat" in block or "StyledText" in block or "RichText" in block:
                continue
            if REMOTE_TEXT.search(block):
                line = src[: m.start()].count("\n") + 1
                bad.append(f"{qml.name}:{line}")
    assert bad == [], "Text showing remote data without textFormat: Text.PlainText: " + ", ".join(bad)


def test_unread_first_is_a_stable_partition(util):
    rows = [
        {"id": "a", "unread": 0}, {"id": "b", "unread": 3}, {"id": "c", "unread": 0},
        {"id": "d", "unread": 1}, {"id": "e", "unread": 0},
    ]
    assert [r["id"] for r in util("unreadFirst", rows)] == ["b", "d", "a", "c", "e"]
    assert [r["id"] for r in util("unreadFirst", [])] == []
    assert [r["id"] for r in util("unreadFirst", [{"id": "x", "unread": 0}])] == ["x"]


def test_toggle_in_list_adds_once_and_drops(util):
    ids = util("toggleInList", [], "a@c", True)
    assert ids == ["a@c"]
    ids = util("toggleInList", ids, "a@c", True)          # no duplicate
    assert ids == ["a@c"]
    ids = util("toggleInList", ids, "b@c", True)
    assert ids == ["a@c", "b@c"]
    ids = util("toggleInList", ids, "a@c", False)          # dropped from the middle
    assert ids == ["b@c"]
    ids = util("toggleInList", ids, "zz@c", False)         # missing id is a no-op
    assert ids == ["b@c"]
    assert util("toggleInList", [], "x@c", False) == []


# ---------------------------------------------------------------- qrc guard: both ways
APP_DIR = Path(__file__).resolve().parents[2] / "client" / "app"
# Runtime payload of the .sis: everything under the qrc's base except C++ sources and build files.
QRC_SKIP_DIRS = {"src", ".venv", "__pycache__"}
QRC_SKIP_FILES = {"app.qrc", "Symchat.pro"}


def test_qrc_lists_every_runtime_file_and_nothing_missing():
    """A file the QML references but that is not in the .qrc is not deployed with the
    .sis: on the phone it is a broken image / LoadError. And a qrc entry without a file
    fails the resource compiler."""
    qrc = (APP_DIR / "app.qrc").read_text()
    listed = {m.group(1).strip() for m in re.finditer(r"<file[^>]*>([^<]+)</file>", qrc)}
    missing_on_disk = sorted(f for f in listed if not (APP_DIR / f).is_file())
    on_disk = set()
    for p in APP_DIR.rglob("*"):
        if not p.is_file():
            continue
        rel = p.relative_to(APP_DIR).as_posix()
        top = rel.split("/")[0]
        if top in QRC_SKIP_DIRS or rel in QRC_SKIP_FILES:
            continue
        on_disk.add(rel)
    not_listed = sorted(f for f in on_disk if f not in listed)
    assert missing_on_disk == [], "qrc entries with no file: " + ", ".join(missing_on_disk)
    assert not_listed == [], "runtime files missing from app.qrc: " + ", ".join(not_listed)


# ---------------------------------------------------------------- ES3 guard for Qt 4.7
ES3_BAD = re.compile(r"(^|[^A-Za-z_.])(let|const)\s+[A-Za-z_]|=>|`|\.\.\.[A-Za-z_\[]|Object\.(keys|assign|entries|values)\(")


def _strip_comments(src):
    out = []
    i, n = 0, len(src)
    while i < n:
        c = src[i]
        if c in "\"'":
            j = i + 1
            while j < n and src[j] != c:
                j += 2 if src[j] == "\\" else 1
            out.append(c + " " * (j - i - 1) + c)  # blank the string body, keep the quotes
            i = j + 1
        elif src.startswith("//", i):
            j = src.find("\n", i)
            j = n if j < 0 else j
            out.append(" " * (j - i))
            i = j
        elif src.startswith("/*", i):
            j = src.find("*/", i + 2)
            j = n if j < 0 else j + 2
            out.append(re.sub(r"[^\n]", " ", src[i:j]))
            i = j
        else:
            out.append(c)
            i += 1
    return "".join(out)


def test_qml_and_js_are_es3_only():
    """The phone's Qt 4.7 JavaScriptCore parses ES3 only: let/const, arrows, template
    strings, spread and the ES5 Object helpers would fail at QML load time on device."""
    bad = []
    for f in sorted(QML_DIR.glob("*.qml")) + sorted((QML_DIR / "js").glob("*.js")):
        code = _strip_comments(f.read_text())
        for m in ES3_BAD.finditer(code):
            line = code[: m.start()].count("\n") + 1
            bad.append(f"{f.name}:{line}: {m.group(0)!r}")
    assert bad == [], "ES5+/ES6 syntax Qt 4.7 cannot parse: " + ", ".join(bad)


# ------------------------------------------------- sourceSize guard for remote Images
REMOTE_IMG = re.compile(r"source:\s*[^\n]*(relayUrl|/media/|https?://)")
SIZED_CALL = re.compile(r"(Emoji\.image|store\.(mesh|header|coverUrl)|/emoji/|/preview\?|\?s=|&s=)")


def test_remote_images_have_source_size():
    """A network Image without sourceSize decodes the full file — expensive on a 680 MHz
    phone. Relay endpoints that take a size parameter (emoji ?s=, mesh/header w&h) are exempt."""
    bad = []
    for qml in sorted(QML_DIR.glob("*.qml")):
        src = qml.read_text()
        for m in re.finditer(r"\bImage\s*\{", src):
            start = m.end()
            depth, i = 1, start
            while i < len(src) and depth:
                if src[i] == "{":
                    depth += 1
                elif src[i] == "}":
                    depth -= 1
                i += 1
            block = src[start:i]
            if "sourceSize" in block:
                continue
            t = REMOTE_IMG.search(block)
            if t and not SIZED_CALL.search(block):
                line = src[: m.start()].count("\n") + 1
                bad.append(f"{qml.name}:{line}")
    assert bad == [], "remote Image without sourceSize: " + ", ".join(bad)


# ------------------------------------------------- import whitelist (Qt Quick 1.1 only)
IMPORT_OK = re.compile(
    r"import (QtQuick 1\.1|com\.nokia\.symbian 1\.1|com\.nokia\.extras 1\.1"
    r"|QtMultimediaKit 1\.1|QtMobility\.(feedback|multimedia|systeminfo) 1\.[0-9]+"
    r'|"js/[A-Za-z_]+\.js" as [A-Za-z]+)$'
)


def test_qml_imports_stay_on_the_qt4_whitelist():
    """The phone runs Qt Quick 1.1 / Symbian components only; anything else (QtQuick 2.x,
    a stray module) fails at load on device, not in the Qt 6 harness."""
    bad = []
    for qml in sorted(QML_DIR.glob("*.qml")):
        for line in qml.read_text().splitlines():
            if line.startswith("import ") and not IMPORT_OK.match(line.strip()):
                bad.append(f"{qml.name}: {line.strip()}")
    assert bad == [], "imports outside the Qt Quick 1.1 whitelist: " + "; ".join(bad)


# ------------------------------------------------- lite mode guard ("Reduce animation")
def test_animations_are_gated_on_lite_mode():
    """Settings > Appearance > "Reduce animation" (default on until the owner's N8 frame
    numbers say otherwise): every Behavior must be gated on Store.liteMode() and every
    endless animation must reference it, so the switch turns all continuous motion off
    at once (it applies on next start)."""
    bad = []
    for qml in sorted(QML_DIR.glob("*.qml")):
        src = qml.read_text()
        for pat, what in ((r"\bBehavior on [\w.]+ \{", "Behavior"),
                          (r"\b(?:Sequential|Parallel)Animation(?: on [\w.]+)? \{", "endless animation")):
            for m in re.finditer(pat, src):
                start = m.end()
                depth, i = 1, start
                while i < len(src) and depth:
                    if src[i] == "{":
                        depth += 1
                    elif src[i] == "}":
                        depth -= 1
                    i += 1
                block = src[start:i]
                if what == "endless animation" and "Animation.Infinite" not in block:
                    continue
                if "liteMode" not in block:
                    bad.append(f"{qml.name}:{src[: m.start()].count(chr(10)) + 1} {what} not gated on liteMode")
    assert bad == [], "ungated animation: " + "; ".join(bad)


def test_lite_mode_defaults_on_in_the_shipped_app():
    """The harness copy of Store.js flips the default to render animations; the shipped
    app must keep it on (until the owner's N8 frame numbers say otherwise)."""
    assert 'getJson("liteMode", true)' in (QML_DIR / "js" / "Store.js").read_text()


# ---------------------------------------------------------------- Store.js prefs
STORE_JS = QML_DIR / "js" / "Store.js"

STUB = """
var __kv = {};
function openDatabaseSync() {
    function tx() {
        return { executeSql: function (sql, args) {
            if (sql.indexOf("CREATE TABLE") === 0) return { rows: { length: 0 } };
            if (sql.indexOf("SELECT v FROM kv") === 0) {
                var v = __kv[args[0]];
                return { rows: { length: v === undefined ? 0 : 1,
                                item: function () { return { v: v }; } } };
            }
            if (sql.indexOf("INSERT OR REPLACE INTO kv") === 0) { __kv[args[0]] = args[1]; return { rows: { length: 0 } }; }
            if (sql.indexOf("DELETE FROM kv") === 0) { delete __kv[args[0]]; return { rows: { length: 0 } }; }
            throw new Error("unexpected sql: " + sql);
        } };
    }
    return { transaction: function (fn) { fn(tx()); }, readTransaction: function (fn) { fn(tx()); } };
}
"""


@pytest.fixture(scope="module")
def store():
    app = QCoreApplication.instance() or QCoreApplication([])
    engine = QJSEngine()
    source = STORE_JS.read_text().replace(".pragma library", "", 1)
    result = engine.evaluate(STUB + "\n" + source, str(STORE_JS))
    assert not result.isError(), result.toString()

    def call(name, *args):
        value = engine.evaluate(f"{name}({', '.join(json.dumps(a) for a in args)})")
        assert not value.isError(), value.toString()
        return value.toVariant()

    call.keep = (app, engine)
    return call


def test_lite_mode_pref_defaults_on_and_round_trips(store):
    assert store("liteMode") is True                 # default when never set
    store("setLiteMode", False)
    assert store("liteMode") is False
    store("setLiteMode", True)
    assert store("liteMode") is True
