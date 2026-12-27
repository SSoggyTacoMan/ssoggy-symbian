"""What the desktop UI harnesses share (apps/slack/tools/uiharness, apps/spotify/tools/uiharness).

Each harness runs an app's real Qt Quick 1.1 QML on Qt 6 (PySide6) with Python stand-ins for the
C++ shell. Everything that is the same for every app lives here: the QML rewrite that Qt 6 needs,
a free-port helper, and `HarnessBase`, the bits of the `Harness` class that do not depend on the
app (evaluating JS in QML scopes and ending the run). App-specific rewrites, stand-ins and
scenarios stay in each app's run.py.

Import it after the harness has set QT_QPA_PLATFORM: PySide6 is loaded here.
"""

from __future__ import annotations

import os
import re
import shutil
import socket
import sys
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QTimer, QUrl
from PySide6.QtQml import QQmlEngine, QQmlExpression

# Symbian Components enums, which do not exist in Qt 6, as their numeric values.
ENUMS = {
    "PageStatus.Inactive": "0", "PageStatus.Activating": "1", "PageStatus.Active": "2", "PageStatus.Deactivating": "3",
    "PageOrientation.Automatic": "0", "PageOrientation.LockPortrait": "1", "PageOrientation.LockLandscape": "2",
    "DialogStatus.Closed": "0", "DialogStatus.Opening": "1", "DialogStatus.Open": "2", "DialogStatus.Closing": "3",
}


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def qt6_qml(text: str) -> str:
    """One QML or JS file of the phone app, made to load on Qt 6."""
    text = text.replace("import QtQuick 1.1", "import QtQuick 2.15")
    for k, v in ENUMS.items():
        text = text.replace(k, v)
    # Qt 6 dropped Qt.application.active; the harness app is always in front.
    text = text.replace("Qt.application.active", "(Qt.application.state === Qt.ApplicationActive)")
    # Qt 6 dropped TextInput's open/closeSoftwareInputPanel(); Qt.inputMethod does the same.
    text = re.sub(r"\b(?:\w+\.)+openSoftwareInputPanel\(\)", "Qt.inputMethod.show()", text)
    return re.sub(r"\b(?:\w+\.)+closeSoftwareInputPanel\(\)", "Qt.inputMethod.hide()", text)


def prepare_qml_tree(src: Path, dst: Path, patch: Callable[[Path, str], str]) -> Path:
    """Copy the phone's qml folder to dst/qml, rewritten for Qt 6, and return its main.qml.

    `patch(file, text)` is the app's own rewrite of each file, applied after `qt6_qml`.
    """
    shutil.copytree(src, dst / "qml")
    for f in (dst / "qml").rglob("*"):
        if f.suffix in (".qml", ".js"):
            f.write_text(patch(f, qt6_qml(f.read_text(encoding="utf-8"))), encoding="utf-8")
    return dst / "qml" / "main.qml"


class HarnessBase:
    """The parts of a `Harness` that do not depend on the app.

    The subclass sets `view` (QQuickView), `app`, `log`, `steps` ([(ms, fn)]), `shots`,
    `qtlog` (Path) and `_saved_err` (the saved stderr fd) in `__init__`.
    """

    def root(self):
        return self.view.rootObject()

    def js(self, expr, obj=None):
        """Evaluate `expr` in the QML scope of `obj` (the root by default)."""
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

    def _safe(self, fn):
        def go():
            try:
                fn()
            except Exception as e:  # noqa: BLE001 - report and keep going
                self.log.append(f"HARNESS-ERROR {type(e).__name__}: {e}")
        return go

    def _run_steps(self, end_ms):
        """Run the scheduled steps, quit the event loop at `end_ms`, and return (log, shots).

        Qt's own warnings, which went to stderr, are put in front of the harness's.
        """
        # One timer at a time: a slow step (a first screenshot) then pushes the rest
        # back, instead of leaving them to fire together with no time between.
        queue = sorted(self.steps, key=lambda step: step[0]) + [(end_ms, self.app.quit)]

        def run_next(i, previous):
            ms, fn = queue[i]

            def fire():
                self._safe(fn)()
                if i + 1 < len(queue):
                    run_next(i + 1, ms)
            QTimer.singleShot(max(0, ms - previous), fire)

        run_next(0, 0)
        self.app.exec()
        self.view.setSource(QUrl())
        sys.stderr.flush()
        os.dup2(self._saved_err, 2)
        lines = [ln for ln in self.qtlog.read_text(errors="replace").splitlines() if ln.strip()] \
            if self.qtlog.exists() else []
        if lines and os.environ.get("HARNESS_LIVE"):
            for ln in lines:
                print(ln, file=sys.stderr)
            sys.stderr.flush()
        self.log = lines + self.log
        return self.log, self.shots
