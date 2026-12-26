#!/bin/sh
# Runs the phone app on Qt 4.8 against a demo relay. Run inside ubuntu:18.04 from the repository root:
#   python -m sympress_relay --demo --host 127.0.0.1 --port 8790   (on the machine whose network the container shares)
#   docker run --rm --network host -v "$PWD:/src" -w /src ubuntu:18.04 sh apps/press/tools/qt4run/run.sh
# RELAY sets another address. Screenshots and the log go to apps/press/dist/qt4/.
set -eu
# All of them, also when another check (tools/qml4check) already installed part of Qt in this container.
packages="libqt4-dev libqt4-declarative libqt4-sql-sqlite libssl1.0.0 qt4-qmake g++ make xvfb xauth fonts-dejavu-core tzdata"
if ! dpkg -s $packages >/dev/null 2>&1; then
    export DEBIAN_FRONTEND=noninteractive
    apt-get update -qq
    apt-get install -y -qq --no-install-recommends $packages >/dev/null
fi
export TZ=Europe/Amsterdam    # the phone is in the Netherlands, and "today" depends on it
root=$PWD
here=$root/apps/press/tools/qt4run
work=/tmp/qt4run
out=$root/apps/press/dist/qt4
rm -rf "$work" "$out"
mkdir -p "$work/build" "$work/imports/com/nokia/symbian" "$work/imports/com/nokia/extras" "$work/imports/QtMultimediaKit" "$out"
(cd "$work/build" && qmake-qt4 "$here/qt4run.pro" >/dev/null && make -s >/dev/null)

# The harness's stand-ins for the Belle components, as QtQuick 1.1.
mock=$root/apps/press/tools/uiharness/mock
for module in com/nokia/symbian com/nokia/extras QtMultimediaKit; do
    for f in "$mock/$module"/*; do
        sed -e 's/import QtQuick 2\.15/import QtQuick 1.1/' -e 's/property var /property variant /' -e 's/; verticalAlignment: TextInput\.AlignVCenter//' "$f" > "$work/imports/$module/$(basename "$f")"
    done
done
cp "$here/mock/"* "$work/imports/com/nokia/symbian/"

cp -r "$root/apps/press/phone/qml" "$work/qml"
# The one change to the app: let Drive.qml reach its Client.
sed -i 's/^    showStatusBar: true$/    property variant testClient: client\n    showStatusBar: true/' "$work/qml/main.qml"
grep -q testClient "$work/qml/main.qml"

status=0
xvfb-run -a -s "-screen 0 800x800x24" "$work/build/qt4run" "$work/qml/main.qml" "$here/Drive.qml" "$work/imports" "$out" \
    "${RELAY:-127.0.0.1:8790}" > "$out/log.txt" 2>&1 || status=$?
cat "$out/log.txt"
rm -rf "$out/storage"
[ $status -eq 0 ] && echo "qt4run: ok" || echo "qt4run: FAILED"
exit $status
