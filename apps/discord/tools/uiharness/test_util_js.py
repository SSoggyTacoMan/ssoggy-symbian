"""Unit tests for the phone's shared JS helpers (phone/qml/js/*.js) in Qt 6's QJSEngine.

util.js / mute.js are plain ECMAScript 3 shared by every page, so they load straight into a
QJSEngine: no relay, no QML scene, no screen. Qt 6's engine is not the phone's Qt 4.7 one, but
these helpers use nothing that differs (regexes, string methods, JSON).

  pip install PySide6-Essentials pytest
  python -m pytest -q tools/uiharness/test_util_js.py
"""

import json
from pathlib import Path

import pytest
from PySide6.QtCore import QCoreApplication
from PySide6.QtQml import QJSEngine

QML = Path(__file__).resolve().parents[2] / "phone" / "qml" / "js"


@pytest.fixture(scope="module")
def js():
    app = QCoreApplication.instance() or QCoreApplication([])  # QJSEngine needs one
    engine = QJSEngine()
    for name in ("util.js", "mute.js"):
        source = (QML / name).read_text().replace(".pragma library", "", 1)
        result = engine.evaluate(source, str(QML / name))
        assert not result.isError(), result.toString()

    def call(name, *args):
        value = engine.evaluate(f"{name}({', '.join(json.dumps(a) for a in args)})")
        assert not value.isError(), value.toString()
        return value.toVariant()

    call.keep = (app, engine)
    return call


# ---------------------------------------------------------------- util.js


def test_trim(js):
    assert js("trim", "  hi \n") == "hi"


def test_day_label_and_clock(js):
    assert js("clock", 1796240989) == js("clock", 1796240989)  # stable
    assert js("duration", 75) == "1:15"
    assert js("duration", 0) == "0:00"
    assert js("humanSize", 241000) == "235 KB"
    assert js("humanSize", 500) == "500 B"
    assert js("fileUrl", "E:/Images/a.jpg") == "file:///E:/Images/a.jpg"


def test_grouped_follow_ups(js):
    prev = {"isSystem": False, "replyAuthor": "", "authorId": "1", "ts": 1000}
    assert js("grouped", prev, {"isSystem": False, "replyAuthor": "", "authorId": "1", "ts": 1000 + 60}) is True
    assert js("grouped", prev, {"isSystem": False, "replyAuthor": "", "authorId": "2", "ts": 1060}) is False
    assert js("grouped", prev, {"isSystem": False, "replyAuthor": "x", "authorId": "1", "ts": 1060}) is False
    assert js("grouped", prev, {"isSystem": True, "replyAuthor": "", "authorId": "1", "ts": 1060}) is False
    assert js("grouped", prev, {"isSystem": False, "replyAuthor": "", "authorId": "1", "ts": 1000 + 8 * 60}) is False


def test_react_line_escapes_and_marks_mine(js):
    rs = [{"key": "👍", "label": ":thumbs_<up>", "n": 3, "me": True}, {"key": "x:1", "label": ":x:", "n": 1, "me": False}]
    line = js("reactLine", rs)
    assert ":thumbs_&lt;up&gt;" in line
    assert "#949cf7" in line  # own reaction in the accent colour
    assert js("reactLine", []) == ""


def test_to_item_roles_are_flat_and_typed(js):
    m = {
        "id": "1577773807162911264", "channel": "1", "guild": "2",
        "author": {"id": "3", "name": "Aino", "avatar": "/media?s=40", "color": "#f47fff", "bot": False},
        "text": "hi", "html": "hi", "ts": 1796240989, "edited": False, "mine": False,
        "highlight": False, "system": False, "nonce": None, "reply": None,
        "attachments": [{"name": "notes.txt", "size": 20, "image": False, "w": None, "h": None, "thumb": None}],
        "embeds": [{"title": "T", "text": "d", "color": "#5865f2"}],
        "reactions": [{"key": "👍", "label": ":thumbs_up:", "n": 2, "me": False}],
        "gif": None, "voice": None,
    }
    item = js("toItem", m)
    assert item["mid"] == "1577773807162911264"  # ids stay strings
    assert item["attachLabel"] == "notes.txt (20 B)"
    assert item["embedTitle"] == "T"
    assert item["reactLine"] != ""
    assert item["thumb"] == ""
    for v in item.values():
        assert not isinstance(v, (dict, list)), "roles must be flat"


