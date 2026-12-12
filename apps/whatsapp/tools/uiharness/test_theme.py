"""W8 theme check: text stays readable (WCAG AA, 4.5:1) on the dark Belle theme.

Colours come from the QML source, so a change there is caught here. platformStyle values are the
dark Belle theme's (as in the harness). A light theme is a hardware check (HARDWARE H36): Belle's
components keep their own palette, and only the phone shows what a third-party theme does.
"""
import re
from pathlib import Path

import pytest

QML = Path(__file__).resolve().parents[2] / "client" / "app" / "qml"
STYLE = {"colorNormalLight": "#FFFFFF", "colorNormalMid": "#A6A6A6"}
PAGE = "#000000"


def lum(h):
    r, g, b = (int(h.lstrip("#")[i:i + 2], 16) / 255 for i in (0, 2, 4))
    f = lambda c: c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)


def ratio(a, b):
    hi, lo = sorted((lum(a), lum(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def over(fg, bg, alpha):
    """fg painted at alpha over bg."""
    fg, bg = fg.lstrip("#"), bg.lstrip("#")
    return "#" + "".join("%02X" % round(int(fg[i:i + 2], 16) * alpha + int(bg[i:i + 2], 16) * (1 - alpha))
                         for i in (0, 2, 4))


def source(name):
    return (QML / name).read_text()


def app_color(prop):
    return re.search(r"property color %s: \"(#[0-9A-Fa-f]{6})\"" % prop, source("main.qml")).group(1)


def pairs():
    md = source("MessageDelegate.qml")
    out_meta = re.search(r'color: row\.mine \? "(#[0-9A-Fa-f]{6})" : platformStyle\.colorNormalMid', md).group(1)
    alpha = float(re.search(r"opacity: row\.mine \? 1 : ([0-9.]+)", md).group(1))
    incoming = over(STYLE["colorNormalLight"], PAGE, alpha)
    card = re.search(r'color: "(#[0-9A-Fa-f]{6})"', source("QuickReply.qml")).group(1)
    return [
        ("incoming text", STYLE["colorNormalLight"], incoming),
        ("incoming time", STYLE["colorNormalMid"], incoming),
        ("outgoing text", "#FFFFFF", app_color("outgoing")),
        ("outgoing time", out_meta, app_color("outgoing")),
        ("unread time in the list", app_color("green"), PAGE),
        ("list snippet", STYLE["colorNormalMid"], PAGE),
        ("quick reply card", STYLE["colorNormalLight"], card),
    ]


@pytest.mark.parametrize("name,fg,bg", pairs(), ids=[p[0] for p in pairs()])
def test_text_contrast_is_aa(name, fg, bg):
    assert ratio(fg, bg) >= 4.5, f"{name}: {fg} on {bg} is {ratio(fg, bg):.2f}:1"


def test_ratio_helper():
    assert round(ratio("#FFFFFF", "#000000"), 1) == 21.0
    assert round(ratio("#777777", "#FFFFFF"), 2) == 4.48
