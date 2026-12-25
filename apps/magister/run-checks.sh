#!/bin/sh
# Run every local check for Symmagister:   sh apps/magister/run-checks.sh
# One-time setup:   cd apps/magister/relay && uv sync --extra dev
set -u
cd "$(dirname "$0")"
fail=0
say() { echo "== $*"; }

say "relay: ruff + compileall + pytest"
(cd relay && .venv/bin/ruff check symmagister_relay tests && .venv/bin/python -m compileall -q symmagister_relay tests \
    && .venv/bin/python -m pytest -q) || fail=1

[ $fail -eq 0 ] && echo "ALL CHECKS PASSED" || echo "SOME CHECKS FAILED"
exit $fail
