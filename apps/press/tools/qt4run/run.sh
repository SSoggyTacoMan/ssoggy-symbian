#!/bin/sh
# Runs the phone app on Qt 4.8 against a demo relay. Run inside ubuntu:18.04 from the repository root:
#   python -m sympress_relay --demo --host 127.0.0.1 --port 8790   (on the machine whose network the container shares)
#   docker run --rm --network host -v "$PWD:/src" -w /src ubuntu:18.04 sh apps/press/tools/qt4run/run.sh
# With OPEN_RELAY=127.0.0.1:8791 (a second demo relay, started with SYMPRESS_OPEN=1) it also walks a first
# start against the public relay: over TLS with the pinned certificate, and with a certificate that isn't.
# RELAY sets another address. Screenshots and the log go to apps/press/dist/qt4/.
set -eu
# All of them, also when another check (tools/qml4check) already installed part of Qt in this container.
packages="libqt4-dev libqt4-declarative libqt4-sql-sqlite libssl1.0.0 qt4-qmake g++ make xvfb xauth fonts-dejavu-core tzdata socat openssl"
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
# The walk types its own relay; the built-in one is walked separately, below.
sed -i 's|^var relay = .*;|var relay = "";|' "$work/qml/js/config.js"
grep -q '^var relay = "";' "$work/qml/js/config.js"
# The one change to the app: let Drive.qml reach its Client.
sed -i 's/^    showStatusBar: true$/    property variant testClient: client\n    showStatusBar: true/' "$work/qml/main.qml"
grep -q testClient "$work/qml/main.qml"

status=0
xvfb-run -a -s "-screen 0 800x800x24" "$work/build/qt4run" "$work/qml/main.qml" "$here/Drive.qml" "$work/imports" "$out" \
    "${RELAY:-127.0.0.1:8790}" > "$out/log.txt" 2>&1 || status=$?
cat "$out/log.txt"

if [ -n "${OPEN_RELAY:-}" ]; then
    # Like the real one: self-signed, and its name is not the address.
    for name in ours other; do
        openssl req -x509 -newkey rsa:2048 -nodes -days 2 -subj /CN=symbiscord-relay -keyout "$work/$name.key" -out "$work/$name.crt" 2>/dev/null
    done
    cat "$work/ours.crt" "$work/ours.key" > "$work/ours.pem"
    socat "openssl-listen:9443,bind=127.0.0.1,cert=$work/ours.pem,verify=0,fork,reuseaddr" "tcp:$OPEN_RELAY" 2>/dev/null &
    proxy=$!
    cp -r "$work/qml" "$work/qmljoin"
    sed -i -e 's|^var relay = .*;|var relay = "https://127.0.0.1:9443";|' -e 's|^var audio = .*;|var audio = "";|' "$work/qmljoin/js/config.js"
    for expect in trusted:ours refused:other; do
        mkdir -p "$out/${expect%:*}"
        TRUST_CERT="$work/${expect#*:}.crt" xvfb-run -a -s "-screen 0 800x800x24" "$work/build/qt4run" "$work/qmljoin/main.qml" \
            "$here/DriveJoin.qml" "$work/imports" "$out/${expect%:*}" "${expect%:*}" > "$out/${expect%:*}/log.txt" 2>&1 || status=1
        echo "== public relay, certificate ${expect%:*}"
        cat "$out/${expect%:*}/log.txt"
    done
    # A proxy that was simply gone would also leave the app on the setup page.
    grep -q "certificate refused" "$out/refused/log.txt" || { echo "FAILED: the wrong certificate was never seen"; status=1; }
    kill $proxy
fi
rm -rf "$out/storage" "$out/trusted/storage" "$out/refused/storage"
[ $status -eq 0 ] && echo "qt4run: ok" || echo "qt4run: FAILED"
exit $status
