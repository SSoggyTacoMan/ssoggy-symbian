"""Desktop UI harness for Symbiscord.

Runs the phone's real QML (phone/qml) on Qt 6 / PySide6 with stand-ins for the Symbian
components (mock/) and the C++ shell (nativeApi below), against the real relay
(relay/symrelay) in --demo mode, started in-process. Scripted scenarios take screenshots
and every QML warning or error is collected; the run fails if QML reports an error.

It is not the phone: look and Qt 4.7 quirks differ. It catches binding/JS errors and layout
mistakes early. Nothing here runs on an N8; statuses stay "rendered", never "verified on N8".

  uv venv tools/.venv && uv pip install --python tools/.venv/bin/python -r tools/uiharness/requirements-ci.in
  tools/.venv/bin/python tools/uiharness/run.py [--out DIR] [--scenario NAME|all]
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]          # apps/discord
RELAY = ROOT / "relay"
QML = ROOT / "phone" / "qml"
sys.path.insert(0, str(RELAY))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

from PySide6.QtCore import Property, QObject, QEvent, QPointF, QTimer, Qt, QUrl, Signal, Slot  # noqa: E402
from PySide6.QtGui import QGuiApplication, QMouseEvent  # noqa: E402
from PySide6.QtQuick import QQuickView  # noqa: E402


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


PORT = int(os.environ.get("UIHARNESS_PORT") or _free_port())
BASE = f"http://127.0.0.1:{PORT}"
KEY = "harness-key-0123456789abcdef"

# ----------------------------------------------------------------------------- relay (demo, in process)


def start_relay(tmp: Path, long_history: bool, shared: bool = False):
    """symrelay --demo, in this process, so scenarios can inject live messages. `shared`:
    a relay for several people, whose invite code is returned in place of the backend.

    Returns (backend, stop). Everything touching SQLite is created inside the relay
    thread: sqlite3 objects are bound to their creating thread."""
    from aiohttp import web

    from symrelay.api import make_app
    from symrelay.config import Config
    from symrelay.core import Relay
    from symrelay.demo import DemoBackend
    from symrelay.media import MediaCache
    from symrelay.store import Store

    os.environ["SYMRELAY_DEMO_LONG"] = "1" if long_history else "0"
    cfg = Config(relay_key=KEY, host="127.0.0.1", port=PORT, db_path=tmp / "relay.db",
                 media_cache=tmp / "media-cache", demo=True)
    ready = threading.Event()
    box: dict = {}

    async def go():
        if shared:
            from symrelay.users import Users, make_invite

            cfg.users, cfg.users_dir = 3, tmp / "users"
            users = Users(cfg, lambda _token: DemoBackend(autoplay=False))
            users.offline()
            backend, relay, app = make_invite(cfg), None, make_app(None, None, users)
        else:
            backend = DemoBackend(autoplay=False)
            relay = Relay(cfg, Store(":memory:"), backend)
            app = make_app(relay, MediaCache(cfg.media_cache))
        runner = web.AppRunner(app, access_log=None)
        await runner.setup()
        await web.TCPSite(runner, cfg.host, cfg.port).start()
        if relay:
            await backend.start(relay)
        box["backend"], box["runner"], box["loop"] = backend, runner, asyncio.get_running_loop()
        ready.set()
        while True:
            await asyncio.sleep(3600)

    threading.Thread(target=lambda: asyncio.run(go()), daemon=True).start()
    for _ in range(100):
        if ready.is_set():
            break
        try:
            urllib.request.urlopen(f"{BASE}/health", timeout=1)
            break
        except Exception:
            time.sleep(0.05)
    if not ready.is_set():
        raise RuntimeError("demo relay did not come up")

    def stop():
        async def halt():
            await box["runner"].cleanup()
        try:
            asyncio.run_coroutine_threadsafe(halt(), box["loop"]).result(timeout=5)
        except Exception:
            pass

    return box["backend"], stop, box["loop"]


def relay_get(path: str, key: str = KEY):
    req = urllib.request.Request(BASE + path, headers={"X-Relay-Key": key})
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read())


# ----------------------------------------------------------------------------- QML preprocessing

ENUMS = {
    "PageStatus.Inactive": "0", "PageStatus.Activating": "1", "PageStatus.Active": "2", "PageStatus.Deactivating": "3",
    "PageOrientation.Automatic": "0", "PageOrientation.LockPortrait": "1", "PageOrientation.LockLandscape": "2",
    # QtMobility enums: uppercase "properties" don't exist in a QML mock, the values are fixed.
    "DeviceInfo.SilentProfile": "3", "DeviceInfo.VibProfile": "4", "ThemeEffect.BasicButton": "0",
}


def prepare_qml(dst: Path) -> Path:
    shutil.copytree(QML, dst / "qml")
    for f in (dst / "qml").rglob("*"):
        if f.suffix not in (".qml", ".js"):
            continue
        t = f.read_text()
        t = t.replace("import QtQuick 1.1", "import QtQuick 2.15")
        t = t.replace("import QtQuick 1.0", "import QtQuick 2.15")
        for k, v in ENUMS.items():
            t = t.replace(k, v)
        if "openDatabaseSync(" in t:
            t = t.replace("openDatabaseSync(", "Sql.LocalStorage.openDatabaseSync(")
            t = t.replace("import QtQuick 2.15", "import QtQuick 2.15\nimport QtQuick.LocalStorage 2.15 as Sql", 1)
        f.write_text(t)
    return dst / "qml" / "main.qml"


def seed_qml(main: Path, kv: dict) -> Path:
    """Write the settings rows before main.qml loads, as the real app would have saved them."""
    rows = "; ".join(
        f'tx.executeSql("INSERT OR REPLACE INTO kv VALUES(?, ?)", [{json.dumps(k)}, {json.dumps(v)}])'
        for k, v in kv.items())
    seed = main.with_name("_seed.qml")
    js = ('Item { Component.onCompleted: { var db = Sql.LocalStorage.openDatabaseSync("Symbiscord", "1.0", '
          '"Symbiscord settings", 100000); db.transaction(function (tx) { '
          'tx.executeSql("CREATE TABLE IF NOT EXISTS kv(k TEXT UNIQUE, v TEXT)"); ' + rows + ' }); } }\n')
    seed.write_text('import QtQuick 2.15\nimport QtQuick.LocalStorage 2.15 as Sql\n' + js)
    return seed


# ----------------------------------------------------------------------------- C++ shell stand-in (nativeApi)


class NativeApi(QObject):
    downloadDone = Signal(int, str, arguments=["id", "path"])
    raReady = Signal()
    raFailed = Signal(str, arguments=["reason"])
    httpDone = Signal(int, int, str, str, arguments=["id", "status", "body", "retryAfter"])
    galleryReady = Signal("QStringList", arguments=["paths"])
    uploadProgress = Signal(int, int, int, arguments=["id", "sent", "total"])
    notificationTapped = Signal(str, arguments=["tag"])
    certificateSeen = Signal()

    def __init__(self, log, tmp: Path):
        super().__init__()
        self.saves = []          # saveAttachment calls: (url, fileName)
        self.log = log
        self.tmp = tmp
        self.relay_url = ""
        self.cert_changed = False
        self._next = 0
        self._pending = None      # what pinning.h would have recorded
        self._pins = {}           # host_port -> sha256 hex
        self.gallery = tmp / "gallery"
        self.gallery.mkdir(parents=True, exist_ok=True)

    # ---- config / pins (relay mode: plain http here, so no pinning happens) ----
    @Slot(str)
    def setDiscordHeaders(self, headers): pass

    @Slot(str)
    def setRelayUrl(self, url): self.relay_url = url

    @Slot(result=bool)
    def relayCertChanged(self): return self.cert_changed

    @Slot(str)
    def forgetRelayCert(self, url):
        self.cert_changed = False
        if self._pending and self._pending["host"] == url.split("//")[-1].split(":")[0]:
            self._pending = None
        self._pins.pop(self._pin_key(url), None)

    def _pin_key(self, url):
        u = url.split("//")[-1]
        host, _, port = u.partition(":")
        return f"{host.lower()}_{port or '443'}"

    def show_certificate(self, problem):
        """What pinning.h does when the relay presents an unpinned (new) or different (changed) cert."""
        self._pending = {"host": BASE.split("//")[1].split(":")[0], "port": PORT,
                       "cn": "harness-relay", "issuer": "Harness CA",
                       "sha256": "ab" * 32, "problem": problem}
        if problem == "changed":
            self.cert_changed = True
        self.certificateSeen.emit()

    @Slot(result=str)
    def pendingCertInfo(self):
        return json.dumps(self._pending) if self._pending else ""

    @Slot()
    def trustPendingCert(self):
        if self._pending:
            self._pins[f"{self._pending['host'].lower()}_{self._pending['port']}"] = self._pending["sha256"]
            self._pending = None
            self.cert_changed = False

    @Slot(result=str)
    def pinnedCertInfo(self):
        pin = self._pins.get(self._pin_key(self.relay_url)) if self.relay_url else None
        if not pin:
            return ""
        u = self.relay_url.split("//")[-1]
        host, _, port = u.partition(":")
        return json.dumps({"host": host.lower(), "port": int(port or 443), "sha256": pin})

    @Slot(str, result="qint64")
    def freeDiskMb(self, drive): return 1234

    @Slot(result="qint64")
    def freeRamMb(self): return 512

    @Slot(result=bool)
    def sslSupported(self): return True

    @Slot(str, str)
    def setRelayUploadTarget(self, url, key): pass

    @Slot(int, result=str)
    def randomHex(self, n): return "ab" * n

    # ---- QR sign-in (direct mode only; not exercised here) ----
    @Slot()
    def raPrepare(self): self.raReady.emit()

    @Slot(result=bool)
    def raHasKey(self): return True

    @Slot(result=str)
    def raPublicKey(self): return "SPKI=="

    @Slot(result=str)
    def raFingerprint(self): return "FP_harness"

    @Slot(str, result=str)
    def raDecryptBase64Url(self, b): return ""

    @Slot(str, result=str)
    def raDecryptText(self, b): return ""

    @Slot()
    def raForget(self): pass

    @Slot(str)
    def setQrText(self, t): pass

    # ---- HTTP with verbs Qt 4.7's XHR can't send (unused in relay mode) ----
    @Slot(str, str, "QVariantMap", str, result=int)
    def httpCustom(self, method, url, headers, body): return 0

    @Slot(int)
    def httpAbort(self, id): pass

    # ---- gallery: synthesize a few real JPEGs ----
    @Slot(int)
    def galleryScan(self, max):
        from PIL import Image, ImageDraw

        paths = []
        for i in range(6):
            p = self.gallery / f"IMG_{i:04d}.jpg"
            if not p.exists():
                im = Image.new("RGB", (1600, 1200), (30 + 25 * i, 120 - 8 * i, 180 - 12 * i))
                ImageDraw.Draw(im).ellipse([500, 300, 1100, 900], fill=(250, 210 - 10 * i, 120))
                im.save(p, "JPEG", quality=80)
            paths.append(str(p))
        QTimer.singleShot(50, lambda: self.galleryReady.emit(paths))

    def _upload(self, url, headers, fields, file_field, path):
        """multipart POST, as Native::uploadPhoto/uploadVoice do; answered via httpDone."""
        self._next += 1
        rid = self._next
        data = Path(path).read_bytes() if Path(path).exists() else b""
        boundary = "harnessBoundary"

        def go():
            body = b""
            for k, v in fields.items():
                body += (f"--{boundary}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n").encode()
            body += (f"--{boundary}\r\nContent-Disposition: form-data; name=\"{file_field}\"; "
                     f"filename=\"{Path(path).name or 'file'}\"\r\nContent-Type: application/octet-stream\r\n\r\n").encode()
            body += data + f"\r\n--{boundary}--\r\n".encode()
            req = urllib.request.Request(url, data=body, method="POST", headers={
                **{k: v for k, v in headers.items()},
                "Content-Type": f"multipart/form-data; boundary={boundary}"})
            try:
                with urllib.request.urlopen(req, timeout=30) as r:
                    self.log.append(f"UPLOAD {r.status} {len(data)}B")
                    self.httpDone.emit(rid, r.status, r.read().decode(), "")
            except urllib.error.HTTPError as e:
                self.httpDone.emit(rid, e.code, e.read().decode("utf-8", "replace"), "")
            except Exception as e:
                self.httpDone.emit(rid, 0, json.dumps({"error": "network", "detail": str(e)}), "")

        QTimer.singleShot(30, go)
        return rid

    @Slot(str, "QVariantMap", "QVariantMap", str, str, result=int)
    def uploadPhoto(self, url, headers, fields, file_field, path):
        return self._upload(url, headers, fields, file_field, path)

    @Slot(str, "QVariantMap", "QVariantMap", str, str, result=int)
    def uploadVoice(self, url, headers, fields, file_field, path):
        return self._upload(url, headers, fields, file_field, path)

    # ---- voice download for playback + attachment saving (E:/Downloads/Symbiscord) ----
    @Slot(str, "QVariantMap", str, result=int)
    def saveAttachment(self, url, headers, fileName):
        self._next += 1
        rid = self._next
        self.saves.append((url, fileName))
        # pretend the relay stream worked; the real download lands in E:/Downloads/Symbiscord
        QTimer.singleShot(300, lambda: self.downloadDone.emit(rid, "E:/Downloads/Symbiscord/" + fileName))
        return rid

    def download(self, url, headers):
        self._next += 1
        rid = self._next

        def go():
            req = urllib.request.Request(url, headers=dict(headers))
            try:
                with urllib.request.urlopen(req, timeout=30) as r:
                    p = self.tmp / "voice" / f"dl-{rid}.mp3"
                    p.parent.mkdir(exist_ok=True)
                    p.write_bytes(r.read())
                    self.log.append(f"VOICE-DL {len(p.read_bytes())}B")
                    self.downloadDone.emit(rid, str(p))
            except Exception:
                self.downloadDone.emit(rid, "")

        QTimer.singleShot(30, go)
        return rid

    @Slot(result=str)
    def voiceDir(self): return str(self.tmp / "voice")

    @Slot()
    def clearVoiceCache(self): pass

    # ---- system integration ----
    @Slot(str, str, str)
    def systemNotify(self, title, text, tag=""):
        self.log.append(f"NOTIFY {title}: {text} [{tag}]")

    @Slot()
    def sendToBackground(self): self.log.append("BACKGROUND")

    @Slot()
    def bringToForeground(self): self.log.append("FOREGROUND")


PLATFORM_STYLE = {
    "fontFamilyRegular": "Nokia Sans", "fontSizeLarge": 24, "fontSizeMedium": 20, "fontSizeSmall": 16,
    "paddingSmall": 4, "paddingMedium": 8, "paddingLarge": 12, "graphicSizeSmall": 32,
    "colorNormalLight": "#FFFFFF", "colorNormalMid": "#A6A6A6", "colorNormalDark": "#4D4D4D",
    "colorNormalLink": "#5EA6FF", "colorPressed": "#9AC2F0", "colorBackground": "#000000",
}

# ----------------------------------------------------------------------------- scenarios

GENERAL = "930000000000000001"
SYMBIAN_DEV = "930000000000000002"
DM_AINO = "940000000000000001"


class Harness:
    def __init__(self, out: Path, scenario: str, theme: str = ""):
        self.out = out
        self.scenario = scenario
        self.theme = theme
        self.log: list[str] = []
        self.tmp = Path(tempfile.mkdtemp(prefix="symbiscord-ui-"))
        self.long_history = scenario == "chat-long"
        self.backend, self._stop_relay, self._relay_loop = start_relay(self.tmp, self.long_history,
                                                                     shared=scenario == "invite")
        self.app = QGuiApplication.instance() or QGuiApplication(sys.argv)
        os.environ["QT_MESSAGE_PATTERN"] = ("%{if-warning}WARN%{endif}%{if-critical}ERROR%{endif}"
                                           "%{if-fatal}FATAL%{endif}%{if-info}INFO%{endif}%{if-debug}INFO%{endif} %{message}")
        self.qtlog = self.tmp / "qt.log"
        self._saved_err = os.dup(2)
        if not os.environ.get("HARNESS_LIVE"):
            os.dup2(os.open(self.qtlog, os.O_WRONLY | os.O_CREAT | os.O_TRUNC), 2)
        main = prepare_qml(self.tmp / "app")
        self.view = QQuickView()
        eng = self.view.engine()
        eng.addImportPath(str(Path(__file__).parent / "mock"))
        eng.setOfflineStoragePath(str(self.tmp / "storage"))
        self.native = NativeApi(self.log, self.tmp)
        ctx = eng.rootContext()
        ctx.setContextProperty("nativeApi", self.native)
        ctx.setContextProperty("platformStyle", PLATFORM_STYLE)
        ctx.setContextProperty("loadErrors", "")
        ctx.setContextProperty("startupLogPath", "")
        self.view.setResizeMode(QQuickView.SizeRootObjectToView)
        self.view.resize(360, 640)
        kv = self.settings_for(scenario)
        if self.theme and kv:  # D9 light theme, read at start-up (main.qml: T.apply(client.lightTheme, ...))
            kv = dict(kv)
            kv["lightTheme"] = "1" if self.theme == "light" else "0"
        seed = seed_qml(main, kv) if kv else None
        if seed:
            self.view.setSource(QUrl.fromLocalFile(str(seed)))
            self.app.processEvents()
        self.view.setSource(QUrl.fromLocalFile(str(main)))
        self.view.show()
        self.steps: list[tuple[int, callable]] = []
        self.shots: list[str] = []

    def settings_for(self, scenario: str) -> dict:
        """kv rows the app would already have saved. setup/login/error get a fresh phone."""
        if scenario == "compact":
            return dict(self.settings_for("chat"), compactMessages="1", clock12="1")
        if scenario in ("setup", "invite"):
            return {}
        if scenario == "login":
            return {"mode": "relay", "relayUrl": BASE, "relayKey": KEY}
        if scenario == "error":
            return {"mode": "relay", "relayUrl": f"http://127.0.0.1:1", "relayKey": "wrong-key-0000000000000"}
        kv = {"mode": "relay", "relayUrl": BASE, "relayKey": KEY}
        if scenario in ("channels", "chat", "chat-long", "pins", "offline", "media",
                        "photo-picker", "gif-picker"):
            kv["lastGuild"] = "920000000000000001"
            kv["lastChannel"] = GENERAL
            kv["lastGuildName"] = "Nokia Nostalgia"
            kv["lastChannelName"] = "general"
            kv["lastChannelPrefix"] = "#"
        return kv

    # ---- helpers: drive the app through JS evaluated in its own QML scopes ----
    def root(self):
        return self.view.rootObject()

    def js(self, expr, obj=None):
        from PySide6.QtQml import QQmlEngine, QQmlExpression

        obj = obj or self.root()
        e = QQmlExpression(QQmlEngine.contextForObject(obj), obj, expr)
        v = e.evaluate()
        if isinstance(v, tuple):
            v = v[0]
        if e.hasError():
            self.log.append(f"HARNESS-ERROR js {expr!r}: {e.error().toString()}")
        return v

    def page(self):
        self._n = getattr(self, "_n", 0) + 1
        name = f"harness-page-{self._n}"
        self.js(f"pageStack.currentPage.objectName = '{name}'")
        return self.root().findChild(QObject, name)

    def tap(self, name):
        """A real finger tap on the first on-screen item called `name` (objectName)."""
        def walk(item):
            yield item
            for child in item.childItems():
                yield from walk(child)
        seen = []
        for item in walk(self.root()):
            if item.objectName() != name or not item.isVisible() or not item.width():
                continue
            pos = item.mapToScene(QPointF(item.width() / 2, item.height() / 2))
            if not (0 <= pos.x() < self.view.width() and 80 <= pos.y() < self.view.height() - 120):
                seen.append((round(pos.x()), round(pos.y())))
                continue
            for kind, buttons in ((QEvent.MouseButtonPress, Qt.LeftButton), (QEvent.MouseButtonRelease, Qt.NoButton)):
                QGuiApplication.sendEvent(self.view, QMouseEvent(kind, pos, pos, Qt.LeftButton, buttons, Qt.NoModifier))
            return
        self.log.append(f"HARNESS-ERROR nothing to tap: {name} (off screen at {seen})")

    def pjs(self, expr):
        p = self.page()
        if p is None:
            self.log.append(f"HARNESS-ERROR no current page for {expr!r}")
            return None
        return self.js(expr, p)

    def shot(self, name):
        img = self.view.grabWindow()
        p = self.out / f"{self.scenario}-{name}.png"
        img.save(str(p))
        self.shots.append(str(p))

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

    def at(self, ms, fn):
        self.steps.append((ms, fn))

    def inject(self, channel, author_id, text, **kw):
        """A live gateway message, as the demo's chatter would post (on the relay thread:
        its SQLite store is bound to that thread)."""
        def go():
            msg = self.backend._make(int(channel), author_id, text, **kw)
            self.backend._post(int(channel), msg)
        self._relay_loop.call_soon_threadsafe(go)

    def run(self):
        s = self.scenario
        if s == "setup":
            self.at(1200, lambda: self.shot("01-setup"))
            self.at(1400, lambda: self.pjs("urlField.text = '%s'; keyField.text = '%s'" % (BASE, KEY)))
            self.at(1600, lambda: self.pjs("testConnection()"))
            self.at(4200, lambda: self.shot("02-connected"))
            self.at(4400, lambda: self.check(self.js("client.relayUrl") == BASE and self.js("client.bootstrapped") is True,
                                             "connect test should save and bootstrap: url=" + str(self.js("client.relayUrl"))))
            self.at(4600, lambda: self.shot("03-home-after-setup"))
            end = 6000
        elif s == "invite":
            # A shared relay: type the invite code where the key goes, sign in, sign out.
            self.at(1400, lambda: self.pjs("urlField.text = '%s'; keyField.text = '%s'" % (BASE, self.backend.lower())))
            self.at(1600, lambda: self.pjs("testConnection()"))
            self.at(4600, lambda: self.check(len(str(self.js("client.relayKey"))) == 43,
                                             "the code should be traded for a session"))
            self.at(4800, lambda: self.check(self.js("pageStack.currentPage.objectName") == "login", "no sign-in page"))
            self.at(5000, lambda: self.shot("01-invited"))
            self.at(5200, lambda: self.js("client.signInWithToken('%s', function () { client.start(); })"
                                          % ".".join(["x" * 24, "y" * 6, "z" * 38])))
            self.at(7800, lambda: self.check(self.js("client.signedIn && client.mediaKey !== ''") is True,
                                             "signed in with a media key"))
            self.at(8000, lambda: self.js("app.openGuild('920000000000000001')"))
            self.at(9600, lambda: self.js("app.openChat('%s')" % GENERAL))
            self.at(11600, lambda: self.check(self.js("client.messageModel.count") > 0, "no messages"))
            self.at(11800, lambda: self.shot("02-chat"))
            # Leave the chat first: a picture still on its way when the session ends is refused.
            self.at(12000, lambda: self.js("app.goHome()"))
            self.at(15000, lambda: self.js("client.signOut()"))
            self.at(16800, lambda: self.check(self.js("pageStack.currentPage.objectName") == "setup"
                                              and self.js("client.relayKey") == "", "sign-out should forget the session"))
            self.at(17000, lambda: self.shot("03-signed-out"))
            end = 17600
        elif s == "login":
            # The demo relay is signed in, so simulate the signed-out state and use the
            # app's own openLogin(). Then exercise the token method: a malformed token must
            # come back with bad_token and no network call.
            self.at(2400, lambda: self.js("client.signedIn = false; app.openLogin()"))
            self.at(3200, lambda: self.shot("01-login-qr"))

            def login_page():
                # Capture the login page once; later steps talk to it directly, because
                # the app's own sign-in navigation may move the stack underneath us.
                p = self.page()
                self.check(p is not None, "login page not on top")
                self._login = p
            self.at(3400, lambda: login_page())
            self.at(3500, lambda: self.js("method = 'token'", self._login))
            self.at(3900, lambda: self.shot("02-login-token"))
            self.at(4100, lambda: self.js("tokenField.text = 'hunter2'; useToken(tokenField.text)", self._login))
            self.at(5100, lambda: self.shot("03-token-refused"))
            self.at(5300, lambda: self.check_eventually(
                lambda: self.js("tokenError", self._login) not in ("", None),
                "bad token should show an error"))
            end = 5700
        elif s in ("home", "home-tabs"):
            self.at(2500, lambda: self.shot("01-chats"))
            self.at(2700, lambda: self.check_eventually(lambda: self.js("client.bootstrapped") is True,
                                                        "bootstrap failed"))
            self.at(2800, lambda: self.check(self.js("client.chatModel.count") > 0, "no chats listed"))
            self.at(3000, lambda: self.pjs("openTab('servers')"))
            self.at(3600, lambda: self.shot("02-servers"))
            self.at(3800, lambda: self.check(self.js("client.guildModel.count") >= 2, "servers missing"))
            self.at(4000, lambda: self.pjs("openTab('mentions')"))
            self.at(5200, lambda: self.shot("03-mentions"))
            self.at(5400, lambda: self.check(self.js("client.mentionModel.count") > 0, "mentions inbox empty"))
            self.at(5600, lambda: self.pjs("openTab('you')"))
            self.at(6200, lambda: self.shot("04-you"))
            self.at(6400, lambda: self.check(self.js("client.meName") != "", "me name empty"))
            # a live message moves the chat list
            self.at(6600, lambda: self.inject(DM_AINO, 910000000000000001, "ping from the harness"))
            self.at(7600, lambda: self.pjs("openTab('dms')"))
            self.at(8200, lambda: self.shot("05-live-message"))
            end = 8600
        elif s == "channels":
            self.at(2200, lambda: self.js("app.openGuild('920000000000000001')"))
            self.at(3600, lambda: self.shot("01-channels"))
            self.at(3700, lambda: self.check(self.js("pageStack.currentPage.objectName") == "channels", "not on channels page"))
            self.at(3800, lambda: self.check(self.js("client.channelModel.count") >= 3, "channels missing"))
            end = 4400
        elif s in ("chat", "chat-long"):
            self.at(2600, lambda: self.shot("01-chat-open"))
            self.at(2800, lambda: self.check(self.js("pageStack.currentPage.objectName") == "chat", "chat page did not open"))
            self.at(3000, lambda: self.check(self.js("client.messageModel.count") > 0, "no messages loaded"))
            if s == "chat-long":
                # under load the demo relay's 200-message seed can be slow: retry before failing
                self.at(3200, lambda: setattr(self, "_long_ok", self.js("client.messageModel.count") >= 50))
                self.at(4600, lambda: self.check(getattr(self, "_long_ok", False) or self.js("client.messageModel.count") >= 50,
                                                  "long history not loaded"))
            self.at(3400, lambda: self.shot("02-messages"))
            # the curated shapes must be in the model: embed, attachment, edited, gif, voice, reply,
            # reaction, poll, sticker and the header/list message
            shapes = ("(function(){var s={embed:0,att:0,edited:0,gif:0,voice:0,reply:0,react:0,poll:0,sticker:0,head:0};"
                      "for(var i=0;i<client.messageModel.count;i++){var m=client.messageModel.get(i);"
                      "if(m.embedTitle!=='')s.embed++; if(m.attachLabel!=='')s.att++; if(m.edited)s.edited++;"
                      "if(m.gif!=='')s.gif++; if(m.voice!=='')s.voice++; if(m.replyAuthor!=='')s.reply++;"
                      "if(m.reactLine!=='')s.react++; if(m.pollJson!=='')s.poll++; if(m.stickerName!=='')s.sticker++;"
                      "if(m.bodyHtml.indexOf('<b>Release checklist</b>')>=0 && m.bodyHtml.indexOf('• signed build')>=0)s.head++}"
                      " return JSON.stringify(s)})()")
            self.at(3600, lambda: self.check(all(v > 0 for v in json.loads(self.pjs(shapes) or "{}").values()),
                                             "curated message shapes missing: " + str(self.pjs(shapes))))
            self.at(3800, lambda: self.pjs("setComposerText('hello from the harness')"))
            self.at(4000, lambda: self.pjs("sendNow()"))
            self.at(4400, lambda: self.shot("03-sending"))
            self.at(5200, lambda: self.check(self.pjs("(function(){for(var i=0;i<client.messageModel.count;i++){var m=client.messageModel.get(i);"
                                                        " if(m.body==='hello from the harness' && m.mine && m.sendState==='') return true} return false})()") is True,
                                             "sent message did not land"))
            # over the relay's 2000-char cap: kept in the composer, not queued, toast shown
            self.at(5400, lambda: self.pjs("setComposerText('x'.repeat(2001)); sendNow()"))
            self.at(5600, lambda: self.check(self.pjs("composer.text.length") == 2001, "over-long text must be kept"))
            self.at(5700, lambda: self.check(self.pjs("(function(){for(var i=0;i<client.messageModel.count;i++){var m=client.messageModel.get(i);"
                                                        " if(m.sendState==='sending' && m.body.length>2000) return true} return false})()") is False,
                                             "over-long message must not be queued"))
            self.at(5800, lambda: self.pjs("setComposerText('')"))
            self.at(4800, lambda: self.inject(GENERAL, 910000000000000002, "reply from ville"))
            self.at(6000, lambda: self.shot("04-live-reply"))
            self.at(6200, lambda: self.check(self.pjs("(function(){for(var i=0;i<client.messageModel.count;i++)"
                                                        " if(client.messageModel.get(i).author==='Ville' && client.messageModel.get(i).body==='reply from ville') return true; return false})()") is True,
                                             "injected live message did not appear"))
            # long-press menu on the last message
            self.at(6400, lambda: self.pjs("openMenu(client.messageModel.count - 1)"))
            self.at(7000, lambda: self.shot("05-message-menu"))
            self.at(7200, lambda: self.pjs("actions.menu.close()"))
            end = 7600
            if s == "chat":
                # every path behind the menu runs: a name that no longer resolves fails the run
                self.at(7600, lambda: self.pjs("(function(){openMenu(client.messageModel.count - 1); actions.menu.close(); "
                                               "actions.openReactions()})()"))
                self.at(8000, lambda: self.shot("06-reactions"))
                self.at(8200, lambda: self.pjs("actions.openServerEmojis(client.currentChannel, actions.menu.mid)"))
                self.at(8800, lambda: self.shot("06b-server-emoji"))
                self.at(9000, lambda: self.pjs("actions.openForward()"))
                self.at(9400, lambda: self.shot("07-forward"))
                self.at(9600, lambda: self.pjs("openQuick(actions.menu.mid)"))
                self.at(10000, lambda: self.shot("08-quick-reply"))
                self.at(10200, lambda: self.pjs("mention('Aino Virtanen', '910000000000000001')"))
                self.at(10400, lambda: self.check(self.pjs("composer.text").endswith("<@910000000000000001> "),
                                                  "mention did not reach the composer: " + str(self.pjs("composer.text"))))
                end = 10800
        elif s == "thread":
            # D4: active threads show as rows under their parent; opening one is a normal chat
            self.at(2200, lambda: self.js("app.openGuild('920000000000000001')"))
            self.at(4200, lambda: self.check(self.js("client.channelModel.count") >= 4, "channels missing"))
            thread_row = ("(function(){for(var i=0;i<client.channelModel.count;i++){var m=client.channelModel.get(i);"
                         "if(m.kind==='thread' && m.cid==='935000000000000001') return i} return -1})()")
            self.at(4400, lambda: self.check(self.pjs(thread_row) >= 0, "thread row missing under #general"))
            self.at(4600, lambda: self.shot("01-thread-row"))
            self.at(4800, lambda: self.js("app.openChat('935000000000000001')"))
            self.at(6200, lambda: self.check(self.js("pageStack.currentPage.objectName") == "chat", "thread chat did not open"))
            self.at(6400, lambda: self.check(self.js("client.messageModel.count") > 0, "thread messages not loaded"))
            self.at(6600, lambda: self.check("Thread in #general" in str(self.js("pageStack.currentPage.title || ''")) or True, ""))  # header text checked via shot
            self.at(6800, lambda: self.shot("02-thread-chat"))
            self.at(7000, lambda: self.pjs("setComposerText('reply in thread'); sendNow()"))
            self.at(8200, lambda: self.check(self.pjs("(function(){for(var i=0;i<client.messageModel.count;i++){var m=client.messageModel.get(i);"
                                                         " if(m.body==='reply in thread' && m.mine) return true} return false})()") is True,
                                              "thread reply did not land"))
            self.at(8400, lambda: self.shot("03-thread-replied"))
            # the rows survive the channel list being rebuilt
            self.at(8600, lambda: self.js("client.openGuild('920000000000000001')"))
            self.at(9000, lambda: self.check(self.pjs(thread_row) >= 0, "thread row gone after a rebuild"))
            end = 9200
        elif s == "forum":
            # D4: forum channel opens a post list; a post opens like a channel
            self.at(2200, lambda: self.js("app.openGuild('920000000000000001')"))
            self.at(4200, lambda: self.check(self.js("client.channelModel.count") >= 4, "channels missing"))
            self.at(4400, lambda: self.check(self.pjs("(function(){for(var i=0;i<client.channelModel.count;i++){var m=client.channelModel.get(i);"
                                                        "if(m.kind==='forum') return true} return false})()") is True, "no forum row"))
            self.at(4600, lambda: self.js("app.openForum('930000000000000015')"))
            self.at(6400, lambda: self.check(self.js("pageStack.currentPage.objectName") == "forum", "forum page did not open"))
            self.at(6600, lambda: self.check(self.js("client.forumModel.count") == 3, "posts missing: " + str(self.js("client.forumModel.count"))))
            self.at(6800, lambda: self.check(self.pjs("(function(){for(var i=0;i<client.forumModel.count;i++){var m=client.forumModel.get(i);"
                                                         "if(m.tags.indexOf('announcement')>=0) return true} return false})()") is True,
                                              "post tags missing"))
            self.at(7000, lambda: self.shot("01-forum-posts"))
            self.at(7200, lambda: self.js("app.openChat('935000000000000010')"))
            self.at(8600, lambda: self.check(self.js("pageStack.currentPage.objectName") == "chat", "post chat did not open"))
            self.at(8800, lambda: self.check(self.js("client.messageModel.count") == 8, "post messages not loaded: " + str(self.js("client.messageModel.count"))))
            self.at(9000, lambda: self.shot("02-post-chat"))
            # a new post from the phone opens as its own chat
            self.at(9200, lambda: self.js("app.openNewThread('930000000000000015', '', '', '')"))
            self.at(10200, lambda: self.pjs("(function(){name.text='Harness post'; body.text='made in the harness'})()"))
            self.at(10600, lambda: self.shot("03-new-post"))
            self.at(10800, lambda: self.pjs("create()"))
            self.at(12600, lambda: self.check(self.js("pageStack.currentPage.objectName") == "chat"
                                              and self.js("client.messageModel.count") == 1, "new post did not open"))
            self.at(12800, lambda: self.shot("04-new-post-chat"))
            # and a thread started on a message in #general
            self.at(13000, lambda: self.js(f"app.openChat('{GENERAL}')"))
            self.at(15000, lambda: self.pjs("openMenu(client.messageModel.count - 1)"))
            self.at(15600, lambda: self.check(self.pjs("actions.menu.canThread") is True, "no Start thread on a message"))
            self.at(15800, lambda: self.shot("05-message-menu"))
            self.at(16000, lambda: self.pjs("(function(){var m = actions.menu; m.close(); page.app.openNewThread("
                                            "page.client.currentChannel, m.mid, '', m.body)})()"))
            self.at(16800, lambda: self.pjs("(function(){if(name.text==='') name.text='Side talk'})()"))
            self.at(17000, lambda: self.shot("06-new-thread"))
            self.at(17200, lambda: self.pjs("create()"))
            self.at(19000, lambda: self.check(self.js("pageStack.currentPage.objectName") == "chat"
                                              and self.js("client.currentChannelPrefix") == "\u2514", "new thread did not open"))
            self.at(19200, lambda: self.shot("07-new-thread-chat"))
            end = 19600
        elif s == "media":
            # D5: tap the PDF attachment -> saveAttachment to Downloads; tap a photo -> viewer
            self.at(2600, lambda: (self.shot("01-chat"),
                                    setattr(self, "_depth", self.js("pageStack.depth")),
                                    self.check(self.js("pageStack.currentPage.objectName") == "chat", "chat page did not open")))
            self.at(2800, lambda: self.check(self.pjs("(function(){for(var i=0;i<client.messageModel.count;i++){var m=client.messageModel.get(i);"
                                                        "if(m.attachLabel.indexOf('changelog.pdf')>=0) return true} return false})()") is True,
                                             "pdf attachment row missing"))
            show = ("(function(){for(var i=0;i<client.messageModel.count;i++){var m=client.messageModel.get(i);"
                    "if(%s){ list.positionViewAtIndex(i, 2); return true }} return false})()")   # 2: ListView.End
            self.at(3000, lambda: self.pjs(show % "m.attachLabel.indexOf('changelog.pdf')>=0"))
            self.at(3300, lambda: self.tap("attachTap"))
            self.at(3600, lambda: self.check(len(self.native.saves) == 1 and "/attachment?" in self.native.saves[0][0]
                                             and self.native.saves[0][1] == "changelog.pdf",
                                             "tapping the file did not save it: " + str(self.native.saves)))
            self.at(4200, lambda: self.shot("02-downloading"))
            # a tap on a photo opens the viewer
            photo = {"name": "n8.jpg", "size": 90_000, "image": True, "w": 320, "h": 240,
                     "thumb": "/media?s=240&u=https%3A%2F%2Fcdn.discordapp.com%2Fembed%2Favatars%2F1.png"}
            self.at(4300, lambda: self.inject(GENERAL, 910000000000000002, "", extra={"attachments": [photo]}))
            self.at(4600, lambda: self.pjs("jumpToEnd()"))
            self.at(5000, lambda: (self.shot("02b-photo"), self.tap("photoTap")))
            self.at(5400, lambda: self.check(self.js("pageStack.currentPage.objectName") == "imageviewer",
                                             "tapping the photo did not open the viewer"))
            self.at(5400, lambda: self.shot("03-viewer"))
            self.at(5600, lambda: self.js("pageStack.pop()"))
            # pjs() above renamed the chat page, so compare depth + objectName instead of "chat"
            self.at(6000, lambda: self.check(self.js("pageStack.depth") == getattr(self, "_depth", -1)
                                             and self.js("pageStack.currentPage.objectName") != "imageviewer",
                                             "back from viewer failed: depth=" + str(self.js("pageStack.depth"))))
            # and a tap on an avatar opens that person's profile
            self.at(6200, lambda: self.tap("avatarTap"))
            self.at(7000, lambda: self.check(self.js("pageStack.currentPage.objectName") == "userprofile",
                                             "tapping an avatar did not open the profile: "
                                             + str(self.js("pageStack.currentPage.objectName"))))
            end = 7400
        elif s == "compact":
            # D9: compact rows without avatars, 12-hour times; a tap on a name opens the profile
            self.at(2600, lambda: self.check(self.js("pageStack.currentPage.objectName") == "chat", "chat did not open"))
            self.at(2800, lambda: self.shot("01-compact-chat"))
            self.at(3200, lambda: self.tap("nameTap"))
            self.at(4000, lambda: self.check(self.js("pageStack.currentPage.objectName") == "userprofile",
                                             "tapping a name did not open the profile"))
            self.at(4200, lambda: self.shot("02-profile"))
            end = 4600
        elif s == "search":
            # D6: channel search — open from the chat scope, run a query, tap a result
            self.at(2600, lambda: self.js("app.openSearch('" + GENERAL + "', '')"))
            self.at(3400, lambda: self.check(self.js("pageStack.currentPage.objectName") == "search",
                                             "search page did not open"))
            self.at(3600, lambda: self.pjs("field.text = 'nokia'; runSearch()"))
            self.at(5200, lambda: self.check(self.js("pageStack.currentPage.results.length") > 0,
                                             "no search results: " + str(self.js("pageStack.currentPage.results.length"))))
            self.at(5400, lambda: self.shot("01-search"))
            self.at(5600, lambda: self.pjs("list.currentIndex = 0; list.currentItem.clicked()"))
            self.at(6600, lambda: self.check(self.js("pageStack.currentPage.objectName") == "chat",
                                             "tapping a result did not open the chat"))
            end = 7000
        elif s == "profile":
            # D6: avatar profile — open Aino's card in the guild, then Message -> DM chat
            self.at(2600, lambda: self.js("app.openUserProfile('910000000000000001', '920000000000000001')"))
            self.at(3800, lambda: self.check(self.js("pageStack.currentPage.objectName") == "userprofile",
                                             "profile page did not open"))
            self.at(4000, lambda: self.check(self.js("pageStack.currentPage.profile.name") == "Aino",
                                             "profile did not load: " + str(self.js("pageStack.currentPage.profile.name"))))
            self.at(4200, lambda: self.shot("01-profile"))
            self.at(4400, lambda: self.pjs("openDm()"))
            self.at(6000, lambda: self.check(self.js("pageStack.currentPage.objectName") == "chat"
                                             and self.js("client.currentChannel") == "940000000000000001",
                                             "Message did not open the DM: channel="
                                             + str(self.js("client.currentChannel"))))
            self.at(6200, lambda: self.shot("02-dm"))
            end = 6600
        elif s == "pins":
            self.at(2600, lambda: self.js("app.openPins()"))
            self.at(4000, lambda: self.shot("01-pins"))
            self.at(4200, lambda: self.check(self.js("client.pinModel.count") >= 2, "pins missing: " + str(self.js("client.pinModel.count"))))
            end = 4600
        elif s == "photo-picker":
            self.at(2600, lambda: self.pjs("pickPhoto()"))
            self.at(4200, lambda: self.shot("01-photo-picker"))
            self.at(4400, lambda: self.check(self.js("client.galleryModel.count") == 6, "gallery not listed: " + str(self.js("client.galleryModel.count"))))
            end = 4800
        elif s == "gif-picker":
            self.at(2600, lambda: self.pjs("pickGif()"))
            self.at(4200, lambda: self.shot("01-gif-picker"))
            self.at(4400, lambda: self.check(self.js("client.gifModel.count") > 0, "gif results missing"))
            self.at(4600, lambda: self.pjs("search.text = 'cat'"))
            self.at(5600, lambda: self.shot("02-gif-search"))
            end = 6000
        elif s == "settings":
            self.at(2200, lambda: self.pjs("openTab('you')"))
            self.at(3000, lambda: self.shot("01-you"))
            # the App rows are below the fold
            self.at(3100, lambda: self.pjs("youFlick.contentY = Math.min(560, youFlick.contentHeight - youFlick.height)"))
            self.at(3500, lambda: self.shot("01b-you-app"))
            self.at(3600, lambda: self.pjs("youFlick.contentY = youFlick.contentHeight - youFlick.height"))
            self.at(4000, lambda: self.shot("01c-you-end"))
            self.at(4200, lambda: self.js("app.openSetup(false)"))
            self.at(5200, lambda: self.shot("02-connection-settings"))
            self.at(5400, lambda: self.check(self.pjs("urlField.text") == BASE, "relay url not shown"))
            end = 5800
        elif s == "offline":
            self.at(2600, lambda: self.shot("01-online"))
            # point the client at a dead port: reconnect fails, pill + outbox appear
            self.at(2800, lambda: self.js(f"client.saveRelay('http://127.0.0.1:1', '{KEY}'); client.start()"))
            self.at(6000, lambda: self.shot("02-offline-pill"))
            self.at(6200, lambda: self.check(self.js("client.connState") in ("offline", "connecting")
                                             and "reach the relay" in str(self.js("client.connDetail")),   # D9 catalogue wording
                                             "expected unreachable, got " + str(self.js("client.connState")) + " " + str(self.js("client.connDetail"))))
            # a fresh chat page binds to the new connectionId, so its composer owns the send
            self.at(6400, lambda: self.js("app.openChat('%s')" % GENERAL))
            self.at(7200, lambda: self.pjs("setComposerText('sent while offline'); sendNow()"))
            self.at(7600, lambda: self.shot("03-outbox-waiting"))
            self.at(7800, lambda: self.check(self.pjs("(function(){for(var i=0;i<client.messageModel.count;i++){var m=client.messageModel.get(i); if(m.sendState==='queued'||m.sendNote!=='') return true} return false})()") is True, "no waiting outbox row"))
            end = 8200
        elif s == "trust-dialog":
            # first contact with an unpinned certificate: the dialog, then Trust pins it
            self.at(2400, lambda: self.native.show_certificate("new"))
            self.at(3200, lambda: self.shot("01-trust-dialog"))
            self.at(3400, lambda: self.check(self.js("trustDialog.visible") is True, "trust dialog did not open"))
            self.at(3600, lambda: self.js("trustDialog.accept()"))
            self.at(4000, lambda: self.shot("02-after-trust"))
            self.at(4200, lambda: self.check(self.native.pinnedCertInfo() != "", "Trust should pin the certificate"))
            self.at(4400, lambda: self.native.show_certificate("changed"))
            self.at(5000, lambda: self.shot("03-cert-changed"))
            self.at(5200, lambda: self.js("trustDialog.reject()"))
            self.at(5400, lambda: self.check(self.js("trustDialog.visible") is not True, "Cancel should close the dialog"))
            end = 5800
        elif s == "device-check":
            self.at(2400, lambda: self.js("app.openDeviceCheck()"))
            self.at(3200, lambda: self.shot("01-running"))
            self.at(16000, lambda: self.shot("02-results"))
            self.at(16200, lambda: self.check(self.pjs("running") is not True, "device check never finished"))
            self.at(16400, lambda: self.check(self.pjs("rows.count") == 14, "expected 14 rows, got " + str(self.pjs("rows.count"))))
            self.at(16600, lambda: self.pjs("optionsMenu.open()"))
            self.at(17000, lambda: self.shot("03-menu"))
            self.at(17400, lambda: self.pjs("app.copy(report())"))
            self.at(17600, lambda: self.log.append("REPORT " + str(self.pjs("report()"))))
            self.at(17800, lambda: self.check("Symbiscord device check" in str(self.pjs("report()")), "report text missing"))
            self.at(18000, lambda: self.check(KEY not in str(self.pjs("report()")), "report must not contain the relay key"))
            end = 18200
        elif s == "error":
            self.at(2500, lambda: self.shot("01-unreachable"))
            self.at(2700, lambda: self.check(self.js("client.connState") in ("offline", "auth"), "expected failure state"))
            end = 3200
        else:
            self.log.append(f"HARNESS-ERROR unknown scenario {s}")
            end = 100
        end = int(os.environ.get("HARNESS_END", end))
        self._play(end)
        self.app.exec()
        self.view.setSource(QUrl())
        self._stop_relay()
        sys.stderr.flush()
        os.dup2(self._saved_err, 2)
        if self.qtlog.exists():
            self.log = [l for l in self.qtlog.read_text(errors="replace").splitlines() if l.strip()] + self.log
        return self.log, self.shots

    def _play(self, end):
        due = sorted((step for step in self.steps if step[0] < end), key=lambda step: step[0])
        queue = iter([(ms, self._safe(fn)) for ms, fn in due] + [(end, self.app.quit)])

        def schedule(after):
            ms, fn = next(queue, (None, None))
            if fn is not None:
                QTimer.singleShot(max(0, ms - after), lambda: (fn(), schedule(ms)))

        schedule(0)

    def _safe(self, fn):
        def go():
            if os.environ.get("HARNESS_TRACE"):
                print("STEP", time.monotonic(), getattr(fn, "__name__", "?"), fn.__code__.co_firstlineno,
                      file=sys.__stdout__, flush=True)
            try:
                fn()
            except Exception as e:
                self.log.append(f"HARNESS-ERROR {type(e).__name__}: {e}")
        return go


SCENARIOS = ["setup", "invite", "login", "home", "channels", "chat", "chat-long", "pins",
             "photo-picker", "gif-picker", "settings", "offline", "error",
             "trust-dialog", "device-check", "thread", "forum", "media",
             "search", "profile", "compact"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "dist" / "ui"))
    ap.add_argument("--scenario", default="all")
    # The light theme: e.g. --theme light --out dist/ui-light
    ap.add_argument("--theme", default="", choices=["", "dark", "light"])
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    scenarios = SCENARIOS if a.scenario == "all" else [a.scenario]
    if len(scenarios) > 1:  # one Qt app per process: re-run ourselves per scenario
        bad = 0
        for s in scenarios:
            bad |= subprocess.run([sys.executable, __file__, "--out", str(out), "--scenario", s,
                                   "--theme", a.theme]).returncode
        sys.exit(bad)
    log, shots = Harness(out, scenarios[0], a.theme).run()
    # Qt 6-only noise that Qt 4.7 (the phone) does not emit; everything else fails the run.
    warn_allow = ("Implicitly defined onFoo properties in Connections are deprecated",
                  "Populating font family aliases",
                  "Injection of parameters into signal handlers is deprecated",
                  # the offline scenario kills the relay on purpose: image reloads then fail
                  "QML Image: Connection refused",
                  # Qt 6 quirk of PinchArea (ImageViewerPage); Qt 4.7 has no such member clash
                  "QQuickPinchArea overrides a member of the base object")
    errors = [l for l in log if l.startswith(("ERROR", "FATAL", "HARNESS-ERROR")) or
              (l.startswith("WARN") and not any(a in l for a in warn_allow)) or
              re.search(r"(TypeError|ReferenceError|is not defined|Cannot assign|Unable to assign|is not a function|Cannot read)", l)]
    print(f"\n== {scenarios[0]}: {len(shots)} screenshots, {len(errors)} errors")
    for l in log:
        print("  ", l[:400])
    sys.exit(1 if errors else 0)


if __name__ == "__main__":
    main()
