#!/bin/sh
# Run every local check for Symmagister:   sh apps/magister/run-checks.sh
# One-time setup:   cd apps/magister/relay && uv sync --extra dev --extra ui
set -u
cd "$(dirname "$0")"
fail=0
say() { echo "== $*"; }

say "relay: ruff + compileall + pytest"
(cd relay && .venv/bin/ruff check symmagister_relay tests ../tools && .venv/bin/python -m compileall -q symmagister_relay tests \
    && .venv/bin/python -m pytest -q) || fail=1

say "phone: node tests + QML guards"
node --test phone/tests/*.test.js || fail=1
sh phone/tools/check_qml.sh || fail=1
python3 ../spotify/phone/tools/qmlcheck.py phone/qml || fail=1

if relay/.venv/bin/python -c "import PySide6" 2>/dev/null; then
    say "phone: UI harness (screenshots in dist/ui)"
    relay/.venv/bin/python tools/uiharness/run.py --scenario all || fail=1
else
    say "UI harness: SKIPPED (uv sync --extra dev --extra ui in relay/)"
fi

[ $fail -eq 0 ] && echo "ALL CHECKS PASSED" || echo "SOME CHECKS FAILED"
exit $fail
