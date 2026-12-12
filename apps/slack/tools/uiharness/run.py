"""Desktop harness for the Symbslack UI.

Runs the phone's real QML (phone/qml) on Qt 6 / PySide6 with stand-ins for the Symbian
components (tools/uiharness/mock) and for the C++ `native` object, against the real relay
(`slackrelay --demo`, seeded, no random chatter). Scripted scenarios take screenshots into
dist/ui/ and every QML warning/error is collected; the run fails on any QML error.

It is not the phone: fonts, the Belle theme and Qt 4.7 quirks differ. It catches binding and
JS errors and layout mistakes early, and shows what every screen looks like.

  uv pip install --python relay/.venv/bin/python -e 'relay[test]' PySide6-Essentials
  relay/.venv/bin/python tools/uiharness/run.py [--scenario setup|main|chat|login|direct|all] [--out DIR]

The `direct` scenario runs the app in direct mode (js/direct.js in the app, no relay) against a
fake slack.com (fake_slack_server.py, the relay tests' fake). Every scenario's slack.com URLs
point at that local fake, so the harness never talks to Slack.
"""

from __future__ import annotations

import argparse
import base64
import binascii
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request
from pathlib import Path

METHODS_JS = "methods.join(',')"
PAIR_YES = "pairAnswer(true)"
PAIR_TOKEN = "method = 'token'; startPair()"
POP_PAGE = "app.pageStack.pop()"  # QML: back one page
ROOT = Path(__file__).resolve().parents[2]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

from PySide6.QtCore import Property, QEventLoop, QObject, QPointF, QEvent, QTimer, Qt, QUrl, Signal, Slot  # noqa: E402
from PySide6.QtGui import QColor, QGuiApplication, QImage, QMouseEvent, QFontDatabase, QPainter  # noqa: E402
from PySide6.QtQml import QQmlComponent, QQmlEngine, QQmlExpression  # noqa: E402
from PySide6.QtQuick import QQuickImageProvider, QQuickView  # noqa: E402

KEY = "harness-key-0123456789abcdef"


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


# ----------------------------------------------------------------------------- QML preprocessing

ENUMS = {
    "PageStatus.Inactive": "0", "PageStatus.Activating": "1", "PageStatus.Active": "2", "PageStatus.Deactivating": "3",
    "PageOrientation.Automatic": "0", "PageOrientation.LockPortrait": "1", "PageOrientation.LockLandscape": "2",
    "DialogStatus.Closed": "0", "DialogStatus.Opening": "1", "DialogStatus.Open": "2", "DialogStatus.Closing": "3",
}


def prepare_qml(dst: Path, slack: str) -> Path:
    shutil.copytree(ROOT / "phone" / "qml", dst / "qml")
    for f in (dst / "qml").rglob("*"):
        if f.suffix not in (".qml", ".js"):
            continue
        t = f.read_text()
        t = t.replace("import QtQuick 1.1", "import QtQuick 2.15")
        for k, v in ENUMS.items():
            t = t.replace(k, v)
        # Qt 6 dropped Qt.application.active; the harness app is always in front.
        t = t.replace("Qt.application.active", "(Qt.application.state === Qt.ApplicationActive)")
        # Qt 6 dropped TextInput's open/closeSoftwareInputPanel(); Qt.inputMethod does the same.
        t = re.sub(r"\b(?:\w+\.)+openSoftwareInputPanel\(\)", "Qt.inputMethod.show()", t)
        t = re.sub(r"\b(?:\w+\.)+closeSoftwareInputPanel\(\)", "Qt.inputMethod.hide()", t)
        # slack.com is the local fake (direct mode's API base and the Setup page's probe).
        t = t.replace('"https://slack.com/api/api.test"', json.dumps(slack + "/api/api.test"))
        if f.name == "DirectBackend.qml":
            t = t.replace("highlightWords: []", "highlightWords: [], apiBase: " + json.dumps(slack + "/api/"))
        if "openDatabaseSync(" in t and f.suffix == ".qml":
            t = t.replace("import QtQuick 2.15", "import QtQuick 2.15\nimport QtQuick.LocalStorage 2.15 as Sql", 1)
            t = t.replace("openDatabaseSync(", "Sql.LocalStorage.openDatabaseSync(")
        f.write_text(t)
    return dst / "qml" / "main.qml"


# Stand-ins for the pairing page's address (native/pair.cpp serves plain HTTP on the phone's LAN
# address by design). Test data only: nothing connects to these.
PAIR_URL = "http://192.168.1.20:50123"  # NOSONAR


# ----------------------------------------------------------------------------- C++ shell stand-ins

class Native(QObject):
    """phone/native/native.h as far as relay mode uses it."""
    httpDone = Signal(str, int, str, arguments=["id", "status", "body"])
    uploadProgress = Signal(str, "qint64", "qint64", arguments=["id", "sent", "total"])
    galleryReady = Signal("QVariantList", arguments=["paths"])
    pairReceived = Signal(str, str, str, arguments=["kind", "a", "b"])
    pairEnded = Signal(str, arguments=["reason"])
    pairSsoRequested = Signal()

    def __init__(self, log, base):
        super().__init__()
        self.log, self.base = log, base

    @Slot(str)
    def setRelayUrl(self, url):
        pass  # the harness has a fixed relay; the phone's Setup page is what calls this

    @Slot(str, "QVariantMap", "QVariantMap", str, str, result=str)
    def uploadPhoto(self, url, headers, fields, name, path):
        self.log.append(f"UPLOAD {fields}")
        return ""

    @Slot(str)
    def httpAbort(self, i):
        pass

    @Slot(int)
    def galleryScan(self, n):
        QTimer.singleShot(200, lambda: self.galleryReady.emit([]))

    @Slot(str, str)
    def notify(self, title, text):
        self.log.append(f"NOTIFY {title}: {text}")

    @Slot()
    def minimize(self):
        self.log.append("MINIMIZE")

    # ---- direct mode: the session the network manager would add to slack.com requests
    @Slot(str, str)
    def setSlackSession(self, token, d):
        self.log.append(f"SLACK-SESSION {'set' if token else 'cleared'}")
        if "xoxc-" in token and "xoxc-FAKE" not in token:
            self.log.append("HARNESS-ERROR a real-looking token reached the harness")

    @Slot(result=str)
    def signInCookie(self):
        return ""

    @Slot()
    def clearSignInCookie(self):
        pass  # no cookie jar in the harness

    @Slot(int, result=str)
    def randomHex(self, n):
        return os.urandom(max(0, min(64, n))).hex()

    # ---- direct mode pairing (native/pair.cpp): the page is served on the phone's Wi-Fi address
    @Slot(str, bool, result=str)
    def pairStart(self, team, sso):
        self.log.append(f"PAIR start {team!r} sso={'yes' if sso else 'no'}")
        return PAIR_URL

    @Slot()
    def pairStop(self):
        self.log.append("PAIR stop")

    @Slot(str)
    def pairSsoUrl(self, url):
        self.log.append(f"PAIR sso-url {url!r}")

    @Slot(bool)
    def pairSetBusy(self, busy):
        pass  # the real page refuses submissions while the sign-in page is mid-request

    @Slot(result=bool)
    def sslSupported(self): return True  # the desktop Qt has TLS

    @Slot(str, result=bool)
    def openUrl(self, url):
        """Same allowlist as Native::openUrl; never actually opens anything here."""
        ok = url.split(":", 1)[0].lower() in ("http", "https", "mailto", "tel")
        self.log.append(f"OPEN {url} {'ok' if ok else 'refused'}")
        return ok


