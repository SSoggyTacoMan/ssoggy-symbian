"""Desktop harness for the Symmagister UI.

Runs the phone's real QML (phone/qml) on Qt 6 / PySide6 with stand-ins for the Symbian components (mock/),
against the real relay serving its demo school. The school's clock starts on a Tuesday morning, so every
screen has something on it whatever day this runs. Scripted scenarios take screenshots into dist/ui/ and
every QML warning is collected; the run fails on any QML error or failed check.

It is not the phone: fonts, the Belle theme and Qt 4.7 quirks differ. It catches binding and JS errors and
layout mistakes early, and shows what every screen looks like.

  cd relay && uv sync --extra dev --extra ui
  relay/.venv/bin/python tools/uiharness/run.py [--scenario NAME|all]   (the names are in SCENARIOS) [--out DIR]
"""

from __future__ import annotations

import argparse
import asyncio
import html
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]  # apps/magister
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")
sys.path.insert(0, str(ROOT.parents[1] / "tools" / "uiharness"))
sys.path.insert(0, str(ROOT / "relay"))

SCENARIOS = ["setup", "open", "main", "look", "school", "write", "unsure", "parent", "paging", "rights", "background", "offline", "auth"]
# QML that is broken, as opposed to Qt 6 grumbling about Qt 4.7's syntax (Connections' old handler form).
BROKEN = re.compile(r"TypeError|ReferenceError|SyntaxError|is not defined|Cannot assign|Unable to assign|is not a function|"
                    r"Cannot read|is not a type|Type error|Unable to determine|non-existent property|Binding loop|"
                    r"Cannot anchor|is unavailable|HARNESS-ERROR|^FATAL|^CRITICAL")


def two_children(relay, demo) -> None:
    """The demo's account becomes a parent. Sam's answers are slow and Noor's are recognisable, so a late answer that
    lands on the wrong child shows."""
    relay.upstream.school.children = [(31001, "Sam"), (31002, "Noor")]
    real = relay.upstream.get

    async def get(lane, path, params=None):
        answer = await real(lane, path, params)
        if path.startswith("personen/31001/"):
            await asyncio.sleep(1.2)
        if path == "personen/31002/afspraken":
            for row in answer["Items"]:
                row["Vakken"] = [{"Id": 99, "Naam": "dans"}]
        if path.startswith("personen/31002/") and path.endswith("cijferoverzichtvooraanmelding"):
            answer["Items"] = answer["Items"][:1]
        return answer
    relay.upstream.get = get


def serve(port: int, quirk: str = "") -> None:
    """The demo relay, with a clock that starts on Tuesday 15 December 2026 at 10:00 and then runs."""
    from aiohttp import web

    from symmagister_relay import demo
    from symmagister_relay.__main__ import build
    from symmagister_relay.config import Config
    from symmagister_relay.errors import unavailable
    from symmagister_relay.normalize import AMSTERDAM
    from symmagister_relay.web import RELAY

    offset = datetime(2026, 12, 15, 10, 0, tzinfo=AMSTERDAM).timestamp() - time.time()

    async def main():
        app, _ = await build(Config(demo=True, relay_key="harness-relay-key-0123"), lambda: time.time() + offset)
        relay = app[RELAY]
        if quirk == "unsure":           # Magister takes the message and the answer gets lost
            async def lost(lane, path, body):
                error = unavailable()
                error.maybe_done = True
                raise error
            relay.upstream.post = lost
        if quirk == "rights":           # a school that switched grades and messages off
            for name in ("Cijfers", "Berichten"):
                del relay.upstream.school.rights[name]
            await demo.sign_in(relay.store, relay.upstream)
        if quirk == "parent":
            two_children(relay, demo)
            await demo.sign_in(relay.store, relay.upstream)
        runner = web.AppRunner(app, handler_cancellation=True, access_log=None)
        await runner.setup()
        await web.TCPSite(runner, "127.0.0.1", port).start()
        await asyncio.Event().wait()

    asyncio.run(main())


def serve_open(port: int) -> None:
    """The public relay with a made-up Magister behind it. Magister's own login page is played by `computer`."""
    from aiohttp import web

    sys.path.insert(0, str(ROOT / "relay"))
    from symmagister_relay.__main__ import build
    from symmagister_relay.config import Config
    from tests.fixtures.fake_magister import FakeMagister

    async def site(app, at: int):
        runner = web.AppRunner(app, handler_cancellation=True, access_log=None)
        await runner.setup()
        await web.TCPSite(runner, "127.0.0.1", at).start()

    async def main():
        fake = FakeMagister(base=f"http://127.0.0.1:{port + 1}")
        await site(fake.app(), port + 1)
        app, _ = await build(Config(open=True, public_url="symmagister.ssoggy.com", fake_upstream=fake.base,
                                    data_dir=Path(tempfile.mkdtemp(prefix="symmagister-open-"))))
        await site(app, port)
        await asyncio.Event().wait()

    asyncio.run(main())


