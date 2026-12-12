"""Desktop harness for the Symao3 UI.

Runs the phone's real QML (phone/qml) on Qt 6 / PySide6 with stand-ins for the Symbian
components (tools/uiharness/mock), against the real ao3relay (started as a subprocess,
seeded with two test EPUBs: one with a cover and a multi-page chapter). Scripted scenarios
take screenshots into dist/ui/ and every QML error is collected; the run fails on any error.

It is not the phone: fonts, the Belle theme and Qt 4.7 quirks differ. It catches binding and
JS errors and layout mistakes early, and shows what every screen looks like.

  uv pip install --python relay/.venv/bin/python PySide6-Essentials
  relay/.venv/bin/python tools/uiharness/run.py [--scenario library|book|reader|search|all] [--out DIR]
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]  # apps/ao3
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

from PySide6.QtCore import QEventLoop, QObject, QPointF, QEvent, QTimer, Qt, QUrl  # noqa: E402
from PySide6.QtGui import QGuiApplication, QMouseEvent  # noqa: E402
from PySide6.QtQml import QQmlComponent, QQmlEngine, QQmlExpression  # noqa: E402
from PySide6.QtQuick import QQuickView  # noqa: E402

KEY = "harness-key-0123456789abcdef"


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


# ----------------------------------------------------------------------------- QML preprocessing

def prepare_qml(dst: Path) -> Path:
    shutil.copytree(ROOT / "phone" / "qml", dst / "qml")
    for f in (dst / "qml").rglob("*"):
        if f.suffix not in (".qml", ".js"):
            continue
        t = f.read_text()
        t = t.replace("import QtQuick 1.1", "import QtQuick 2.15")
        if "openDatabaseSync(" in t and f.suffix == ".qml":
            t = t.replace("import QtQuick 2.15", "import QtQuick 2.15\nimport QtQuick.LocalStorage 2.15 as Sql", 1)
        if "openDatabaseSync(" in t and f.suffix == ".js":
            t = t.replace(".pragma library", ".pragma library\n.import QtQuick.LocalStorage 2.15 as Sql")
        t = t.replace("openDatabaseSync(", "Sql.LocalStorage.openDatabaseSync(")
        if f.name == "main.qml":
            # The real PageStackWindow pushes initialPage itself; the mock does not.
            hook = ("Component.onCompleted: { if (pageStack.depth === 0 && initialPage) pageStack.push(initialPage) }\n")
            t = t.rstrip()
            assert t.endswith("}")
            t = t[:-1] + hook + "}\n"
        f.write_text(t)
    return dst / "qml" / "main.qml"


# ----------------------------------------------------------------------------- relay + seed books

def _epub(path: Path, title: str, author: str, chapters: list, cover: bool):
    import zipfile
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("META-INF/container.xml",
                   '<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles>'
                   '<rootfile full-path="OEBPS/content.opf"/></rootfiles></container>')
        meta = '<meta name="cover" content="cov"/>' if cover else ""
        cov_item = '<item id="cov" href="cover.png" media-type="image/png"/>' if cover else ""
        items = "".join('<item id="c%d" href="c%d.xhtml" media-type="application/xhtml+xml"/>' % (i, i)
                        for i in range(len(chapters)))
        spine = "".join('<itemref idref="c%d"/>' % i for i in range(len(chapters)))
        z.writestr("OEBPS/content.opf",
                   '<package xmlns="http://www.idpf.org/2007/opf" xmlns:dc="http://purl.org/dc/elements/1.1/">'
                   '<metadata><dc:title>%s</dc:title><dc:creator>%s</dc:creator>%s</metadata>'
                   '<manifest>%s%s</manifest><spine>%s</spine></package>'
                   % (title, author, meta, items, cov_item, spine))
        for i, (heading, body) in enumerate(chapters):
            z.writestr("OEBPS/c%d.xhtml" % i,
                       "<html><body><h2>%s</h2>%s</body></html>" % (heading, body))
        if cover:
            # a real 1x1 PNG: the QML Image must be able to decode it for the cover to show
            import base64
            z.writestr("OEBPS/cover.png", base64.b64decode(
                "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="))


def start_relay(port: int, tmp: Path) -> tuple[subprocess.Popen, dict]:
    """The real ao3relay on 127.0.0.1:port with two books uploaded. Returns (proc, {title: id})."""
    env = dict(os.environ, AO3RELAY_KEY=KEY, AO3RELAY_DATA=str(tmp / "data"), AO3RELAY_HOST="127.0.0.1",
               AO3RELAY_PORT=str(port))
    proc = subprocess.Popen([sys.executable, "-m", "ao3relay"], cwd=ROOT / "relay", env=env,
                            stdout=open(tmp / "relay.log", "w"), stderr=subprocess.STDOUT)
    base = f"http://127.0.0.1:{port}"
    for _ in range(100):
        try:
            urllib.request.urlopen(base + "/v1/health", timeout=1)
            break
        except OSError:
            time.sleep(0.1)
    else:
        proc.kill()
        sys.exit("relay did not start: " + (tmp / "relay.log").read_text())

    long_body = "".join("<p>%s</p>" % ("lorem ipsum dolor sit amet " * 30) for _ in range(30)) + \
                "<p>the needle hides in this chapter</p>"
    books = {}
    for name, title, author, chapters, cover in (
        ("a.epub", "Long Sample", "writer one", [("One", "<p>short first</p>"), ("Two", long_body)], True),
        ("b.epub", "Another Tale", "writer two", [("Only", "<p>all alone</p>")], False),
    ):
        p = tmp / name
        _epub(p, title, author, chapters, cover)
        req = urllib.request.Request(base + "/v1/upload", data=p.read_bytes(),
                                     headers={"X-Relay-Key": KEY}, method="POST")
        with urllib.request.urlopen(req, timeout=30) as r:
            books[title] = json.load(r)["id"]
        time.sleep(5.1)  # the relay rate-limits uploads to one per 5 s per key
    return proc, books


# ----------------------------------------------------------------------------- harness

class Harness:
    def __init__(self, out: Path, scenario: str, port: int, size=(360, 640), theme: str = ""):
        self.out, self.scenario, self.port, self.size = out, scenario, port, size
        self.theme = theme
        self.base = f"http://127.0.0.1:{port}"
        self.log: list[str] = []
        self.shots: list[str] = []
        self.steps: list[tuple[int, callable]] = []
        self.tmp = Path(tempfile.mkdtemp(prefix="symao3-ui-"))
        self.app = QGuiApplication.instance() or QGuiApplication(sys.argv)
        self.qtlog = self.tmp / "qt.log"
        os.environ["QT_MESSAGE_PATTERN"] = ("%{if-warning}WARN%{endif}%{if-critical}ERROR%{endif}"
                                            "%{if-fatal}FATAL%{endif} %{message}")
        self._saved_err = os.dup(2)
        os.dup2(os.open(self.qtlog, os.O_WRONLY | os.O_CREAT | os.O_TRUNC), 2)
        main = prepare_qml(self.tmp / "app")
        self.view = QQuickView()
        eng = self.view.engine()
        eng.addImportPath(str(Path(__file__).parent / "mock"))
        eng.setOfflineStoragePath(str(self.tmp / "storage"))
        kv = {"baseUrl": self.base, "relayKey": KEY}
        if self.theme:
            kv["theme"] = self.theme
        self.seed_settings(eng, kv)
        ctx = eng.rootContext()
        ctx.setContextProperty("platformStyle", {
            "fontFamilyRegular": "Helvetica", "fontSizeLarge": 22, "fontSizeMedium": 20, "fontSizeSmall": 18,
            "paddingSmall": 4, "paddingMedium": 8, "paddingLarge": 12, "borderSizeMedium": 20, "graphicSizeSmall": 32,
            "colorNormalLight": "#FFFFFF", "colorNormalMid": "#A6A6A6", "colorNormalDark": "#4D4D4D",
            "colorNormalLink": "#5EA6FF", "colorPressed": "#FFFFFF", "colorBackground": "#000000",
        })
        self.view.setResizeMode(QQuickView.SizeRootObjectToView)
        self.view.resize(*self.size)
        self.view.setSource(QUrl.fromLocalFile(str(main)))
        self.view.show()

    def seed_settings(self, eng, kv):
        """Write Store.js's table the way the app does, so it starts configured."""
        rows = ";".join("tx.executeSql('INSERT OR REPLACE INTO kv VALUES(?, ?)', [%s, %s])"
                        % (json.dumps(k), json.dumps(v)) for k, v in kv.items())
        src = ("import QtQuick 2.15\nimport QtQuick.LocalStorage 2.15\nQtObject { Component.onCompleted: {"
               " var db = LocalStorage.openDatabaseSync('Symao3', '1.0', 'Symao3 reader', 1000000);"
               " db.transaction(function (tx) { tx.executeSql('CREATE TABLE IF NOT EXISTS kv(k TEXT PRIMARY KEY, v TEXT)');"
               f" {rows}; }}); }} }}")
        c = QQmlComponent(eng)
        c.setData(src.encode(), QUrl("seed.qml"))
        obj = c.create()
        if obj is None:
            self.log.append("HARNESS-ERROR seed: " + c.errorString())
        self._seed = obj

    def root(self):
        return self.view.rootObject()

    def js(self, expr, obj=None):
        obj = obj or self.root()
        if obj is None:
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
        orig = self.js("app.pageStack.currentPage ? app.pageStack.currentPage.objectName : ''")
        self.js(f"app.pageStack.currentPage.objectName = '{name}'")
        p = self.root().findChild(QObject, name)
        self.js(f"app.pageStack.currentPage.objectName = {json.dumps(orig or '')}")
        if p is None:
            self.log.append(f"HARNESS-ERROR no current page for {expr!r}")
            return None
        return self.js(expr, p)

    def wait_for(self, expr, want, timeout_ms=8000, label=""):
        """Poll a JS expression until it equals `want` (or just truthy when want is True)."""
        deadline = timeout_ms
        while deadline > 0:
            loop = QEventLoop()
            QTimer.singleShot(100, loop.quit)
            loop.exec()
            deadline -= 100
            v = self.js(expr)
            if want is True and v:
                return True
            if v == want:
                return True
        self.log.append(f"HARNESS-ERROR wait_for {label or expr!r}: got {self.js(expr)!r}, wanted {want!r}")
        return False

    def shot(self, name):
        img = self.view.grabWindow()
        p = self.out / f"{self.scenario}-{name}.png"
        img.save(str(p))
        self.shots.append(str(p))

    def mouse(self, kind, x, y):
        types = {"press": QEvent.Type.MouseButtonPress, "move": QEvent.Type.MouseMove,
                 "release": QEvent.Type.MouseButtonRelease}
        held = Qt.MouseButton.NoButton if kind == "release" else Qt.MouseButton.LeftButton
        button = Qt.MouseButton.NoButton if kind == "move" else Qt.MouseButton.LeftButton
        pos = QPointF(x, y)
        QGuiApplication.sendEvent(self.view, QMouseEvent(types[kind], pos, pos, self.view.mapToGlobal(pos),
                                                         button, held, Qt.KeyboardModifier.NoModifier))

    def tap(self, x, y):
        self.mouse("press", x, y)
        QTimer.singleShot(60, lambda: self.mouse("release", x, y))

    def long_press(self, x, y, hold_ms=800):
        self.mouse("press", x, y)
        QTimer.singleShot(hold_ms, lambda: self.mouse("release", x, y))

    def at(self, ms, fn):
        self.steps.append((ms, fn))

    def check(self, ok, why):
        if not ok:
            self.log.append(f"HARNESS-ERROR check failed: {why}")

    def _safe(self, fn):
        def go():
            try:
                fn()
            except Exception as e:
                self.log.append(f"HARNESS-ERROR {type(e).__name__}: {e}")
        return go

    # ---- scenarios

    def _scenario_library(self, step):
        step(2500, lambda: self.shot("01-library"))
        step(0, lambda: self.check(self.js("app.pageStack.currentPage.books.length") == 2,
                                   "two books in the list"))
        # mark the long book as read-into, re-fetch, switch to "recent": it must come first
        def seed_recent():
            self._set_progress(self.js(self.OPEN_LONG), 1, 0)
            self.pjs("refresh()")
        step(200, seed_recent)
        step(2000, lambda: (self.js("app.cycleSort()"), self.pjs("reSort()")))
        step(500, lambda: self.check(self.pjs("books[0].title") == "Long Sample",
                                     "recent sort puts the book with progress first"))
        step(100, lambda: self.shot("01b-library-recent"))
        # filter box: typing narrows the list by title/author
        step(100, lambda: self.pjs("filter = 'long'; apply()"))
        step(300, lambda: self.check(self.pjs("books.length") == 1 and self.pjs("books[0].title") == "Long Sample",
                                     "filter narrows to the matching book"))
        step(100, lambda: self.pjs("filter = ''; apply()"))
        step(300, lambda: self.check(self.pjs("books.length") == 2, "clearing the filter restores the list"))
        # a term that matches no title/author but exists inside a book: global search finds it
        step(100, lambda: self.pjs("filter = 'needle'; apply()"))
        step(2000, lambda: self.check(self.pjs("books.length") == 0, "no local title match for 'needle'"))
        step(0, lambda: self.check(self.pjs("globalResults.length") == 1
                                   and "needle" in (self.pjs("Api.globalHitLabel(globalResults[0])") or ""),
                                   "global /v1/search found the needle"))
        step(100, lambda: self.shot("01c-library-globalsearch"))
        # delete flow: removeBook opens the confirm dialog (ids don't resolve in page-scope
        # expressions, so the dialog is found as a child object and driven from Python)
        step(100, lambda: self.pjs("filter = ''; apply()"))
        step(500, lambda: self.long_press(180, 100))
        step(1200, lambda: self._open_delete_dialog())
        step(100, lambda: self.check(self._dialog is not None and self.js("visible", self._dialog) == True,
                                     "delete dialog opened"))
        step(100, lambda: self.js("accept()", self._dialog))
        step(2500, lambda: self.check(self.pjs("books.length") == 1, "list dropped to one book"))
        step(0, lambda: self.check(len(self._http_library()) == 1, "relay also has one book left"))

    def _open_delete_dialog(self):
        self._dialog = None
        for c in self.root().findChildren(QObject):
            if c.metaObject().className().endswith("QueryDialog") or "QueryDialog" in c.metaObject().className():
                self._dialog = c
        if self._dialog is None:  # dialog not reparented yet: open it via the page function
            self.pjs("removeBook(books[0].id)")
            for c in self.root().findChildren(QObject):
                if "QueryDialog" in c.metaObject().className():
                    self._dialog = c

    def _http_library(self):
        req = urllib.request.Request(self.base + "/v1/library", headers={"X-Relay-Key": KEY})
        with urllib.request.urlopen(req, timeout=10) as r:
            return json.load(r)["books"]

    def _scenario_library(self, step):
        step(2500, lambda: self.shot("01-library"))
        step(0, lambda: self.check(self.js("app.pageStack.currentPage.books.length") == 2,
                                   "two books in the list"))
        # mark the long book as read-into, re-fetch, switch to "recent": it must come first
        def seed_recent():
            self._set_progress(self.js(self.OPEN_LONG), 1, 0)
            self.pjs("refresh()")
        step(200, seed_recent)
        step(2000, lambda: (self.js("app.cycleSort()"), self.pjs("reSort()")))
        step(500, lambda: self.check(self.pjs("books[0].title") == "Long Sample",
                                     "recent sort puts the book with progress first"))
        step(100, lambda: self.shot("01b-library-recent"))
        # filter box: typing narrows the list by title/author
        step(100, lambda: self.pjs("filter = 'long'; apply()"))
        step(300, lambda: self.check(self.pjs("books.length") == 1 and self.pjs("books[0].title") == "Long Sample",
                                     "filter narrows to the matching book"))
        step(100, lambda: self.pjs("filter = ''; apply()"))
        step(300, lambda: self.check(self.pjs("books.length") == 2, "clearing the filter restores the list"))
        # a term that matches no title/author but exists inside a book: global search finds it
        step(100, lambda: self.pjs("filter = 'needle'; apply()"))
        step(2000, lambda: self.check(self.pjs("books.length") == 0, "no local title match for 'needle'"))
        step(0, lambda: self.check(self.pjs("globalResults.length") == 1
                                   and "needle" in (self.pjs("Api.globalHitLabel(globalResults[0])") or ""),
                                   "global /v1/search found the needle"))
        step(100, lambda: self.shot("01c-library-globalsearch"))
        # delete flow: removeBook opens the confirm dialog (ids don't resolve in page-scope
        # expressions, so the dialog is found as a child object and driven from Python)
        step(100, lambda: self.pjs("filter = ''; apply()"))
        step(500, lambda: self.long_press(180, 100))
        step(1200, lambda: self._open_delete_dialog())
        step(100, lambda: self.check(self._dialog is not None and self.js("visible", self._dialog) == True,
                                     "delete dialog opened"))
        step(100, lambda: self.js("accept()", self._dialog))
        step(2500, lambda: self.check(self.pjs("books.length") == 1, "list dropped to one book"))
        step(0, lambda: self.check(len(self._http_library()) == 1, "relay also has one book left"))

    def _open_delete_dialog(self):
        self._dialog = None
        for c in self.root().findChildren(QObject):
            if c.metaObject().className().endswith("QueryDialog") or "QueryDialog" in c.metaObject().className():
                self._dialog = c
        if self._dialog is None:  # dialog not reparented yet: open it via the page function
            self.pjs("removeBook(books[0].id)")
            for c in self.root().findChildren(QObject):
                if "QueryDialog" in c.metaObject().className():
                    self._dialog = c

    def _http_library(self):
        req = urllib.request.Request(self.base + "/v1/library", headers={"X-Relay-Key": KEY})
        with urllib.request.urlopen(req, timeout=10) as r:
            return json.load(r)["books"]

    def _set_field(self, placeholder, value):
        # ids don't resolve in page-scope expressions; drive the TextField object directly
        page = self.root().findChild(QObject, "")  # placeholder, replaced below
        cur = self.js("app.pageStack.currentPage")
        for c in cur.findChildren(QObject):
            if "TextField" in c.metaObject().className() and c.property("placeholderText") == placeholder:
                c.setProperty("text", value)
                return
        self.log.append("HARNESS-ERROR no field with placeholder %r" % placeholder)

    # the seeded "Long Sample" (2 chapters, cover, multi-page chapter); the list is title-sorted
    OPEN_LONG = ("(function(){ var bs = app.pageStack.currentPage.books;"
                 " for (var i = 0; i < bs.length; i++) if (bs[i].chapters === 2) return bs[i].id; return '' })()")

    def _set_progress(self, bid, ch, page):
        req = urllib.request.Request(self.base + "/v1/book/%s/progress" % bid,
                                     data=json.dumps({"ch": ch, "page": page}).encode(),
                                     headers={"X-Relay-Key": KEY, "Content-Type": "application/json"},
                                     method="POST")
        with urllib.request.urlopen(req, timeout=10) as r:
            assert r.status == 200

    def _get_progress(self, bid):
        req = urllib.request.Request(self.base + "/v1/book/" + bid, headers={"X-Relay-Key": KEY})
        with urllib.request.urlopen(req, timeout=10) as r:
            return json.load(r).get("progress")

    def _get_book(self, bid):
        req = urllib.request.Request(self.base + "/v1/book/" + bid, headers={"X-Relay-Key": KEY})
        with urllib.request.urlopen(req, timeout=10) as r:
            return json.load(r)

    def _post_bookmark(self, bid, ch, page, note):
        req = urllib.request.Request(self.base + "/v1/book/%s/bookmark" % bid,
                                     data=json.dumps({"ch": ch, "page": page, "note": note}).encode(),
                                     headers={"X-Relay-Key": KEY, "Content-Type": "application/json"},
                                     method="POST")
        with urllib.request.urlopen(req, timeout=10) as r:
            assert r.status == 200

    def _scenario_book(self, step):
        def seed_and_open():
            self.bid = self.js(self.OPEN_LONG)  # library page is current here
            self._set_progress(self.bid, 1, 0)  # pretend we read to ch 2
            self.js("app.pageStack.push(Qt.resolvedUrl('BookPage.qml'), { bookId: %s })" % json.dumps(self.bid))
        step(2500, seed_and_open)
        step(2500, lambda: self.shot("02-book"))
        step(0, lambda: self.check(self.pjs("book !== null && book.chapters.length === 2"), "TOC loaded"))
        step(0, lambda: self.check(self.pjs("book.progress && book.progress.ch === 1"), "progress shown"))
        step(1500, lambda: self.check(self.pjs("coverUri") != "", "cover data URI loaded"))
        step(0, lambda: self.check(self.pjs("cover.status") == 1, "cover image decoded (Image.Ready)"))
        # "Start over" resets the stored progress to the first page
        step(100, lambda: self.pjs("startOver()"))
        step(1500, lambda: self.check((self._get_progress(self.bid) or {}).get("ch") == 0,
                                       "start over reset progress to ch 0"))
        # bookmarks seeded over HTTP show in the book page's bookmark section
        step(100, lambda: self._post_bookmark(self.bid, 1, 2, "the good part"))
        step(100, lambda: self.pjs("load()"))
        step(1500, lambda: self.check(self.pjs("book.bookmarks.length") == 1
                                       and self.pjs("book.bookmarks[0].note") == "the good part",
                                       "bookmark appears in book info"))
        # re-page at a bigger size: fewer pages, same book id, progress+bookmarks reset,
        # and the local page cache dropped (pages moved)
        step(100, lambda: self.pjs("Store.setNum('rechunkChars', 20000); app.reloadSettings();"
                                   " Store.setJson('page:stale:0:0', { text: 'x' })"))
        step(100, lambda: self.pjs("repage()"))
        step(3000, lambda: self.check(self.pjs("book !== null && book.pages") < 4,
                                       "re-page reduced the page count (pages=%s)" % self.pjs("book && book.pages")))
        step(500, lambda: self.check(self._get_book(self.bid).get("progress") is None
                                     and self._get_book(self.bid).get("bookmarks") == [],
                                     "rechunk reset progress and bookmarks"))
        step(300, lambda: self.check(self.pjs("Store.getJson('page:stale:0:0', null) === null"),
                                     "re-page cleared the local page cache"))

    def _scenario_reader(self, step):
        step(2500, lambda: self.js(
            "app.pageStack.push(Qt.resolvedUrl('BookPage.qml'), { bookId: %s })" % self.OPEN_LONG))
        step(2000, lambda: self.pjs("openAt(1, 0)"))
        step(2500, lambda: self.shot("03-reader"))
        step(0, lambda: self.check(self.pjs("current !== null && current.ch === 1"), "reader on chapter 2"))
        step(0, lambda: self.check("min left" in (self.pjs("navLabel()") or ""), "ETA label shows minutes left"))
        step(0, lambda: self.check(self.pjs("Store.getJson('page:' + bookId + ':' + ch + ':' + page, null) !== null"),
                                   "viewed page is cached locally"))
        step(0, lambda: self.check(bool(self.pjs("current.pages")) and self.pjs("current.pages") > 1,
                                   "multi-page chapter"))
        step(100, lambda: self.pjs("go(current.next)"))
        step(2000, lambda: self.shot("04-reader-next"))
        step(0, lambda: self.check(self.pjs("current.page") == 1, "moved to page 2"))
        # the page after the current one was prefetched into the local cache
        step(1500, lambda: self.check(
            self.pjs("Store.getJson('page:' + bookId + ':' + current.ch + ':' + (current.page + 1), null) !== null"),
            "next page prefetched into the local cache"))
        # edge tap turns the page back (left edge x=20; right edge would go forward again)
        step(100, lambda: self.tap(20, 300))
        step(1500, lambda: self.check(self.pjs("current.page") == 0, "left-edge tap went back to page 1"))
        step(100, lambda: self.tap(340, 300))
        step(1500, lambda: self.check(self.pjs("current.page") == 1, "right-edge tap went forward again"))
        # progress was written back for the page just shown: ask the relay directly, from outside the app
        step(500, lambda: self._check_progress())
        # the ★ button bookmarks the current page
        step(100, lambda: self.pjs("addBookmark()"))
        step(1500, lambda: self.check(len(self._get_book(self.pjs("bookId")).get("bookmarks", [])) >= 1,
                                       "★ bookmarked the page (seen over HTTP)"))
        # chapter jump overlay: open, both chapters listed, jump to chapter 1
        step(100, lambda: self.pjs("showToc = true"))
        step(1500, lambda: self.check(self.pjs("bookInfo.chapters.length") == 2, "TOC overlay lists 2 chapters"))
        step(100, lambda: self.shot("04b-reader-toc"))
        step(100, lambda: self.pjs("go({ ch: 0, page: 0 })"))
        step(1500, lambda: self.check(self.pjs("current.ch") == 0 and not self.pjs("showToc"),
                                       "jumped to chapter 1, overlay closed"))
        # page scrubber: global page index -> {ch, page} (toc: ch 1 has 1 page, ch 2 has 3)
        step(100, lambda: self.pjs("scrubTo(3)"))
        step(1500, lambda: self.check(self.pjs("current.ch") == 1 and self.pjs("current.page") == 2,
                                       "scrubber jumped to global page 3 (ch 2, page 3)"))
        step(100, lambda: self.pjs("scrubTo(0)"))
        step(1500, lambda: self.check(self.pjs("current.ch") == 0 and self.pjs("current.page") == 0,
                                       "scrubber back to global page 0 (ch 1, page 1)"))
        step(0, lambda: self.check(self.pjs("scrubMax") == self.pjs("current.book_pages") - 1,
                                   "scrubber range is the book's page count"))

    def _check_progress(self):
        try:
            bid = self.pjs("bookId")
            req = urllib.request.Request(self.base + "/v1/book/" + bid, headers={"X-Relay-Key": KEY})
            with urllib.request.urlopen(req, timeout=10) as r:
                prog = json.load(r).get("progress")
            self.check(prog == {"ch": 1, "page": 1, "at": prog["at"]} if prog else False,
                       "relay remembers ch 1 page 1, got %r" % (prog,))
        except Exception as e:
            self.log.append(f"HARNESS-ERROR progress check: {e}")

    def _scenario_settings(self, step):
        step(2500, lambda: self.js("app.pageStack.push(Qt.resolvedUrl('SettingsPage.qml'))"))
        step(1500, lambda: self.shot("06-settings"))
        step(100, lambda: self.pjs("testConnection()"))
        step(5000, lambda: self.check("book" in (self.js("banner.text") or ""),
                                      "test connection reports the book count (banner=%r)" % self.js("banner.text")))
        # content cache: seed a page cache entry, clear it, gone
        step(100, lambda: self.pjs("Store.setJson('page:seed:0:0', { text: 'x' });"
                                   " Store.setJson('book:seed', { title: 'y' })"))
        step(200, lambda: self.check(self.pjs("Store.getJson('page:seed:0:0', null) !== null"), "cache seeded"))
        step(100, lambda: self.pjs("Store.clearContentCache()"))
        step(300, lambda: self.check(self.pjs("Store.getJson('page:seed:0:0', null) === null")
                                   and self.pjs("Store.getJson('book:seed', null) === null"),
                                   "clearContentCache removed page and book entries"))
        # wrong key must say so, not just "no answer"
        step(100, lambda: self.pjs("testConnection(undefined, 'wrong-key-wrong-key-wrong')"))
        step(5000, lambda: self.check("key is wrong" in (self.js("banner.text") or ""),
                                      "wrong key is reported as such (banner=%r)" % self.js("banner.text")))

    def _scenario_search(self, step):
        step(2500, lambda: self.js(
            "app.pageStack.push(Qt.resolvedUrl('BookPage.qml'), { bookId: %s })" % self.OPEN_LONG))
        step(2000, lambda: self.pjs("openAt(1, 0)"))
        step(2500, lambda: self.pjs("searching = true"))
        step(100, lambda: self.pjs("search('needle')"))
        step(2000, lambda: self.shot("05-search"))
        step(0, lambda: self.check(self.pjs("results.length") == 1, "one hit for 'needle'"))
        step(0, lambda: self.check("needle" in (self.pjs("results[0].snippet") or ""), "snippet contains the hit"))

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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "dist" / "ui"))
    ap.add_argument("--scenario", default="all",
                    choices=["all", "library", "book", "reader", "search", "settings"])
    ap.add_argument("--size", default="360x640")
    # The light theme: e.g. --theme light --out dist/ui-light
    ap.add_argument("--theme", default="", choices=["", "dark", "light"])
    a = ap.parse_args()
    size = tuple(int(v) for v in a.size.lower().split("x"))
    out = Path(a.out).resolve()
    if ROOT not in out.parents and out != ROOT:
        ap.error("--out must be inside %s" % ROOT)
    out.mkdir(parents=True, exist_ok=True)
    scenarios = ["library", "book", "reader", "search", "settings"] if a.scenario == "all" else [a.scenario]
    if len(scenarios) > 1:  # one Qt app per process: re-run ourselves per scenario
        bad = 0
        for s in scenarios:
            bad |= subprocess.run([sys.executable, __file__, "--out", str(out), "--scenario", s,
                                   "--size", "%dx%d" % size, "--theme", a.theme]).returncode  # NOSONAR dev tool, fixed args
        sys.exit(bad)
    tmp = Path(tempfile.mkdtemp(prefix="symao3-relay-"))
    port = free_port()
    relay, books = start_relay(port, tmp)
    try:
        log, shots = Harness(out, scenarios[0], port, size, a.theme).run()
    finally:
        relay.terminate()
    errors = [ln for ln in log if ln.startswith(("ERROR", "FATAL", "HARNESS-ERROR")) or
              re.search(r"(TypeError|ReferenceError|is not defined|Cannot assign|Unable to assign|is not a function|"
                        r"Cannot read|is not a type|Type error|Unable to determine)", ln)]
    print(f"\n== {scenarios[0]}: {len(shots)} screenshots, {len(errors)} errors")
    for ln in log:
        print("  ", ln[:400])
    sys.exit(1 if errors else 0)


if __name__ == "__main__":
    main()
