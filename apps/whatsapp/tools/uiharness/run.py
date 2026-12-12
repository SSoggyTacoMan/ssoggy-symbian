"""Desktop harness for the Symchat UI.

Runs the phone's real QML (client/app/qml) on Qt 6 / PySide6 with stand-ins for the Symbian components and
for the C++ shell, against the real relay (relay/) backed by an in-memory fake OpenWA. Scripted scenarios
take screenshots and every QML warning or error is collected; the run fails if QML reports an error.

It is not the phone: look and Qt 4.7 quirks differ. It catches binding/JS errors and layout mistakes early.

  pip install -r relay/requirements.txt PySide6-Essentials
  python tools/uiharness/run.py [--out DIR] [--scenario main|link|welcome|open|pair|check|media|groups|notify|all]
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import hmac
import io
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
from hashlib import sha256
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "relay"))
sys.path.insert(0, str(ROOT))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

import httpx  # noqa: E402
import uvicorn  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402
from PySide6.QtCore import Property, QObject, QEvent, QPointF, QTimer, Qt, QUrl, Signal, Slot  # noqa: E402
from PySide6.QtGui import QGuiApplication, QMouseEvent  # noqa: E402
from PySide6.QtQuick import QQuickView  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from belle_relay.app import create_app  # noqa: E402
from belle_relay.config import Settings  # noqa: E402
from belle_relay import pairing, preview  # noqa: E402
from belle_relay.db import DB  # noqa: E402
from belle_relay.openwa import OpenWA  # noqa: E402
from tests import fake_openwa  # noqa: E402

def _free_port():
    """A port nothing listens on now, so several harness runs (other checkouts, other cases) can run at once."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


PORT = int(os.environ.get("UIHARNESS_PORT") or _free_port())
BASE = f"http://127.0.0.1:{PORT}"
STATE = {"key": ""}

# ----------------------------------------------------------------------------- QML preprocessing

ENUMS = {
    "PageStatus.Inactive": "0", "PageStatus.Activating": "1", "PageStatus.Active": "2", "PageStatus.Deactivating": "3",
    "PageOrientation.Automatic": "0", "PageOrientation.LockPortrait": "1", "PageOrientation.LockLandscape": "2",
}


def prepare_qml(dst: Path) -> Path:
    src = ROOT / "client" / "app"
    for sub in ("qml", "images", "icons", "emoji"):
        shutil.copytree(src / sub, dst / sub)
    for f in (dst / "qml").rglob("*"):
        if f.suffix not in (".qml", ".js"):
            continue
        t = f.read_text()
        t = t.replace("import QtQuick 1.1", "import QtQuick 2.15")
        for k, v in ENUMS.items():
            t = t.replace(k, v)
        if f.name == "Store.js":
            t = t.replace(".pragma library", ".pragma library\n.import QtQuick.LocalStorage 2.15 as Sql")
            t = t.replace("openDatabaseSync(", "Sql.LocalStorage.openDatabaseSync(")
            # The harness renders the full UI, animations included; the shipped default is lite ON.
            t = t.replace('getJson("liteMode", true)', 'getJson("liteMode", false)')
        for patch in filter(None, os.environ.get("HARNESS_PATCH", "").split(";;")):  # debugging aid: file|old|new
            name, old, new = patch.split("|")
            if f.name == name:
                assert old in t, patch
                t = t.replace(old, new)
        f.write_text(t)
    return dst / "qml" / "main.qml"


# ----------------------------------------------------------------------------- C++ shell stand-ins

class Config(QObject):
    changed = Signal()
    certificateEvent = Signal()

    def __init__(self, configured: bool):
        super().__init__()
        self._address = f"127.0.0.1:{PORT}"  # the phone's built-in server; here the local relay
        self._key = "set" if configured else ""
        self._notify = True
        self._vibrate = True
        self._tone = True
        self.moved_url = self.moved_tag = ""  # set by a test of the server rename
        self._pin = ""
        self._problem = ""
        self._seen = ""
        self._proto = 1
        self._clock = 0

    movedFromUrl = Property(str, lambda s: s.moved_url, notify=changed)
    movedFromTag = Property(str, lambda s: s.moved_tag, notify=changed)

    @Slot()
    def moveDone(self):
        self.moved_url = self.moved_tag = ""

    def _relay(self):
        return self.normalize(self._address)

    relayUrl = Property(str, _relay, notify=changed)
    address = Property(str, lambda s: s._address, notify=changed)
    configured = Property(bool, lambda s: bool(s._relay() and s._key), notify=changed)
    keyHint = Property(str, lambda s: "...abcd" if s._key else "", notify=changed)
    accountTag = Property(str, lambda s: ("acct-" + s._key) if s._key else "", notify=changed)
    version = Property(str, lambda s: "1.1.0-harness", constant=True)
    defaultServer = Property(str, lambda s: f"127.0.0.1:{PORT}", constant=True)
    certHint = Property(str, lambda s: s._pin[:17] if s._pin else "", notify=changed)
    sslSupported = Property(bool, lambda s: True, constant=True)
    certProblem = Property(str, lambda s: s._problem, notify=certificateEvent)
    seenCertText = Property(str, lambda s: s._seen, notify=certificateEvent)
    signsRequests = Property(bool, lambda s: False, notify=changed)

    def _gp(self):
        return self._proto

    def _sp(self, v):
        self._proto = v
        self.changed.emit()

    relayProto = Property(int, _gp, _sp, notify=changed)

    @Slot(int)
    def setRelayProto(self, v):
        if v > self._proto:  # same rule as relay.cpp: never down for the same relay
            self._sp(v)

    @Slot(result=str)
    def healthNonce(self):
        self._nonce = "0123456789abcdef0123456789abcdef"
        return self._nonce

    @Slot(float, str, result=bool)
    def acceptRelayTime(self, t, sig):
        # The harness relay runs on https-less http without signing (signsRequests is False): taken as is.
        self._clock = int(t) - int(time.time())
        return True

    def show_certificate(self, problem):
        """What relay.cpp does when the relay presents an unpinned (new) or different (changed) certificate."""
        self._problem = problem
        self._seen = "\n".join(":".join(["AB", "CD", "EF", "01", "23", "45", "67", "89"]) for _ in range(4))
        self.certificateEvent.emit()

    @Slot()
    def trustSeen(self):
        if self._problem == "new":
            self._pin = "AB:CD:EF:01:23:45"
        self._problem = ""
        self.certificateEvent.emit()
        self.changed.emit()

    @Slot()
    def forgetCertificate(self):
        self._pin = ""
        self._problem = ""
        self.certificateEvent.emit()
        self.changed.emit()

    @Slot(result=str)
    def pendingCertHint(self):
        return ""

    def _gn(self):
        return self._notify

    def _sn(self, v):
        self._notify = v
        self.changed.emit()

    notifications = Property(bool, _gn, _sn, notify=changed)

    def _gv(self):
        return self._vibrate

    def _sv(self, v):
        self._vibrate = v
        self.changed.emit()

    vibrate = Property(bool, _gv, _sv, notify=changed)

    def _gt(self):
        return self._tone

    def _st(self, v):
        self._tone = v
        self.changed.emit()

    tone = Property(bool, _gt, _st, notify=changed)

    @Slot(str, result=str)
    def normalize(self, a):
        a = a.strip()
        if not a:
            return ""
        a = a.rstrip("/")
        if not a.startswith(("http://", "https://")):  # same rule as Config::normalize in relay.cpp
            port = re.search(r":(\d+)$", a)
            if not port:
                a = f"https://{a}:9445"
            else:
                a = ("https://" if port.group(1) in ("443", "9445") else "http://") + a
        return a

    @Slot(str, str)
    def save(self, address, key):
        self._address = address.strip()
        if key.strip():
            self._key = key.strip()
            if self._key.startswith("bc_"):
                STATE["key"] = self._key  # what the C++ network layer would now send
        self.changed.emit()

    @Slot(str, str)
    def setPending(self, a, k):
        pass

    @Slot()
    def clearPending(self):
        pass


class Platform(QObject):
    activeChanged = Signal()
    composerEnter = Signal()
    callKey = Signal()

    def __init__(self, log):
        super().__init__()
        self.log = log

    _composer_enter_enabled = False
    composerEnterEnabled = Property(bool, lambda self: self._composer_enter_enabled,
                                   lambda self, enabled: setattr(self, "_composer_enter_enabled", enabled))

    def eventFilter(self, obj, event):
        if (self._call_key_enabled and event.type() == QEvent.Type.KeyPress
                and event.key() in (Qt.Key.Key_Yes, Qt.Key.Key_Call)):
            if not event.isAutoRepeat():
                self.callKey.emit()
            return True
        if self._composer_enter_enabled:
            if ((event.type() == QEvent.Type.KeyPress and event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter))
                    or (event.type() == QEvent.Type.InputMethod and event.commitString() in ("\r", "\n"))):
                self.composerEnter.emit()
                return True
        return super().eventFilter(obj, event)

    _call_key_enabled = False
    callKeyEnabled = Property(bool, lambda self: self._call_key_enabled,
                              lambda self, enabled: setattr(self, "_call_key_enabled", enabled))

    _active = True
    active = Property(bool, lambda s: s._active, notify=activeChanged)

    def set_active(self, on):
        """The app going to the background (False) or coming back to the foreground (True)."""
        self._active = on
        self.activeChanged.emit()

    @Slot(str, str)
    def notify(self, title, text):
        self.log.append(f"NOTIFY {title}: {text}")

    @Slot(int)
    def vibrate(self, ms):
        self.log.append(f"VIBRATE {ms}")

    @Slot()
    def playTone(self):
        self.log.append("TONE")

    @Slot()
    def minimize(self):
        self.log.append("MINIMIZE")

    @Slot(str)
    def copy(self, t):
        self.log.append(f"COPY {t}")

    @Slot(str, result=float)
    def freeSpaceMb(self, drive):
        return 1234.0

    @Slot(str, result=bool)
    def openUrl(self, url):  # mirrors Platform::openUrl's scheme allow-list
        ok = url.split(":", 1)[0].lower() in ("http", "https", "mailto", "tel")
        self.log.append(f"OPEN {url}" if ok else f"OPEN-REFUSED {url}")
        return ok

    @Slot(str)
    def mark(self, name):
        """Harness only: lets a QML callback tell the test it ran."""
        self.log.append(f"MARK {name}")


