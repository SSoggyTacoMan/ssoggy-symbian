"""Desktop harness for the Symspot UI (quality plan S1).

Runs the phone's real QML (phone/qml) on Qt 6 / PySide6 with stand-ins for the Symbian
components (tools/uiharness/mock) and for the C++ shell's context objects (settings, relay,
pcm, mediaKeys, nowPlaying, streamProxy, localLibrary), against the real relay in demo mode
(`python -m symspot_relay --demo`: a made-up Spotify on loopback, nothing leaves the machine).
Scripted scenarios take screenshots into dist/ui/ and collect every QML warning and error;
the run fails on any of them.

It is not the phone: fonts, the Belle theme and Qt 4.7 quirks differ. It catches binding and
JS errors and layout mistakes early, and shows what every screen looks like. Screens it shows
are "rendered (UI harness)", never "verified on N8".

  cd relay && uv run --extra dev --with PySide6-Essentials python ../tools/uiharness/run.py \
      [--scenario welcome|main|offline|all] [--out DIR]
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]  # apps/spotify
POP_PAGE = "window.pageStack.pop()"
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")
sys.path.insert(0, str(ROOT.parents[1] / "tools" / "uiharness"))

from PySide6.QtCore import (
    Property,
    QAbstractListModel,
    QByteArray,
    QObject,
    Qt,
    QTimer,
    QUrl,
    Signal,
    Slot,
)
from PySide6.QtGui import QGuiApplication
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkRequest
from PySide6.QtQml import QQmlEngine, QQmlExpression, QQmlNetworkAccessManagerFactory
from PySide6.QtQuick import QQuickView
from qt6 import HarnessBase, free_port, prepare_qml_tree  # noqa: E402

SCENARIOS = ["welcome", "main", "offline"]


# ----------------------------------------------------------------------------- QML preprocessing

def prepare_qml(dst: Path, relay_host: str) -> Path:
    def patch(f: Path, t: str) -> str:
        if f.name == "config.js":  # never the real public relay: the demo one on loopback
            t, n = re.subn(r'var defaultRelay = "[^"]*";', f"var defaultRelay = {json.dumps(relay_host)};", t)
            if not n:
                raise RuntimeError("config.js has no defaultRelay line to rewrite; refusing to load the real relay")
        if f.suffix == ".js" and "openDatabaseSync(" in t:
            # Qt 4.7 has LocalStorage as a global; Qt 6 needs the module (js/snapshot.js).
            t = t.replace(".pragma library", ".pragma library\n.import QtQuick.LocalStorage 2.15 as Sql", 1)
            t = t.replace("openDatabaseSync(", "Sql.LocalStorage.openDatabaseSync(")
        return t

    return prepare_qml_tree(ROOT / "phone" / "qml", dst, patch)


# ----------------------------------------------------------------------------- C++ shell stand-ins

class Settings(QObject):
    """shell/src/settings.h: QSettings by key (here in memory)."""
    changed = Signal(str, arguments=["key"])

    def __init__(self, seed=None):
        super().__init__()
        self.kv = dict(seed or {})

    @Slot(str, result="QVariant")
    @Slot(str, "QVariant", result="QVariant")
    def value(self, key, fallback=None):
        return self.kv.get(key, fallback)

    @Slot(str, "QVariant")
    def setValue(self, key, value):
        self.kv[key] = value
        self.changed.emit(key)

    @Slot(str)
    def remove(self, key):
        self.kv.pop(key, None)
        self.changed.emit(key)


class Relay(QObject):
    """shell/src/relaynet.h: the relay address and pairing token. The token goes on every request
    as X-Symspot-Token (TokenNam below), never into QML's own requests."""
    baseChanged = Signal()
    tokenChanged = Signal()
    pinChanged = Signal()
    onlineChanged = Signal()
    discoveringChanged = Signal()
    relayFound = Signal(str, str, arguments=["url", "name"])

    def __init__(self, log, base="", token=""):
        super().__init__()
        self.log = log
        self._base, self._token, self._pin = base, token, ""

    def _get_base(self):
        return self._base

    def _set_base(self, v):
        if v != self._base:
            self._base = v
            self.baseChanged.emit()

    def _get_token(self):
        return self._token

    def _set_token(self, v):
        if v != self._token:
            self._token = v
            self.tokenChanged.emit()

    def _get_pin(self):
        return self._pin

    def _set_pin(self, v):
        if v != self._pin:
            self._pin = v
            self.pinChanged.emit()

    base = Property(str, _get_base, _set_base, notify=baseChanged)
    token = Property(str, _get_token, _set_token, notify=tokenChanged)
    pin = Property(str, _get_pin, _set_pin, notify=pinChanged)
    online = Property(bool, lambda self: True, notify=onlineChanged)
    discovering = Property(bool, lambda self: False, notify=discoveringChanged)

    @Slot()
    def connectNetwork(self):
        # Stand-in for the phone's native part; the harness has nothing to do here.
        pass

    @Slot()
    def discover(self):
        self.log.append("RELAY discover")

    @Slot(str, result=str)
    def normalize(self, address):
        a = address.strip()
        if a and "://" not in a:
            # Same rule as the phone: a bare host:port is plain HTTP on the home WLAN.
            a = "http://" + a  # NOSONAR
        return a.rstrip("/")

    @Slot(str, result=str)
    def fingerprintFor(self, base):
        return ""

    @Slot(result=bool)
    def pinMismatch(self):
        return False

    @Slot(result=str)
    def upgradedPin(self):
        # Stand-in for relaynet's SHA-1 to SHA-256 pin upgrade (S9): nothing to move.
        return ""

    @Slot(str)
    def setPairingTarget(self, base):
        # Stand-in for the phone's native part; the harness has nothing to do here.
        pass