def computer(base: str, code: str) -> str:
    """What somebody does in a browser with the code on the phone: sign in to Magister. Returns the last page."""
    class Stay(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *_):
            return None

    browser = urllib.request.build_opener(urllib.request.HTTPCookieProcessor())

    def post(path: str, **form) -> str:
        with browser.open(urllib.request.Request(base + path, urllib.parse.urlencode(form).encode(), {"Origin": base}), timeout=10) as r:
            return r.read().decode()

    page = post("/code", code=code)
    csrf = re.search(r'name="csrf" value="([^"]+)"', page)[1]
    page = post("/login/start", csrf=csrf, school="", username="")
    login = re.search(r'name="login_id" value="([^"]+)"', page)[1]
    try:
        urllib.request.build_opener(Stay).open(html.unescape(re.search(r'href="([^"]+/connect/authorize[^"]+)"', page)[1]), timeout=10)
    except urllib.error.HTTPError as e:
        return post("/login/complete", csrf=csrf, login_id=login, redirect=e.headers["Location"])
    raise RuntimeError("the made-up Magister did not redirect")


def start_relay(port: int, tmp: Path, quirk: str) -> subprocess.Popen:
    proc = subprocess.Popen([sys.executable, __file__, "--serve", str(port), "--quirk", quirk],  # NOSONAR dev tool
                            stdout=open(tmp / "relay.log", "w"), stderr=subprocess.STDOUT)
    for _ in range(600):                # a busy machine needs its time
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/api/v1/health", timeout=1)
            return proc
        except OSError:
            time.sleep(0.1)
    proc.kill()
    sys.exit("relay did not start: " + (tmp / "relay.log").read_text())


