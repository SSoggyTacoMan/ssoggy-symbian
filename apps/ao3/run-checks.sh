#!/bin/sh
# Run every local check for Symao3 (from the repo root: sh apps/ao3/run-checks.sh).
# The UI harness needs PySide6 in the relay venv:
#   uv pip install --python apps/ao3/relay/.venv/bin/python PySide6-Essentials
set -eu
cd "$(dirname "$0")"
fail=0
say() { echo "== $*"; }

say "relay: pytest + ruff + compileall"
(cd relay && .venv/bin/python -m pytest -q && uvx --no-build ruff@0.17.7 check ao3relay tests && .venv/bin/python -m compileall -q ao3relay tests) || fail=1

say "phone: node tests"
node --test phone/tests/*.test.js || fail=1

say "phone: structure (Qt Quick 1.1 imports, ES3, qrc)"
(cd phone && sh tools/check_qml.sh) || fail=1

say "phone: shared qmlcheck guards (ES5+/ES6, PlainText, sourceSize)"
python3 ../spotify/phone/tools/qmlcheck.py phone/qml || fail=1

if relay/.venv/bin/python -c "import PySide6" 2>/dev/null; then
    say "phone: UI harness (all three themes)"
    QT_QPA_PLATFORM=offscreen relay/.venv/bin/python tools/uiharness/run.py --scenario all --out dist/ui || fail=1
    QT_QPA_PLATFORM=offscreen relay/.venv/bin/python tools/uiharness/run.py --scenario all --theme light --out dist/ui-light || fail=1
    QT_QPA_PLATFORM=offscreen relay/.venv/bin/python tools/uiharness/run.py --scenario all --theme sepia --out dist/ui-sepia || fail=1
else
    echo "== UI harness skipped (no PySide6 in relay/.venv; see header comment)"
fi

[ $fail -eq 0 ] && echo "ALL CHECKS PASSED" || echo "SOME CHECKS FAILED"
exit $fail