class TokenNam(QNetworkAccessManager):
    def __init__(self, relay, parent=None):
        super().__init__(parent)
        self.relay = relay

    def createRequest(self, op, request, data=None):
        req = QNetworkRequest(request)
        if self.relay.token and request.url().toString().startswith(self.relay.base or "\0"):
            req.setRawHeader(QByteArray(b"X-Symspot-Token"), QByteArray(self.relay.token.encode()))
        return super().createRequest(op, req, data)


class NamFactory(QQmlNetworkAccessManagerFactory):
    def __init__(self, relay):
        super().__init__()
        self.relay, self.keep = relay, []

    def create(self, parent):
        nam = TokenNam(self.relay, parent)
        self.keep.append(nam)
        return nam


class Pcm(QObject):
    """shell/src/pcmplayer.h: nothing plays; status follows play()/stop()."""
    statusChanged = Signal()
    activeChanged = Signal()
    epochChanged = Signal()
    bufferChanged = Signal()
    interrupted = Signal()

    def __init__(self, log):
        super().__init__()
        self.log, self._status = log, "stopped"

    status = Property(str, lambda self: self._status, notify=statusChanged)
    errorString = Property(str, lambda self: "", notify=statusChanged)
    active = Property(bool, lambda self: self._status == "playing", notify=activeChanged)
    epoch = Property(int, lambda self: 0, notify=epochChanged)
    bufferedMs = Property(int, lambda self: 1200 if self._status == "playing" else 0, notify=bufferChanged)
    def _set_start(self, ms):
        self._start = ms
        self.bufferChanged.emit()

    startBufferMs = Property(int, lambda self: getattr(self, "_start", 1500), _set_start, notify=bufferChanged)
    targetBufferMs = Property(int, lambda self: 3000, notify=bufferChanged)
    underruns = Property(int, lambda self: 0, notify=bufferChanged)

    def _to(self, s):
        self._status = s
        self.statusChanged.emit()
        self.activeChanged.emit()
        self.bufferChanged.emit()

    @Slot(str)
    def play(self, url):
        self.log.append("PCM play")
        self._to("playing")

    @Slot()
    def stop(self):
        self._to("stopped")

    @Slot(bool)
    def setPaused(self, paused):
        self._to("paused" if paused else "playing")

    @Slot(int)
    def expectEpoch(self, epoch):
        # Stand-in for the phone's native part; the harness has nothing to do here.
        pass