def test_to_item_attachment_fields_and_gif_quality(js):
    # a photo (thumb) opens in the viewer; a file (no thumb) gets a download row
    m = {
        "id": "1", "channel": "1", "guild": "2", "author": "bob", "text": "", "html": "",
        "ts": 1, "edited": False, "mine": False, "highlight": False, "system": False,
        "nonce": None, "reply": None,
        "attachments": [
            {"name": "cat.jpg", "size": 1000, "image": True, "w": 800, "h": 600,
             "thumb": "/media?s=240&u=x", "url": "https://cdn.discordapp.com/a/cat.jpg"},
            {"name": "notes.txt", "size": 20, "image": False, "w": None, "h": None, "thumb": None,
             "url": "https://cdn.discordapp.com/a/notes.txt"},
        ],
        "embeds": [], "reactions": [], "gif": None, "voice": None,
    }
    item = js("toItem", m)
    assert item["attachLabel"] == "+1 more"          # the photo takes the thumbnail slot
    assert item["attachName"] == "notes.txt"          # the file row names the first non-image
    assert item["attachUrl"] == "https://cdn.discordapp.com/a/notes.txt"
    file_only = js("toItem", dict(m, attachments=[m["attachments"][1]]))
    assert file_only["attachLabel"] == "notes.txt (20 B)"
    assert file_only["attachName"] == "notes.txt"
    photo = js("toItem", dict(m, attachments=[m["attachments"][0]]))
    assert photo["attachLabel"] == ""
    assert photo["attachName"] == ""
    assert photo["attachUrl"] == ""
    # D5 GIF quality setting: Low caps the relay proxy size at 120 px
    assert js("gifSrc", "/gif?s=200&u=x", 1) == "/gif?s=120&u=x"
    assert js("gifSrc", "/gif?s=200&u=x", 0) == "/gif?s=200&u=x"
    assert js("gifSrc", "/media?s=40&u=x", 1) == "/media?s=40&u=x"   # not a gif: untouched
    assert js("gifSrc", "", 1) == ""


# ---------------------------------------------------------------- mute.js


def test_mute_parse_and_ping_allowed(js):
    assert js("parse", "") == {}
    assert js("parse", "{bad json") == {}
    assert js("parse", json.dumps({"123": 1})) == {"123": 1}
    # muted means silent, even for an @you (the phone's decision point)
    assert js("pingAllowed", True, False, False) is False
    assert js("pingAllowed", False, True, False) is False
    assert js("pingAllowed", False, False, True) is True   # a DM always pings
    assert js("pingAllowed", False, False, False) is True


def test_to_item_emojis_json(js):
    m = {
        "id": "1", "channel": "1", "guild": "2", "author": "bob", "text": "x", "html": "x",
        "ts": 1, "edited": False, "mine": False, "highlight": False, "system": False,
        "nonce": None, "reply": None, "attachments": [], "embeds": [], "reactions": [],
        "gif": None, "voice": None,
        "emojis": [{"id": "940000000000000001", "name": "symbian",
                    "img": "/media?s=32&u=https%3A%2F%2Fcdn.discordapp.com%2Femojis%2F940000000000000001.png"}],
    }
    item = js("toItem", m)
    assert json.loads(item["emojisJson"])[0]["name"] == "symbian"
    assert js("toItem", dict(m, emojis=[]))["emojisJson"] == ""
    assert js("toItem", {k: v for k, v in m.items() if k != "emojis"})["emojisJson"] == ""
