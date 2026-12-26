#!/bin/sh
# Run every local check for Sympress (from the repo root: sh apps/press/run-checks.sh).
# The UI harness needs PySide6 in the relay venv:
#   uv pip install --python apps/press/relay/.venv/bin/python PySide6-Essentials
set -eu
cd "$(dirname "$0")"
fail=0
say() { echo "== $*"; }

say "relay: pytest + ruff + compileall"
(cd relay && .venv/bin/python -m pytest -q && uvx --no-build ruff@0.17.7 check sympress_relay tests && .venv/bin/python -m compileall -q sympress_relay tests) || fail=1

say "phone: node tests"
node --test phone/tests/*.test.js || fail=1

say "phone: structure (Qt Quick 1.1 imports, ES3, qrc)"
(cd phone && sh tools/check_qml.sh) || fail=1

say "phone: shared qmlcheck guards (ES5+/ES6, PlainText, sourceSize)"
python3 ../spotify/phone/tools/qmlcheck.py phone/qml || fail=1

if relay/.venv/bin/python -c "import PySide6" 2>/dev/null; then
    say "phone: UI harness"
    QT_QPA_PLATFORM=offscreen relay/.venv/bin/python tools/uiharness/run.py --scenario all --out dist/ui || fail=1
else
    echo "== UI harness skipped (no PySide6 in relay/.venv; see header comment)"
fi

[ $fail -eq 0 ] && echo "ALL CHECKS PASSED" || echo "SOME CHECKS FAILED"
exit $fail
