#!/bin/sh
# Run every app's local checks from the repository root:   sh tools/run-all-checks.sh
# Best effort per app: a missing venv or tool is reported and skipped, not fatal.
# Heavy/optional parts (UI harnesses needing PySide6, Qt 4.8 qml4check needing docker)
# are skipped with a note when their tool is absent.
# NOTE: if another session is editing a file mid-scan, one section may fail
# transiently (e.g. qmlcheck catching a half-written QML file); re-run that
# single section before treating it as a real regression.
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

for app in ao3 slack discord spotify whatsapp press magister; do
    if [ -x "apps/$app/relay/.venv/bin/python" ]; then
        run "$app relay pytest" apps/$app/relay/.venv/bin/python -m pytest -q --rootdir="apps/$app/relay" -c "apps/$app/relay/pyproject.toml" "apps/$app/relay"
    else
        skip "$app relay pytest" "no .venv (uv sync in apps/$app/relay first)"
    fi
done
run "store tools unittest" sh -c "cd apps/store/tools && python3 -m unittest discover -s ."
# node --test with explicit files: directory mode would miss tools/test_*.js.
# No `|| true` here: a failing phone suite must fail this script.
for t in "ao3:apps/ao3/phone" "discord:apps/discord/phone" "spotify:apps/spotify/phone" "slack:apps/slack/phone" "store:apps/store/phone" "press:apps/press/phone" "magister:apps/magister/phone"; do
    app=${t%%:*}; dir=${t#*:}
    files=$(ls "$dir"/tests/*.test.js "$dir"/tests/*.test.cjs "$dir"/tests/*.test.mjs \
            "$dir"/tools/test_*.js "$dir"/tools/*.test.js "$dir"/tools/*.test.cjs 2>/dev/null)
    if [ -n "$files" ]; then
        run "$app phone node tests" node --test $files
    else
        skip "$app phone node tests" "no test files matched"
    fi
done
for app in ao3 slack discord press magister; do
    run "$app check_qml" sh -c "cd apps/$app/phone && sh tools/check_qml.sh"
done
run "js members (all apps)" python3 tools/check_js_members.py
run "spotify qmlcheck" python3 apps/spotify/phone/tools/qmlcheck.py apps/spotify/phone/qml
run "whatsapp qmlcheck" python3 apps/spotify/phone/tools/qmlcheck.py apps/whatsapp/client/app/qml
run "store qmlcheck" python3 apps/spotify/phone/tools/qmlcheck.py apps/store/phone/qml
run "ao3 shared qmlcheck guards" python3 apps/spotify/phone/tools/qmlcheck.py apps/ao3/phone/qml
run "press shared qmlcheck guards" python3 apps/spotify/phone/tools/qmlcheck.py apps/press/phone/qml
run "magister qmlcheck" python3 apps/spotify/phone/tools/qmlcheck.py apps/magister/phone/qml
run "qmlcheck unit tests" sh -c "cd apps/spotify/phone/tools && ../../relay/.venv/bin/python -m pytest test_qmlcheck.py -q"
run "spotify tool pytest" sh -c "cd apps/spotify/relay && .venv/bin/python -m pytest -q ../phone/tools/test_symbuild.py ../phone/tests/test_phone.py"

if command -v uvx >/dev/null 2>&1; then
    run "ruff (all relay trees)" uvx ruff@latest check \
        apps/discord/relay/symrelay apps/discord/relay/tests \
        apps/slack/relay/slackrelay apps/slack/relay/tests \
        apps/whatsapp/relay/belle_relay apps/whatsapp/relay/tests \
        apps/spotify/relay/symspot_relay apps/spotify/relay/tests \
        apps/press/relay/sympress_relay apps/press/relay/tests \
        apps/magister/relay/symmagister_relay apps/magister/relay/tests
else
    skip "ruff (all relay trees)" "no uvx on this machine"
fi

if [ -x apps/whatsapp/tools/.venv/bin/python ]; then
    run "whatsapp uiharness pytest" sh -c "cd apps/whatsapp && tools/.venv/bin/python -m pytest -q tools/uiharness"
else
    skip "whatsapp uiharness pytest" "no apps/whatsapp/tools/.venv"
fi

if [ -x apps/ao3/relay/.venv/bin/python ] && apps/ao3/relay/.venv/bin/python -c "import PySide6" 2>/dev/null; then
    run "ao3 UI harness (dark+light+sepia)" sh apps/ao3/run-checks.sh
else
    skip "ao3 UI harness" "no PySide6 in apps/ao3/relay/.venv"
fi
if [ -x apps/press/relay/.venv/bin/python ] && apps/press/relay/.venv/bin/python -c "import PySide6" 2>/dev/null; then
    run "press UI harness" apps/press/relay/.venv/bin/python apps/press/tools/uiharness/run.py
else
    skip "press UI harness" "no PySide6 in apps/press/relay/.venv"
fi
if [ -x apps/magister/relay/.venv/bin/python ] && apps/magister/relay/.venv/bin/python -c "import PySide6" 2>/dev/null; then
    run "magister UI harness" apps/magister/relay/.venv/bin/python apps/magister/tools/uiharness/run.py --scenario all
else
    skip "magister UI harness" "no PySide6 in apps/magister/relay/.venv (uv sync --extra dev --extra ui)"
fi
if command -v docker >/dev/null 2>&1; then
    run "qml4check (Qt 4.8, docker)" sh tools/qml4check/run.sh
else
    skip "qml4check" "no docker on this machine (CI runs it)"
fi

printf '\n'
[ $fail -eq 0 ] && echo "ALL APP CHECKS PASSED" || echo "SOME CHECKS FAILED"
exit $fail
