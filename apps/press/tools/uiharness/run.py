"""Desktop harness for the Sympress UI.

Runs the phone's real QML (phone/qml) on Qt 6 with stand-ins for the Symbian components (mock/),
against the real relay in demo mode. It taps through every screen, saves screenshots in dist/ui/, and
fails on any QML warning or failed check.

It is not the phone: fonts, the Belle theme and Qt 4.7's quirks differ (tools/qml4check covers the
Qt 4 syntax). It finds script errors, broken bindings and layout mistakes.

  uv pip install --python relay/.venv/bin/python PySide6-Essentials
  relay/.venv/bin/python tools/uiharness/run.py [--scenario setup|join|firstrun|lists|reader|offline|all] [--out DIR]
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]  # apps/press
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")
sys.path.insert(0, str(ROOT.parents[1] / "tools" / "uiharness"))

from PySide6.QtCore import QEvent, QEventLoop, QObject, QPointF, Qt, QTimer, QUrl, Slot  # noqa: E402
from PySide6.QtGui import QDesktopServices, QGuiApplication, QMouseEvent  # noqa: E402
from PySide6.QtQuick import QQuickItem, QQuickView  # noqa: E402
from qt6 import HarnessBase, free_port, prepare_qml_tree  # noqa: E402

# Qt 6 complaining about Qt 4 style, or about the desktop. Everything else is a failure.
HARMLESS = ("Implicitly defined onFoo properties in Connections", "Injection of parameters into signal handlers", "Populating font family aliases")


def for_qt6(file: Path, text: str) -> str:
    if "openDatabaseSync(" in text:
        text = text.replace(".pragma library", ".pragma library\n.import QtQuick.LocalStorage 2.15 as Sql", 1)
        text = text.replace("openDatabaseSync(", "Sql.LocalStorage.openDatabaseSync(")
    return text


class Relay:
    """`sympress_relay --demo`, behind a gate the harness can shut to play "no connection"."""

    def __init__(self, tmp: Path, event_seconds: int = 0, public: bool = False):
        inner, self.port = free_port(), free_port()
        self.open = True
        env = dict(os.environ, SYMPRESS_DEMO_EVENT_SECONDS=str(event_seconds), SYMPRESS_OPEN="1" if public else "")
        self.log = open(tmp / "relay.log", "w")
        self.proc = subprocess.Popen([sys.executable, "-W", "ignore", "-m", "sympress_relay", "--demo", "--host", "127.0.0.1", "--port", str(inner)],
                                     cwd=ROOT / "relay", env=env, stdout=self.log, stderr=self.log)
        for _ in range(600):
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{inner}/api/v1/health", timeout=1)
                break
            except OSError:
                time.sleep(0.1)
        else:
            self.stop()
            sys.exit("the relay did not start: " + (tmp / "relay.log").read_text())
        self.loop = asyncio.new_event_loop()
        self.pipes: set = set()
        ready = threading.Event()
        threading.Thread(target=self._gate, args=(inner, ready), daemon=True).start()
        ready.wait(5)

    def _gate(self, inner: int, ready: threading.Event):
        async def pump(reader, writer):
            try:
                while data := await reader.read(65536):
                    writer.write(data)
                    await writer.drain()
            except (OSError, asyncio.CancelledError):
                pass
            finally:
                writer.close()

        async def client(reader, writer):
            if not self.open:
                writer.transport.abort()
                return
            try:
                there, back = await asyncio.open_connection("127.0.0.1", inner)
            except OSError:         # the relay is stopping while the app still asks
                writer.transport.abort()
                return
            self.pipes |= {writer, back}
            await asyncio.gather(pump(reader, back), pump(there, writer))
            self.pipes -= {writer, back}

        async def serve():
            await asyncio.start_server(client, "127.0.0.1", self.port)
            ready.set()

        asyncio.set_event_loop(self.loop)
        self.loop.create_task(serve())
        self.loop.run_forever()

    def shut(self):
        self.open = False
        self.loop.call_soon_threadsafe(lambda: [w.transport.abort() for w in list(self.pipes)])

    def stop(self):
        self.proc.terminate()
        self.proc.wait(30)
        self.log.close()


class Browser(QObject):
    """Takes the addresses the app would open in the phone's browser."""

    def __init__(self):
        super().__init__()
        self.opened: list[str] = []
        for scheme in ("http", "https"):
            QDesktopServices.setUrlHandler(scheme, self, "browse")

    @Slot(QUrl)
    def browse(self, url):
        self.opened.append(url.toString())


