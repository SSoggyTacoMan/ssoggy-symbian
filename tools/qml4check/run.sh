#!/bin/sh
# Run inside ubuntu:18.04 (the last Ubuntu with Qt 4.8) from the repository root:
#   docker run --rm -v "$PWD:/src" -w /src ubuntu:18.04 sh tools/qml4check/run.sh [app...]
# Apps: discord slack spotify whatsapp store ao3 press magister (default: all). Reports go to dist/qml4check/.
set -eu
if ! command -v qmake-qt4 >/dev/null 2>&1; then
    export DEBIAN_FRONTEND=noninteractive
    apt-get update -qq
    apt-get install -y -qq --no-install-recommends libqt4-dev libqt4-declarative libqt4-sql-sqlite qt4-qmake g++ make python3 xvfb xauth >/dev/null
fi
build=/tmp/qml4check-build
mkdir -p "$build" dist/qml4check
(cd "$build" && qmake-qt4 "$OLDPWD/tools/qml4check/qml4check.pro" >/dev/null && make -s >/dev/null)

apps=${*:-discord slack spotify whatsapp store ao3 press magister}
status=0
for app in $apps; do
    case $app in
        discord)  qml=apps/discord/phone/qml ;;
        slack)    qml=apps/slack/phone/qml ;;
        spotify)  qml=apps/spotify/phone/qml ;;
        whatsapp) qml=apps/whatsapp/client/app/qml ;;
        store)    qml=apps/store/phone/qml ;;
        ao3)      qml=apps/ao3/phone/qml ;;
        press)    qml=apps/press/phone/qml ;;
        magister) qml=apps/magister/phone/qml ;;
        *) echo "unknown app $app"; exit 2 ;;
    esac
    stubs=dist/qml4check/stubs-$app
    rm -rf "$stubs"
    python3 tools/qml4check/gen_stubs.py "$app"
    echo "=== $app"
    if xvfb-run -a "$build/qml4check" "$qml" "$stubs" main.qml 4 > "dist/qml4check/$app.txt" 2>&1; then
        echo "ok"
    else
        status=1
    fi
    grep -E '^(JS-ERROR|QML-ERROR|MAIN-ERROR|  |SUMMARY)' "dist/qml4check/$app.txt" || true
done
exit $status