class MediaKeys(QObject):
    volumeUp, volumeDown, playPause, play, pause, stop, next, previous = (Signal() for _ in range(8))
    available = Property(bool, lambda self: False, constant=True)
    songInfoAvailable = Property(bool, lambda self: False, constant=True)


class NowPlaying(QObject):
    popupsChanged = Signal()
    widgetChanged = Signal()
    popups = Property(bool, lambda self: False, notify=popupsChanged)
    widgetAvailable = Property(bool, lambda self: False, notify=widgetChanged)
    bluetoothInfo = Property(bool, lambda self: False, constant=True)

    def __init__(self, log):
        super().__init__()
        self.log = log

    @Slot(str, str, str, str, str, int)
    def setTrack(self, uri, title, artist, album, cover, ms):
        self.log.append(f"NOWPLAYING {title!r}")

    @Slot(bool, int)
    def setPlayback(self, playing, pos):
        # Stand-in for the phone's native part; the harness has nothing to do here.
        pass

    @Slot()
    def clear(self):
        # Stand-in for the phone's native part; the harness has nothing to do here.
        pass

    @Slot()
    def sendToBackground(self):
        self.log.append("BACKGROUND")


class StreamProxy(QObject):
    @Slot(str, result=str)
    def local(self, url):
        return url  # plain HTTP relay: the phone would read it directly too


LOCAL_SONGS = [
    {"kind": "local", "uri": "file:///E:/Music/Ovi/01.mp3", "name": "Comes with Music", "artists": "N-Gage Trio",
     "album": "Ovi Store Hits", "number": 1, "ms": 201000, "img": "", "artist_id": "", "album_id": ""},
    {"kind": "local", "uri": "file:///E:/Music/Ovi/02.mp3", "name": "Pentaband (instrumental)", "artists": "Belle",
     "album": "Ovi Store Hits", "number": 2, "ms": 187000, "img": "", "artist_id": "", "album_id": ""},
]


class LocalLibrary(QAbstractListModel):
    """shell/src/locallibrary.h: two made-up MP3s on E:."""
    countChanged = Signal()
    scanningChanged = Signal()
    foundChanged = Signal()
    filterChanged = Signal()
    scanFinished = Signal(int, arguments=["total"])
    KEYS = ("kind", "uri", "name", "artists", "album", "number", "ms", "img", "section")

    def __init__(self):
        super().__init__()
        self._filter = ""

    def rowCount(self, parent=None):
        return 0 if parent is not None and parent.isValid() else len(LOCAL_SONGS)

    def roleNames(self):
        return {Qt.ItemDataRole.UserRole + 1 + i: QByteArray(k.encode()) for i, k in enumerate(self.KEYS)}

    def data(self, index, role):
        key = self.KEYS[role - Qt.ItemDataRole.UserRole - 1] if role > Qt.ItemDataRole.UserRole else ""
        row = LOCAL_SONGS[index.row()]
        return row.get(key, row["album"] if key == "section" else None)

    count = Property(int, lambda self: len(LOCAL_SONGS), notify=countChanged)
    total = Property(int, lambda self: len(LOCAL_SONGS), notify=countChanged)
    scanning = Property(bool, lambda self: False, notify=scanningChanged)
    found = Property(int, lambda self: len(LOCAL_SONGS), notify=foundChanged)
    scanned = Property(bool, lambda self: True, notify=scanningChanged)

    def _set_filter(self, v):
        self._filter = v
        self.filterChanged.emit()

    filter = Property(str, lambda self: self._filter, _set_filter, notify=filterChanged)

    @Slot()
    def scan(self):
        QTimer.singleShot(100, lambda: self.scanFinished.emit(len(LOCAL_SONGS)))

    @Slot(int, result="QVariantMap")
    def get(self, row):
        return dict(LOCAL_SONGS[row]) if 0 <= row < len(LOCAL_SONGS) else {}

    @Slot(result="QVariantList")
    def entries(self):
        return [dict(s) for s in LOCAL_SONGS]


# ----------------------------------------------------------------------------- scenarios