# client/app/src/filepolicy.cpp's allow-list (test_native.py checks the C++ against this copy)
OPENABLE = {"pdf", "txt", "csv", "rtf", "doc", "docx", "xls", "xlsx", "ppt", "pptx", "odt", "ods", "odp",
            "jpg", "jpeg", "png", "gif", "bmp", "mp3", "m4a", "aac", "amr", "wav", "mp4", "m4v", "3gp"}


def openable(name: str) -> bool:
    dot = name.rfind(".")
    return dot > 0 and name[dot + 1:].lower() in OPENABLE


def sniff_ok(path: Path) -> bool:
    """A cut-down filepolicy.cpp contentMatches for the types the harness sends (test_native.py has the rest)."""
    head = path.read_bytes()[:4096]
    ext = path.suffix.lower().lstrip(".")
    if ext == "pdf":
        return head.startswith(b"%PDF-")
    if ext in ("mp4", "m4v", "m4a", "3gp"):
        return head[4:8] == b"ftyp"
    return True


class Downloads(QObject):
    """Stands in for src/downloads.cpp: fetches the relay's video or document into a temp folder."""
    ready = Signal(str, str, arguments=["messageId", "url"])
    progress = Signal(str, float, arguments=["messageId", "fraction"])
    failed = Signal(str, str, arguments=["messageId", "reason"])

    def __init__(self, log):
        super().__init__()
        self.log = log
        self.dir = Path(tempfile.mkdtemp(prefix="belle-dl-"))
        self.done: dict[str, str] = {}

    @Slot(str, str, str)
    def fetch(self, mid, kind, name):
        path = "video" if kind == "video" else "file"
        url = f"{BASE}/media/{mid}?w=1280" if kind == "image" else f"{BASE}/media/{mid}/{path}"
        r = httpx.get(url, headers={"X-Api-Key": STATE["key"]}, timeout=120)
        if r.status_code != 200:
            reasons = {413: "Too big for this phone. Open it on your main phone.", 415: "This phone can't play that video",
                       404: "Not available any more", 410: "Expired: open it on your main phone"}
            QTimer.singleShot(100, lambda: self.failed.emit(mid, reasons.get(r.status_code, "Download failed")))
            return
        fname = f"{mid}.mp4" if kind == "video" else (f"Symchat-{mid}.jpg" if kind == "image" else (name or "file"))
        if kind == "image":
            self.log.append(f"SAVED-IMAGE {fname} {len(r.content)}")
        if not openable(fname):
            fname += ".download"  # as Downloads::fetch: never an installer's or a script's extension
        target = self.dir / fname
        target.write_bytes(r.content)
        self.done[mid] = QUrl.fromLocalFile(str(target)).toString()
        QTimer.singleShot(150, lambda: self.progress.emit(mid, 0.5))
        QTimer.singleShot(400, lambda: self.ready.emit(mid, self.done[mid]))

    @Slot(str, result=str)
    def saved(self, mid):
        return self.done.get(mid, "")

    @Slot(str, result=bool)
    def busy(self, mid):
        return False

    @Slot(str)
    def cancel(self, mid):
        self.log.append(f"DOWNLOAD-CANCEL {mid}")

    @Slot(str, result=bool)
    def canOpen(self, url):
        path = Path(QUrl(url).toLocalFile())
        return (QUrl(url).scheme() == "file" and path.exists() and openable(path.name) and url in self.done.values()
                and sniff_ok(path))

    @Slot(str, result=bool)
    def open(self, url):
        if not self.canOpen(url):
            self.log.append(f"OPEN-REFUSED {Path(QUrl(url).toLocalFile()).name}")
            return False
        self.log.append(f"OPEN-FILE {Path(QUrl(url).toLocalFile()).name}")
        return True

    @Slot(str, result=str)
    def folder(self, kind):  # the phone's folders, for text on screen (files really go to self.dir)
        return {"image": "E:/Images/Symchat", "video": "E:/Videos/Symchat"}.get(kind, "E:/Downloads/Symchat")


class Storage(QObject):
    """Settings > Storage: sizes of the app's own caches (fixed numbers here), and clearing them."""
    def __init__(self, log):
        super().__init__()
        self.log = log
        self.pictures = 2_400_000.0

    @Slot(result=float)
    def voiceBytes(self):
        return 0.0 if "CLEAR-VOICE" in self.log else 1_300_000.0

    @Slot(result=float)
    def pictureBytes(self):
        return self.pictures

    @Slot()
    def clearPictures(self):
        self.pictures = 0.0
        self.log.append("CLEAR-PICTURES")


class AudioCache(QObject):
    ready = Signal(str, str, arguments=["messageId", "url"])
    failed = Signal(str, str, arguments=["messageId", "reason"])

    def __init__(self, log=None):
        super().__init__()
        self.log = log if log is not None else []

    @Slot(str, result=str)
    def cached(self, mid):
        return ""

    @Slot(str)
    def fetch(self, mid):
        r = httpx.get(f"{BASE}/media/{httpx.URL(mid)}/audio".replace(f"{httpx.URL(mid)}", mid), headers={"X-Api-Key": STATE["key"]})
        if r.status_code == 200:
            p = Path(tempfile.gettempdir()) / "belle-voice.m4a"
            p.write_bytes(r.content)
            QTimer.singleShot(300, lambda: self.ready.emit(mid, QUrl.fromLocalFile(str(p)).toString()))
        else:
            reason = "Expired: open it on your main phone" if r.status_code == 410 else f"Download failed {r.status_code}"
            QTimer.singleShot(100, lambda: self.failed.emit(mid, reason))

    @Slot(str, result=bool)
    def busy(self, mid):
        return False

    @Slot()
    def clear(self):
        self.log.append("CLEAR-VOICE")


class Recorder(QObject):
    """Stands in for QtMultimediaKit: 'records' a tone with ffmpeg so the relay gets a real AAC file."""
    recordingChanged = Signal()
    durationChanged = Signal()
    failed = Signal(str, arguments=["reason"])
    limitReached = Signal(str, arguments=["path"])

    def __init__(self):
        super().__init__()
        self._rec, self._ms = False, 0
        self.discarded: list[str] = []
        self._tick = QTimer(self)
        self._tick.setInterval(100)
        self._tick.timeout.connect(self._step)

    def _step(self):
        self._ms += 100
        self.durationChanged.emit()

    @Property(bool, notify=recordingChanged)
    def recording(self):
        return self._rec

    @Property(int, notify=durationChanged)
    def duration(self):
        return self._ms

    @Slot(result=bool)
    def start(self):
        self._rec, self._ms = True, 0
        self._tick.start()
        self.recordingChanged.emit()
        self.durationChanged.emit()
        return True

    @Slot(result=str)
    def stop(self):
        self._tick.stop()
        secs = max(1, self._ms // 1000)
        self._rec = False
        self.recordingChanged.emit()
        p = Path(tempfile.gettempdir()) / f"belle-rec-{time.time_ns()}.m4a"
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", f"sine=frequency=260:duration={secs}",
                        "-ac", "1", "-c:a", "aac", str(p)], check=True)
        return str(p)

    @Slot()
    def cancel(self):
        self._tick.stop()
        if self._rec:
            self._rec = False
            self.recordingChanged.emit()

    @Slot(str)
    def discard(self, path):
        self.discarded.append(path)

    def hit_limit(self):
        """As Recorder::onDuration at 5 minutes: stops by itself and hands over the file."""
        self._ms = 300_000
        self.limitReached.emit(self.stop())