def pair(base: str) -> str:
    request = urllib.request.Request(base + "/api/v1/pair", data=b'{"code":"246810","name":"harness"}',
                                     headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(request, timeout=10) as response:
        return json.load(response)["device_token"]


def run_scenario(name: str, out: Path, size: tuple[int, int]) -> int:
    from PySide6.QtCore import QEventLoop, QObject, QTimer, QUrl, Signal, Slot, qInstallMessageHandler
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtQml import QQmlComponent, QQmlEngine, QQmlExpression
    from PySide6.QtQuick import QQuickView
    from qt6 import HarnessBase, free_port, prepare_qml_tree

    log: list[str] = []

    def message(mode, _context, text):
        log.append(f"{mode.name.replace('Qt', '').replace('Msg', '').upper()} {text}")

    def patch(f: Path, text: str) -> str:
        if f.name == "config.js":           # never the real public relay
            text = re.sub(r'relay = "[^"]*"', f'relay = "{base if name == "open" else ""}"', text)
        if "openDatabaseSync(" in text:
            text = text.replace(".pragma library", ".pragma library\n.import QtQuick.LocalStorage 2.15 as Sql")
            text = text.replace("openDatabaseSync(", "Sql.LocalStorage.openDatabaseSync(")
        return text

    class Downloader(QObject):
        """Stands in for src/attachmentsaver.cpp: fetches with the token and saves under a temporary folder."""
        saved = Signal(str, bool, arguments=["path", "picture"])
        failed = Signal(str, arguments=["message"])

        def __init__(self, folder: Path):
            super().__init__()
            self.folder = folder

        @Slot(str, str, str)
        def save(self, url: str, token: str, name: str):
            try:
                request = urllib.request.Request(url, headers={"Authorization": "Bearer " + token})
                with urllib.request.urlopen(request, timeout=10) as response:  # NOSONAR the harness's own relay
                    path = self.folder / Path(name).name
                    path.write_bytes(response.read())
                self.saved.emit(str(path), path.suffix == ".png")
            except OSError as e:
                self.failed.emit(str(e))

    class Harness(HarnessBase):
        def __init__(self, base: str, settings: dict):
            self.base, self.log, self.shots = base, log, []
            tmp = Path(tempfile.mkdtemp(prefix="symmagister-ui-"))
            self.app = QGuiApplication.instance() or QGuiApplication(sys.argv)
            qInstallMessageHandler(message)
            main = prepare_qml_tree(ROOT / "phone" / "qml", tmp / "app", patch)
            self.view = QQuickView()
            engine = self.view.engine()
            engine.addImportPath(str(Path(__file__).parent / "mock"))
            engine.setOfflineStoragePath(str(tmp / "storage"))
            self.seed(engine, settings)
            self.downloader = Downloader(tmp)
            engine.rootContext().setContextProperty("downloader", self.downloader)
            self.view.setResizeMode(QQuickView.SizeRootObjectToView)
            self.view.resize(*size)
            self.view.setSource(QUrl.fromLocalFile(str(main)))
            self.view.show()

        def seed(self, engine, settings: dict):
            """Write cache.js's table the way the app does."""
            rows = "".join("tx.executeSql('INSERT OR REPLACE INTO kv VALUES(?, ?)', [%s, %s]);"
                           % (json.dumps(k), json.dumps(v)) for k, v in settings.items())
            source = ("import QtQuick 2.15\nimport QtQuick.LocalStorage 2.15\nQtObject { Component.onCompleted: {"
                      " var db = LocalStorage.openDatabaseSync('Symmagister', '1.0', 'Symmagister', 5000000);"
                      " db.transaction(function (tx) {"
                      " tx.executeSql('CREATE TABLE IF NOT EXISTS kv (k TEXT PRIMARY KEY, v TEXT)');"
                      f" {rows} }}); }} }}")
            component = QQmlComponent(engine)
            component.setData(source.encode(), QUrl("seed.qml"))
            self._seed = component.create()
            if self._seed is None:
                self.log.append("HARNESS-ERROR seed: " + component.errorString())

        def wait(self, ms: int = 100):
            loop = QEventLoop()
            QTimer.singleShot(ms, loop.quit)
            loop.exec()

        def find(self, name: str):
            """A page or item by objectName (the current page of the stack counts too)."""
            if name == "page":
                return self.js("app.pageStack.currentPage")
            found = self.root().findChild(QObject, name)
            if found is None:
                self.log.append(f"HARNESS-ERROR no item named {name!r}")
            return found

        def on(self, name: str, expr: str):
            """Evaluate `expr` as the page called `name` would: its properties, its functions and its ids."""
            item = self.find(name)
            if item is None:
                return None
            # A page declared inside another file has that file's context; its own ids live in its children's.
            child = next((c for c in item.children() if QQmlEngine.contextForObject(c) is not None), item)
            expression = QQmlExpression(QQmlEngine.contextForObject(child), item, expr)
            value = expression.evaluate()
            value = value[0] if isinstance(value, tuple) else value
            if expression.hasError():
                self.log.append(f"HARNESS-ERROR js {expr!r}: {expression.error().toString()}")
            return value.toVariant() if hasattr(value, "toVariant") else value

        def until(self, expr: str, where: str = "", label: str = "", timeout: int = 8000):
            """Wait until `expr` is truthy, in the scope of `where` or of the root."""
            value = None
            for _ in range(timeout // 100):
                value = self.on(where, expr) if where else self.js(expr)
                if value:
                    return value
                self.wait()
            self.log.append(f"HARNESS-ERROR timed out: {label or expr} (got {value!r})")
            return value

        def check(self, ok, why: str):
            if not ok:
                self.log.append(f"HARNESS-ERROR check failed: {why}")

        def shot(self, shot_name: str):
            self.wait(250)
            path = out / f"{name}-{shot_name}.png"
            self.view.grabWindow().save(str(path))
            self.log.append(f"SHOT {shot_name}")
            self.shots.append(str(path))

        def page(self) -> str:
            return self.js("app.pageStack.currentPage ? app.pageStack.currentPage.objectName : ''") or ""

        def push(self, expr: str, objectname: str):
            self.js(expr)
            self.until(f"app.pageStack.currentPage && app.pageStack.currentPage.objectName === '{objectname}'",
                       label=objectname + " page")

        def back(self):
            self.js("app.pageStack.pop()")
            self.wait(200)

        def current(self, objectname: str):
            self.until(f"app.pageStack.currentPage && app.pageStack.currentPage.objectName === '{objectname}'",
                       label=objectname + " page")

        def dialog(self, press: str = "accept"):
            """Press a button of the confirm dialog that is open: "accept" or "reject"."""
            found = [o for o in self.view.contentItem().findChildren(QObject)
                     if "QueryDialog" in o.metaObject().className() and o.property("visible")]
            self.check(len(found) == 1, f"one open dialog, got {len(found)}")
            if found:
                self.js(press + "()", found[0])

        # ------------------------------------------------------------- scenarios
        def setup(self):
            self.until("app.pageStack.currentPage && app.pageStack.currentPage.objectName === 'setup'", label="setup page")
            self.shot("01-setup")
            self.on("page", f"urlField.text = '{self.base}'; codeField.text = '000000'; doPair()")
            self.until("error !== ''", "page", "wrong code is reported")
            self.check("klopt niet" in str(self.on("page", "error")), "wrong-code message")
            self.shot("02-setup-wrong-code")
            self.on("page", "codeField.text = '246810'; doPair()")
            self.until("app.configured && app.sessionLoaded && app.account !== null", label="paired and loaded")
            self.check(self.js("app.account.name") == "Sam de Vries", "the demo pupil is shown")
            self.until("rows.length > 0", "todayPage", "today's lessons")
            self.until("absenceText !== ''", "todayPage", "the absence line on the very first load")
            self.shot("03-paired")
            self.check("bijgewerkt om 10:" in str(self.on("todayPage", "Format.updatedLabel(updatedAt)")), "when it was fetched")
            # uncouple, through the confirm dialog
            self.js("app.openTab('more')")
            self.on("morePage", "unpairDialog.open()")
            self.shot("04-uncouple")
            self.dialog()
            self.current("setup")
            self.check("ontkoppeld" in str(self.on("page", "notice")), "uncoupled, and it says so")
            self.check(self.js("!app.configured && app.deviceToken === ''"), "the token is gone")

        def open(self):
            self.until("app.pageStack.currentPage && app.pageStack.currentPage.objectName === 'setup'", label="setup page")
            self.current("home")            # by itself: nothing to choose or type
            self.until("active && code.length === 9", "signIn", "a code to type on a computer")
            self.shot("01-sign-in")
            # a relay of your own, and back: the account that was made is kept
            token = self.js("app.deviceToken")
            self.js("app.goSetup('', true)")
            self.current("setup")
            self.wait(300)
            self.check(self.on("page", "own && !busy"), "asks for an address and a code")
            self.shot("02-own-relay")
            self.js("app.leaveSetup()")
            self.current("home")
            self.until("active && code.length === 9", "signIn", "the code again")
            self.check(self.js("app.deviceToken") == token, "still the same account")
            self.check("Gelukt" in computer(self.base, self.on("signIn", "code")), "signed in on the computer")
            self.until("app.account && app.account.name === 'Sam de Vries'", label="the phone goes on by itself")
            self.until("day !== null && !loading", "todayPage", "today")
            self.check(not self.on("signIn", "active"), "the sign-in screen is gone")
            self.shot("04-signed-in")
            # Magister wants a new login: the banner leads to the same screen
            self.js("handleEvents([{ type: 'auth.expired' }], false)")
            self.js("app.openPage('SignInPage.qml', {})")
            self.current("signin")
            self.js("app.goBack()")
            self.js("app.manualRefresh()")
            self.js("app.unpairDevice()")
            self.current("setup")
            self.check(not self.js("app.refreshing"), "a refresh that was under way doesn't block the next one")
            self.check(self.js("app.deviceToken") == "" and "ontkoppeld" in self.on("page", "notice"), "uncoupled")
            self.wait(400)
            self.check(self.on("page", "!busy && !starting") and not self.js("app.configured"), "and it stays that way")
            self.shot("05-uncoupled")
            # an account the relay removed, found out before any session was loaded: start again, nothing to fill in
            self.js("app.finishPair(Config.relay, '0123456789abcdef.gone')")
            self.until("app.configured && app.deviceToken.indexOf('.gone') < 0 && app.sessionLoaded", label="a new account by itself")
            self.current("home")

        def main_screens(self):
            self.until("app.sessionLoaded && app.account !== null", label="session")
            self.until("rows.length > 0 && latest.length > 0 && messagesData", "todayPage", "today loaded")
            self.check(self.on("todayPage", "nowNextObj.item !== null"), "a current or next lesson")
            self.check(self.on("page", "tools.children[0].width === 360 && tools.children[0].each >= 44"), "tabs wide enough to tap")
            self.shot("01-today")

            self.js("app.openTab('schedule')")
            self.until("days.length === 7", "schedulePage", "a week of days")
            self.shot("02-schedule")
            self.on("schedulePage", "selectDay(3)")
            self.shot("02b-schedule-test-day")
            self.on("schedulePage", "selectDay(4)")
            self.until("rows.length === 0", "schedulePage", "Saturday is empty")
            self.check(self.on("schedulePage", "nextIdx") == 6, "Monday is the next school day")
            self.shot("02c-schedule-empty")
            self.on("schedulePage", "goNextDay()")
            self.check(self.on("schedulePage", "rows.length > 0"), "jumped to Monday")

            self.js("app.openTab('grades')")
            self.until("subjects.length === 6", "gradesPage", "six subjects")
            self.wait(1500)                 # the demo fills in the weights in the background
            self.on("gradesPage", "refresh()")
            self.until("!weightsPending && !loading", "gradesPage", "weights arrived")
            self.shot("03-grades")
            subject = self.on("gradesPage", "subjects[2].id")
            self.push(f"app.pageStack.push(Qt.resolvedUrl('SubjectPage.qml'), {{ subjectId: '{subject}', year: '' }})",
                      "subject")
            self.until("gradeRows.length === 3 && neededState === 'ok' && projectedState === 'ok'", "page",
                       "grades and calculator")
            self.shot("03b-subject")
            self.on("page", "targetField.text = '10'")
            self.check(self.on("page", "neededState") == "bad", "a 10 average is out of reach")
            self.on("page", "targetField.text = 'x'")
            self.check(self.on("page", "neededState") == "bad", "nonsense is reported")
            self.back()

            self.js("app.openTab('messages')")
            self.until("items.length === 12", "messagesPage", "the inbox")
            self.shot("04-messages")
            self.on("messagesPage", "searchField.text = 'museum'; doSearch()")
            self.until("items.length === 1 && !loading", "messagesPage", "search result")
            self.on("messagesPage", "clearSearch()")
            self.until("items.length === 12", "messagesPage", "search cleared")
            self.push("app.pageStack.push(Qt.resolvedUrl('MessagePage.qml'), { messageId: '9012' })", "message")
            self.until("doc && doc.attachments.length === 2 && !unread", "page", "message opened and marked read")
            self.shot("04b-message")
            self.back()
            self.until("!items[0].unread", "messagesPage", "the list shows it as read")

            self.js("app.openTab('more')")
            self.shot("05-more")
            self.on("morePage", "app.setLiteMode(false)")
            self.check(self.js("app.liteMode") is False, "lite mode off")
            self.on("morePage", "app.setLiteMode(true)")

        def bottom(self, where: str):
            """Scroll the page's first scrolling area to its end."""
            self.wait(300)          # until it is laid out
            self.check(self.on(where, "(function () { for (var i = 0; i < children.length; i++) { var c = children[i];"
                                      " if (c.contentY !== undefined && c.visible && c.contentHeight > c.height && c.height > 200) {"
                                      " c.contentY = c.contentHeight - c.height; return true; } } return false; })()") is True,
                       f"{where} has something to scroll")

        def look(self):
            """What the other scenarios don't show: the lower halves, a lesson, and the light theme."""
            self.until("app.sessionLoaded && app.account !== null", label="session")
            self.until("rows.length > 0 && latest.length > 0 && messagesData && !loading", "todayPage", "today loaded")
            self.bottom("todayPage")
            self.shot("01-today-end")
            self.on("todayPage", "app.openLesson(rows[rows.length - 1].item)")
            self.current("detail")
            self.check(self.on("page", "facts.length") >= 3, "time, room and teacher of a lesson")
            self.shot("02-lesson")
            self.back()
            self.js("app.openTab('grades')")
            self.until("subjects.length === 6 && !weightsPending && !loading", "gradesPage", "grades", timeout=20000)
            self.on("gradesPage", "app.openPage('SubjectPage.qml', { subjectId: subjects[3].id, year: '' })")
            self.current("subject")
            self.until("gradeRows.length === 3 && neededState !== ''", "page", "a subject")
            self.on("page", "targetField.bump(0.1)")
            self.check(self.on("page", "targetField.text") == "7,1", "a step up")
            self.bottom("page")
            self.shot("03-calculator")
            self.back()
            self.js("app.openTab('more')")
            self.bottom("morePage")
            self.shot("04-more-end")
            self.js("app.setLight(true)")
            for number, tab in enumerate(("today", "schedule", "grades", "messages", "more"), 5):
                self.js(f"app.openTab('{tab}')")
                self.wait(500)
                self.shot(f"{number:02}-light-{tab}")
            self.push("app.openPage('MessagePage.qml', { messageId: '9012' })", "message")
            self.until("doc && !loading", "page", "a message")
            self.shot("10-light-message")
            self.js("app.setLight(false)")

        def offline(self):
            self.until("app.sessionLoaded && app.account !== null", label="session")
            self.until("rows.length > 0 && messagesData", "todayPage", "today loaded")
            self.js("app.openTab('schedule')")
            self.until("days.length === 7", "schedulePage", "schedule cached")
            self.relay.send_signal(signal.SIGSTOP)      # frozen: requests are accepted and never answered
            self.js("app.dataRev = app.dataRev + 1")
            start = time.time()
            self.until("stale && !loading", "schedulePage", "stale banner on the schedule", timeout=20000)
            self.log.append(f"DEBUG took {time.time() - start:.1f}s, error={self.on('schedulePage', 'error')!r}")
            self.check(self.on("schedulePage", "rows.length > 0"), "the cached day is still shown")
            self.shot("01-schedule-offline")
            self.js("app.openTab('today')")
            self.until("stale && !loading", "todayPage", "stale banner on today", timeout=20000)
            self.js("app.loadSession(function () {})")
            self.until("app.relayOffline", label="the relay counts as away", timeout=20000)
            self.shot("02-today-offline")
            self.js("app.manualRefresh()")
            self.check(self.js("app.refreshing"), "a refresh is under way")
            self.until("!app.refreshing", label="and it ends", timeout=20000)
            self.check("Geen antwoord" in str(self.js("banner.text")), "says that it failed")
            self.relay.send_signal(signal.SIGCONT)
            # at worst: a poll that was already held (32 s watchdog), a retry 2 s later, and another held one
            self.until("!app.relayOffline", label="back without a tap", timeout=90000)
            self.until("!stale && !loading", "todayPage", "fresh again", timeout=20000)
            self.shot("03-today-back")

        def auth(self):
            self.until("app.sessionLoaded && app.account !== null", label="session")
            self.until("rows.length > 0", "todayPage", "today loaded")
            # the relay reports that Magister wants a new sign-in
            self.js("app.applySession({ account: { name: 'Sam de Vries', school: 'demo', state: 'needs_login', children: [] },"
                    " capabilities: app.capabilities, demo: true }, true)")
            self.check(self.on("page", "needsLogin") is True, "needs_login is noticed")
            self.shot("01-needs-login")
            # this phone is removed on the relay: the next request says so and everything is forgotten
            token = self.js("app.deviceToken")
            request = urllib.request.Request(self.base + "/api/v1/unpair", data=b"{}", method="POST",
                                             headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"})
            urllib.request.urlopen(request, timeout=10).close()
            self.js("app.manualRefresh()")
            self.until("app.pageStack.currentPage && app.pageStack.currentPage.objectName === 'setup'",
                       label="back at setup")
            self.check(self.js("app.deviceToken === '' && app.account === null") is True, "token and account are gone")
            self.check("niet meer gekoppeld" in str(self.on("page", "notice")), "the reason is shown")
            self.check(self.on("page", "app.account") is None, "nothing is left to show")
            self.shot("02-removed")

        def school(self):
            self.until("app.sessionLoaded && app.account !== null", label="session")
            self.until("absenceText !== ''", "todayPage", "today's absence line")
            self.shot("00-today-absence")
            self.js("app.openTab('schedule')")
            self.until("days.length === 7", "schedulePage", "a week of days")
            self.on("schedulePage", "week = true")
            self.shot("01-week")
            self.on("schedulePage", "week = false")
            self.js("app.openTab('more')")
            self.check(self.on("morePage", "schoolLists().length") == 4, "four school lists")
            self.shot("02-more")

            for kind, count, label in (("assignments", 4, "03-assignments"), ("absences", 3, "08-absences"),
                                       ("studies", 3, "05-studies"), ("activities", 2, "09-activities")):
                self.push(f"app.openPage('InfoListPage.qml', {{ kind: '{kind}' }})", "list")
                self.until(f"rows.length === {count} && !loading", "page", kind)
                self.shot(label)
                if kind == "assignments":
                    self.on("page", "open('7103')")
                    self.current("detail")
                    self.check("spelling" in str(self.on("page", "plain")), "the feedback is shown")
                    self.shot("04-assignment")
                    self.back()
                if kind == "studies":
                    self.on("page", "open('8201')")
                    self.until("app.pageStack.currentPage.kind === 'guide' && app.pageStack.currentPage.rows.length === 2",
                               label="the guide's parts")
                    self.shot("06-guide")
                    self.on("page", "open('82011')")
                    self.current("detail")
                    self.until("doc && doc.attachments.length === 1 && !loading", "page", "the part in full")
                    self.shot("07-section")
                    self.js("app.saveAttachment(app.baseUrl + '/api/v1/studiewijzers/8201/sections/82011/attachments/8801', 'a.txt')")
                    self.until("banner.text.indexOf('Opgeslagen') === 0", where="", label="study file saved")
                    self.back()
                    self.back()
                if kind == "activities":
                    self.on("page", "open('8401')")
                    self.current("activity")
                    self.until("doc && doc.elements.length === 2 && !loading", "page", "the activity")
                    self.shot("10-activity")
                    self.on("page", "ask('8501', true)")
                    self.shot("11-confirm")
                    self.dialog()
                    self.until("!busy && !loading && doc.elements[0].subscribed", "page", "signed up")
                    self.shot("12-signed-up")
                    self.on("page", "ask('8501', false)")
                    self.dialog()
                    self.until("!busy && !loading && !doc.elements[0].subscribed", "page", "signed off")
                    self.back()
                self.back()

        def write(self):
            self.until("app.sessionLoaded && app.account !== null", label="session")
            self.js("app.openTab('messages')")
            self.until("items.length === 12", "messagesPage", "the inbox")
            self.shot("01-inbox")
            # a picture is downloaded, then shown in the app
            self.push("app.openPage('MessagePage.qml', { messageId: '9012' })", "message")
            self.until("doc && doc.attachments.length === 2", "page", "the message")
            self.on("page", "save(doc.attachments[1])")
            self.current("image")
            picture = self.find("picture")
            for _ in range(200):                # asynchronous: 1 is Image.Ready
                if self.js("status === 1", picture):
                    break
                self.wait()
            self.check(self.js("status === 1 && height === 240", picture), "the picture is drawn")
            self.shot("02-image")
            self.back()
            self.on("page", "app.openPage('ComposePage.qml', { replyTo: '9012', replyName: doc.from })")
            self.current("compose")
            self.on("page", "bodyField.text = 'Ik neem mijn pas mee.'")
            self.shot("03-reply")
            self.on("page", "leave()")
            self.shot("03b-discard")
            self.dialog("reject")               # keep writing
            self.current("compose")
            self.check(self.on("page", "bodyField.text") == "Ik neem mijn pas mee.", "nothing typed is lost")
            self.on("page", "ask()")
            self.dialog()
            self.current("message")
            self.back()

            self.push("app.openPage('ComposePage.qml', {})", "compose")
            self.on("page", "ask()")
            self.check("ontvanger" in str(self.on("page", "error")), "a recipient is needed")
            self.on("page", "searchField.text = 'kui'; search()")
            self.until("contacts.length === 1", "page", "a contact")
            self.shot("04-contacts")
            self.on("page", "choose(contacts[0].id, contacts[0].name)")
            self.on("page", "subjectField.text = 'Vraag over 27'; bodyField.text = 'Moet 27c ook?'")
            self.shot("05-compose")
            self.on("page", "ask()")
            self.dialog()
            self.current("home")
            self.js("app.openTab('messages')")
            self.on("messagesPage", "selectFolder('2')")
            self.until("!loading && items.length > 0 && items[0].subject === 'Vraag over 27'", "messagesPage", "in Sent")
            self.shot("06-sent")

        def unsure(self):
            self.until("app.sessionLoaded && app.account !== null", label="session")
            self.push("app.openPage('ComposePage.qml', { replyTo: '9012', replyName: 'F. Yilmaz' })", "compose")
            self.on("page", "bodyField.text = 'Ik neem mijn pas mee.'")
            first = self.on("page", "nonce")
            self.on("page", "ask()")
            self.dialog()
            self.until("unsure && !busy", "page", "it can't tell whether it was sent")
            self.check("Verzonden items" in str(self.on("page", "error")), "where to look")
            self.shot("01-unsure")
            self.on("page", "sendAnew()")
            self.check(self.on("page", "nonce") != first and self.on("page", "!unsure"), "sending anew is a new message")
            self.dialog()

        def paging(self):
            self.until("app.sessionLoaded && app.account !== null", label="session")
            self.js("app.openTab('messages')")
            self.until("items.length === 12 && !loading", "messagesPage", "the inbox")
            self.on("messagesPage", "selectFolder('3')")
            self.until("items.length === 25 && !loading", "messagesPage", "25 messages")
            self.on("messagesPage", "msgList.contentY = 900")
            # news while the next page is on its way must not lose the page, the place or the list
            self.on("messagesPage", "loadMore()")
            self.js("app.dataRev++")
            self.until("items.length === 50 && !loading && !loadingMore", "messagesPage", "50 messages, in spite of news")
            self.check(self.on("messagesPage", "msgList.contentY") == 900, "still at the same place")
            self.on("messagesPage", "loadMore()")
            self.until("items.length === 60 && !loadingMore", "messagesPage", "60 messages")
            self.js("app.dataRev++")
            self.until("!loading", "messagesPage", "asked again")
            self.check(self.on("messagesPage", "items.length === 60 && !more && msgList.contentY === 900"), "news keeps it all")
            self.on("messagesPage", "markReadLocally(items[0].id)")
            self.check(self.on("messagesPage", "Store.getJson(cacheKey('3', ''), null).items.length") == 25, "one page is kept for later")
            self.shot("01-old")
            # the week too
            self.js("app.openTab('schedule')")
            self.until("days.length === 7 && !loading", "schedulePage", "the week")
            self.on("schedulePage", "week = true")
            self.wait(300)
            self.on("schedulePage", "weekList.contentY = 400")
            self.js("app.dataRev++")
            self.until("!loading", "schedulePage", "the week again")
            self.check(self.on("schedulePage", "weekList.contentY") == 400, "the week stays where it was")
            self.push("app.openPage('MessagePage.qml', { messageId: '1' })", "message")
            self.until("error !== '' && !loading", "page", "a message that is gone")
            self.check(self.on("page", "!stale"), "is not called old data")
            self.back()
            self.push("app.openPage('MessagePage.qml', { messageId: '8960' })", "message")
            self.until("doc && doc.truncated && !loading", "page", "the longest message")
            self.shot("02-long")
            self.back()

        def rights(self):
            self.until("app.sessionLoaded && app.account !== null", label="session")
            self.until("rows.length > 0 && !loading && loaded", "todayPage", "today loaded")
            self.check(self.on("todayPage", "!stale"), "what the school switched off is not an outage")
            self.check(self.on("todayPage", "gradesError === '' && messagesError === ''"), "nor an error on Vandaag")
            self.js("app.openTab('grades')")
            self.check(self.on("page", "currentTab") == "today", "no way to a page that isn't there")
            self.shot("01-today")
            self.on("todayPage", "scheduleError = 'x'; gradesError = 'x'; messagesError = 'x'")
            self.js("app.capabilities = []")
            self.check(self.on("todayPage", "scheduleError + gradesError + messagesError") == "", "nor an error about it")
            self.check(self.on("todayPage", "!canSchedule && !canGrades && !canMessages"), "a school that allows nothing")
            self.check(self.on("todayPage", "rows.length === 0 && absenceText === '' && scheduleData === null"),
                       "and nothing of it stays on screen")
            self.shot("02-nothing")

        def background(self):
            self.until("app.sessionLoaded && app.eventsRunning", label="polling")
            self.until("rows.length > 0 && !loading", "todayPage", "today loaded")
            self.js("app.awayAfter = 300")
            self.js("app.inFront = false")
            self.until("!app.eventsRunning && app.wasAway", label="the poll stops in the background")
            before = self.js("app.dataRev")
            self.wait(500)
            self.js("app.inFront = true")
            self.until("app.eventsRunning && !app.wasAway", label="and starts again in front")
            self.check(self.js("app.dataRev") == before + 1, "everything is asked for again, once")
            # real news from the relay: one banner, and Vandaag shows it
            before = self.js("app.dataRev")
            request = urllib.request.Request(self.base + "/demo/news", data=b"{}", method="POST", headers={
                "X-Relay-Key": "harness-relay-key-0123", "Content-Type": "application/json"})
            urllib.request.urlopen(request, timeout=20).read()
            self.until("unread === 4 && latest[0].value === '8.4' && !loading", "todayPage", "the news is on Vandaag")
            self.check("nieuw bericht, 1 nieuw cijfer, rooster gewijzigd" in str(self.js("banner.text")), "one banner for all of it")
            self.check(self.js("app.dataRev") == before + 1, "and one round of requests")
            self.shot("01-news")
            # an old answer, without asking again: the clock moves on, past midnight to the next day
            asked = self.on("todayPage", "asked")
            old = "var s = Store.getJson(scheduleKey(), null); s.got = '' + (new Date().getTime() - %d); showSchedule(s);"
            self.on("todayPage", old % (6 * 3600000))
            self.check(self.on("todayPage", "clock.substring(0, 13)") == "2026-12-15T16", "six hours on")
            self.check(self.on("todayPage", "!nowNextObj.isNow && nowNextObj.item.start.substring(0, 10)") == "2026-12-16",
                       "the next lesson is tomorrow's")
            self.js("app.nowFrom = { now: '2026-12-15T10:00:00+01:00', got: '' + (new Date().getTime() - %d) }; app.moveClock()" % (24 * 3600000))
            self.check(self.js("app.nowIso.substring(0, 10)") == "2026-12-16", "and what came yesterday says so")
            self.check("gisteren" in str(self.on("todayPage", "Format.staleLabel(updatedAt, app.nowIso)")), "also when it was fetched")
            self.on("todayPage", old % (24 * 3600000))
            self.check(self.on("todayPage", "day.date") == "2026-12-16", "yesterday's answer shows today")
            self.check(self.on("todayPage", "asked") == asked, "and the relay wasn't asked for it")
            # a look at another app that lasts a moment changes nothing
            self.js("app.awayAfter = 10000")
            self.js("app.inFront = false")
            self.wait(300)
            self.js("app.inFront = true")
            self.check(self.js("app.dataRev") == before + 1 and self.js("app.eventsRunning"), "a short absence is ignored")
            # setup can be left again while this phone is still paired
            self.js("app.goSetup('')")
            self.current("setup")
            self.check(not self.js("app.eventsRunning"), "no polling on the setup page")
            self.js("app.leaveSetup()")
            self.current("home")
            self.until("app.eventsRunning && app.configured", label="back in the app, still paired")

        def parent(self):
            self.until("app.sessionLoaded && app.kids.length === 2", label="two children")
            # switch while Sam's answers are still on their way: they must not land on Noor
            self.js("app.setChild('31002')")
            dans = "rows.length > 0 && rows[0].item && rows[0].item.title === 'Dans'"
            self.until("!loading && " + dans, "todayPage", "today of the second child")
            self.wait(2500)
            self.check(self.on("todayPage", dans), "a late answer for the first child stays off today")
            self.check(self.on("todayPage", "Store.getJson(scheduleKey(), null).days[0].items[0].title") == "Dans",
                       "and out of the second child's cache")
            self.check(self.on("todayPage", "gradesData.subjects.length") == 1, "the second child's grades")
            self.js("app.openTab('more')")
            self.shot("01-more")
            self.js("app.openTab('schedule')")
            self.until("days.length === 7 && !loading", "schedulePage", "the second child's week")
            self.js("app.openTab('grades')")
            self.until("subjects.length === 1 && !loading", "gradesPage", "the second child's subjects")
            # a child with nothing cached and a relay that is gone: better empty than the other child's data
            self.on("gradesPage", "Store.clearCache()")
            self.relay.send_signal(signal.SIGSTOP)
            self.js("app.setChild('31001')")
            self.check(self.on("gradesPage", "subjects.length") == 0, "no subjects of the other child")
            self.check(self.on("schedulePage", "days.length") == 0, "no week of the other child")
            self.relay.send_signal(signal.SIGCONT)
            self.until("subjects.length === 6 && !loading", "gradesPage", "the first child's subjects")
            self.push("app.openPage('InfoListPage.qml', { kind: 'absences' })", "list")
            self.until("rows.length === 3 && !loading", "page", "the first child's absences")

    tmp = Path(tempfile.mkdtemp(prefix="symmagister-relay-"))
    port = free_port()
    relay = start_relay(port, tmp, name)
    base = f"http://127.0.0.1:{port}"
    try:
        settings = {} if name in ("setup", "open") else {"baseUrl": base, "deviceToken": pair(base)}
        harness = Harness(base, settings)
        harness.relay = relay
        try:
            {"main": harness.main_screens}.get(name, getattr(harness, name, None))()
        except Exception as e:  # noqa: BLE001 - report and keep what there is
            log.append(f"HARNESS-ERROR {type(e).__name__}: {e}")
        running = len(log)          # taking the scene apart makes its own noise about missing parents
        harness.view.setSource(QUrl())
    finally:
        relay.send_signal(signal.SIGCONT)       # a frozen relay can't be terminated
        relay.terminate()
    errors = [line for line in log[:running] if BROKEN.search(line)]
    print(f"\n== {name}: {len(harness.shots)} screenshots, {len(errors)} errors")
    for line in errors if not os.environ.get("HARNESS_VERBOSE") else log:
        print("  ", line[:300])
    return 1 if errors else 0


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--scenario", default="all", choices=["all", *SCENARIOS])
    ap.add_argument("--out", default=str(ROOT / "dist" / "ui"))
    ap.add_argument("--size", default="360x640")
    ap.add_argument("--serve", type=int, help=argparse.SUPPRESS)
    ap.add_argument("--quirk", default="", help=argparse.SUPPRESS)
    args = ap.parse_args()
    if args.serve and args.quirk == "open":
        serve_open(args.serve)
        return
    if args.serve:
        serve(args.serve, args.quirk)
        return
    out = Path(args.out).resolve()
    if ROOT not in out.parents:
        ap.error(f"--out must be inside {ROOT}")
    out.mkdir(parents=True, exist_ok=True)
    if args.scenario == "all":          # one Qt application per process
        sys.exit(max(subprocess.run([sys.executable, __file__, "--scenario", s, "--out", str(out),  # NOSONAR
                                     "--size", args.size]).returncode for s in SCENARIOS))
    sys.exit(run_scenario(args.scenario, out, tuple(int(v) for v in args.size.lower().split("x"))))


if __name__ == "__main__":
    main()
