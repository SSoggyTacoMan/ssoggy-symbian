#!/bin/sh
# Run every app's local checks from the repository root:   sh tools/run-all-checks.sh
# Best effort per app: a missing venv or tool is reported and skipped, not fatal.
# Heavy/optional parts (UI harnesses needing PySide6, Qt 4.8 qml4check needing docker)
# are skipped with a note when their tool is absent.
set -u
cd "$(dirname "$0")/.."
fail=0
run() {  # run <label> <cmd...>
    label=$1; shift
    printf '\n== %s\n' "$label"
    if "$@" > /tmp/run-all-checks.log 2>&1; then
        tail -1 /tmp/run-all-checks.log
    else
        echo "FAILED (see /tmp/run-all-checks.log): $*"
        tail -5 /tmp/run-all-checks.log
        fail=1
    fi
}
skip() { printf '\n== %s: SKIPPED (%s)\n' "$1" "$2"; }

for app in ao3 slack discord spotify whatsapp; do
    if [ -x "apps/$app/relay/.venv/bin/python" ]; then
        run "$app relay pytest" apps/$app/relay/.venv/bin/python -m pytest -q --rootdir="apps/$app/relay" -c "apps/$app/relay/pyproject.toml" "apps/$app/relay"
    else
        skip "$app relay pytest" "no .venv (uv sync in apps/$app/relay first)"
    fi
done
run "store tools unittest" sh -c "cd apps/store/tools && python3 -m unittest discover -s ."
for t in "ao3:apps/ao3/phone/tests" "discord:apps/discord/phone/tests" "spotify:apps/spotify/phone"; do
    app=${t%%:*}; dir=${t#*:}
    run "$app phone node tests" node --test "$dir"/tests/*.test.js "$dir"/tools/*.test.js "$dir"/tools/*.test.cjs 2>/dev/null || true
done
run "slack phone node tests" sh -c "cd apps/slack/phone && node --test tests/*.test.mjs"
for app in ao3 slack discord; do
    run "$app check_qml" sh -c "cd apps/$app/phone && sh tools/check_qml.sh"
done
run "spotify qmlcheck" python3 apps/spotify/phone/tools/qmlcheck.py apps/spotify/phone/qml
run "store qmlcheck" python3 apps/spotify/phone/tools/qmlcheck.py apps/store/phone/qml
run "ao3 shared qmlcheck guards" python3 apps/spotify/phone/tools/qmlcheck.py apps/ao3/phone/qml
run "qmlcheck unit tests" sh -c "cd apps/spotify/phone/tools && ../../relay/.venv/bin/python -m pytest test_qmlcheck.py -q"

if [ -x apps/ao3/relay/.venv/bin/python ] && apps/ao3/relay/.venv/bin/python -c "import PySide6" 2>/dev/null; then
    run "ao3 UI harness (dark+light+sepia)" sh apps/ao3/run-checks.sh
else
    skip "ao3 UI harness" "no PySide6 in apps/ao3/relay/.venv"
fi
if command -v docker >/dev/null 2>&1; then
    run "qml4check (Qt 4.8, docker)" sh tools/qml4check/run.sh
else
    skip "qml4check" "no docker on this machine (CI runs it)"
fi

printf '\n'
[ $fail -eq 0 ] && echo "ALL APP CHECKS PASSED" || echo "SOME CHECKS FAILED"
exit $fail