class Harness(HarnessBase):
    def __init__(self, out: Path, scenario: str, base: str, token: str, size=(360, 640)):
        self.out, self.scenario, self.base, self.size = out, scenario, base, size
        self.log: list[str] = []
        self.shots: list[str] = []
        self.steps: list[tuple[int, object]] = []
        self.tmp = Path(tempfile.mkdtemp(prefix="symspot-ui-"))
        # Before QGuiApplication exists: initializing it (or the platform plugin) may
        # format a first message, and Qt reads the pattern only then.
        os.environ["QT_MESSAGE_PATTERN"] = ("%{if-warning}WARN%{endif}%{if-critical}ERROR%{endif}"
                                            "%{if-fatal}FATAL%{endif}%{if-info}INFO%{endif}%{if-debug}INFO%{endif} %{message}")
        self.app = QGuiApplication.instance() or QGuiApplication(sys.argv)
        self.qtlog = self.tmp / "qt.log"
        self._saved_err = os.dup(2)
        # Always capture (HARNESS_LIVE forwards the captured lines to stderr at the
        # end in HarnessBase._run_steps, instead of losing warning classification).
        os.dup2(os.open(self.qtlog, os.O_WRONLY | os.O_CREAT | os.O_TRUNC), 2)
        main = prepare_qml(self.tmp / "app", base.split("://", 1)[1])
        paired = scenario != "welcome"
        self.settings = Settings({"audio/format": "mp3"})
        self.relay = Relay(self.log, base if paired else "", token if paired else "")
        self.objs = [self.settings, self.relay, Pcm(self.log), MediaKeys(), NowPlaying(self.log), StreamProxy(),
                     LocalLibrary()]
        self.view = QQuickView()
        eng = self.view.engine()
        self.nam = NamFactory(self.relay)
        eng.setNetworkAccessManagerFactory(self.nam)
        eng.addImportPath(str(Path(__file__).parent / "mock"))
        eng.setOfflineStoragePath(str(self.tmp / "storage"))
        ctx = eng.rootContext()
        for name, obj in zip(("settings", "relay", "pcm", "mediaKeys", "nowPlaying", "streamProxy", "localLibrary"),
                             self.objs, strict=True):
            ctx.setContextProperty(name, obj)
        for name, v in (("appVersion", "harness"), ("qtVersion", "4.7.4"), ("sslSupported", True),
                        ("startupNotes", ""), ("pcmAvailable", True), ("buildFeatures", "full"), ("devMode", False),
                        ("loadErrors", ""), ("loadSource", "")):
            ctx.setContextProperty(name, v)
        ctx.setContextProperty("screen", {"width": size[0], "height": size[1], "currentOrientation": 1})
        ctx.setContextProperty("platformStyle", {
            "fontFamilyRegular": "Helvetica Neue", "fontSizeLarge": 22, "fontSizeMedium": 20, "fontSizeSmall": 18,
            "paddingSmall": 4, "paddingMedium": 8, "paddingLarge": 12,
            "colorNormalLight": "#FFFFFF", "colorNormalMid": "#A6A6A6",
        })
        self.view.setResizeMode(QQuickView.ResizeMode.SizeRootObjectToView)
        self.view.resize(*size)
        self.view.setSource(QUrl.fromLocalFile(str(main)))
        self.view.show()

    def at_top(self, name):
        """Whether the list called `name` shows the top of its header."""
        v = self.root().findChild(QObject, name)
        return v is not None and v.property("contentY") <= v.property("originY") + 1

    def pjs(self, expr):
        """Evaluate in the current page's scope (its ids and functions)."""
        self._n = getattr(self, "_n", 0) + 1
        name = f"harness-page-{self._n}"
        orig = self.js("window.pageStack.currentPage.objectName")
        self.js(f"window.pageStack.currentPage.objectName = '{name}'")
        p = self.root().findChild(QObject, name)
        self.js(f"window.pageStack.currentPage.objectName = {json.dumps(orig or '')}")
        if p is None:
            self.log.append(f"HARNESS-ERROR no current page for {expr!r}")
            return None
        # The page's own ids live in its file's context, which its children carry (the page
        # itself carries main.qml's, where it was declared).
        inner = self._inner_context(p)
        if inner is not None:
            e = QQmlExpression(inner, p, expr)
            v = e.evaluate()
            v = v[0] if isinstance(v, tuple) else v
            if e.hasError():
                self.log.append(f"HARNESS-ERROR pjs {expr!r}: {e.error().toString()}")
            return v.toVariant() if hasattr(v, "toVariant") else v
        return self.js(expr, p)

    @staticmethod
    def _inner_context(page):
        """The first child context that differs from the page's own, or None."""
        outer = QQmlEngine.contextForObject(page)
        for c in [*page.children(), *(page.childItems() if hasattr(page, "childItems") else [])]:
            inner = QQmlEngine.contextForObject(c)
            if inner is not None and inner != outer:
                return inner
        return None

    def shot(self, name):
        p = self.out / f"{self.scenario}-{name}.png"
        if not self.view.grabWindow().save(str(p)):
            self.log.append(f"HARNESS-ERROR screenshot save failed: {p}")
            return
        self.shots.append(str(p))

    def check(self, ok, why):
        if not ok:
            self.log.append(f"HARNESS-ERROR check failed: {why}")

    def run(self):
        from symspot_relay import demo

        s = self.scenario
        t = [0]

        def step(dt, fn):
            t[0] += dt
            self.steps.append((t[0], fn))

        def go(page, props):
            return lambda: self.js(f"window.go({json.dumps(page)}, {json.dumps(props)})")

        mine = demo._playlist(0)
        album = demo._album(0)
        artist = demo._artist(0)
        if s == "welcome":
            step(1500, lambda: self.shot("01-welcome"))
            step(0, lambda: self.check(self.js("window.pageStack.currentPage.objectName") in ("", "Welcome"),
                                       "unpaired phone opens on Welcome"))
            step(100, lambda: self.pjs("mode = 'manual'"))
            step(400, lambda: self.shot("02-manual"))
            step(100, lambda: self.pjs(f"target = {json.dumps(self.base)}; code = 'K7Q2'; pairId = 'x'; mode = 'pairing'"))
            step(400, lambda: self.shot("03-pairing-code"))
            step(100, lambda: self.pjs("mode = 'find'; message = \"This phone isn't paired any more. Pair it again to continue.\""))
            step(400, lambda: self.shot("04-unpaired-message"))
        elif s == "main":
            step(2500, lambda: self.shot("01-home"))
            step(0, lambda: self.check(self.js("appStore.connected"), "store connected to the demo relay"))
            step(0, lambda: self.check(self.js("appStore.signedIn"), "demo relay reports signed in"))
            step(100, lambda: self.pjs("tabs.currentTab = searchTab"))
            step(300, lambda: self.pjs("searchTab.searchAgain('nokia')"))
            step(1500, lambda: self.shot("02-search"))
            step(100, lambda: self.pjs("tabs.currentTab = libraryTab"))
            step(1500, lambda: self.shot("03-library"))
            step(0, lambda: self.check(self.at_top("libraryList"), "Library starts below its first rows"))
            step(0, lambda: self.check(self.pjs("libraryTab.visible && !homeTab.visible"),
                                       f"library tab shown (lib {self.pjs('libraryTab.visible')}, home {self.pjs('homeTab.visible')})"))
            step(100, lambda: self.pjs("tabs.currentTab = homeTab"))
            step(100, go("Collection", {"kind": "playlist", "uri": mine["uri"], "name": mine["name"], "img": ""}))
            step(1800, lambda: self.shot("04-playlist"))
            step(100, lambda: self.js("window.pageStack.push(Qt.resolvedUrl('pages/ReorderPage.qml'), "
                                      f"{{store: appStore, playlistId: {json.dumps(mine['id'])}, name: {json.dumps(mine['name'])}}})"))
            step(2000, lambda: self.pjs("(grab.at = 2 * rowHeight + 5, dragFrom = dragAt = 0, dragTo(grab.at))"))
            step(200, lambda: self.shot("04b-reorder-dragging"))
            step(100, lambda: self.pjs("drop()"))
            step(1500, lambda: self.check(self.pjs("changed && saving === 0 && feed.model.get(2).pos === 2 && feed.model.get(0).pos === 0"),
                                         "a dragged song is saved and the places follow"))
            step(0, lambda: self.shot("04c-reorder-saved"))
            step(100, lambda: self.js(POP_PAGE))
            step(600, lambda: self.pjs("trackMenu.show(feed.model.get(0))"))
            step(500, lambda: self.shot("04d-song-menu"))
            step(100, lambda: self.pjs("trackMenu.close()"))
            step(100, lambda: self.js(POP_PAGE))
            step(200, go("Collection", {"kind": "album", "uri": album["uri"], "name": album["name"], "img": ""}))
            step(1800, lambda: self.shot("05-album"))
            step(100, lambda: self.js(POP_PAGE))
            show = demo._show()
            step(200, go("Collection", {"kind": "show", "uri": show["uri"], "name": show["name"], "img": ""}))
            step(1800, lambda: self.shot("05b-podcast"))
            step(0, lambda: self.check(self.pjs("feed.model.count") == 3,
                                       "podcast page lists its three episodes"))
            step(100, lambda: self.js(POP_PAGE))
            step(200, go("Artist", {"uri": artist["uri"], "name": artist["name"], "img": ""}))
            step(1800, lambda: self.shot("06-artist"))
            step(100, lambda: self.js(POP_PAGE))
            step(200, go("NowPlaying", {}))
            step(1800, lambda: self.shot("07-now-playing"))
            step(100, lambda: self.js("appStore.command('pause', {})"))
            step(1500, lambda: self.shot("08-now-playing-paused"))
            step(100, lambda: self.js("appStore.command('seek', {ms: 7000})"))
            step(100, lambda: self.pjs("lyricsMode = true"))
            step(1500, lambda: self.check(self.pjs("lyricsModel.source") == "betterlyrics" and self.pjs("lyricsModel.duet"),
                                          f"word-timed duet loaded (source {self.pjs('lyricsModel.source')})"))
            step(0, lambda: self.shot("08b-lyrics-duet"))
            step(100, lambda: self.js("appStore.setLyricsLarge(true)"))
            step(600, lambda: self.shot("08b2-lyrics-large"))
            step(100, lambda: self.js("appStore.setLyricsLarge(false)"))
            step(100, lambda: self.pjs("trackMenu.lyricsRequested()"))
            step(600, lambda: self.pjs("(toggle(1), toggle(2))"))
            step(200, lambda: self.shot("08c-lyrics-card-lines"))
            step(100, lambda: self.pjs("make()"))
            step(2500, lambda: self.check(self.pjs("cardId !== '' && url.indexOf('/card/') > 0"), "the relay made a lyrics card"))
            step(300, lambda: self.shot("08d-lyrics-card-code"))
            step(100, lambda: self.js(POP_PAGE))
            step(100, lambda: self.pjs("lyricsMode = false"))
            step(100, lambda: self.js(POP_PAGE))
            step(200, go("Queue", {}))
            step(1500, lambda: self.shot("09-queue"))
            step(100, lambda: self.js(POP_PAGE))
            step(200, go("Devices", {}))
            step(1500, lambda: self.shot("10-devices"))
            step(100, lambda: self.js(POP_PAGE))
            step(200, go("Settings", {}))
            step(1200, lambda: self.shot("11-settings"))
            step(0, lambda: self.check(self.js("appStore.lite") is True, "Lite mode is on by default"))
            # The harness seeds the old audio/format = mp3: it must come back as quality Low.
            step(0, lambda: self.check(self.js("appStore.quality") == "low", "old MP3 setting becomes quality Low"))
            step(100, lambda: self.js("appStore.setQuality('auto')"))
            step(200, lambda: self.check(self.js("appStore.playFormat") == "pcm",
                                         f"quality Auto plays PCM on the LAN (got {self.js('appStore.playFormat')})"))
            step(100, lambda: self.pjs("liteSwitch.checked = false"))
            step(300, lambda: self.check(self.js("appStore.lite") is False, "Lite switch turns full motion on"))
            step(100, lambda: self.js("appStore.setQuality('low')"))
            step(300, lambda: self.shot("11b-settings-low-full-motion"))
            step(0, lambda: self.check(self.js("appStore.playFormat") == "mp3" and "br=128" in self.js("appStore.streamUrl('mp3')"),
                                       "quality Low asks for MP3 128"))
            step(100, lambda: self.js("appStore.setQuality('low')"))
            step(100, lambda: self.pjs("liteSwitch.checked = true"))
            step(100, lambda: self.js("window.pageStack.push(Qt.resolvedUrl('pages/LyricsSourcesPage.qml'), {store: appStore})"))
            step(1000, lambda: self.shot("11c-lyrics-sources"))
            step(100, lambda: self.pjs("toggle(0)"))
            step(1500, lambda: self.check(self.pjs("sources[0].on") is False and self.js("appStore.lyricsSourcesRev") == 1,
                                         "a lyrics source switched off is saved"))
            step(100, lambda: self.pjs("save(Util.movedUp(sources, 3))"))
            step(1500, lambda: self.check(self.pjs("sources[2].name") == "lrclib", "a lyrics source moved up is saved"))
            step(0, lambda: self.shot("11d-lyrics-sources-changed"))
            step(100, lambda: self.js(POP_PAGE))
            step(400, lambda: self.js(POP_PAGE))
            step(200, go("Replay", {}))
            # The demo's plays have fixed dates, so "this month" is empty in any later month.
            step(300, lambda: self.pjs("pick(3)"))
            step(1800, lambda: self.check(self.pjs("summary && summary.plays > 1"), "Replay has plays for all time"))
            step(0, lambda: self.shot("12-replay"))
            step(100, lambda: self.js("window.pageStack.push(Qt.resolvedUrl('pages/ReplayStoriesPage.qml'), {store: appStore, "
                                      "summary: window.pageStack.currentPage.summary})"))
            step(1200, lambda: self.shot("12b-replay-story"))
            step(100, lambda: self.pjs("step(1)"))
            step(800, lambda: self.shot("12c-replay-story-song"))
            step(100, lambda: self.pjs("at = cards.length - 1"))
            step(500, lambda: self.shot("12d-replay-story-list"))
            step(100, lambda: self.pjs("step(1)"))
            step(500, lambda: self.check(self.js("window.pageStack.currentPage.objectName") == "Replay", "a tap past the last card goes back"))
            step(100, lambda: self.js(POP_PAGE))
            step(200, go("List", {"title": "Recently played", "path": "/v1/history"}))
            step(1500, lambda: self.shot("13-history"))
            step(100, lambda: self.js(POP_PAGE))
            step(200, go("Local", {}))
            step(1200, lambda: self.shot("14-local"))
            step(100, lambda: self.js(POP_PAGE))
            step(200, lambda: self.js("window.pageStack.push(Qt.resolvedUrl('pages/PhoneTestPage.qml'), {store: appStore})"))
            step(1200, lambda: self.shot("15-phone-test"))
            step(0, lambda: self.check("Sound: not tested" in str(self.pjs("summary.text")), "phone test summary shown"))
            step(100, lambda: self.pjs("frameMeter.start()"))
            step(3800, lambda: self.check(self.pjs("framesJson") != "null", "frame meter finished and reported"))
            step(0, lambda: self.check("Frames: " in str(self.pjs("summary.text")) and "not measured" not in str(self.pjs("summary.text")),
                                       "summary carries the frame line"))
            step(100, lambda: self.shot("16-phone-test-motion"))
            step(100, lambda: self.js(POP_PAGE))
        elif s == "offline":
            # The relay goes away after the first state: reconnecting, then the failure screen.
            step(2500, lambda: self.shot("01-online"))
            step(100, lambda: self.js("relay.base = 'http://127.0.0.1:9'"))
            step(4000, lambda: self.shot("02-relay-unreachable"))
            step(0, lambda: self.check(not self.js("appStore.connected"), "store notices the relay is gone"))
            # Home was saved on the phone while online (S5): offline it shows that copy and says so.
            step(100, lambda: self.pjs("homeTab.load(false)"))
            step(2500, lambda: self.shot("03-home-saved-copy"))
            step(0, lambda: self.check("showing what was" in str(self.pjs("homeTab.note")),
                                       f"home keeps its rows offline (note: {self.pjs('homeTab.note')!r}, error: {self.pjs('homeTab.error')!r})"))
            # As after a restart with no relay: nothing on screen, the copy saved on the phone shows.
            step(100, lambda: self.pjs("homeTab.loadedOnce = false; homeTab.sections = []; homeTab.note = ''; homeTab.load(false)"))
            step(2500, lambda: self.shot("04-home-saved-on-phone"))
            step(0, lambda: self.check("saved at" in str(self.pjs("homeTab.note"))
                                       and self.pjs("homeTab.sections.length") > 0,
                                       f"cold offline start shows the phone's saved copy (note: {self.pjs('homeTab.note')!r})"))
        return self._run_steps(t[0] + 500)