class Uploader(QObject):
    """The C++ Uploader: raw file bytes to /messages/voice or /messages/photo, plus the photo scan."""
    progress = Signal(str, "qint64", "qint64", arguments=["clientId", "sent", "total"])
    finished = Signal(str, int, str, arguments=["clientId", "status", "body"])
    photosReady = Signal("QVariantList", arguments=["photos"])

    def __init__(self, gallery: Path):
        super().__init__()
        self.gallery = gallery

    @Slot(str, str, str, str, str, str, result=str)
    def send(self, kind, path, chat, cid, caption, number):
        local = QUrl(path).toLocalFile() if path.startswith("file:") else path
        data = Path(local).read_bytes()
        params = {"chat": chat, "client_id": cid}
        if kind == "photo" and caption:
            params["caption"] = caption
        if number:
            params["number"] = number

        def go():
            self.progress.emit(cid, len(data) // 2, len(data))
            r = httpx.post(f"{BASE}/messages/{kind}", params=params, content=data,
                           headers={"X-Api-Key": STATE["key"], "Content-Type": "application/octet-stream"}, timeout=30)
            self.finished.emit(cid, r.status_code, r.text)
        QTimer.singleShot(400, go)
        return ""

    @Slot(str)
    def abort(self, cid):
        pass

    @Slot(str, result=bool)
    def busy(self, cid):
        return False

    @Slot(int)
    def recentPhotos(self, n):
        self.gallery.mkdir(parents=True, exist_ok=True)
        out = []
        for i in range(9):
            p = self.gallery / f"IMG_{i:04d}.jpg"
            if not p.exists():
                im = Image.new("RGB", (1600, 1200), (30 + 25 * i, 120 - 8 * i, 180 - 12 * i))
                ImageDraw.Draw(im).ellipse([500, 300, 1100, 900], fill=(250, 210 - 10 * i, 120))
                im.save(p, "JPEG", quality=80)
            out.append(QUrl.fromLocalFile(str(p)).toString())
        QTimer.singleShot(300, lambda: self.photosReady.emit(out))


# ----------------------------------------------------------------------------- relay with seeded data

def photo_bytes() -> bytes:
    im = Image.new("RGB", (1200, 900))
    d = ImageDraw.Draw(im)
    for y in range(900):
        d.line([(0, y), (1200, y)], fill=(40 + y // 6, 90 + y // 10, 160 - y // 8))
    d.ellipse([820, 120, 1020, 320], fill=(255, 220, 120))
    d.polygon([(0, 900), (380, 420), (760, 900)], fill=(30, 70, 50))
    d.polygon([(500, 900), (900, 500), (1200, 900)], fill=(45, 95, 65))
    b = io.BytesIO()
    im.save(b, "JPEG", quality=85)
    return b.getvalue()


def face_jpeg(group: bool) -> bytes:
    """A stand-in profile picture: soft background with a simple head-and-shoulders shape."""
    im = Image.new("RGB", (640, 640), (70, 120, 170) if group else (200, 140, 110))
    d = ImageDraw.Draw(im)
    for i, x in enumerate((150, 320, 490) if group else (320,)):
        c = (240, 220, 200) if (i % 2 == 0) else (120, 80, 60)
        d.ellipse([x - 90, 150, x + 90, 330], fill=c)
        d.ellipse([x - 160, 360, x + 160, 760], fill=(40, 60, 90) if group else (60, 90, 120))
    b = io.BytesIO()
    im.save(b, "JPEG", quality=85)
    return b.getvalue()


def qr_like_png() -> bytes:
    """Not a real code: a QR-looking pattern so the link screen shows something sized like one."""
    import random
    rnd = random.Random(7)
    n, cell = 29, 8
    im = Image.new("L", ((n + 8) * cell, (n + 8) * cell), 255)
    d = ImageDraw.Draw(im)
    for y in range(n):
        for x in range(n):
            finder = any(x0 <= x < x0 + 7 and y0 <= y < y0 + 7 for x0, y0 in ((0, 0), (n - 7, 0), (0, n - 7)))
            on = (finder and (x % 6 == 0 or y % 6 == 0 or (2 <= x % (n - 7 or 1) <= 4))) if finder else rnd.random() < 0.5
            if on:
                d.rectangle([(x + 4) * cell, (y + 4) * cell, (x + 5) * cell - 1, (y + 5) * cell - 1], fill=0)
    b = io.BytesIO()
    im.save(b, "PNG")
    return b.getvalue()


def voice_bytes() -> bytes:
    p = Path(tempfile.gettempdir()) / "belle-harness.ogg"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "sine=frequency=330:duration=4",
                    "-c:a", "libopus", "-b:a", "16k", str(p)], check=True)
    return p.read_bytes()


MILA, CREW, DAD, SAM = "31611111111@c.us", "120363041234@g.us", "31622222222@c.us", "31633333333@c.us"
OLD = "31677777777@c.us"  # archived in WhatsApp


def video_bytes() -> bytes | None:
    """A 2-second test clip, or None when this ffmpeg cannot make one (the card then shows its placeholder)."""
    out = Path(tempfile.mkdtemp(prefix="belle-vid-")) / "clip.mp4"
    try:
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=25",
                        "-f", "lavfi", "-i", "sine=frequency=330", "-t", "2", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                        "-c:a", "aac", "-shortest", str(out)], check=True, timeout=60)
        return out.read_bytes()
    except (OSError, subprocess.SubprocessError):
        return None


def preview_net() -> preview.Fetcher:
    """Link previews without the internet: one fake site with a page and a picture."""
    page = (b"<html><head><meta property='og:title' content='Pizzeria Napoli: menu and opening hours'>"
            b"<meta property='og:description' content='Wood-fired pizza in the old town since 1987.'>"
            b"<meta property='og:image' content='/pic.jpg'></head></html>")

    async def resolve(host, port):
        return ["93.184.216.34"]

    def site(request):
        if request.url.path == "/pic.jpg":
            return httpx.Response(200, content=photo_bytes(), headers={"content-type": "image/jpeg"})
        return httpx.Response(200, content=page, headers={"content-type": "text/html"})
    return preview.Fetcher(resolve=resolve, transport=httpx.MockTransport(site))


def m(mid, chat, body, ts, me=False, type_="text", **kw):
    return {"id": mid, "from": "me@c.us" if me else chat, "to": chat if me else "me@c.us", "chatId": chat, "body": body,
            "type": type_, "timestamp": ts, "fromMe": me, "isGroup": chat.endswith("@g.us"),
            "kind": "group" if chat.endswith("@g.us") else "individual", **kw}


def add_key(app, key):
    """The phone's C++ network layer adds X-Api-Key. A Python NAM factory would be called from Qt's loader
    threads and deadlock on the GIL, so here the relay side adds the header to keyless requests instead."""
    async def wrapped(scope, receive, send):
        if scope["type"] == "http" and not any(k == b"x-api-key" for k, _ in scope["headers"]):
            scope = dict(scope, headers=list(scope["headers"]) + [(b"x-api-key", (STATE["key"] or key).encode())])
        await app(scope, receive, send)
    return wrapped


