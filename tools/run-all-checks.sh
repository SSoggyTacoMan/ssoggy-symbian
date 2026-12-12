#!/bin/sh
# Run every app's local checks from the repository root:   sh tools/run-all-checks.sh
# Best effort per app: a missing venv or tool is reported and skipped, not fatal.
# Heavy/optional parts (UI harnesses needing PySide6, Qt 4.8 qml4check needing docker)
# are skipped with a note when their tool is absent.
set -u
cd "$(dirname "$0")/.."
fail=0
# One log directory per invocation, one log file per check: a failure's log is
# never overwritten by the next check.
logdir=/tmp/run-all-checks-$(date +%Y%m%d-%H%M%S)-$$
mkdir -p "$logdir"
run() {  # run <label> <cmd...>
    label=$1; shift
    log="$logdir/$(echo "$label" | tr ' /' '__').log"
    printf '\n== %s\n' "$label"
    if "$@" > "$log" 2>&1; then
        tail -1 "$log"
    else
        echo "FAILED (see $log): $*"
        tail -5 "$log"
        fail=1
    fi
}
skip() { printf '\n== %s: SKIPPED (%s)\n' "$1" "$2"; }

for app in ao3 slack discord spotify whatsapp; do
    if [ ! -d "apps/$app/relay" ]; then
        skip "$app relay pytest" "apps/$app/relay does not exist"
    elif [ -x "apps/$app/relay/.venv/bin/python" ]; then
        run "$app relay pytest" apps/$app/relay/.venv/bin/python -m pytest -q --rootdir="apps/$app/relay" -c "apps/$app/relay/pyproject.toml" "apps/$app/relay"
    else
        skip "$app relay pytest" "no .venv (uv sync in apps/$app/relay first)"
    fi
done
if [ -d apps/store/tools ]; then
    run "store tools unittest" sh -c "cd apps/store/tools && python3 -m unittest discover -s ."
else
    skip "store tools unittest" "apps/store/tools does not exist"
fi
# node --test with explicit files: directory mode would miss tools/test_*.js.
# No `|| true` here: a failing phone suite must fail this script.
for t in "ao3:apps/ao3/phone" "discord:apps/discord/phone" "spotify:apps/spotify/phone" "slack:apps/slack/phone"; do
    app=${t%%:*}; dir=${t#*:}
    files=$(ls "$dir"/tests/*.test.js "$dir"/tests/*.test.cjs "$dir"/tests/*.test.mjs \
            "$dir"/tools/test_*.js "$dir"/tools/*.test.js "$dir"/tools/*.test.cjs 2>/dev/null)
    if [ -n "$files" ]; then
        run "$app phone node tests" node --test $files
    else
        skip "$app phone node tests" "no test files matched"
    fi
done
for app in ao3 slack discord; do
    if [ -f "apps/$app/phone/tools/check_qml.sh" ]; then
        run "$app check_qml" sh -c "cd apps/$app/phone && sh tools/check_qml.sh"
    else
        skip "$app check_qml" "apps/$app/phone/tools/check_qml.sh does not exist"
    fi
done
if [ -d apps/spotify/phone/qml ]; then
    run "spotify qmlcheck" python3 apps/spotify/phone/tools/qmlcheck.py apps/spotify/phone/qml
else
    skip "spotify qmlcheck" "apps/spotify/phone/qml does not exist"
fi
if [ -d apps/store/phone/qml ]; then
    run "store qmlcheck" python3 apps/spotify/phone/tools/qmlcheck.py apps/store/phone/qml
else
    skip "store qmlcheck" "apps/store/phone/qml does not exist"
fi
if [ -d apps/ao3/phone/qml ]; then
    run "ao3 shared qmlcheck guards" python3 apps/spotify/phone/tools/qmlcheck.py apps/ao3/phone/qml
else
    skip "ao3 shared qmlcheck guards" "apps/ao3/phone/qml does not exist"
fi
if [ -x apps/spotify/relay/.venv/bin/python ] && [ -f apps/spotify/phone/tools/test_qmlcheck.py ]; then
    run "qmlcheck unit tests" sh -c "cd apps/spotify/phone/tools && ../../relay/.venv/bin/python -m pytest test_qmlcheck.py -q"
else
    skip "qmlcheck unit tests" "no apps/spotify/relay/.venv or no test_qmlcheck.py"
fi

if [ -x apps/whatsapp/tools/.venv/bin/python ] && [ -d apps/whatsapp/tools/uiharness ]; then
    run "whatsapp uiharness pytest" sh -c "cd apps/whatsapp && tools/.venv/bin/python -m pytest -q tools/uiharness"
else
    skip "whatsapp uiharness pytest" "no apps/whatsapp/tools/.venv or no uiharness"
fi

if [ -f apps/ao3/run-checks.sh ] && [ -x apps/ao3/relay/.venv/bin/python ] && apps/ao3/relay/.venv/bin/python -c "import PySide6" 2>/dev/null; then
    run "ao3 UI harness (dark+light+sepia)" sh apps/ao3/run-checks.sh
else
    skip "ao3 UI harness" "no apps/ao3/run-checks.sh, or no PySide6 in apps/ao3/relay/.venv"
fi
if command -v docker >/dev/null 2>&1; then
    # Qt 4.8 lives in Ubuntu 18.04; run the checker in that container (as CI does),
    # never on the host: run.sh would apt-get install on a non-root machine.
    run "qml4check (Qt 4.8, docker)" docker run --rm -v "$PWD:/src" -w /src ubuntu:18.04 sh tools/qml4check/run.sh
else
    skip "qml4check" "no docker on this machine (CI runs it)"
fi

printf '\n'
[ $fail -eq 0 ] && echo "ALL APP CHECKS PASSED" || echo "SOME CHECKS FAILED"
exit $fail
