"""Tests for the shared qmlcheck.py scanner (strip_comments / es3_violations)."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import qmlcheck  # noqa: E402


def test_line_comments_are_blanked_but_keep_line_numbers():
    src = "var a = 1; // note `backtick` here\nvar b = 2;\n"
    code = qmlcheck.strip_comments(src)
    assert code.split("\n")[0].count("`") == 0
    assert "var b = 2;" in code.split("\n")[1]


def test_regex_literal_with_quotes_does_not_swallow_following_comment():
    # /"/g contains a quote; the scanner must treat the whole literal as code, not a string,
    # so the // comment after it is still blanked (regression: whatsapp Util.js backtick false positive)
    src = 'function f(s) { return s.replace(/"/g, "&quot;"); }\n// `tick` in this comment is fine\n'
    code = qmlcheck.strip_comments(src)
    assert code.count("`") == 0
    assert qmlcheck.es3_violations("x.js", src) == []


def test_regex_with_escaped_slash_and_class():
    src = r'var re = /https?:\/\/[^\s<>"\']+/; // trailing `comment`' + "\n"
    code = qmlcheck.strip_comments(src)
    assert "//" not in code.split("\n")[0]
    assert code.count("`") == 0
    assert qmlcheck.es3_violations("x.js", src) == []


def test_division_is_not_mistaken_for_regex():
    src = "var x = a / b;\nvar y = (a + b) / 2; // `c`\n"
    code = qmlcheck.strip_comments(src)
    assert "a / b" in code and "(a + b) / 2" in code
    assert code.count("`") == 0


def test_real_template_literal_is_still_flagged():
    src = "var s = `hello ${name}`;\n"
    assert qmlcheck.es3_violations("x.js", src) != []


def test_arrow_function_is_still_flagged():
    src = "var f = (a) => a + 1;\n"
    assert qmlcheck.es3_violations("x.js", src) != []


def test_ms_in_property_real_is_flagged_but_variant_is_not():
    bad = "Item {\n    property real nowMs: 0\n    Component.onCompleted: nowMs = new Date().getTime()\n}\n"
    assert qmlcheck.ms_real_violations("x.qml", bad) != []
    good = bad.replace("property real nowMs", "property variant nowMs")
    assert qmlcheck.ms_real_violations("x.qml", good) == []
    # pixel offsets are fine: no ms-scale RHS
    pixels = "Item {\n    property real now: 0\n    onXChanged: now = Math.max(0, start - contentY)\n}\n"
    assert qmlcheck.ms_real_violations("x.qml", pixels) == []


def test_unquoted_on_key_is_refused_in_qml():
    src = 'function f() { return {name: "a", on: true}; }\n'
    assert qmlcheck.es3_violations("Page.qml", src)
    assert qmlcheck.es3_violations("Page.qml", src.replace("on:", '"on":')) == []
    assert qmlcheck.es3_violations("lib.js", src) == []