class SlackImages(QQuickImageProvider):
    """image://symbslack/... (native/imageprovider.cpp) drawn as plain tiles: no fetching."""

    def __init__(self):
        super().__init__(QQuickImageProvider.ImageType.Image)

    def requestImage(self, ident, size, requested):
        parts = ident.split("/")
        px = max(16, min(360, int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else 32))
        img = QImage(px, px, QImage.Format.Format_ARGB32_Premultiplied)
        img.fill(QColor(0, 0, 0, 0) if parts[0] == "e" else QColor("#000000"))
        p = QPainter(img)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QColor(0, 0, 0, 0))
        if parts[0] == "l" and len(parts) > 2:
            # imageprovider.cpp letterAvatar: the colour disc and the name's first letter
            p.setBrush(QColor("#" + parts[2]))
            p.drawEllipse(0, 0, px, px)
            name = ""
            if len(parts) > 3:
                try:
                    raw = parts[3] + "=" * (-len(parts[3]) % 4)
                    name = base64.urlsafe_b64decode(raw).decode("utf-8", "replace").strip()
                except (ValueError, binascii.Error):
                    name = ""
            f = p.font()
            f.setPixelSize(max(8, px // 2))
            f.setBold(True)
            p.setFont(f)
            p.setPen(QColor("white"))
            p.drawText(img.rect(), Qt.AlignmentFlag.AlignCenter, (name[:1] or "?").upper())
        elif parts[0] == "e":
            p.setBrush(QColor("#232529"))
            p.drawRoundedRect(0, 0, px, px, px / 4, px / 4)
        else:
            # A real photo on the phone: here a grey disc with a head-and-shoulders mark.
            p.setBrush(QColor("#4A4D52"))
            p.drawEllipse(0, 0, px, px)
            p.setBrush(QColor("#9A9C9E"))
            p.drawEllipse(int(px * 0.34), int(px * 0.18), int(px * 0.32), int(px * 0.32))
            p.drawEllipse(int(px * 0.18), int(px * 0.56), int(px * 0.64), int(px * 0.6))
        p.end()
        return img


# ----------------------------------------------------------------------------- scenarios

class Harness:
    def __init__(self, out: Path, scenario: str, port: int, slack: str, size: tuple[int, int] = (360, 640),
                 theme: str = ""):
        self.out, self.scenario, self.port, self.slack, self.size = out, scenario, port, slack, size
        self.theme = theme
        self.base = f"http://127.0.0.1:{port}"
        self.log: list[str] = []
        self.shots: list[str] = []
        self.steps: list[tuple[int, callable]] = []
        self.tmp = Path(tempfile.mkdtemp(prefix="symbslack-ui-"))
        self.app = QGuiApplication.instance() or QGuiApplication(sys.argv)
        self.qtlog = self.tmp / "qt.log"
        os.environ["QT_MESSAGE_PATTERN"] = ("%{if-warning}WARN%{endif}%{if-critical}ERROR%{endif}"
                                            "%{if-fatal}FATAL%{endif}%{if-info}INFO%{endif}%{if-debug}INFO%{endif} %{message}")
        self._saved_err = os.dup(2)
        if not os.environ.get("HARNESS_LIVE"):
            os.dup2(os.open(self.qtlog, os.O_WRONLY | os.O_CREAT | os.O_TRUNC), 2)
        main = prepare_qml(self.tmp / "app", slack)
        self.view = QQuickView()
        eng = self.view.engine()
        eng.addImportPath(str(Path(__file__).parent / "mock"))
        eng.setOfflineStoragePath(str(self.tmp / "storage"))
        eng.addImageProvider("symbslack", SlackImages())
        if scenario == "direct":
            sys.path.insert(0, str(ROOT / "relay" / "tests"))
            from fake_slack import FAKE_D, FAKE_TOKEN
            self.seed_settings(eng, {"mode": "direct"})
            self.seed_settings(eng, {"session": json.dumps({"token": FAKE_TOKEN, "d": FAKE_D, "team_id": "T0TEAM",
                                                            "user_id": "U0ME", "domain": "acme"})},
                               table="direct_kv", slot="_seed2")
        elif scenario not in ("setup", "keyless"):
            self.seed_settings(eng, {"relayUrl": self.base, "relayKey": KEY, "mode": "relay"})
        if self.theme:   # You tab > Theme, read at start-up (main.qml applyTheme)
            self.seed_settings(eng, {"theme": self.theme}, slot="_theme")
        self.native = Native(self.log, self.base)
        ctx = eng.rootContext()
        ctx.setContextProperty("nativeApi", self.native)
        ctx.setContextProperty("platformStyle", {
            "fontFamilyRegular": "Helvetica Neue", "fontSizeLarge": 22, "fontSizeMedium": 20, "fontSizeSmall": 18,
            "paddingSmall": 4, "paddingMedium": 8, "paddingLarge": 12, "borderSizeMedium": 20, "graphicSizeSmall": 32,
            "colorNormalLight": "#FFFFFF", "colorNormalMid": "#A6A6A6", "colorNormalDark": "#4D4D4D",
            "colorNormalLink": "#5EA6FF", "colorPressed": "#FFFFFF", "colorBackground": "#000000",
        })
        self.view.setResizeMode(QQuickView.SizeRootObjectToView)
        self.view.resize(*self.size)
        self.view.setSource(QUrl.fromLocalFile(str(main)))
        self.view.show()

    def seed_settings(self, eng, kv, table="kv", slot="_seed"):
        """Write the app's settings table the way Client.qml (or DirectBackend.qml, table
        direct_kv) does, so it starts configured."""
        rows = ";".join(f"tx.executeSql('INSERT OR REPLACE INTO {table} VALUES(?, ?)', [{json.dumps(k)}, {json.dumps(v)}])"
                        for k, v in kv.items())
        src = ("import QtQuick 2.15\nimport QtQuick.LocalStorage 2.15\nQtObject { Component.onCompleted: {"
               " var db = LocalStorage.openDatabaseSync('symbslack', '1.0', 'Symbslack settings', 100000);"
               f" db.transaction(function (tx) {{ tx.executeSql('CREATE TABLE IF NOT EXISTS {table}(k TEXT UNIQUE, v TEXT)');"
               f" {rows}; }}); }} }}")
        c = QQmlComponent(eng)
        c.setData(src.encode(), QUrl("seed.qml"))
        obj = c.create()
        if obj is None:
            self.log.append("HARNESS-ERROR seed: " + c.errorString())
        setattr(self, slot, obj)

    # helpers: everything is driven through JS evaluated in the app's own QML scopes
    def root(self):
        return self.view.rootObject()

    def js(self, expr, obj=None):
        obj = obj or self.root()
        if obj is None:  # main.qml failed to load: the log says why
            self.log.append(f"HARNESS-ERROR no root object for {expr!r}")
            return None
        e = QQmlExpression(QQmlEngine.contextForObject(obj), obj, expr)
        v = e.evaluate()
        if isinstance(v, tuple):
            v = v[0]
        if e.hasError():
            self.log.append(f"HARNESS-ERROR js {expr!r}: {e.error().toString()}")
        if hasattr(v, "toVariant"):
            v = v.toVariant()
        return v

    def pjs(self, expr):
        """Evaluate in the current page's scope (its ids and functions)."""
        self._n = getattr(self, "_n", 0) + 1
        name = f"harness-page-{self._n}"
        orig = self.js("app.pageStack.currentPage.objectName")  # the app reads it ("chat", "home")
        self.js(f"app.pageStack.currentPage.objectName = '{name}'")
        p = self.root().findChild(QObject, name)
        self.js(f"app.pageStack.currentPage.objectName = {json.dumps(orig or '')}")
        if p is None:
            self.log.append(f"HARNESS-ERROR no current page for {expr!r}")
            return None
        return self.js(expr, p)

    def current_page_name(self):
        return self.js("app.pageStack.currentPage ? app.pageStack.currentPage.objectName : ''") or ""

    def open_tab(self, name, wait_ms=6000):
        """Switch Home's tab. Home must be the current page: on a slow runner the app can still be
        settling (boot, resuming a conversation) when the step's timer fires, and openTab is a
        function of HomePage only. Wait briefly for it; say which page is there if it never shows."""
        waited = 0
        while self.current_page_name() != "home" and waited < wait_ms:
            loop = QEventLoop()
            QTimer.singleShot(100, loop.quit)
            loop.exec()
            waited += 100
        if waited:
            where = self.current_page_name() or "none"
            if where == "home":
                self.log.append(f"   NOTE open_tab({name!r}): Home became current after {waited} ms")
            else:
                self.log.append(f"HARNESS-ERROR open_tab({name!r}): Home is not current after {waited} ms; "
                                f"current page is {where!r}")
                return None
        return self.pjs(f"openTab({name!r})")

    def shot(self, name):
        img = self.view.grabWindow()
        p = self.out / f"{self.scenario}-{name}.png"
        img.save(str(p))
        self.shots.append(str(p))

    def mouse(self, kind, x, y):
        types = {"press": QEvent.Type.MouseButtonPress, "move": QEvent.Type.MouseMove, "release": QEvent.Type.MouseButtonRelease}
        held = Qt.MouseButton.NoButton if kind == "release" else Qt.MouseButton.LeftButton
        button = Qt.MouseButton.NoButton if kind == "move" else Qt.MouseButton.LeftButton
        pos = QPointF(x, y)
        QGuiApplication.sendEvent(self.view, QMouseEvent(types[kind], pos, pos, self.view.mapToGlobal(pos),
                                                         button, held, Qt.KeyboardModifier.NoModifier))

    def tap(self, x, y):
        self.mouse("press", x, y)
        QTimer.singleShot(60, lambda: self.mouse("release", x, y))

    def check(self, ok, why):
        if not ok:
            self.log.append(f"HARNESS-ERROR check failed: {why}")

    def check_eventually(self, okfn, why, timeout_ms=2000):
        """Poll okfn until it passes or the timeout: QML bindings settle asynchronously,
        and a loaded machine can be slower than the step's fixed delay."""
        deadline = time.monotonic() + timeout_ms / 1000

        def attempt():
            try:
                ok = bool(okfn())
            except Exception:
                ok = False
            if ok:
                return
            if time.monotonic() >= deadline:
                self.check(False, why)
                return
            QTimer.singleShot(50, attempt)

        attempt()

    def paste_session(self):
        """What the person at the computer does with the one-time page."""
        sys.path.insert(0, str(ROOT / "relay" / "tests"))
        from fake_slack import FAKE_D, FAKE_TOKEN
        url = self.pjs("handoffUrl")
        self.check(str(url).startswith(self.base + "/auth/"), "one-time page address: %s" % url)
        form = urllib.parse.urlencode({"kind": "token", "token": FAKE_TOKEN, "d": FAKE_D}).encode()
        page = urllib.request.urlopen(str(url), data=form, timeout=10).read().decode()
        found = re.search(r'class="num">(\d{6})<', page)
        self.check(bool(found), "the computer page shows a code")
        self.number = found.group(1) if found else ""

    def at(self, ms, fn):
        self.steps.append((ms, fn))

    def _scenario_setup(self, step):
        step(1200, lambda: self.shot("01-setup"))
        # This relay is locked with RELAY_KEY: the key field appears once the relay asks.
        step(0, lambda: self.check(not self.pjs("keyField.visible"), "no key field until a relay asks"))
        step(100, lambda: self.pjs(f"pick('relay'); urlField.text = '{self.base}'; test()"))
        step(1200, lambda: self.check(self.pjs("needKey && keyField.visible"), "key field shown when asked"))
        step(0, lambda: self.shot("01b-setup-needs-key"))
        step(100, lambda: self.pjs(f"keyField.text = '{KEY}'; test()"))
        step(1500, lambda: self.shot("02-setup-connected"))

    def _scenario_keyless(self, step):
        # No RELAY_KEY: only the address is typed, then sign-in finishes on "a computer".
        step(1200, lambda: self.pjs(f"pick('relay'); urlField.text = '{self.base}'"))
        step(300, lambda: self.shot("00-setup"))
        step(100, lambda: self.pjs("test()"))
        step(2500, lambda: self.check(
            self.js("client.relayKey.length >= 40 && client.mediaKey !== '' && !client.signedIn"),
            "the relay gave this phone its secret"))
        step(0, lambda: self.shot("01-signin"))
        # Simulate a phone holding a pending secret that the relay no longer knows.
        step(0, lambda: self.js(
            "client.saveRelay(client.relayUrl, '%s', client.mediaKey); "
            "client.bootstrapped = false; client.start()" % ("z" * 43)))
        step(2500, lambda: self.check(self.js(
            "client.relayKey.length >= 40 && client.relayKey !== '%s' && "
            "client.mediaKey !== '' && client.bootstrapped && !client.signedIn" % ("z" * 43)),
            "an unknown phone secret is renewed and returns to sign-in"))
        step(100, lambda: self.pjs("run('team', {domain: 'acme'})"))
        step(1500, lambda: self.pjs("run('handoff', {})"))
        step(1200, lambda: self.check(self.pjs("view") == "handoff", "one-time code shown"))
        step(0, lambda: self.shot("02-handoff"))
        step(100, self.paste_session)
        step(5000, lambda: self.check(self.pjs("view") == "confirm", "phone asks for the computer's code"))
        step(0, lambda: self.shot("02b-confirm"))
        step(100, lambda: self.pjs("run('confirm', {code: '%s'})" % self.number))
        step(5000, lambda: self.check(self.js("client.signedIn && client.bootstrapped"), "signed in"))
        step(0, lambda: self.shot("03-home"))

    def _scenario_main(self, step):
        step(2200, lambda: self.shot("01-home"))
        step(100, lambda: self.open_tab('dms'))
        step(700, lambda: self.shot("02-dms"))
        step(100, lambda: self.pjs("dmList.unreadOnly = true"))
        step(400, lambda: self.shot("02b-dms-unread"))
        step(100, lambda: self.pjs("dmList.unreadOnly = false"))
        step(100, lambda: self.pjs("openRowMenu('C0MPDM')"))
        step(500, lambda: self.shot("02c-dm-row-menu"))
        step(100, lambda: self.pjs("rowMenu.close()"))
        step(100, lambda: self.open_tab('activity'))
        step(1300, lambda: self.shot("03-activity"))
        step(100, lambda: self.open_tab('you'))
        step(700, lambda: self.shot("04-you"))
        step(100, lambda: self.pjs("youTab.contentY = youTab.contentY + 520"))
        step(500, lambda: self.shot("04a-you-appearance"))   # Theme chips, Emoji in messages
        step(100, lambda: self.pjs("youTab.contentY = 0"))
        step(100, lambda: self.open_tab('home'))
        step(200, lambda: self.pjs("homePull.busy = true"))
        step(900, lambda: self.shot("04b-home-refreshing"))
        step(100, lambda: self.pjs("homePull.busy = false"))
        step(300, lambda: self.pjs("menu.open()"))
        step(500, lambda: self.shot("05-home-menu"))
        step(100, lambda: self.pjs("menu.close()"))
        step(200, lambda: self.js("app.openThreads()"))
        step(1300, lambda: self.shot("06-threads"))
        step(100, lambda: self.js(POP_PAGE))
        step(200, lambda: self.js("app.openSearch()"))
        step(500, lambda: self.pjs("field.text = 'nokia'; submit()"))
        step(1300, lambda: self.shot("07-search"))
        step(100, lambda: self.js(POP_PAGE))
        # Connection states, set by hand: the live long-poll puts them back at once.
        # The pill's mode is pinned (the long-poll would reset connState before the shot).
        step(300, lambda: self.pjs("client.everOnline = true; pill.mode = 'connecting'"))
        step(1500, lambda: self.shot("08-reconnecting"))   # the pill fades in (late when the desktop is busy)
        step(0, lambda: self.check(self.pjs("pill.visible"), "reconnecting pill shown"))
        step(100, lambda: self.js("client.bootstrapped = false; client.connState = 'offline'"))
        step(300, lambda: self.shot("09-relay-unreachable"))
        step(100, lambda: self.check(self.pjs("failed"), "unreachable relay screen shown"))
        # Last, as the rebuild is slow: You > Theme rebuilds every page in the other look
        # (theme.js values are read once, so a page left standing would keep the old colours).
        flip = "dark" if self.theme == "light" else "light"
        want = "#000000" if flip == "dark" else "#ffffff"
        step(100, lambda: self.js(f"client.bootstrapped = true; client.connState = 'online'; app.setTheme('{flip}')"))
        step(1500, lambda: self.shot("10-you-" + flip))
        step(0, lambda: self.check(self.pjs("tab") == "you" and str(self.pjs("String(pageBg.color)")).lower() == want,
                                   f"after setTheme('{flip}') the rebuilt home page is on You with a {want} background"))
        step(0, lambda: self.check(bool(self.js("app.platformInverted")) == (flip == "light"),
                                   "setTheme sets platformInverted for the Belle components"))

    def _scenario_login(self, step):
        # The demo relay has no sign-in (GET /login is 404), so the steps are rendered from
        # the relay's login states directly; error is cleared after each poll lands.
        team = "{step: 'team', team: 'Nokia Nostalgia', domain: 'nokia-nostalgia', sso: true, email: ''}"
        step(1500, lambda: self.js("client.signedIn = false; app.openLogin()"))
        step(900, lambda: self.pjs("error = ''"))
        step(300, lambda: self.shot("01-workspace"))
        step(100, lambda: self.pjs(f"st = {team}; error = ''"))
        step(400, lambda: self.shot("02-email"))
        step(100, lambda: self.pjs("method = 'sso'"))
        step(400, lambda: self.shot("03-sso"))
        step(0, lambda: self.check_eventually(lambda: self.pjs(METHODS_JS) == "email,sso,token",
                                             "optional SSO keeps all three sign-in methods"))
        step(100, lambda: self.pjs("st = {step: 'team', team: 'No SSO', sso: false}"))
        step(100, lambda: self.check_eventually(
            lambda: self.pjs(METHODS_JS) == "email,token" and self.pjs("method") == "email",
            "a workspace without SSO removes that tab and falls back to email"))
        step(100, lambda: self.pjs(f"st = {team}"))
        step(100, lambda: self.pjs("method = 'token'"))
        step(400, lambda: self.shot("04-token"))
        step(100, lambda: self.pjs("st = {step: 'email_sent', team: 'Nokia Nostalgia', domain: 'nokia-nostalgia',"
                                   " email: 'you@example.com'}"))
        step(400, lambda: self.shot("05-code"))
        step(100, lambda: self.pjs("st = {step: 'team', team: 'Nokia Nostalgia', domain: 'nokia-nostalgia',"
                                   " handoff: 'K7Q2XD'}; error = ''"))
        step(400, lambda: self.shot("06-handoff"))
        # Direct mode signs in on the phone: SSO in the phone's browser, a pasted token.
        dteam = "{step: 'team', team: 'Nokia Nostalgia', domain: 'nokia-nostalgia', sso: true, email: '', direct: true}"
        step(100, lambda: self.pjs(f"st = {dteam}; method = 'sso'; error = ''"))
        step(400, lambda: self.shot("07-direct-sso"))
        step(100, lambda: self.pjs("st = {step: 'sso', team: 'Nokia Nostalgia', domain: 'nokia-nostalgia', direct: true,"
                                   " sso_url: 'https://nokia-nostalgia.slack.com/sso/saml/start'}; error = ''"))
        step(400, lambda: self.shot("08-direct-sso-paste"))
        step(100, lambda: self.pjs(f"st = {dteam}; method = 'token'; error = ''"))
        step(400, lambda: self.shot("09-direct-token"))
        # A workspace that requires SSO has no email sign-in: no Email tab, opens on SSO.
        step(100, lambda: self.pjs("st = {}; method = 'email'; error = ''"))
        step(100, lambda: self.pjs("st = {step: 'team', team: 'Nokia Nostalgia', domain: 'nokia-nostalgia', sso: true,"
                                   " sso_required: true, email: '', direct: true}"))
        step(400, lambda: self.shot("10-sso-required"))
        step(0, lambda: self.check(self.pjs(METHODS_JS) == "sso,token" and self.pjs("method") == "sso",
                                   "SSO-required workspace: tabs are sso,token and it opens on sso (got %s / %s)"
                                   % (self.pjs(METHODS_JS), self.pjs("method"))))
        step(0, lambda: self.check(not self.pjs("emailField.visible"), "SSO-required workspace: no email field"))
        # Direct mode: the phone serves a page and waits for a computer.
        step(100, lambda: self.pjs(PAIR_TOKEN))
        step(400, lambda: self.shot("11-pair"))
        step(0, lambda: self.check(self.pjs("view") == "pair" and any(ln.startswith("PAIR start") for ln in self.log),
                                   "pair view shows after startPair()"))
        # Each click on the served page's sign-in link must fetch a new address (a SAML request
        # works once). A stand-in client hands out numbered ones.
        step(100, lambda: self.pjs("client = {real: client, was: st, n: 0, direct: true,"
                                   " loginStep: function (path, body, done) { this.n += 1;"
                                   " if (this.n === 4) { done(502, {detail: 'No SSO link'}); return; }"
                                   " done(200, {login: {step: 'sso', team: 'T', direct: true,"
                                   " sso_url: 'https://sso.example/' + this.n}}); }}"))
        step(100, lambda: self.native.pairSsoRequested.emit())
        step(100, lambda: self.native.pairSsoRequested.emit())
        step(300, lambda: self.check(
            [ln for ln in self.log if ln.startswith("PAIR sso-url")]
            == ["PAIR sso-url 'https://sso.example/1'", "PAIR sso-url 'https://sso.example/2'"],
            "each sign-in click gets a fresh SSO address"))
        step(100, lambda: self.pjs("stopPair(); openSso()"))
        step(100, lambda: self.pjs("openSso()"))
        step(100, lambda: self.check(
            [ln for ln in self.log if ln.startswith("OPEN https://sso.example/")] == ["OPEN https://sso.example/3 ok"]
            and self.pjs("!busy && error === 'No SSO link'"),
            "opening from the phone fetches a fresh link and never reopens it after a failed refresh"))
        step(100, lambda: self.pjs("error = ''; startPair()"))
        # An address that arrives after its page was closed and another opened is dropped.
        step(100, lambda: self.pjs("client = {real: client.real, was: client.was, direct: true,"
                                   " loginStep: function (path, body, done) { this.late = done; }}"))
        step(100, lambda: self.native.pairSsoRequested.emit())
        step(100, lambda: self.pjs("stopPair(); startPair()"))
        step(100, lambda: self.pjs("client.late(200, {login: {step: 'sso', team: 'T', direct: true,"
                                   " sso_url: 'https://sso.example/late'}})"))
        step(300, lambda: self.check(not any("late" in ln for ln in self.log),
                                     "a late SSO address from a closed page is dropped"))
        step(100, lambda: self.pjs("stopPair()"))
        step(100, lambda: self.pjs("st = client.was; client = client.real"))
        step(300, lambda: self.check(self.pjs("view") == "method" and "PAIR stop" in self.log,
                                     "stopPair() closes the page and goes back to the tabs"))
        step(100, lambda: self.pjs(PAIR_TOKEN))
        step(100, lambda: self.native.pairEnded.emit("expired"))
        step(300, lambda: self.check(self.pjs("view") == "method" and "timed out" in str(self.pjs("error")),
                                     "the page closing on its own returns to the tabs with a message"))
        # What the computer sends lands in the right login step fields.
        step(0, lambda: self.check(self.pjs("JSON.stringify(pairStep('token', 'T1', 'D2'))")
                                   == '{"path":"token","body":{"token":"T1","d":"D2"}}',
                                   "a pasted token and d cookie map to the token step's fields"))
        step(0, lambda: self.check(self.pjs("JSON.stringify(pairStep('sso', 'ul-slack://x', ''))")
                                   == '{"path":"sso_finish","body":{"redirect":"ul-slack://x"}}',
                                   "a pasted SSO address maps to the sso_finish step's redirect"))
        # Direct mode: what the computer sends is run as that login step. A stand-in client
        # records it; nothing is sent anywhere.
        step(100, lambda: self.pjs(PAIR_TOKEN))
        step(100, lambda: self.pjs("(function () { var sent = []; client = {direct: true, real: client, sent: sent,"
                                   " loginStep: function (path, body, done) {"
                                   " sent.push([path, body]); done(200, {login: st}); }}; })()"))
        step(100, lambda: self.native.pairReceived.emit("token", "xoxc-FAKE-token", "xoxd-FAKE-cookie"))
        step(100, lambda: self.native.pairReceived.emit("sso", "ul-slack://FAKE-redirect", ""))
        # Nothing is used until the owner confirms on the phone.
        step(200, lambda: self.check(self.pjs("pairAsking") and self.pjs("client.sent.length") == 0,
                                     "a received sign-in waits for a yes on the phone"))
        step(100, lambda: self.shot("12-pair-confirm"))
        step(100, lambda: self.pjs("pairAnswer(false)"))
        step(100, lambda: self.check(not self.pjs("pairAsking") and self.pjs("client.sent.length") == 0,
                                     "saying no throws it away"))
        step(100, lambda: self.native.pairReceived.emit("token", "xoxc-FAKE-token", "xoxd-FAKE-cookie"))
        step(100, lambda: self.native.pairReceived.emit("sso", "ul-slack://FAKE-later", ""))
        step(100, lambda: self.pjs(PAIR_YES))
        step(100, lambda: self.native.pairReceived.emit("sso", "ul-slack://FAKE-redirect", ""))
        step(100, lambda: self.pjs(PAIR_YES))
        step(300, lambda: self.check(
            self.pjs("JSON.stringify(client.sent)")
            == '[["token",{"token":"xoxc-FAKE-token","d":"xoxd-FAKE-cookie"}],'
               '["sso_finish",{"redirect":"ul-slack://FAKE-redirect"}]]',
            "only the first pending submission is approved, and each kind reaches its own login step (got %s)"
            % self.pjs("JSON.stringify(client.sent)")))
        step(100, lambda: self.native.pairReceived.emit("sso", "ul-slack://FAKE-expired", ""))
        step(100, lambda: self.check(self.pjs("pairAsking && client.sent.length === 2"),
                                   "a submission is pending when the page expires"))
        step(100, lambda: self.native.pairEnded.emit("expired"))
        step(100, lambda: self.pjs(PAIR_YES))
        step(100, lambda: self.check(self.pjs("!pairing && !pairAsking && pairUrl === ''"
                                            " && pairHeld === undefined && client.sent.length === 2"),
                                   "expiry clears the pending submission and prevents approval"))
        step(100, lambda: self.pjs("client = client.real"))
        # This harness client is in relay mode: a session posted to the pairing page is dropped.
        step(100, lambda: self.pjs(PAIR_TOKEN))
        step(100, lambda: self.native.pairReceived.emit("token", "xoxc-FAKE-0000000000000000", "xoxd-FAKE-0000000000000000"))
        step(300, lambda: self.check(
            self.pjs("!busy && !pairAsking && pairHeld === undefined"),
            "relay mode: a pairing submission is discarded, neither sent nor held"))
        # Menu > Start over closes the served page too.
        step(100, lambda: self.pjs("startOver()"))
        step(300, lambda: self.check(not self.pjs("pairing") and self.pjs("view") != "pair",
                                     "Start over stops pairing"))

    def _scenario_chat(self, step):
        step(1800, lambda: self.js("app.openChat('C0GENERAL', '')"))
        step(1600, lambda: self.shot("01-general"))
        step(100, lambda: self.pjs("list.positionViewAtIndex(list.count - 14, ListView.Beginning)"))
        step(500, lambda: self.shot("02-general-threads"))
        step(100, lambda: self.pjs("jumpToEnd()"))
        step(300, lambda: self.pjs("composer.text = 'shipping the Slack port tonight :rocket:'; sendNow()"))
        step(250, lambda: self.shot("03-sending"))
        step(4500, lambda: self.shot("04-sent-and-reply"))
        # over the relay's 4000-char cap: kept in the composer, not queued
        step(100, lambda: self.pjs("composer.text = 'x'.repeat(4001); sendNow()"))
        step(250, lambda: self.check(self.pjs("composer.text.length") == 4001, "over-long text must be kept"))
        step(50, lambda: self.check(self.pjs("(function(){for(var i=0;i<client.messageModel.count;i++){var m=client.messageModel.get(i);"
                                              " if(m.sendState==='sending' && m.body.length>4000) return true} return false})()") is False,
                                   "over-long message must not be queued"))
        step(50, lambda: self.pjs("composer.text = ''"))
        # You > Emoji in messages: bundled emoji become pictures in the text (RichText rows).
        step(100, lambda: self.js("client.emojiInText = true"))
        step(600, lambda: self.shot("04b-emoji-in-text"))
        step(0, lambda: self.check(
            "<img" in str(self.js("client.inlineEmoji('hi <font color=\\\"#abadb0\\\">:rocket:</font>', 20)"))
            and self.js("client.inlineEmoji('<font color=\\\"#abadb0\\\">:partyparrot:</font>', 20)") == ""
            and "/emoji?name=partyparrot" in str(self.js(
                "client.inlineEmoji('<font color=\\\"#abadb0\\\">:partyparrot:</font>', 20, ' partyparrot ')")),
            "bundled and workspace emoji become pictures; unknown names stay text"))
        step(100, lambda: self.js("client.emojiInText = false"))
        step(100, lambda: self.pjs("openMenu(client.messageModel.count - 3)"))
        step(1200, lambda: self.shot("05-message-menu"))  # the first open builds the emoji pictures
        step(100, lambda: self.pjs("msgMenu.close(); openReactionsFor(client.messageModel.count - 3)"))
        step(800, lambda: self.check(self.pjs("picker.shown && !msgMenu.shown"), "reaction picker open, menu closed"))
        step(700, lambda: self.shot("06-reaction-picker"))
        step(100, lambda: self.pjs("picker.tab = 'food'"))
        step(900, lambda: self.shot("06a-picker-food"))
        step(100, lambda: self.pjs("picker.filter = 'th'"))
        step(500, lambda: self.check(self.pjs("picker.names.length > 0"), "emoji filter finds 'th'"))
        step(100, lambda: self.shot("06b-picker-filter"))
        step(100, lambda: self.pjs("picker.close()"))
        step(700, lambda: self.check(self.pjs("!picker.shown"), "reaction picker closed"))
        # Composer suggestions: @ people, then : emoji; picking one rewrites the word.
        step(200, lambda: self.pjs("composer.text = 'thanks @ai'; composer.cursorPosition = composer.text.length"))
        step(400, lambda: self.check(self.pjs("composerBar.suggestions.length > 0"), "@ suggestions shown"))
        step(300, lambda: self.shot("06c-mention-suggest"))
        step(100, lambda: self.pjs("composerBar.complete(0)"))
        step(200, lambda: self.check(self.pjs("composer.text.indexOf('@Aino') === 7 && composerBar.suggestions.length === 0"),
                                     "picking a person inserts '@Name '"))
        step(100, lambda: self.pjs("composer.text = composer.text + 'and #ge'; composer.cursorPosition = composer.text.length"))
        step(400, lambda: self.shot("06d-channel-suggest"))
        step(100, lambda: self.pjs("composer.text = 'ship it :ro'; composer.cursorPosition = composer.text.length"))
        step(1500, lambda: self.shot("06e-emoji-suggest"))
        step(100, lambda: self.pjs("composer.text = 'line one\\nline two\\nline three\\nline four\\nline five'"))
        step(400, lambda: self.check(self.pjs("composerBar.height < 260"), "composer stops growing at four lines"))
        step(100, lambda: self.shot("06f-multiline"))
        step(100, lambda: self.pjs("composer.text = ''"))
        step(200, lambda: self.pjs("msgMenu.index = client.messageModel.count - 3; openQuickReply()"))
        step(500, lambda: self.check(self.pjs("quick.shown && quick.rootTs !== ''"), "quick reply sheet open"))
        step(100, lambda: self.pjs("quickBar.text = 'on it'"))
        step(300, lambda: self.shot("06g-quick-reply"))
        step(100, lambda: self.pjs("sendQuickReply()"))
        step(1200, lambda: self.check(self.pjs("!quick.shown && quick.error === '' && quickBar.text === ''"), "quick reply sent and sheet closed"))
        step(0, lambda: self.check(self.js("banner.visible"), "quick reply confirmed with a banner"))
        step(100, lambda: self.js("banner.close(); app.openInfo()"))   # the banner would cover the header
        step(1500, lambda: self.shot("06h-channel-info"))
        step(0, lambda: self.check(self.pjs("list.contentY <= list.originY + 1"), "channel details open at the top"))
        step(100, lambda: self.pjs("act('mute')"))
        step(1000, lambda: self.check(self.pjs("muted"), "muted from channel details"))
        step(0, lambda: self.shot("06i-channel-muted"))
        step(100, lambda: self.pjs("act('mute')"))
        step(1000, lambda: self.check(self.pjs("!muted"), "unmuted again"))
        step(100, lambda: self.pjs("act('search')"))
        step(800, lambda: self.check(self.pjs("field.text === 'in:#general '"), "search scoped to the channel"))
        step(0, lambda: self.shot("06j-channel-search"))
        step(100, lambda: self.js(POP_PAGE))
        step(300, lambda: self.js(POP_PAGE))
        step(200, lambda: self.pjs("openThreadAt(firstThreadIndex())"))
        step(1500, lambda: self.shot("07-thread"))
        mine = "(function(){for(var i=client.threadModel.count-1;i>0;i--)if(client.threadModel.get(i).mine)return i;return -1})()"
        step(100, lambda: self.pjs("openMenu(%s)" % mine))
        step(1200, lambda: self.shot("07b-thread-menu"))
        step(100, lambda: self.check(self.pjs("msgMenu.shown && msgMenu.mine"), "thread menu opened on your reply"))
        step(100, lambda: self.pjs("msgMenu.close(); startEdit(msgMenu.mid, msgMenu.raw)"))
        step(600, lambda: self.shot("07c-thread-edit"))
        step(100, lambda: self.check(self.pjs("editMid !== '' && composer.text !== ''"), "editing a thread reply"))
        step(100, lambda: self.pjs("endEdit()"))
        step(100, lambda: self.js(POP_PAGE))
        step(300, lambda: self.js(POP_PAGE))
        step(300, lambda: self.js("app.openChat('D0AINO', '')"))
        step(1500, lambda: self.shot("08-dm"))
        step(100, lambda: self.js("app.openInfo()"))
        step(1500, lambda: self.shot("08b-dm-info"))
        step(100, lambda: self.js(POP_PAGE))
        step(100, lambda: self.js(POP_PAGE))
        step(300, lambda: self.js("app.openChat('C0SYMBDEV', '')"))
        step(1500, lambda: self.shot("09-app-message"))
        step(100, lambda: self.js(POP_PAGE))
        step(300, lambda: self.js("app.openChat('C0QUIET', '')"))
        step(1200, lambda: self.shot("10-empty"))
        step(100, lambda: self.js("app.openImage('/avatar?s=360&id=U0AINO&name=Aino%20Virtanen', 'Aino Virtanen', 360, 360)"))
        step(1200, lambda: self.shot("11-image-viewer"))
        step(100, lambda: self.pjs("zoomTo(2, 180, 300)"))
        step(400, lambda: self.shot("12-image-zoomed"))

    def _scenario_direct(self, step):
        # The app in direct mode: js/direct.js boots against the fake slack.com.
        step(3000, lambda: self.check(self.js("client.direct && client.backend !== null"), "direct backend running"))
        step(100, lambda: self.shot("01-home"))
        step(100, lambda: self.open_tab('dms'))
        step(700, lambda: self.shot("02-dms"))
        step(100, lambda: self.open_tab('home'))
        step(200, lambda: self.js("app.openChat('C0GENERAL', '')"))
        step(2000, lambda: self.shot("03-chat"))
        step(100, lambda: self.pjs("composer.text = 'sent without a relay'; sendNow()"))
        step(2500, lambda: self.shot("04-sent"))
        step(100, lambda: self.check(self.js("client.messageModel.count >= 5"),
                                     "history loaded and message sent (rows: %s)" % self.js("client.messageModel.count")))
        step(100, lambda: self.js(POP_PAGE))
        step(300, lambda: self.js("app.openSetup(false)"))
        step(1500, lambda: self.shot("05-setup-direct"))

    def run(self):
        s = self.scenario
        t = [0]

        def step(dt, fn):
            t[0] += dt
            self.at(t[0], fn)

        getattr(self, "_scenario_" + s)(step)
        end = t[0] + 400
        for ms, fn in self.steps:
            QTimer.singleShot(ms, self._safe(fn))
        QTimer.singleShot(end, self.app.quit)
        self.app.exec()
        self.view.setSource(QUrl())
        sys.stderr.flush()
        os.dup2(self._saved_err, 2)
        if self.qtlog.exists():
            self.log = [ln for ln in self.qtlog.read_text(errors="replace").splitlines() if ln.strip()] + self.log
        return self.log, self.shots

    def _safe(self, fn):
        def go():
            try:
                fn()
            except Exception as e:  # report and keep going
                self.log.append(f"HARNESS-ERROR {type(e).__name__}: {e}")
        return go


def start_relay(port: int, tmp: Path, slack: str = "") -> subprocess.Popen:
    """The demo relay behind KEY; or, given the fake Slack's address, a real one with no key."""
    env = dict(os.environ, RELAY_KEY="" if slack else KEY, SLACK_API_BASE=slack and slack + "/api/",
               SLACK_WS_URL=slack and slack.replace("http", "ws") + "/ws", SLACK_LIVE="poll",
               RELAY_USERS_DIR=str(tmp / "users"), SLACK_WORKSPACES="", RELAY_PUBLIC_URL="", RELAY_PORT=str(port), RELAY_HOST="127.0.0.1", DEMO_SEED="7",
               DEMO_AUTOPLAY="0", RELAY_MEDIA_CACHE=str(tmp / "media"), RELAY_EMOJI_DIR=str(tmp / "emoji"))
    # Real emoji in the screenshots where the desktop has a colour emoji font (else letter tiles).
    for font in (os.environ.get("HARNESS_EMOJI_FONT", ""), "/System/Library/Fonts/Apple Color Emoji.ttc",
                 "/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf"):
        if font and Path(font).is_file():
            env["RELAY_EMOJI_FONT"] = font
            break
    mode = [] if slack else ["--demo"]
    proc = subprocess.Popen([sys.executable, "-m", "slackrelay", *mode, "--env", "/dev/null"], cwd=tmp, env=env,
                            stdout=open(tmp / "relay.log", "w"), stderr=subprocess.STDOUT)
    for _ in range(100):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=1)
            return proc
        except OSError:
            time.sleep(0.1)
    proc.kill()
    sys.exit("relay did not start: " + (tmp / "relay.log").read_text())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "dist" / "ui"))
    ap.add_argument("--scenario", default="all", choices=["all", "setup", "keyless", "main", "chat", "login", "direct"])
    # The plan's second screen: 360x360 (E6-like square phones). Use another --out folder.
    ap.add_argument("--size", default="360x640", help="window size, WIDTHxHEIGHT")
    # The light theme: e.g. --theme light --out dist/ui-light
    ap.add_argument("--theme", default="", choices=["", "dark", "light", "auto"])
    a = ap.parse_args()
    size = tuple(int(v) for v in a.size.lower().split("x"))
    out = Path(a.out).resolve()
    if ROOT not in out.parents and out != ROOT:
        ap.error("--out must be inside %s" % ROOT)
    out.mkdir(parents=True, exist_ok=True)
    scenarios = ["setup", "keyless", "main", "chat", "login", "direct"] if a.scenario == "all" else [a.scenario]
    if len(scenarios) > 1:  # one Qt app per process: re-run ourselves per scenario
        bad = 0
        for s in scenarios:
            # why: dev tool; scenario is one of a fixed list, size is parsed, --out is inside the app folder
            bad |= subprocess.run([sys.executable, __file__, "--out", str(out), "--scenario", s,  # NOSONAR
                                   "--size", "%dx%d" % size, "--theme", a.theme]).returncode
        sys.exit(bad)
    tmp = Path(tempfile.mkdtemp(prefix="symbslack-relay-"))
    slack_port = free_port()
    slack = subprocess.Popen([sys.executable, str(Path(__file__).parent / "fake_slack_server.py"), str(slack_port)],
                             stdout=open(tmp / "fake_slack.log", "w"), stderr=subprocess.STDOUT)
    for _ in range(100):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{slack_port}/api/api.test", timeout=1)
            break
        except OSError:
            time.sleep(0.1)
    relay = None
    try:
        port = free_port()   # only now: the fake Slack holds its own, so they can't collide
        relay = start_relay(port, tmp, f"http://127.0.0.1:{slack_port}" if scenarios[0] == "keyless" else "")
        log, shots = Harness(out, scenarios[0], port, f"http://127.0.0.1:{slack_port}", size, a.theme).run()
    finally:
        if relay is not None:
            relay.terminate()
        slack.terminate()
    # Phone-only modules (QtMultimediaKit sound, QtMobility haptics) load through Loaders
    # that tolerate their absence; Qt 6 has neither.
    phone_only = ("SoundEffect is not a type", "QtMobility.feedback")
    log = [ln for ln in log if not any(p in ln for p in phone_only)]
    errors = [ln for ln in log if ln.startswith(("ERROR", "FATAL", "HARNESS-ERROR")) or
              re.search(r"(TypeError|ReferenceError|is not defined|Cannot assign|Unable to assign|is not a function|"
                        r"Cannot read|is not a type|Type error|Unable to determine)", ln)]
    print(f"\n== {scenarios[0]}: {len(shots)} screenshots, {len(errors)} errors")
    for ln in log:
        print("  ", ln[:400])
    sys.exit(1 if errors else 0)


if __name__ == "__main__":
    main()