class Relay:
    def __init__(self, tmp: Path, linked: bool, signup: str = "invite"):
        self.fake = fake_openwa.FakeState()
        self.has_clip = False
        self.fake.qr_png = qr_like_png()
        self.fake.pictures = {MILA: "https://pps.whatsapp.net/mila.jpg", CREW: "https://pps.whatsapp.net/crew.jpg"}

        def cdn(request):  # stands in for WhatsApp's picture CDN
            return httpx.Response(200, content=face_jpeg("crew" in str(request.url)), headers={"content-type": "image/jpeg"})
        self.wa = OpenWA("http://openwa/api", fake_openwa.KEY, transport=httpx.ASGITransport(app=fake_openwa.build(self.fake)),
                         picture_transport=httpx.MockTransport(cdn))
        self.db = DB(tmp / "relay.db")
        self.settings = Settings("http://openwa/api", fake_openwa.KEY, "http://relay:8080", tmp, False, 25.0, signup=signup)
        self.app = create_app(self.settings, wa=self.wa, db=self.db, previewer=preview_net())
        self.key = self.db.issue("harness")
        self.uid = self.db.user_by_name("harness")["id"]
        STATE["key"] = self.key
        self.server = uvicorn.Server(uvicorn.Config(add_key(self.app, self.key), host="127.0.0.1", port=PORT, log_level="warning",
                                                  loop="asyncio", http="h11"))  # uvloop logs Qt-aborted image loads as errors
        self.thread = threading.Thread(target=self.server.run, daemon=True)
        self.thread.start()
        for _ in range(100):
            try:
                httpx.get(f"{BASE}/health")
                break
            except httpx.HTTPError:
                time.sleep(0.05)
        if linked:
            self.link()

    def h(self):
        return {"X-Api-Key": self.key}

    def hook(self, event, data):
        u = self.db.user(self.uid)
        body = json.dumps({"event": event, "timestamp": "x", "sessionId": u["session_id"], "idempotencyKey": "k",
                           "deliveryId": f"d{time.time_ns()}", "data": data}).encode()
        sig = "sha256=" + hmac.new(u["hook_secret"].encode(), body, sha256).hexdigest()
        return httpx.post(f"{BASE}/hook/{self.uid}", content=body, headers={"X-OpenWA-Signature": sig, "Content-Type": "application/json"})

    def link(self):
        httpx.post(f"{BASE}/link/start", headers=self.h(), json={})
        time.sleep(0.2)
        sid = self.db.user(self.uid)["session_id"]
        self.fake.sessions[sid]["status"] = "ready"
        self.hook("session.status", {"sessionId": sid, "status": "ready"})
        now = int(time.time())
        self.fake.chats[sid] = [
            {"id": MILA, "name": "Mila Jansen", "isGroup": False, "kind": "individual", "unreadCount": 2, "timestamp": now - 300,
             "lastMessage": "Are you coming tonight?", "lastMessageType": "text", "archived": False, "pinned": False, "muted": False},
            {"id": CREW, "name": "Weekend crew", "isGroup": True, "kind": "group", "unreadCount": 5, "timestamp": now - 3600,
             "lastMessage": "", "lastMessageType": "image", "archived": False, "pinned": False, "muted": False},
            {"id": SAM, "name": "Sam", "isGroup": False, "kind": "individual", "unreadCount": 0, "timestamp": now - 90000,
             "lastMessage": "", "lastMessageType": "voice", "archived": False, "pinned": False, "muted": False},
            {"id": DAD, "name": "Dad", "isGroup": False, "kind": "individual", "unreadCount": 1, "timestamp": now - 200000,
             "lastMessage": "Call me when you can", "lastMessageType": "text", "archived": False, "pinned": False, "muted": True},
            {"id": "31644444444@c.us", "name": "", "isGroup": False, "kind": "individual", "unreadCount": 0, "timestamp": now - 900000,
             "lastMessage": "Thanks!", "lastMessageType": "text", "archived": False, "pinned": False, "muted": False},
            {"id": OLD, "name": "Old flatmates", "isGroup": False, "kind": "individual", "unreadCount": 3,
             "timestamp": now - 400000, "lastMessage": "Who still has the spare key?", "lastMessageType": "text",
             "archived": True, "pinned": False, "muted": False},
        ]
        y = now - 86400
        self.fake.history[(sid, MILA)] = [
            m("h1", MILA, "Hey! Did you get the tickets?", y, False),
            m("h2", MILA, "Yes, two for Saturday", y + 60, True),
            m("h3", MILA, "", y + 120, False, "image", media={"mimetype": "image/jpeg"}),
            m("h4", MILA, "That's the view from the venue. Not bad right? It's a bit of a walk from the station, "
                          "so leave a bit earlier than you'd think.", y + 180, False),
            m("h5", MILA, "", y + 240, True, "voice", media={"mimetype": "audio/ogg; codecs=opus"}),
            m("h6", MILA, "Haha ok", now - 600, True),
            m("h7", MILA, "Are you coming tonight?", now - 300, False),
            m("h7b", MILA, "Bring a jacket, it gets cold", now - 280, False),
        ]
        self.fake.history[(sid, CREW)] = [
            m("g1", CREW, "Who's bringing the speaker?", now - 7200, False, author="31655555555@c.us", contact={"pushName": "Jonas"}),
            m("g2", CREW, "Me", now - 7100, True),
            m("g3", CREW, "", now - 3600, False, "sticker", author="31666666666@c.us", contact={"pushName": "Priya"},
              media={"mimetype": "image/webp"}),
            m("g4", CREW, "@31600000000 can you bring the cables? @31666666666 has the speaker", now - 3500, False,
              author="31655555555@c.us", contact={"pushName": "Jonas"},
              mentionedIds=["31600000000@c.us", "31666666666@c.us"]),
        ]
        self.db.x("UPDATE users SET phone=? WHERE id=?", ("31600000000", self.uid))  # this account, for mentions
        self.fake.groups[CREW] = {  # W6 group info, in OpenWA's GroupInfo shape
            "id": CREW, "name": "Weekend crew", "description": "Saturday plans, lifts and who brings what.",
            "createdAt": now - 400 * 86400, "isAnnounce": False,
            "participants": [
                {"id": "31655555555@c.us", "number": "31655555555", "name": "Jonas", "isAdmin": True, "isSuperAdmin": True},
                {"id": "31666666666@c.us", "number": "31666666666", "name": "Priya", "isAdmin": True, "isSuperAdmin": False},
                {"id": "31600000000@c.us", "number": "31600000000", "isAdmin": False, "isSuperAdmin": False},
                {"id": MILA, "number": MILA.split("@")[0], "name": "Mila", "isAdmin": False, "isSuperAdmin": False},
                {"id": "31677777777@c.us", "number": "31677777777", "isAdmin": False, "isSuperAdmin": False},
            ]}
        # W5 kinds, in Sam's chat (the chat list does not change)
        self.fake.history[(sid, SAM)] = [
            m("mv1", SAM, "", y, False, "video", media={"mimetype": "video/mp4", "sizeBytes": 812_000, "seconds": 2}),
            m("mg1", SAM, "", y + 30, True, "video", gifPlayback=True, media={"mimetype": "video/mp4", "sizeBytes": 90_000}),
            m("md1", SAM, "", y + 60, False, "document",
              media={"mimetype": "application/pdf", "filename": "Tickets Saturday.pdf", "sizeBytes": 241_000}),
            m("md2", SAM, "", y + 75, False, "document",
              media={"mimetype": "application/vnd.symbian.install", "filename": "Free WiFi.sisx", "sizeBytes": 9_000}),
            m("ml1", SAM, "", y + 90, False, "location",
              location={"latitude": 52.3731, "longitude": 4.8926, "description": "Dam Square", "address": "Amsterdam"}),
            m("mc1", SAM, "BEGIN:VCARD\nVERSION:3.0\nFN:Noor Bakker\nTEL;type=CELL:+31 6 1234 5678\nEND:VCARD", y + 120,
              True, "vcard"),
            m("mp1", SAM, "", y + 150, False, "poll",
              poll={"name": "Dinner Friday?", "options": ["Pizza", "Sushi", "Cook at home"], "allowMultipleAnswers": False}),
            m("mo1", SAM, "", y + 180, False, "image", isViewOnce=True, media={"mimetype": "image/jpeg"}),
            m("me1", SAM, "This chat has disappearing messages on", y + 210, False, ephemeralDuration=604800),
        ]
        clip = video_bytes()
        self.has_clip = bool(clip)
        if clip:
            self.fake.media["mv1"] = (clip, "video/mp4")
            self.fake.media["mg1"] = (clip, "video/mp4")
        self.fake.media["md1"] = (b"%PDF-1.4 harness ticket", "application/pdf")
        self.fake.media["md2"] = (b"not really an installer", "application/vnd.symbian.install")
        self.fake.media["h3"] = (photo_bytes(), "image/jpeg")
        self.fake.media["h5"] = (voice_bytes(), "audio/ogg")
        st = io.BytesIO()
        sticker = Image.new("RGBA", (512, 512), (0, 0, 0, 0))
        ImageDraw.Draw(sticker).ellipse([40, 40, 472, 472], fill=(255, 200, 40, 255))
        ImageDraw.Draw(sticker).arc([150, 180, 362, 380], 20, 160, fill=(80, 40, 0, 255), width=24)
        sticker.save(st, "WEBP")
        self.fake.media["g3"] = (st.getvalue(), "image/webp")
        httpx.get(f"{BASE}/chats", headers=self.h())

    def incoming(self, chat, body, author=None, name=None):
        extra = {"author": author, "contact": {"pushName": name}} if author else {}
        return self.hook("message.received", m(f"live{time.time_ns()}", chat, body, int(time.time()), False, **extra))

    def typing(self, chat, state="composing", who=None):
        return self.hook("presence.update", {"chatId": chat, "participants": [{"id": who or chat, "state": state}]})

    def adopt_signup(self):
        """The phone signed itself up: from now on the harness acts for that user."""
        u = self.db.one("SELECT * FROM users WHERE open_signup=1 ORDER BY id DESC LIMIT 1")
        self.uid, self.key = u["id"], STATE["key"]

    def ack_all(self, status):
        for s in self.fake.sent:
            self.hook("message.ack", {"id": s["id"], "messageId": s["id"], "status": status, "ack": 3, "chatId": s["chatId"]})


# ----------------------------------------------------------------------------- scenarios

