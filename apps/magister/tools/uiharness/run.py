"""Desktop harness for the Symmagister UI.

Runs the phone's real QML (phone/qml) on Qt 6 / PySide6 with stand-ins for the Symbian components (mock/),
against the real relay serving its demo school. The school's clock starts on a Tuesday morning, so every
screen has something on it whatever day this runs. Scripted scenarios take screenshots into dist/ui/ and
every QML warning is collected; the run fails on any QML error or failed check.

It is not the phone: fonts, the Belle theme and Qt 4.7 quirks differ. It catches binding and JS errors and
layout mistakes early, and shows what every screen looks like.

  cd relay && uv sync --extra dev --extra ui
  relay/.venv/bin/python tools/uiharness/run.py [--scenario setup|main|offline|auth|all] [--out DIR]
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
import time
import urllib.request
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]  # apps/magister
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")
sys.path.insert(0, str(ROOT.parents[1] / "tools" / "uiharness"))
sys.path.insert(0, str(ROOT / "relay"))

SCENARIOS = ["setup", "main", "offline", "auth"]
# QML that is broken, as opposed to Qt 6 grumbling about Qt 4.7's syntax (Connections' old handler form).
BROKEN = re.compile(r"TypeError|ReferenceError|SyntaxError|is not defined|Cannot assign|Unable to assign|is not a function|"
                    r"Cannot read|is not a type|Type error|Unable to determine|non-existent property|Binding loop|"
                    r"Cannot anchor|is unavailable|HARNESS-ERROR|^FATAL|^CRITICAL")


def serve(port: int) -> None:
    """The demo relay, with a clock that starts on Tuesday 15 December 2026 at 10:00 and then runs."""
    from aiohttp import web

    from symmagister_relay.__main__ import build
    from symmagister_relay.config import Config
    from symmagister_relay.normalize import AMSTERDAM

    offset = datetime(2026, 12, 15, 10, 0, tzinfo=AMSTERDAM).timestamp() - time.time()

    async def main():
        app, _ = await build(Config(demo=True, relay_key="harness-relay-key-0123"), lambda: time.time() + offset)
        runner = web.AppRunner(app, handler_cancellation=True, access_log=None)
        await runner.setup()
        await web.TCPSite(runner, "127.0.0.1", port).start()
        await asyncio.Event().wait()

    asyncio.run(main())


def start_relay(port: int, tmp: Path) -> subprocess.Popen:
    proc = subprocess.Popen([sys.executable, __file__, "--serve", str(port)],  # NOSONAR dev tool, fixed args
                            stdout=open(tmp / "relay.log", "w"), stderr=subprocess.STDOUT)
    for _ in range(100):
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
    from PySide6.QtCore import QEventLoop, QObject, QTimer, QUrl, qInstallMessageHandler
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtQml import QQmlComponent, QQmlEngine, QQmlExpression
    from PySide6.QtQuick import QQuickView
    from qt6 import HarnessBase, free_port, prepare_qml_tree

    log: list[str] = []

    def message(mode, _context, text):
        log.append(f"{mode.name.replace('Qt', '').replace('Msg', '').upper()} {text}")

    def patch(f: Path, text: str) -> str:
        if "openDatabaseSync(" in text:
            text = text.replace(".pragma library", ".pragma library\n.import QtQuick.LocalStorage 2.15 as Sql")
            text = text.replace("openDatabaseSync(", "Sql.LocalStorage.openDatabaseSync(")
        return text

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
            self.shot("03-paired")

        def main_screens(self):
            self.until("app.sessionLoaded && app.account !== null", label="session")
            self.until("rows.length > 0 && latest.length > 0 && messagesData", "todayPage", "today loaded")
            self.check(self.on("todayPage", "nowNextObj.item !== null"), "a current or next lesson")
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

        def offline(self):
            self.until("app.sessionLoaded && app.account !== null", label="session")
            self.until("rows.length > 0 && messagesData", "todayPage", "today loaded")
            self.js("app.openTab('schedule')")
            self.until("days.length === 7", "schedulePage", "schedule cached")
            self.relay.terminate()
            self.relay.wait(10)
            self.js("app.dataRev = app.dataRev + 1")
            start = time.time()
            self.until("stale && !loading", "schedulePage", "stale banner on the schedule", timeout=20000)
            self.log.append(f"DEBUG took {time.time() - start:.1f}s, error={self.on('schedulePage', 'error')!r}")
            self.check(self.on("schedulePage", "rows.length > 0"), "the cached day is still shown")
            self.shot("01-schedule-offline")
            self.js("app.openTab('today')")
            self.until("stale && !loading", "todayPage", "stale banner on today", timeout=20000)
            self.shot("02-today-offline")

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

    tmp = Path(tempfile.mkdtemp(prefix="symmagister-relay-"))
    port = free_port()
    relay = start_relay(port, tmp)
    base = f"http://127.0.0.1:{port}"
    try:
        settings = {} if name == "setup" else {"baseUrl": base, "deviceToken": pair(base)}
        harness = Harness(base, settings)
        harness.relay = relay
        try:
            {"setup": harness.setup, "main": harness.main_screens, "offline": harness.offline,
             "auth": harness.auth}[name]()
        except Exception as e:  # noqa: BLE001 - report and keep what there is
            log.append(f"HARNESS-ERROR {type(e).__name__}: {e}")
        running = len(log)          # taking the scene apart makes its own noise about missing parents
        harness.view.setSource(QUrl())
    finally:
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
    args = ap.parse_args()
    if args.serve:
        serve(args.serve)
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