class Harness(HarnessBase):
    def __init__(self, out: Path, scenario: str, relay: Relay, tmp: Path):
        self.out, self.scenario, self.relay, self.tmp = out, scenario, relay, tmp
        self.log: list[str] = []
        self.shots: list[str] = []
        self.app = QGuiApplication.instance() or QGuiApplication(sys.argv)
        self.browser = Browser()
        self.opened = self.browser.opened
        # Scenarios type their own relay; only "join" has one built in, like the real app.
        built_in = f"http://127.0.0.1:{relay.port}" if scenario == "join" else ""

        def patch(file: Path, text: str) -> str:
            if file.name == "config.js":
                text = re.sub(r'var relay = "[^"]*";', f'var relay = "{built_in}";', text)
                text = re.sub(r'var audio = "[^"]*";', 'var audio = "";', text)
            return for_qt6(file, text)

        self.main = prepare_qml_tree(ROOT / "phone" / "qml", tmp / "app", patch)
        self.view = None
        self.old: list[QQuickView] = []

    def start_app(self):
        """Start the app, or start it again with the same storage."""
        if self.view:
            self.view.setSource(QUrl())
            self.view.hide()
            self.old.append(self.view)      # deleting a view while its requests end crashes PySide
            self.wait(50)
        self.view = QQuickView()
        eng = self.view.engine()
        eng.addImportPath(str(Path(__file__).parent / "mock"))
        eng.setOfflineStoragePath(str(self.tmp / "storage"))
        self.view.setResizeMode(QQuickView.ResizeMode.SizeRootObjectToView)
        self.view.resize(360, 640)
        self.view.setSource(QUrl.fromLocalFile(str(self.main)))
        self.view.show()
        self.view.requestActivate()
        self.wait(200)

    # ---- looking and touching
    def wait(self, ms: int):
        loop = QEventLoop()
        QTimer.singleShot(ms, loop.quit)
        loop.exec()

    def until(self, what: str, test, ms: int = 8000) -> bool:
        end = time.monotonic() + ms / 1000
        while time.monotonic() < end:
            if test():
                return True
            self.wait(40)
        self.log.append(f"HARNESS-ERROR timed out: {what}")
        self.shot("failed-" + what.replace(" ", "-").replace("/", "-")[:40])
        return False

    def check(self, what: str, ok):
        if not ok:
            self.log.append(f"HARNESS-ERROR {what}")
        return ok

    def page(self) -> QObject:
        return self.js("app.pageStack.currentPage")

    def on_page(self, name: str):
        self.until(f"page {name}", lambda: self.page() is not None and self.page().objectName() == name)
        self.wait(80)

    def client(self, expr: str):
        return self.js("client." + expr)

    def items(self):
        def walk(item):
            if item.isVisible() and item.opacity() > 0:
                yield item
                for child in sorted(item.childItems(), key=lambda c: c.z()):
                    yield from walk(child)
        return list(walk(self.view.contentItem()))      # dialogs and menus sit beside the root

    def texts(self) -> list[str]:
        return [t for i in self.items() if isinstance(t := i.property("text"), str) and t and i.width() > 0]

    def sees(self, text: str) -> bool:
        return any(text in t for t in self.texts())

    def spot(self, item: QQuickItem) -> QPointF:
        return item.mapToScene(QPointF(item.width() / 2, item.height() / 2))

    def tap_item(self, item: QQuickItem, hold: bool = False):
        pos = self.spot(item)
        for kind in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonRelease):
            down = kind == QEvent.Type.MouseButtonPress
            QGuiApplication.sendEvent(self.view, QMouseEvent(kind, pos, pos, self.view.mapToGlobal(pos), Qt.MouseButton.LeftButton,
                                                             Qt.MouseButton.LeftButton if down else Qt.MouseButton.NoButton,
                                                             Qt.KeyboardModifier.NoModifier))
            if down and hold:
                self.wait(1000)
        self.wait(120)

    def tap(self, text: str, hold: bool = False, right: bool = False):
        """Tap the item that shows this text; the one on top when there are more, or the rightmost."""
        found = [i for i in self.items() if i.property("text") == text and 0 <= self.spot(i).y() <= 640 and 0 <= self.spot(i).x() <= 360]
        if self.check(f"nothing to tap with the text {text!r}; on screen: {self.texts()[:40]}", found):
            self.tap_item(max(found, key=lambda i: self.spot(i).x()) if right else found[-1], hold)

    def tap_icon(self, name: str, n: int = 0):
        """Tap the nth button with this picture (qml/images)."""
        def picture(i):
            return [str(v.toString()) for v in (i.property("source"), i.property("iconSource")) if isinstance(v, QUrl)]
        found = [i for i in self.items() if any(p.endswith("/" + name) for p in picture(i))]
        if self.check(f"no picture {name}", len(found) > n):
            self.tap_item(found[n])

    def type(self, placeholder: str, text: str):
        found = [i for i in self.items() if i.property("placeholderText") == placeholder]
        if self.check(f"no field {placeholder!r}", found):
            found[-1].setProperty("text", text)
            self.wait(50)

    def scroll(self, what: QObject, y: float):
        what.setProperty("contentY", y)
        self.wait(300)

    def biggest_flickable(self) -> QObject:
        return max((i for i in self.items() if i.property("contentY") is not None), key=lambda i: i.width() * i.height())

    def shot(self, name: str):
        self.wait(120)
        self.check_labels(name)
        p = self.out / f"{self.scenario}-{name}.png"
        self.view.grabWindow().save(str(p))
        self.shots.append(str(p))

    def check_labels(self, shot: str):
        """Button labels and setting titles are ours: none may be cut off (fonts differ per machine)."""
        for item in self.items():
            if item.property("quiet") is not None:                                  # a PushButton
                labels = item.childItems()
            elif item.property("toggle") is not None:                               # a SettingRow
                labels = [c for column in item.childItems() for c in column.childItems()]
            else:
                continue
            for label in labels:
                self.check(f"{shot}: cut off: {label.property('text')!r}", not (label.isVisible() and label.property("truncated")))

    # ---- scenarios
    def pair(self):
        self.start_app()
        self.on_page("setup")
        self.type("192.168.1.10:8790", f"127.0.0.1:{self.relay.port}")
        self.type("6 cijfers", "123456")
        self.tap("Koppel")
        self.on_page("home")
        self.until("list filled", lambda: self.client("viewModel.count") > 20 and not self.client("loading"))

    def run_setup(self):
        self.start_app()
        self.on_page("setup")
        self.shot("01-empty")
        self.tap("Koppel")
        self.check("asks for an address", self.sees("Vul het adres van de relay in."))
        self.type("192.168.1.10:8790", "127.0.0.1:1")
        self.tap("Koppel")
        self.check("asks for a code", self.sees("Vul de code van 6 cijfers in."))
        self.type("6 cijfers", "111111")
        self.tap("Koppel")
        self.until("unreachable", lambda: self.sees("De relay is niet bereikbaar."))
        self.type("192.168.1.10:8790", f"127.0.0.1:{self.relay.port}")
        self.tap("Koppel")
        self.until("wrong code", lambda: self.sees("Deze code klopt niet."))
        self.shot("02-wrong-code")
        self.tap("Dit is een demo-relay")
        self.check("the demo switch fills in the code", any(i.property("text") == "123456" for i in self.items()))
        self.type("Nokia N8", "Testtoestel")
        self.tap("Koppel")
        self.on_page("home")
        self.until("first list", lambda: self.client("viewModel.count") > 20)
        self.shot("03-paired")
        self.start_app()
        self.on_page("home")
        self.check("still paired after a restart, list there at once", self.client("viewModel.count") > 20)
        self.check("the device keeps its name", self.client("deviceName") == "Testtoestel")

        # Disconnect while a read mark is on its way: the next pairing must still send its own.
        self.client("setRead(client.viewModel.get(0).eid, true)")
        self.client("flushQueue()")
        self.client("unpair()")
        self.on_page("setup")
        self.type("192.168.1.10:8790", f"127.0.0.1:{self.relay.port}")
        self.type("6 cijfers", "123456")
        self.tap("Koppel")
        self.on_page("home")
        self.until("list again", lambda: self.client("viewModel.count") > 20 and not self.client("loading"))
        entry = int(self.client("viewModel.get(0).eid"))
        self.client(f"setRead({entry}, true)")
        self.until("a read mark still reaches the relay", lambda: self.ask(f"/entries/{entry}")["read"], 5000)

    def run_join(self):
        """The first start with the built-in public relay: nothing to type."""
        self.relay.open = False
        self.start_app()
        self.on_page("setup")
        self.until("no connection", lambda: self.sees("De relay is niet bereikbaar."), 20000)
        self.shot("01-no-connection")
        self.relay.open = True
        self.tap("Opnieuw proberen")
        self.on_page("home")
        self.until("articles", lambda: self.client("viewModel.count") > 20 and not self.client("loading"), 20000)
        self.shot("02-first-start")
        token = self.client("token")
        self.start_app()
        self.on_page("home")
        self.check("the same account after a restart", self.client("token") == token)
        self.tap("Meer")
        self.check("no relay page to send people to", not self.sees("OPML"))
        self.shot("03-more")
        self.relay.shut()
        self.client("unpair()")
        self.until("told it failed", lambda: self.sees("Wissen lukt nu niet"))
        self.shot("04-wipe-failed")
        self.tap("Annuleer")
        self.check("still signed in: the data is still there", self.client("token") == token)
        # A relay that is gone for good: the phone can still be cleared.
        self.client("unpair()")
        self.until("asked again", lambda: self.sees("Wis hier"))
        self.client("forgetHere('a-different-account')")
        self.check("a late yes for another account erases nothing", self.client("token") == token)
        self.tap("Wis hier")
        self.on_page("setup")
        self.check("cleared without the relay", self.client("token") == "")
        self.relay.open = True
        self.tap("Gebruik de standaard relay")
        self.on_page("home")
        self.until("signed up again", lambda: self.client("token") != "" and self.client("viewModel.count") > 20, 20000)
        token = self.client("token")
        self.client("unpair()")
        self.on_page("setup")
        self.shot("05-wiped")
        self.tap("Gebruik de standaard relay")
        self.on_page("home")
        self.until("articles again", lambda: self.client("viewModel.count") > 20 and not self.client("loading"), 20000)
        second = self.client("token")
        self.check("a new account", second != token)
        # The relay dropped the account (idle for months): the app makes a new one by itself.
        self.ask("/unpair", {})
        self.client("sync(false)")
        self.until("a new account by itself", lambda: self.client("token") not in ("", second), 20000)
        self.on_page("home")
        # Refused again right away: something is wrong, so it stops and says so instead of using up sign-ups.
        self.until("settled", lambda: self.client("viewModel.count") > 20 and not self.client("loading"), 20000)
        self.ask("/unpair", {})
        self.client("sync(false)")
        self.on_page("setup")
        self.wait(1500)
        self.check("no third account on its own", self.client("token") == "")

    def run_firstrun(self):
        """A relay as it is on the first day: no feeds."""
        setup = {"Authorization": "Bearer " + self.post("/pair", {"code": "123456", "name": "opzet"})["device_token"]}
        for entry in self.get("/entries?view=starred", setup)["entries"]:
            self.post(f"/entries/{entry['id']}/star", {"starred": False}, setup)
        for feed in self.get("/feeds", setup):
            self.get(f"/feeds/{feed['id']}", setup, "DELETE")
        self.start_app()
        self.on_page("setup")
        self.type("192.168.1.10:8790", f"127.0.0.1:{self.relay.port}")
        self.type("6 cijfers", "123456")
        self.tap("Koppel")
        self.on_page("home")
        self.until("empty", lambda: self.sees("Nog geen feeds") and not self.client("loading"))
        self.until("toast gone", lambda: not self.sees("Gekoppeld met"), 5000)
        self.shot("01-no-feeds")
        self.tap("Feeds")
        self.shot("02-feeds-tab")
        self.tap("Vandaag")
        self.tap("Nederlandse media toevoegen")
        self.until("articles", lambda: self.client("viewModel.count") > 20 and self.client("presetAll") == 0, 20000)
        self.check("all feeds of the bundle", self.client("feedCount") == 11)
        self.until("toast gone again", lambda: not self.sees("toegevoegd"), 5000)
        self.shot("03-bundle-added")
        self.tap("Meer")
        self.scroll(self.biggest_flickable(), 240)
        self.tap("Meet beeldsnelheid")
        self.until("frames counted", lambda: any(t.endswith(" ms") and " fps · langste " in t and not t.startswith("0 ") for t in self.texts()), 6000)
        self.shot("04-meter")
        self.tap("Meet beeldsnelheid")
        self.check("the meter is gone", not any(" fps " in t for t in self.texts()))

    def run_lists(self):
        self.pair()
        self.until("toast gone", lambda: not self.sees("Gekoppeld met"), 5000)
        self.shot("01-unread")
        self.until("status line", lambda: self.sees("bijgewerkt om "), 25000)    # after the first refresh
        unread = self.client("unread")
        self.tap_item(next(i for i in self.items() if i.property("text") == "Vandaag" and 78 < self.spot(i).y() < 122))
        self.until("today view", lambda: self.client("view") == "today" and not self.client("loading"))
        self.shot("02-today")
        self.tap("Ongelezen")
        self.until("unread view", lambda: self.client("view") == "unread" and not self.client("loading"))

        # The banner: an article comes in while someone is further down the list.
        self.until("first refresh is over", lambda: not self.client("refreshing"), 25000)
        self.scroll(self.biggest_flickable(), 400)
        self.until("banner", lambda: self.sees("nieuw artikel") or self.sees("nieuwe artikelen"), 25000)
        self.shot("03-banner")
        self.tap([t for t in self.texts() if "nieuw artikel" in t or "nieuwe artikelen" in t][0])
        self.until("banner gone", lambda: self.client("newCount") == 0 and not self.client("loading"))
        self.check("the new article is on top", self.sees("Eerste krokussen gezien in Zeeland") or self.sees("Fietsenmaker"))

        starred = self.client("starred")
        self.tap_icon("star.png")
        self.until("starred", lambda: self.client("starred") == starred + 1)

        self.tap("Feeds")
        self.until("feeds", lambda: self.client("feedModel.count") == 5)
        self.wait(600)
        self.shot("04-feeds")
        self.tap("7 feeds toevoegen")
        self.until("bundle", lambda: self.client("feedModel.count") == 12)
        self.until("bundle done", lambda: self.client("presetAll") == 0 and not self.client("loading"), 20000)
        self.wait(600)
        self.shot("05-bundle")
        self.check("the suggestion is gone", not self.sees("Voorstellen"))
        self.tap_icon("add.png")
        self.shot("06-add")
        self.type("adres van de feed of site", "geen-feed.example")
        self.tap("Voeg toe")
        self.until("no feed there", lambda: self.sees("Op dit adres staat geen RSS- of Atom-feed."))
        self.tap_icon("add.png")
        self.type("adres van de feed of site", "voorbeeld.example/feed")
        self.tap("Voeg toe")
        self.until("added", lambda: self.client("feedModel.count") == 13)
        self.scroll(self.biggest_flickable(), 0)
        self.tap("AD", hold=True)
        self.shot("07-feed-menu")
        self.tap("Andere naam")
        self.type("naam van de feed", "Mijn krant")
        self.tap("Bewaar")
        self.until("renamed", lambda: self.sees("Mijn krant"))
        self.tap("Mijn krant", hold=True)
        self.tap("Verwijder")
        self.shot("08-remove")
        self.tap("Verwijder")
        self.until("removed", lambda: self.client("feedModel.count") == 12)
        self.tap("NOS Nieuws")
        self.on_page("entries")
        self.until("feed list", lambda: self.client("entriesModel.count") > 5 and not self.client("feedLoading"))
        self.shot("09-one-feed")
        self.tap_icon("all-read.png")
        self.tap("Ja")
        self.until("feed read", lambda: self.sees("Alles is gelezen."))
        self.tap_item([i for i in self.items() if str(i.property("glyphName") or "") == "toolbar-back"][0])
        self.on_page("home")

        self.tap("Sterren")
        self.until("starred list", lambda: self.client("starredModel.count") >= 4)
        self.shot("10-starred")
        self.tap("Meer")
        self.shot("11-more")
        lite = self.client("liteMode")
        self.check("Lite mode is on by default", lite is True)
        self.tap("Minder animatie")
        self.check("Lite mode can be switched off", self.client("liteMode") is False)
        self.scroll(self.biggest_flickable(), 420)
        self.shot("12-more-below")
        self.scroll(self.biggest_flickable(), 0)
        self.tap("Zoeken")
        self.on_page("search")
        self.type("woord in titel of tekst", "schaats")
        self.tap("Zoeken", right=True)
        self.until("found", lambda: self.client("searchModel.count") >= 2 and not self.client("searching"))
        self.shot("13-search")
        self.type("woord in titel of tekst", "xyzzy")
        self.tap("Zoeken", right=True)
        self.until("nothing found", lambda: self.sees("Niets gevonden"))
        self.tap_item([i for i in self.items() if str(i.property("glyphName") or "") == "toolbar-back"][0])
        self.on_page("home")
        self.tap("Vandaag")
        self.check("unread went down", self.client("unread") != unread)
        self.tap_icon("all-read.png")
        self.shot("14-all-read-ask")
        self.tap("Ja")
        # The demo relay adds an article now and then, so one may arrive right after.
        self.until("all read", lambda: self.client("unread") <= 1 and self.client("viewModel.count") <= 1)
        self.until("toast gone", lambda: not self.sees("Alles is gelezen."), 5000)
        self.shot("15-nothing-left")
        self.tap("Meer")
        self.scroll(self.biggest_flickable(), 480)
        self.tap("Ontkoppel dit apparaat")
        self.tap("Ontkoppel dit apparaat")
        self.on_page("setup")
        self.check("disconnecting wipes the lists", self.client("feedModel.count") == 0 and self.client("token") == "")

    def back(self):
        self.tap_item([i for i in self.items() if str(i.property("glyphName") or "") == "toolbar-back"][0])

    def article_open(self):
        return lambda: self.js("detail !== null && !loading", self.page())

    def run_reader(self):
        self.pair()
        self.until("toast gone", lambda: not self.sees("Gekoppeld met"), 5000)
        unread = self.client("unread")
        self.js("openEntry(1, 'unread')")
        self.on_page("reader")
        self.until("article", self.article_open())
        self.wait(700)
        self.shot("01-top")
        self.check("whole article", self.sees("Volledig artikel"))
        self.check("opening marks it read", self.client("unread") == unread - 1)
        flick = self.biggest_flickable()
        self.scroll(flick, flick.property("originY") + 520)
        self.wait(400)
        self.shot("02-middle")
        self.js("openLink('javascript:alert(1)')", self.page())
        self.check("only web links leave the app", self.opened == [])
        self.js("openLink('https://blog.example/achtergrond')", self.page())
        self.scroll(flick, flick.property("originY") + flick.property("contentHeight") - flick.height())
        self.shot("03-end")
        self.tap("Open in browser")
        self.check(f"links open in the browser: {self.opened}", self.opened == ["https://blog.example/achtergrond", "https://nos.nl/artikel/0"])
        self.scroll(flick, flick.property("originY"))
        for _ in range(4):
            self.tap_icon("text-larger.png")
        self.check("largest text", self.client("textStep") == 4)
        self.shot("04-large-text")
        for _ in range(2):
            self.tap_icon("text-smaller.png")
        self.tap_icon("star.png")
        self.check("star", self.js("isStarred", self.page()))
        self.tap_item([i for i in self.items() if str(i.property("glyphName") or "") == "toolbar-menu"][0])
        self.shot("05-menu")
        self.tap("Verberg afbeeldingen")
        self.wait(300)
        self.shot("06-no-pictures")
        self.client("setSetting('pictures', true)")

        self.js("next()", self.page())
        self.until("next article", lambda: self.js("entryId", self.page()) != 1 and self.article_open()())
        self.shot("07-next")
        self.js("load(10)", self.page())
        self.until("summary", self.article_open())
        self.wait(400)
        self.check("says why it is short", self.sees("Samenvatting. De site vraagt eerst om cookies."))
        self.shot("08-summary")

        podcast = next(i for i in range(1, 41) if self.has_audio(i))
        self.js(f"load({podcast})", self.page())
        self.until("podcast", self.article_open())
        self.wait(500)
        self.tap("Afspelen")
        self.until("plays", lambda: self.sees("Pauze  0:0"))
        self.shot("09-podcast")
        self.back()
        self.on_page("home")
        self.check("plays on after leaving the article", self.js("player.playing"))
        self.js(f"openEntry({podcast}, 'unread')")
        self.on_page("reader")
        self.until("podcast again", self.article_open())
        self.wait(500)
        self.tap([t for t in self.texts() if t.startswith("Pauze")][0])
        self.check("pause", not self.js("player.playing"))
        self.tap("Open in speler")
        self.check("the phone's own player gets a signed address", "/audio?s=" in self.opened[-1])
        self.tap_item([i for i in self.items() if str(i.property("glyphName") or "") == "toolbar-menu"][0])
        self.tap("Markeer als ongelezen")
        self.on_page("home")

    def has_audio(self, entry_id: int) -> bool:
        token = self.client("token")
        req = urllib.request.Request(f"http://127.0.0.1:{self.relay.port}/api/v1/entries/{entry_id}", headers={"Authorization": f"Bearer {token}"})
        with urllib.request.urlopen(req, timeout=5) as r:
            return json.load(r)["enclosure"] is not None

    def run_offline(self):
        self.pair()
        self.until("articles are put on the phone", lambda: self.js("Pending !== null") and self.saved(20), 30000)
        self.relay.shut()
        self.start_app()
        self.on_page("home")
        self.check("the saved list is there at once", self.client("viewModel.count") > 20)
        self.until("offline", lambda: self.client("offline"))
        self.shot("01-list")
        self.check("status says offline", self.sees("offline — bijgewerkt om "))
        unread, first = self.client("unread"), int(self.client("viewModel.get(0).eid"))
        self.js(f"openEntry({first}, 'unread')")
        self.on_page("reader")
        self.until("saved article", self.article_open())
        self.shot("02-article")
        self.tap_icon("star.png")
        self.js("load(99999)", self.page())
        self.until("not saved", lambda: self.sees("Dit artikel staat nog niet op de telefoon."))
        self.shot("03-not-saved")
        self.back()
        self.on_page("home")
        self.check("counts go on offline", self.client("unread") <= unread - 1)
        self.tap("Feeds")
        self.tap("NU.nl")
        self.on_page("entries")
        self.until("feed from the saved list", lambda: self.client("entriesModel.count") > 0 and not self.client("feedLoading"))
        self.back()
        self.on_page("home")
        self.tap("Sterren")
        self.check("starred offline", self.client("starredModel.count") > 3)
        self.start_app()        # the queue has to survive a restart
        self.on_page("home")
        self.until("offline again", lambda: self.client("offline"))
        self.check("still read after a restart", self.client("viewModel.get(0).unread") is False)
        self.relay.open = True
        self.until("back online", lambda: not self.client("offline") and not self.client("loading"), 30000)
        self.wait(500)
        got = self.ask(f"/entries/{first}")
        self.check(f"the relay heard about the article read offline: {got['read']}, {got['starred']}", got["read"] and got["starred"])
        self.shot("04-back-online")

        self.ask("/unpair", {})
        self.client("sync(false)")
        self.on_page("setup")
        self.until("told why", lambda: self.sees("Deze telefoon is ontkoppeld. Koppel hem opnieuw."))
        self.shot("05-disconnected-by-relay")

    def saved(self, n: int) -> bool:
        import sqlite3
        for f in (self.tmp / "storage").rglob("*.sqlite"):
            with sqlite3.connect(f"file:{f}?mode=ro", uri=True) as db:
                return db.execute("SELECT COUNT(*) FROM articles").fetchone()[0] >= n
        return False

    def get(self, path: str, headers: dict, method: str = "GET"):
        req = urllib.request.Request(f"http://127.0.0.1:{self.relay.port}/api/v1{path}", headers=headers, method=method)
        with urllib.request.urlopen(req, timeout=10) as r:
            return json.load(r)

    def post(self, path: str, data: dict, headers: dict | None = None):
        req = urllib.request.Request(f"http://127.0.0.1:{self.relay.port}/api/v1{path}", data=json.dumps(data).encode(), headers=headers or {})
        with urllib.request.urlopen(req, timeout=10) as r:
            return json.load(r)

    def ask(self, path: str, data: dict | None = None):
        req = urllib.request.Request(f"http://127.0.0.1:{self.relay.port}/api/v1{path}", data=None if data is None else json.dumps(data).encode(),
                                     headers={"Authorization": f"Bearer {self.client('token')}"})
        with urllib.request.urlopen(req, timeout=5) as r:
            return json.load(r)


