#!/bin/sh
# Build the phone's signing code (relay.cpp) with desktop Qt 4.8 and record the headers it makes.
# From the repository root, in the qml4check image (Qt 4.8 + g++):
#   podman run --rm -v "$PWD:/src" -w /src localhost/qml4check:latest sh apps/whatsapp/tools/signcheck/run.sh
# then, on the host:  python apps/whatsapp/tools/signcheck/verify.py check apps/whatsapp/dist/signcheck/headers.json
set -eu
here=$(cd "$(dirname "$0")" && pwd)
build=/tmp/signcheck-build
out=apps/whatsapp/dist/signcheck
mkdir -p "$build" "$out"
(cd "$build" && qmake-qt4 "$here/signcheck.pro" >/dev/null && make -s >/dev/null)
python3 "$here/verify.py" emit "$build/signcheck" "$out/headers.json"
echo "wrote $out/headers.json"
