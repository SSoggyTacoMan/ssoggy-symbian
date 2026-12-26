"""Draws the app's icons: phone/qml/icons/<name>-<tint>.png, 24 x 24, from the lines below.

  relay/.venv/bin/python apps/magister/tools/icons.py [--sheet out.png]

Qt Quick 1.1 can't recolour a picture, so every icon exists in four tints: w (dark theme), k (light theme), and the
accent colour of each theme (a, b). The drawings are our own.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
OUT = Path(__file__).resolve().parent.parent / "phone/qml/icons"
TINTS = {"w": "#E9ECF1", "k": "#2A2F37", "a": "#9CBCFF", "b": "#1F55C4"}
# name: SVG inside a 24 x 24 box; lines are 2 wide with round ends
ICONS = {
    "today": '<path d="M4 11.2 12 4.5l8 6.7V19a1 1 0 0 1-1 1h-4.5v-5.5h-5V20H5a1 1 0 0 1-1-1z"/>',
    "calendar": '<rect x="4" y="5.5" width="16" height="14.5" rx="2.5"/><path d="M4 10.5h16M8.5 3v4.5M15.5 3v4.5"/>',
    "grades": '<path d="M5.5 19v-5M12 19V5M18.5 19v-9" stroke-width="3.4"/>',
    "mail": '<rect x="3" y="5" width="18" height="14" rx="2.5"/><path d="m4 7.5 8 6 8-6"/>',
    "more": '<path d="M4 7h16M4 12h16M4 17h16"/>',
    "refresh": '<path d="M19.5 12a7.5 7.5 0 1 1-2.4-5.5M19.5 4v4.5H15"/>',
    "search": '<circle cx="10.5" cy="10.5" r="6.5"/><path d="m15.5 15.5 5 5"/>',
    "compose": '<path d="m4 20 1-4.5L16.2 4.3a1.8 1.8 0 0 1 2.5 0l1 1a1.8 1.8 0 0 1 0 2.5L8.5 19z"/><path d="m14 6.5 3.5 3.5"/>',
    "close": '<path d="M6 6l12 12M18 6 6 18"/>',
    "chevron": '<path d="m9.5 5.5 6.5 6.5-6.5 6.5"/>',
    "list": '<path d="M9 6.5h11M9 12h11M9 17.5h11"/><path d="M4.5 6.5h.01M4.5 12h.01M4.5 17.5h.01" stroke-width="2.8"/>',
    "clip": '<path d="m19.5 11.5-7.6 7.6a4.6 4.6 0 0 1-6.5-6.5l7.9-7.9a3.1 3.1 0 0 1 4.4 4.4l-7.7 7.7a1.5 1.5 0 0 1-2.2-2.2l6.9-6.9"/>',
    "file": '<path d="M6 4.5A1.5 1.5 0 0 1 7.500 3H14l4.500 4.500V19.500A1.500 1.500 0 0 1 17 21H7.500A1.500 1.500 0 0 1 6 19.500z"/><path d="M13.500 3.500V8H18"/>',
    "image": '<rect x="3.500" y="5" width="17" height="14" rx="2.500"/><circle cx="8.800" cy="9.800" r="1.400"/><path d="m4.500 17 5-4.500 3.500 3 3-2.500 4 3.500"/>',
    "download": '<path d="M12 4v11M7 10.500l5 5 5-5M5 20h14"/>',
    "reply": '<path d="M10 6 4 12l6 6"/><path d="M4.500 12H14a6 6 0 0 1 6 6"/>',
    "book": '<path d="M12 6.500C10.500 5.300 8 5 4 5v13c4 0 6.500.300 8 1.500 1.500-1.200 4-1.500 8-1.500V5c-4 0-6.500.300-8 1.500zM12 6.500V19"/>',
    "task": '<rect x="5" y="4.500" width="14" height="16" rx="2.500"/><path d="M9.500 4.500V3h5v1.500M8.800 13l2.300 2.300 4.300-4.600"/>',
    "flag": '<path d="M6 21V4M6 5h12.500l-3 3.800 3 3.700H6"/>',
    "absent": '<circle cx="10" cy="8" r="3.700"/><path d="M3.500 20c.200-4 2.700-6 6.500-6s6.300 2 6.500 6M16 9.500h5"/>',
    "person": '<circle cx="12" cy="8" r="4"/><path d="M4.500 20.500c.300-4.300 3.200-6.500 7.500-6.500s7.200 2.200 7.500 6.500"/>',
    "cup": '<path d="M5 9h11.500v5.500a4.500 4.500 0 0 1-4.500 4.500H9.500A4.500 4.500 0 0 1 5 14.500zM16.500 10.500h1a2.500 2.500 0 0 1 0 5h-1.200M8.500 3.500V6M13 3.500V6"/>',
    "clock": '<circle cx="12" cy="12" r="8.200"/><path d="M12 7.500V12l3 2"/>',
    "pin": '<path d="M12 21c4.300-4.500 6.500-8 6.500-11a6.500 6.500 0 1 0-13 0c0 3 2.200 6.500 6.500 11z"/><circle cx="12" cy="10" r="2.200"/>',
    "link": '<path d="M10 14a4 4 0 0 0 5.700 0l3.100-3.100a4 4 0 0 0-5.700-5.700L12 6.300M14 10a4 4 0 0 0-5.700 0l-3.100 3.100a4 4 0 0 0 5.700 5.700l1.100-1.100"/>',
    "theme": '<path d="M20 14.300A8.300 8.300 0 0 1 9.700 4 8.300 8.300 0 1 0 20 14.300z"/>',
    "motion": '<path d="M3.500 8h8M3.500 12h5M3.500 16h8"/><circle cx="16.500" cy="12" r="4"/>',
    "relay": '<rect x="4" y="4.500" width="16" height="6.500" rx="2"/><rect x="4" y="13" width="16" height="6.500" rx="2"/><path d="M8 7.750h.01M8 16.250h.01" stroke-width="2.800"/>',
    "leave": '<path d="M13 4H7a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h6M10.500 12H20M16.500 8l4 4-4 4"/>',
    "power": '<path d="M12 3.500V12M7.300 6.700a7.500 7.500 0 1 0 9.400 0"/>',
    "check": '<path d="m5 12.500 4.500 4.500L19 7.500"/>',
    "plus": '<path d="M12 5.500v13M5.500 12h13"/>',
    "minus": '<path d="M5.500 12h13"/>',
    "up": '<path d="m4.500 16.500 5.500-5.500 3.500 3.500 6-7M14.500 7.500h5v5"/>',
    "down": '<path d="m4.500 7.500 5.500 5.500 3.500-3.500 6 7M14.500 16.500h5v-5"/>',
    "warn": '<path d="M12 4 3.500 19h17zM12 10v4"/><path d="M12 16.600h.01" stroke-width="2.600"/>',
    "send": '<path d="M4 12 20 4.500 14.500 20l-3.200-6.800zM11.300 13.200 20 4.500"/>',
}


# for Belle's toolbar, whose buttons draw a picture of 40 x 40 with some air around it
BAR = ["reply"]


def svg(body: str, colour: str, air: int) -> bytes:
    box = f"{-air} {-air} {24 + 2 * air} {24 + 2 * air}"
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{box}" fill="none" stroke="{colour}" stroke-width="2" '
            f'stroke-linecap="round" stroke-linejoin="round">{body}</svg>').encode()


def draw(body: str, colour: str, size: int = 24, air: int = 0):
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QImage, QPainter
    from PySide6.QtSvg import QSvgRenderer
    image = QImage(size, size, QImage.Format_ARGB32)
    image.fill(Qt.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.Antialiasing)
    renderer = QSvgRenderer(svg(body, colour, air))
    if not renderer.isValid():
        sys.exit("an icon isn't valid SVG")
    renderer.render(painter)
    painter.end()
    return image


def main() -> None:
    from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter
    from PySide6.QtSvg import QSvgRenderer
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--sheet", help="also write one picture with all of them")
    args = ap.parse_args()
    app = QGuiApplication(sys.argv[:1])
    OUT.mkdir(parents=True, exist_ok=True)
    for old in OUT.glob("*.png"):
        old.unlink()
    for name, body in ICONS.items():
        for tint, colour in TINTS.items():
            draw(body, colour).save(str(OUT / f"{name}-{tint}.png"))
    for name in BAR:
        for tint in "wk":
            draw(ICONS[name], TINTS[tint], 40, 5).save(str(OUT / f"bar-{name}-{tint}.png"))
    renderer = QSvgRenderer(str(OUT.parent.parent / "icons/symmagister.svg"))
    logo = QImage(64, 64, QImage.Format_ARGB32)
    logo.fill(QColor(0, 0, 0, 0))
    painter = QPainter(logo)
    painter.setRenderHint(QPainter.Antialiasing)
    renderer.render(painter)
    painter.end()
    logo.save(str(OUT / "logo.png"))
    if args.sheet:
        sheet = QImage(9 * 72, (len(ICONS) + 8) // 9 * 72, QImage.Format_RGB32)
        sheet.fill(QColor("#101216"))
        painter = QPainter(sheet)
        for n, body in enumerate(ICONS.values()):
            painter.drawImage(n % 9 * 72 + 12, n // 9 * 72 + 12, draw(body, TINTS["w"], 48))
        painter.end()
        sheet.save(args.sheet)
    print(f"{len(ICONS)} icons, {sum(f.stat().st_size for f in OUT.glob('*.png')) // 1024} KB")
    del app


if __name__ == "__main__":
    main()