def start_relay(port: int, tmp: Path) -> tuple[subprocess.Popen, str]:
    out = tmp / "relay.log"
    cmd = [sys.executable, "-m", "symspot_relay", "--demo", "--host", "127.0.0.1", "--port", str(port), "--tls-port", "0"]
    proc = subprocess.Popen(cmd, cwd=ROOT / "relay", stdout=out.open("w"), stderr=subprocess.STDOUT,
                            env=dict(os.environ, SYMSPOT_CONFIG_DIR=str(tmp / "cfg")))
    for _ in range(150):
        m = re.search(r"Phone token: (\S+)", out.read_text(errors="replace"))
        if m:
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{port}/v1/health", timeout=1)
                return proc, m.group(1)
            except OSError:
                pass
        time.sleep(0.1)
    proc.kill()
    sys.exit("relay did not start:\n" + out.read_text(errors="replace"))


# Messages from phone-only modules or Qt 6 itself that say nothing about the app.
IGNORED = (
    "QtMobility.feedback",
    "Populating font family aliases",  # desktop fonts
    "Implicitly defined onFoo properties in Connections are deprecated",  # Qt 4.7 has only that syntax
    "Injection of parameters into signal handlers is deprecated",  # same
)
ERROR_RE = re.compile(r"(TypeError|ReferenceError|is not defined|Cannot assign|Unable to assign|is not a function|"
                      r"Cannot read|is not a type|Type error|Unable to determine|Binding loop)")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "dist" / "ui"))
    ap.add_argument("--scenario", default="all", choices=["all", *SCENARIOS])
    ap.add_argument("--size", default="360x640", help="window size, WIDTHxHEIGHT")
    a = ap.parse_args()
    size = tuple(int(v) for v in a.size.lower().split("x"))
    out = Path(a.out).resolve()
    if ROOT not in out.parents:
        ap.error(f"--out must be inside {ROOT}")
    out.mkdir(parents=True, exist_ok=True)
    if a.scenario == "all":  # one Qt app per process
        bad = 0
        for s in SCENARIOS:
            bad |= subprocess.run([sys.executable, __file__, "--out", str(out), "--scenario", s,
                                   "--size", f"{size[0]}x{size[1]}"], check=False).returncode
        sys.exit(bad)
    sys.path.insert(0, str(ROOT / "relay"))
    tmp = Path(tempfile.mkdtemp(prefix="symspot-relay-"))
    port = free_port()
    relay, token = start_relay(port, tmp)
    try:
        log, shots = Harness(out, a.scenario, f"http://127.0.0.1:{port}", token, size).run()
    finally:
        relay.terminate()
    ignored = IGNORED + (("QML Image: Connection refused",) if a.scenario == "offline" else ())
    log = [ln for ln in log if not any(p in ln for p in ignored)]
    errors = [ln for ln in log if ln.startswith(("WARN", "ERROR", "FATAL", "HARNESS-ERROR")) or ERROR_RE.search(ln)]
    # The token is made up (demo relay on loopback), but keep it out of logs anyway.
    print(f"\n== {a.scenario}: {len(shots)} screenshots, {len(errors)} warnings/errors")
    for ln in log:
        print("  ", ln.replace(token, "<token>")[:400])
    sys.exit(1 if errors else 0)


if __name__ == "__main__":
    main()