class Harness:
    def __init__(self, out: Path, scenario: str):
        self.out = out
        self.scenario = scenario
        self.log: list[str] = []
        self.tmp = Path(tempfile.mkdtemp(prefix="belle-ui-"))
        self.relay = Relay(self.tmp / "relay", linked=scenario in ("main", "check", "media", "groups", "notify"), signup="open" if scenario == "open" else "invite")
        self.app = QGuiApplication.instance() or QGuiApplication(sys.argv)
        # Qt's own stderr goes to a file. A Python message handler would be called from Qt's loader threads
        # while the main thread holds the GIL inside QQmlExpression.evaluate(): a deadlock.
        os.environ["QT_MESSAGE_PATTERN"] = "%{if-warning}WARN%{endif}%{if-critical}ERROR%{endif}%{if-fatal}FATAL%{endif}%{if-info}INFO%{endif}%{if-debug}INFO%{endif} %{message}"
        self.qtlog = self.tmp / "qt.log"
        self._saved_err = os.dup(2)
        if not os.environ.get("HARNESS_LIVE"):
            os.dup2(os.open(self.qtlog, os.O_WRONLY | os.O_CREAT | os.O_TRUNC), 2)
        main = prepare_qml(self.tmp / "app")
        self.view = QQuickView()
        eng = self.view.engine()
        eng.addImportPath(str(Path(__file__).parent / "mock"))
        eng.setOfflineStoragePath(str(self.tmp / "storage"))
        self.config = Config(configured=scenario not in ("welcome", "open", "pair"))
        self.platform = Platform(self.log)
        self.view.installEventFilter(self.platform)
        self.audio = AudioCache(self.log)
        self.downloads = Downloads(self.log)
        self.recorder = Recorder()
        self.uploader = Uploader(self.tmp / "gallery")
        ctx = eng.rootContext()
        ctx.setContextProperty("config", self.config)
        ctx.setContextProperty("platform", self.platform)
        ctx.setContextProperty("audioCache", self.audio)
        ctx.setContextProperty("downloads", self.downloads)
        ctx.setContextProperty("recorder", self.recorder)
        ctx.setContextProperty("uploader", self.uploader)
        self.storage = Storage(self.log)
        ctx.setContextProperty("storage", self.storage)
        ctx.setContextProperty("platformStyle", {
            "fontFamilyRegular": "Helvetica", "fontSizeLarge": 22, "fontSizeMedium": 20, "fontSizeSmall": 16,
            "paddingSmall": 4, "paddingMedium": 8, "paddingLarge": 12, "borderSizeMedium": 20, "graphicSizeSmall": 32,
            "colorNormalLight": "#FFFFFF", "colorNormalMid": "#A6A6A6", "colorNormalDark": "#4D4D4D",
            "colorNormalLink": "#5EA6FF", "colorBackground": "#000000",
        })
        self.view.setResizeMode(QQuickView.SizeRootObjectToView)
        self.view.resize(360, 640)
        if scenario in ("main", "notify"):  # a phone that is already linked: it starts on the chats, not the link screen
            # Seeded before the app loads: starting it twice stalls this harness's network.
            seed = main.with_name("_seed.qml")
            marker = f"linked:{self.config.relayUrl}#{self.config.accountTag}"  # as main.qml's linkedKey()
            seed.write_text('import QtQuick 2.15\nimport "js/Store.js" as Store\n'
                            f'Item {{ Component.onCompleted: Store.set({json.dumps(marker)}, "1") }}\n')
            self.view.setSource(QUrl.fromLocalFile(str(seed)))
        self.view.setSource(QUrl.fromLocalFile(str(main)))
        self.view.show()
        self.steps: list[tuple[int, callable]] = []
        self.shots: list[str] = []

    # helpers: everything is driven through JS evaluated in the app's own QML scopes
    def root(self):
        return self.view.rootObject()

    def js(self, expr, obj=None):
        from PySide6.QtQml import QQmlEngine, QQmlExpression
        obj = obj or self.root()
        e = QQmlExpression(QQmlEngine.contextForObject(obj), obj, expr)
        v = e.evaluate()
        if isinstance(v, tuple):  # some PySide6 versions return (value, isUndefined)
            v = v[0]
        if e.hasError():
            self.log.append(f"HARNESS-ERROR js {expr!r}: {e.error().toString()}")
        return v

    def page(self):
        self._n = getattr(self, "_n", 0) + 1
        name = f"harness-page-{self._n}"
        self.js(f"app.pageStack.currentPage.objectName = '{name}'")
        return self.root().findChild(QObject, name)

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

    def mouse(self, kind, x, y):
        """A real mouse event at window coordinates, so gestures go through the QML MouseAreas."""
        types = {"press": QEvent.Type.MouseButtonPress, "move": QEvent.Type.MouseMove, "release": QEvent.Type.MouseButtonRelease}
        held = Qt.MouseButton.NoButton if kind == "release" else Qt.MouseButton.LeftButton
        button = Qt.MouseButton.NoButton if kind == "move" else Qt.MouseButton.LeftButton
        pos = QPointF(x, y)
        QGuiApplication.sendEvent(self.view, QMouseEvent(types[kind], pos, pos, self.view.mapToGlobal(pos),
                                                         button, held, Qt.KeyboardModifier.NoModifier))

    def swipe_from(self, t, find, dx, shot=None, then=None):
        """From t ms: wait for the bubble `find` (JS giving [x, y] in the window), press on it, drag dx to
        the right in steps, optionally screenshot before letting go, then release."""
        def attempt(tries):
            xy = self.pjs(find)
            if hasattr(xy, "toVariant"):
                xy = xy.toVariant()
            if not xy:
                if tries > 0:
                    QTimer.singleShot(250, lambda: attempt(tries - 1))
                else:
                    self.log.append("HARNESS-ERROR swipe: no bubble found")
                return
            x, y = float(xy[0]), float(xy[1])
            self.mouse("press", x, y)
            for k in range(1, 9):
                QTimer.singleShot(40 * k, lambda k=k: self.mouse("move", x + dx * k / 8, y + k / 4))
            if shot:
                QTimer.singleShot(420, lambda: self.shot(shot))
            def release():
                self.mouse("release", x + dx, y + 2)
                if then:
                    QTimer.singleShot(140, self._safe(then))
            QTimer.singleShot(460, release)
        self.at(t, lambda: attempt(12))

    def check(self, ok, why):
        if not ok:
            self.log.append(f"HARNESS-ERROR check failed: {why}")

    def at(self, ms, fn):
        self.steps.append((ms, fn))

    def run(self):
        s = self.scenario
        say = lambda text: f"composer.text = {json.dumps(text)}; send()"
        if s == "main":
            self.at(1800, lambda: self.shot("01-chats"))
            self.at(2000, lambda: self.pjs("openChat(app.chats.get(0).chatId, null)"))
            self.at(3800, lambda: self.shot("02-conversation"))
            self.at(4000, lambda: self.pjs(say("On my way, 10 min!")))
            self.at(4500, lambda: self.shot("03-sending"))
            self.at(4800, lambda: self.relay.ack_all("read"))
            self.at(5200, lambda: self.relay.incoming(MILA, "Great, see you there"))
            self.at(6200, lambda: self.shot("04-read-and-incoming"))
            self.at(6400, lambda: self.pjs(say("quick one")))
            self.at(6700, lambda: self.pjs(say("and another")))
            self.at(7400, lambda: self.shot("05-slow-down"))
            self.at(7600, lambda: self.js("toggleVoice('h5')"))
            self.at(9200, lambda: self.shot("06-voice"))
            self.at(9400, lambda: self.js("app.pageStack.push(Qt.resolvedUrl('ImageViewerPage.qml'), {msgId: 'h3'})"))
            self.at(11000, lambda: self.shot("07-photo"))
            self.at(11200, lambda: self.js("app.pageStack.pop()"))
            # voice note: tap the mic, talk, tap send
            self.at(12000, lambda: self.pjs("startRecording()"))
            self.at(14000, lambda: self.shot("11-recording"))
            self.at(14200, lambda: self.pjs("sendRecording()"))
            self.at(14450, lambda: self.shot("12-voice-sending"))
            self.at(15400, lambda: self.shot("13-voice-sent"))
            # photo: attach, pick, caption, send
            self.at(15600, lambda: self.pjs("var p = pageStack.push(Qt.resolvedUrl('PhotoPickerPage.qml'), "
                                            "{chatId: chatId, chatName: chatName}); p.picked.connect(sendPicked)"))
            self.at(16800, lambda: self.shot("14-photo-picker"))
            self.at(16900, lambda: self.pjs("chosen = photoModel.get(2).url; caption.text = 'Sunset from the roof'"))
            self.at(18000, lambda: self.shot("15-photo-caption"))
            self.at(18200, lambda: self.pjs("picked(chosen, caption.text); pageStack.pop()"))
            self.at(18450, lambda: self.shot("16-photo-sending"))
            self.at(22000, lambda: self.relay.ack_all("delivered"))
            self.at(23000, lambda: self.shot("17-media-sent"))
            if os.environ.get("HARNESS_DUMP"):  # debugging aid: the chat's rows as the page sees them
                self.at(23050, lambda: print("ROWS", self.pjs("var o=[];for(var i=0;i<msgs.count;i++){var r=msgs.get(i);"
                                                               "o.push([r.msgId,r.type,r.ack,r.localPath,r.body].join('|'))};o.join('\\n')"),
                                             "\nSENT", [(x.get("path"), x.get("id")) for x in self.relay.fake.sent], file=sys.__stdout__))
            self.at(23200, lambda: self.js("app.pageStack.pop()"))
            self.at(23400, lambda: self.relay.incoming(CREW, "Pizza after?", "31655555555@c.us", "Jonas"))
            self.at(24400, lambda: self.shot("08-chats-after"))
            self.at(24600, lambda: self.pjs("openChat(app.chats.get(0).chatId, null)"))
            self.at(25600, lambda: self.relay.typing(CREW, "composing", "31655555555@c.us"))
            self.at(26200, lambda: self.shot("09-group"))
            self.at(26400, lambda: self.js("app.pageStack.push(Qt.resolvedUrl('SettingsPage.qml'))"))
            self.at(27200, lambda: self.shot("10-settings"))
            # typing in the chat list, search, filters, mark unread
            self.at(27400, lambda: self.js("app.pageStack.pop(); app.pageStack.pop()"))
            self.at(27800, lambda: self.relay.typing(MILA))
            self.at(28400, lambda: self.shot("18-typing-in-list"))
            self.at(28600, lambda: self.pjs("openSearch(); searchField.text = 'pizza'"))
            self.at(29800, lambda: self.shot("19-search"))
            self.at(30000, lambda: self.pjs("closeSearch(); app.markUnread(" + json.dumps(SAM) + "); filter = 'unread'"))
            self.at(30700, lambda: self.shot("20-unread-filter"))
            self.at(30900, lambda: self.pjs("filter = 'all'; openChat(" + json.dumps(MILA) + ", null)"))
            self.at(31900, lambda: self.relay.typing(MILA, "recording"))
            self.at(32500, lambda: self.shot("21-typing-in-chat"))
            self.at(32550, lambda: self.check(self.pjs("atBottom") is True, "at the newest message the jump button should be hidden"))
            self.at(32700, lambda: self.pjs("composer.text = 'Hel'"))
            self.at(33400, lambda: self.check(any(s[2] == "typing" for s in self.relay.fake.chat_states),
                                              f"no typing sent to WhatsApp: {self.relay.fake.chat_states}"))
            self.at(33500, lambda: self.check(self.relay.fake.unread != [], "mark unread never reached WhatsApp"))
            self.at(33600, lambda: self.pjs("app.enterSendsPref = false; composer.text = 'Hello'; "
                                           "composer.forceActiveFocus(); composer.cursorPosition = 2"))
            self.at(33700, lambda: QTest.keyClick(self.view, Qt.Key.Key_Return))
            self.at(33800, lambda: self.check(self.pjs("composer.text") == "He\nllo", "Enter should insert a newline"))
            self.at(33900, lambda: self.pjs("app.enterSendsPref = true; composer.text = 'Middle'; composer.cursorPosition = 2"))
            self.at(34000, lambda: QTest.keyClick(self.view, Qt.Key.Key_Enter))
            self.at(34200, lambda: self.check(self.pjs("composer.text") == "", "Enter in the middle should send"))
            # a message search hit opens its chat at that message
            self.at(34400, lambda: self.js("app.pageStack.pop()"))
            self.at(35000, lambda: self.pjs("openSearch(); searchField.text = 'pizza'"))
            self.at(36300, lambda: self.pjs("for (var i = 0; i < view.count; i++) if (view.get(i).msgId) "
                                            "{ openChat(view.get(i).chatId, view.get(i)); break; }"))
            self.at(37300, lambda: self.shot("22-search-hit-opened"))
            self.at(37400, lambda: self.check(self.pjs("selectedMessageId !== '' && indexOf(selectedMessageId) >= 0") is True,
                                              "the search hit's chat did not open at that message"))
            # scrolled up when a message arrives: the jump button counts it
            self.at(37600, lambda: self.js("app.pageStack.pop()"))
            self.at(38000, lambda: self.pjs("closeSearch(); openChat(" + json.dumps(MILA) + ", null)"))
            self.at(39000, lambda: self.pjs("list.positionViewAtBeginning()"))
            self.at(39400, lambda: self.relay.incoming(MILA, "Are you still up?"))
            self.at(40400, lambda: self.shot("23-jump-to-latest"))
            self.at(40500, lambda: self.check(self.pjs("newBelow") == 1, "the jump button should count 1 new message"))
            # a search that finds nothing
            self.at(40600, lambda: self.js("app.pageStack.pop()"))
            self.at(41000, lambda: self.pjs("openSearch(); searchField.text = 'zebra crossing'"))
            self.at(42200, lambda: self.shot("24-search-nothing-found"))
            self.at(42300, lambda: self.pjs("closeSearch()"))
            # reply by swiping a bubble right, react, edit, the long-press menu, forward, unsend
            # the lowest incoming bubble on screen, as a point in the window (left side, where their bubbles are)
            last_in = ("(function () { if (!loaded || list.moving) return null;"
                       " for (var y = list.height - 20; y > 0; y -= 8) {"
                       " var i = list.indexAt(40, list.contentY + y);"
                       " if (i >= 0 && !msgs.get(i).me && msgs.get(i).type === 'text') {"
                       " var p = list.mapToItem(app, 40, y); return [p.x, p.y]; } } })()")
            last_mine = "(function () { for (var i = msgs.count - 1; i >= 0; i--) if (msgs.get(i).me) return i; })()"
            # the earlier part of the run used up the send budget on purpose; start this part fresh
            self.at(42400, lambda: self.relay.db.x("DELETE FROM sends WHERE user_id=?", (self.relay.uid,)))
            self.at(42500, lambda: self.pjs("openChat(" + json.dumps(MILA) + ", null)"))
            def after_swipe():
                replied = self.pjs("!!replyId") is True
                self.check(replied, "swiping a bubble should start a reply")
                if not replied:
                    return
                self.pjs("composer.text = 'Yes, still up'")
                self.shot("26-reply-bar")
                self.pjs("send()")

                def after(ms, fn):
                    QTimer.singleShot(ms, self._safe(fn))

                after(1000, lambda: self.check(self.relay.fake.sent[-1].get("quotedMessageId", "").startswith("live"),
                                                  f"the reply should quote the message: {self.relay.fake.sent[-1]}"))
                after(1100, lambda: self.shot("27-reply-sent"))
                after(2100, lambda: self.pjs("var i = " + last_mine + "; for (var y = list.height - 4; y > 0; y -= 4)"
                                                " if (list.indexAt(200, list.contentY + y) === i) reactY = list.mapToItem(page, 0, y).y;"
                                                " reactY -= 40; reactId = msgs.get(i).msgId"))
                after(3800, lambda: self.shot("28-react-picker"))
                after(3820, lambda: self.pjs("reactPicker.full = true"))
                after(4350, lambda: self.shot("28b-react-all"))
                after(3850, lambda: self.check(self.pjs("reactPicker.opacity === 1") is True,
                                                  "picker should be open: " + str(self.pjs("reactIndex + ' of ' + msgs.count"))))
                after(4500, lambda: self.pjs("reactPicker.pick('\\u2764\\uFE0F')"))
                after(4700, lambda: self.relay.hook("message.reaction", {
                    "messageId": self.relay.fake.sent[-1]["id"], "chatId": MILA, "reaction": "\U0001F984", "senderId": MILA}))
                after(5400, lambda: self.shot("29-reactions"))
                after(5500, lambda: self.check(self.relay.fake.actions and self.relay.fake.actions[-1]["path"] == "react",
                                                  "the reaction never reached WhatsApp"))
                after(7800, lambda: self.relay.db.x("DELETE FROM sends WHERE user_id=?", (self.relay.uid,)))  # queued sends from earlier caught up
                after(7900, lambda: self.pjs("startEdit(" + last_mine + ")"))
                after(8350, lambda: self.shot("30-editing"))
                after(8800, lambda: self.pjs("composer.text = 'Yes, still up! Call?'; send()"))
                after(9600, lambda: self.check(self.relay.fake.actions[-1]["path"] == "edit", "the edit never reached WhatsApp"))
                after(9700, lambda: self.shot("31-edited"))
                after(9800, lambda: self.pjs("menuId = msgs.get(" + last_mine + ").msgId; menuNow = new Date().getTime() / 1000; messageMenu.open()"))
                after(10300, lambda: self.shot("32-message-menu"))
                after(10400, lambda: self.pjs("messageMenu.close(); forward(" + last_mine + ")"))
                after(11300, lambda: self.shot("33-forward-to"))
                after(13100, lambda: self.pjs("forwardTo(" + json.dumps(SAM) + ", 'Sam')"))
                after(14100, lambda: self.check(self.relay.fake.sent[-1].get("path") == "forward", "the forward never reached WhatsApp"))
                after(14200, lambda: self.check(self.pjs("chatId") == MILA, "forwarding should return to the chat"))
                after(17500, lambda: self.pjs("deleteForEveryone(msgs.get(" + last_mine + ").msgId)"))
                after(18300, lambda: self.shot("34-deleted-for-everyone"))
                after(18400, lambda: self.check(self.relay.fake.actions[-1].get("forEveryone") is True, "unsend never reached WhatsApp"))
                # the server's kill switch (admin sends off): the message waits, the banner says why
                after(18600, lambda: self.relay.db.set_meta("sends", "off"))
                after(18700, lambda: self.pjs(say("held for now")))
                # the phone spaces its own sends; give the outbox time to try and hear "paused"
                after(23000, lambda: self.shot("35-sending-paused"))
                after(23100, lambda: self.check(self.pjs("slowDown") == "Sending paused by the server",
                                                "a paused server should say so in the chat"))
                after(23200, lambda: self.relay.db.set_meta("sends", "on"))

                # archived chats, last: they leave the conversation
                after(23600, lambda: self.js("app.pageStack.pop(null)"))
                after(24400, lambda: self.check(self.js("app.archived.count === 1 && app.chatById('%s') !== null" % OLD) is True,
                                                  "the archived chat should be in the archived list"))
                after(24500, lambda: self.pjs("closeSearch(); filter = 'all'"))
                after(24700, lambda: self.pjs("openArchived()"))
                after(25600, lambda: self.shot("35-archived"))
                after(25700, lambda: self.log.append("BEFORE-ARCHIVED-MESSAGE"))
                after(25800, lambda: self.relay.incoming(OLD, "anyone?"))
                after(27100, lambda: self.check(
                    not any("Old flatmates" in l for l in self.log if l.startswith("NOTIFY")), "archived chats must not notify"))
                after(27200, lambda: self.check(self.js("app.archived.count === 1") is True, "a new message must not unarchive"))
                after(27300, lambda: self.shot("36-archived-new-message"))
                after(27500, lambda: self.js("app.pageStack.pop()"))
                after(28100, lambda: self.pjs("openSearch(); query = 'flatmates'"))
                after(29100, lambda: self.shot("37-search-finds-archived"))
                after(29200, lambda: self.pjs("filter = 'unread'"))
                after(29800, lambda: self.check(self.pjs("view.count") == 0, "Unread must leave archived chats out"))
                after(29900, lambda: self.pjs("filter = 'all'; closeSearch()"))
                after(30100, lambda: self.js("app.archived.clear()"))
                after(30200, lambda: self.relay.incoming(OLD, "still there?"))
                after(31500, lambda: self.check(
                    not any("still there?" in l for l in self.log if l.startswith("NOTIFY")),
                    "an archived chat the phone has not listed must not notify"))

            self.swipe_from(43800, last_in, 110, shot="25-swiping", then=after_swipe)
            end = 80000
        elif s == "media":  # W5: video, GIF, document, location, contact, poll, view-once, mention, link preview
            row_of = lambda mid: f"(function(){{for(var i=0;i<msgs.count;i++) if(msgs.get(i).msgId==='{mid}') return msgs.get(i); return null}})()"
            self.at(1800, lambda: self.pjs(f"openChat('{SAM}', null)"))
            self.at(4200, lambda: self.pjs("list.positionViewAtBeginning()"))
            self.at(4700, lambda: self.shot("01-video-gif-document"))
            self.at(4800, lambda: self.check(self.pjs(row_of("mv1") + ".kind") == "video", "video kind reaches the phone"))
            self.at(4900, lambda: self.check(self.pjs(row_of("mo1") + ".kind") == "viewonce", "view once stays a label"))
            self.at(5000, lambda: self.pjs("list.positionViewAtEnd()"))
            self.at(5600, lambda: self.shot("02-location-contact-poll"))
            # a fresh link: the relay reads the page and the card follows
            self.at(5800, lambda: self.relay.incoming(SAM, "Booked us a table https://napoli.example/menu"))
            self.at(7800, lambda: self.pjs("list.positionViewAtEnd()"))
            self.at(8200, lambda: self.shot("03-link-preview"))
            self.at(8300, lambda: self.check(bool(self.pjs("msgs.get(msgs.count - 1).preview")), "link preview card arrived"))
            # tap the video: downloaded, then handed to the phone's player
            self.at(8500, lambda: self.js("app.openMedia('mv1', 'video', '')"))
            self.at(8700, lambda: self.pjs("list.positionViewAtBeginning()"))
            self.at(8800, lambda: self.shot("04-video-downloading"))
            self.at(10500, lambda: self.check(any(l.startswith("OPEN-FILE mv1") for l in self.log) if self.relay.has_clip
                                              else "Not available" in str(self.js("toast.text")), "video handed off"))
            self.at(10600, lambda: self.js("app.openMedia('md1', 'file', 'Tickets Saturday.pdf')"))
            self.at(12000, lambda: self.check(any(l == "OPEN-FILE Tickets Saturday.pdf" for l in self.log),
                                              "document saved and opened"))
            # a document the sender named like an installer: saved under a harmless name, never opened
            self.at(12050, lambda: self.js("app.openMedia('md2', 'file', 'Free WiFi.sisx')"))
            self.at(13000, lambda: self.check(not any("OPEN-FILE Free WiFi" in l for l in self.log)
                                              and (self.downloads.dir / "Free WiFi.sisx.download").exists()
                                              and "can install software" in str(self.js("toast.text")),
                                              "an installer is saved as .download and not opened"))
            self.at(13100, lambda: self.js("app.pageStack.pop()"))
            self.at(13900, lambda: self.pjs(f"openChat('{CREW}', null)"))
            self.at(16000, lambda: self.pjs("list.positionViewAtEnd()"))
            self.at(16500, lambda: self.shot("05-mention"))
            self.at(16600, lambda: self.check(self.pjs(row_of("g4") + ".mentionsMe") is True, "mention of me is flagged"))
            end = 17500
        elif s == "groups":  # W6: group info, starring, the starred list, a search hit deep in a long message
            row_of = lambda mid: f"(function(){{for(var i=0;i<msgs.count;i++) if(msgs.get(i).msgId==='{mid}') return i; return -1}})()"
            self.at(1800, lambda: self.pjs(f"openChat('{CREW}', null)"))
            self.at(3600, lambda: self.pjs("openGroupInfo()"))
            self.at(5200, lambda: self.shot("01-group-info"))
            self.at(5300, lambda: self.check(self.pjs("members.count") == 5 and self.pjs("members.get(0).name") == "Jonas"
                                             and self.pjs("members.get(members.count - 1).name") == "You",
                                             "group info lists admins first and this account last"))
            self.at(5400, lambda: self.check(self.relay.fake.actions == [] and self.relay.fake.sent == [],
                                             "group info must not change the group"))
            self.at(5500, lambda: self.js("app.pageStack.pop()"))
            self.at(6000, lambda: self.pjs("toggleStar(" + row_of("g4") + ")"))
            self.at(6300, lambda: self.pjs("list.positionViewAtEnd()"))
            self.at(6900, lambda: self.shot("02-starred-bubble"))
            self.at(7000, lambda: self.check(self.relay.db.one("SELECT starred FROM messages WHERE id='g4'")["starred"] > 0,
                                             "the star reached the relay"))
            self.at(7050, lambda: self.check(self.relay.fake.sent == [], "starring is not a send"))
            self.at(7100, lambda: self.pjs("menuId = 'g4'; menuNow = new Date().getTime() / 1000; messageMenu.open()"))
            self.at(7700, lambda: self.shot("03-menu-unstar"))
            self.at(7800, lambda: self.pjs("messageMenu.close()"))
            self.at(8000, lambda: self.js("app.pageStack.pop()"))
            self.at(8600, lambda: self.pjs("openStarred()"))
            self.at(9800, lambda: self.shot("04-starred-list"))
            self.at(9900, lambda: self.check(self.pjs("stars.count") == 1 and self.pjs("stars.get(0).msgId") == "g4",
                                             "the starred list shows the starred message"))
            self.at(10000, lambda: self.pjs("openAt(stars.get(0).chatId, {chatId: stars.get(0).chatId, name: stars.get(0).name,"
                                            " initials: stars.get(0).initials, group: true, unread: 0, muted: false, msgId: 'g4'})"))
            self.at(11600, lambda: self.check(self.pjs("chatId") == CREW and self.pjs("selectedMessageId") == "g4",
                                              "tapping a starred message opens its chat at that message"))
            self.at(11700, lambda: self.js("app.pageStack.pop()"))
            # Mila's chat was opened (cached); a word near the end of a long message still shows in the hit
            self.at(12100, lambda: self.pjs(f"openChat('{MILA}', null)"))
            self.at(13600, lambda: self.js("app.pageStack.pop()"))
            self.at(14000, lambda: self.pjs("openSearch(); searchField.text = 'station'"))
            self.at(15400, lambda: self.shot("05-search-excerpt"))
            self.at(15500, lambda: self.check(any(self.pjs(f"view.get({i}).snippet").startswith("\u2026")
                                                  and "station" in self.pjs(f"view.get({i}).snippet")
                                                  for i in range(self.pjs("view.count") or 0)),
                                              "a late match should start the hit's line near it"))
            end = 15800
        elif s == "notify":  # W7: background popups, quiet hours, quick reply through the outbox, voice preview
            count = lambda prefix: sum(1 for l in self.log if l.startswith(prefix))
            qr = lambda: self.root().findChild(QObject, "quickReply")
            hour = time.localtime().tm_hour
            self.at(1800, lambda: self.platform.set_active(False))
            self.at(2000, lambda: self.relay.incoming(MILA, "Are you coming tonight?"))
            self.at(3600, lambda: self.check(count("NOTIFY") == 1 and count("TONE") == 1 and count("VIBRATE") == 1
                                             and self.js("app.inbox.count") == 1,
                                             "a message in the background should pop up, ring and wait in the inbox"))
            # quiet hours around now: the popup still comes, tone and vibration don't
            self.at(3700, lambda: self.js(f"app.setNumPref('quietFrom', {hour}); app.setNumPref('quietTo', {(hour + 1) % 24})"))
            self.at(5600, lambda: self.relay.incoming(SAM, "Ping, did you see the photos?"))
            self.at(7200, lambda: self.check(count("NOTIFY") == 2 and count("TONE") == 1 and count("VIBRATE") == 1
                                             and self.js("app.inbox.count") == 2,
                                             "quiet hours should keep the popup and silence tone and vibration"))
            self.at(7300, lambda: self.js("app.setNumPref('quietFrom', -1); app.setNumPref('quietTo', -1)"))
            # the server pauses sends: a quick reply waits in the outbox like any other message
            self.at(7400, lambda: self.relay.db.set_meta("sends", "off"))
            self.at(7500, lambda: self.platform.set_active(True))
            self.at(8400, lambda: self.shot("01-quick-reply"))
            self.at(8500, lambda: self.check(self.js("quickReply.shown") is True, "coming back should show the quick reply"))
            self.at(8600, lambda: self.js("text = 'On my way'", qr().findChild(QObject, "replyField")))
            self.at(8700, lambda: self.js("reply()", qr()))
            self.at(9500, lambda: self.shot("02-quick-reply-next"))
            self.at(9600, lambda: self.check(self.js("app.inbox.count") == 1 and self.js("quickReply.shown") is True,
                                             "after a reply the next message should be on the card"))
            self.at(12000, lambda: self.check(self.relay.fake.sent == [] and self.js("app.outbox.items.length") == 1,
                                              "a quick reply must wait while sends are paused (same budget as the chat)"))
            self.at(12100, lambda: self.relay.db.set_meta("sends", "on"))
            self.at(12200, lambda: self.js("app.sendBlockedUntil = 0; app.outbox.schedule(0)"))  # as if the paused wait ran out
            self.at(16000, lambda: self.check(any(s.get("text") == "On my way" or s.get("body") == "On my way"
                                                  for s in self.relay.fake.sent)
                                              and self.js("app.outbox.items.length") == 0,
                                              "the quick reply should go out through POST /messages once sends are back"))
            self.at(16100, lambda: self.js("quickReply.close()"))
            # voice notes: the 5-minute cap hands the note to the preview instead of losing it
            self.at(16300, lambda: self.js("app.setPref('voicePreview', true)"))
            # Sam's chat, not Mila's: in Qt 6 (harness only) Mila's chat right after the quick reply sends Qt's
            # ListView into an endless relayout; adding any contentY handler hides it. HARDWARE H54 checks the N8.
            self.at(16400, lambda: self.pjs(f"openChat('{SAM}', null)"))
            self.at(18200, lambda: self.pjs("startRecording()"))
            self.at(18800, lambda: self.pjs("composerBar.holding = true; composerBar.slide = -70"))
            self.at(19200, lambda: self.shot("03-hold-slide-to-cancel"))
            self.at(19300, lambda: self.pjs("composerBar.holding = false; composerBar.slide = 0"))
            self.at(19400, self.recorder.hit_limit)
            self.at(20400, lambda: self.shot("04-voice-preview"))
            self.at(20500, lambda: self.check(self.pjs("pendingVoice") != "" and self.pjs("composerBar.previewing") is True
                                              and not any(s.get("path") == "send-voice" for s in self.relay.fake.sent),
                                              "a note that hits the cap should wait in the preview, not vanish or send"))
            self.at(20600, lambda: self.pjs("discardPreview()"))
            self.at(21000, lambda: self.check(len(self.recorder.discarded) == 1 and self.pjs("pendingVoice") == "",
                                              "discarding the preview should delete the file"))
            self.at(21100, lambda: self.js("app.setPref('voicePreview', false)"))
            self.at(21200, lambda: self.js("app.pageStack.pop()"))
            self.at(21800, lambda: self.js("app.pageStack.push(Qt.resolvedUrl('SettingsPage.qml'))"))
            self.at(22600, lambda: self.js("app.setNumPref('remindEvery', 5)"))
            self.at(22700, lambda: self.pjs("flick.contentY = 250"))
            self.at(22800, lambda: self.shot("05-settings-notifications"))
            self.at(22900, lambda: self.pjs("quietMenu.open()"))
            self.at(23400, lambda: self.shot("06-quiet-hours-presets"))
            self.at(23500, lambda: self.pjs("quietMenu.close()"))
            self.at(23600, lambda: self.js("app.setNumPref('remindEvery', 0)"))
            # W8 storage and text size
            self.at(23700, lambda: self.pjs("flick.contentY = %d" % (self.root().findChild(QObject, "textSizeRow").property("y") - 10)))
            self.at(24300, lambda: self.shot("07-settings-storage"))
            self.at(24400, lambda: self.js("clicked()", self.root().findChild(QObject, "pictureStorageRow")))
            self.at(24700, lambda: self.check("CLEAR-PICTURES" in self.log and self.pjs("pictureBytes") == 0,
                                              "tapping the pictures cache should clear it and show it empty"))
            self.at(24800, lambda: self.js("app.setNumPref('textSize', 4)"))
            self.at(24900, lambda: self.js("app.pageStack.pop()"))
            self.at(25600, lambda: self.shot("08-chats-larger-text"))
            self.at(25700, lambda: self.pjs(f"openChat('{SAM}', null)"))
            self.at(27400, lambda: self.shot("09-chat-larger-text"))
            self.at(27500, lambda: self.js("app.setNumPref('textSize', 0)"))
            end = 27700
        elif s == "link":
            self.at(1500, lambda: self.shot("01-link-starting"))
            self.at(6500, lambda: self.shot("02-link-qr"))
            self.at(6700, lambda: self.pjs("phone.text = '31612345678'; tabBar.children; tabs.currentTab = phoneTab"))
            self.at(6900, lambda: self.pjs("requestCode()"))
            self.at(8500, lambda: self.shot("03-link-code"))
            end = 8800
        elif s == "open":  # open server: nothing to type, the QR code comes up by itself
            self.at(150, lambda: self.shot("01-setting-up"))
            self.at(5500, lambda: self.shot("02-link-qr"))
            self.at(5600, self.relay.adopt_signup)
            self.at(5700, self.relay.link)
            self.at(5800, lambda: self.js("app.refreshMe(null)"))
            def capture_linked_and_open_settings():
                link_page = self.root().findChild(QObject, "linkPage")
                self.check(link_page is not None and self.js("done && qrCard.shown", link_page) is True,
                           "the linked tick should still have the QR beneath it")
                self.shot("03-linked")  # PageStack.push hides LinkPage immediately
                self.js("app.pageStack.push(Qt.resolvedUrl('SettingsPage.qml'))")

            self.at(6700, capture_linked_and_open_settings)
            self.at(8500, lambda: self.js("app.pageStack.pop()"))
            self.at(10800, lambda: self.shot("04-chats"))
            self.at(11000, lambda: self.check(self.js("app.pageStack.currentPage.objectName === 'chatListPage' && app.chats.count > 0") is True,
                                             "did not move on to the chats after returning from settings"))
            end = 11200
        elif s == "check":  # Settings > Device check, then the certificate dialogs
            self.at(1800, lambda: self.js("app.pageStack.push(Qt.resolvedUrl('SettingsPage.qml'))"))
            self.at(2600, lambda: self.shot("01-settings"))
            self.at(2700, lambda: self.js("app.pageStack.push(Qt.resolvedUrl('DeviceCheckPage.qml'))"))
            self.at(4200, lambda: self.shot("02-device-check"))
            self.at(4300, lambda: self.check(self.pjs("rows.count") >= 8 and not self.pjs("running"),
                                             "device check should list every row and finish"))
            self.at(4400, lambda: self.pjs("platform.copy(report())"))
            self.at(4500, lambda: self.check(any(l.startswith("COPY Symchat device check") and self.relay.key not in l
                                                 and not re.search(r"\+?31\s?6\d{8}", l) for l in self.log),
                                             "the copied report should hold no key and no number"))
            self.at(4700, lambda: self.config.show_certificate("new"))
            self.at(5600, lambda: self.shot("03-trust-dialog"))
            self.at(5700, lambda: self.js("trustDialog.accept()"))
            self.at(6000, lambda: self.check(self.config._pin != "" and self.config._problem == "",
                                             "Trust should pin the certificate"))
            self.at(6200, lambda: self.config.show_certificate("changed"))
            self.at(7100, lambda: self.shot("04-certificate-changed"))
            self.at(7200, lambda: self.js("changedDialog.accept()"))
            self.at(7400, lambda: self.js("app.pageStack.pop()"))
            self.at(8200, lambda: self.shot("05-settings-pinned"))
            end = 8400
        elif s == "pair":  # no invite code: pair, the owner approves, the phone joins
            self.at(1200, lambda: self.pjs("startPairing()"))
            self.at(2200, lambda: self.shot("01-pair-code"))
            def approve():
                code = self.pjs("pairCode")
                self.check(bool(re.match(r"^[A-Z2-9]{4}-[A-Z2-9]{4}$", code or "")), "no pairing code on screen")
                self.check(pairing.approve(self.relay.db, code, "harness-pair") == "harness-pair", "approve failed")
            self.at(2400, approve)
            # the phone polls every 5 s: leave time for a second poll, a slow runner can miss the first
            self.at(12500, lambda: self.check(self.config._key.startswith("bc_"), "the paired phone never got its key"))
            self.at(12600, lambda: self.shot("02-paired"))
            end = 12800
        else:  # welcome: type the invite code, Join, straight on to the QR code
            code = self.relay.db.invite("harness")
            self.at(1200, lambda: self.shot("01-welcome"))
            self.at(1300, lambda: self.pjs("invite.text = '000 000 000'; join()"))
            self.at(2000, lambda: self.shot("02-wrong-code"))
            self.at(2200, lambda: self.pjs(f"invite.text = '{code[:3]} {code[3:6]} {code[6:]}'; join()"))
            self.at(2700, lambda: self.shot("03-joined"))
            self.at(8800, lambda: self.shot("04-link-qr"))
            end = 9000
        end = int(os.environ.get("HARNESS_END", end))  # debugging: stop a scenario early
        self._play(end)
        self.app.exec()
        self.view.setSource(QUrl())  # drop the QML before the C++ stand-ins go, or bindings see null
        self.relay.server.should_exit = True
        sys.stderr.flush()
        os.dup2(self._saved_err, 2)
        if self.qtlog.exists():
            self.log = [l for l in self.qtlog.read_text(errors="replace").splitlines() if l.strip()] + self.log
        return self.log, self.shots

    def _play(self, end):
        """Run the steps in time order, each one its planned gap after the step before it has run.

        A timer per step, all started at once, does not keep them apart: Qt's default timers may be 5% off,
        so a step and a check 100 ms after it can fire together, and a slow machine closes longer gaps too."""
        due = sorted((step for step in self.steps if step[0] < end), key=lambda step: step[0])
        queue = iter([(ms, self._safe(fn)) for ms, fn in due] + [(end, self.app.quit)])

        def schedule(after):
            ms, fn = next(queue, (None, None))
            if fn is not None:
                QTimer.singleShot(ms - after, lambda: (fn(), schedule(ms)))

        schedule(0)

    def _safe(self, fn):
        def go():
            if os.environ.get("HARNESS_TRACE"):  # debugging aid: which step was last before a hang
                print("STEP", time.monotonic(), getattr(fn, "__name__", "?"), fn.__code__.co_firstlineno, file=sys.__stdout__, flush=True)
            try:
                fn()
            except Exception as e:  # report and keep going
                self.log.append(f"HARNESS-ERROR {type(e).__name__}: {e}")
        return go


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "dist" / "ui"))
    ap.add_argument("--scenario", default="all")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    scenarios = ["welcome", "open", "link", "pair", "main", "check", "media", "groups", "notify"] if a.scenario == "all" else [a.scenario]
    if len(scenarios) > 1:  # one Qt app per process: re-run ourselves per scenario
        bad = 0
        for s in scenarios:
            bad |= subprocess.run([sys.executable, __file__, "--out", str(out), "--scenario", s]).returncode
        sys.exit(bad)
    log, shots = Harness(out, scenarios[0]).run()
    errors = [l for l in log if l.startswith(("ERROR", "FATAL", "HARNESS-ERROR")) or
              re.search(r"(TypeError|ReferenceError|is not defined|Cannot assign|Unable to assign|is not a function|Cannot read)", l)]
    print(f"\n== {scenarios[0]}: {len(shots)} screenshots, {len(errors)} errors")
    for l in log:
        print("  ", l[:400])
    sys.exit(1 if errors else 0)


if __name__ == "__main__":
    main()