def run(scenario: str, out: Path) -> list[str]:
    tmp = Path(tempfile.mkdtemp(prefix="sympress-ui-"))
    qt_log = tmp / "qt.log"
    os.environ["QT_MESSAGE_PATTERN"] = "%{if-warning}WARN%{endif}%{if-critical}ERROR%{endif}%{if-fatal}FATAL%{endif} %{message}"
    relay = Relay(tmp, event_seconds=12 if scenario == "lists" else 0, public=scenario == "join")
    kept = os.dup(2)
    fd = os.open(qt_log, os.O_WRONLY | os.O_CREAT | os.O_TRUNC)
    os.dup2(fd, 2)
    h = Harness(out, scenario, relay, tmp)
    try:
        getattr(h, "run_" + scenario)()
    except Exception as e:  # noqa: BLE001 - report it with the rest
        h.log.append(f"HARNESS-ERROR {type(e).__name__}: {e}")
        if h.view:
            h.shot("crashed")
    finally:
        if h.view:
            h.view.setSource(QUrl())
        relay.stop()
        sys.stderr.flush()
        os.dup2(kept, 2)
        os.close(fd)
    qt = [ln for ln in qt_log.read_text(errors="replace").splitlines() if ln.strip() and not any(b in ln for b in HARMLESS)
          and not (scenario in ("offline", "join") and "QML Image: Connection" in ln)]
    print(f"{scenario}: {len(h.shots)} screenshots")
    return qt + h.log


def main() -> int:
    names = ["setup", "join", "firstrun", "lists", "reader", "offline"]
    ap = argparse.ArgumentParser()
    ap.add_argument("--scenario", choices=[*names, "all"], default="all")
    ap.add_argument("--out", type=Path, default=ROOT / "dist" / "ui")
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    if args.scenario == "all":
        # One process per scenario: Qt keeps the first LocalStorage path for the lifetime of a
        # process, so a second Harness in the same run would open the phone storage of the first.
        failed = False
        env = dict(os.environ, SYMPRESS_HARNESS_CHILD="1")
        for name in names:
            code = subprocess.run([sys.executable, str(Path(__file__).resolve()), "--scenario", name, "--out", str(args.out)],
                                  env=env).returncode
            failed = failed or code != 0
        print("UI harness: " + ("FAILED" if failed else "ok"))
        return 1 if failed else 0
    bad = [f"[{args.scenario}] {line}" for line in run(args.scenario, args.out)]
    for line in bad:
        print(line)
    if os.environ.get("SYMPRESS_HARNESS_CHILD") != "1":
        print("UI harness: " + ("FAILED" if bad else "ok"))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
