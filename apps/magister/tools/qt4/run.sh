#!/bin/sh
# The phone app in real Qt 4: compiles the C++ (desktop Qt 4.8, C++98), tests the attachment saver and drives the
# QML in QtQuick 1.1 through the screens against the demo relay. The phone runs Qt 4.7.4 and the Belle
# components, which this is not: mock/ stands in for them.
#
#   sh apps/magister/tools/qt4/run.sh [docker|podman]
#
# Screenshots land in apps/magister/dist/qt4/. Files are piped into the containers, so nothing is mounted.
set -eu
cd "$(dirname "$0")/../../../.."
engine=${1:-docker}
relay=magister-qt4-relay-$$
qt=magister-qt4-$$
trap '"$engine" rm -f $qt $relay >/dev/null 2>&1 || true' EXIT
# the native image where there is one: emulated, this takes many times as long
case $(uname -m) in
    arm64 | aarch64) image=docker.io/arm64v8/ubuntu:18.04 ;;
    *) image=docker.io/library/ubuntu:18.04 ;;
esac
pack() {
    COPYFILE_DISABLE=1 tar -cf - --exclude .venv --exclude __pycache__ --exclude dist --exclude '*_cache' \
        apps/magister/phone apps/magister/tools apps/magister/relay tools/uiharness
}

"$engine" run -d --name $relay docker.io/library/python:3.13-slim sleep 1800 >/dev/null
pack | "$engine" exec -i $relay tar -xf - -C /tmp
"$engine" exec -d $relay sh -c 'pip install -q /tmp/apps/magister/relay && cd /tmp/apps/magister/tools/uiharness && { python run.py --serve 8788 --quirk open & python run.py --serve 8787; }'
# 18.04 is the last Ubuntu with Qt 4.8. It shares the relay's network, so 127.0.0.1 reaches it.
"$engine" run -d --init --name $qt --network container:$relay $image sleep 1800 >/dev/null
pack | "$engine" exec -i $qt sh -c 'mkdir -p /src && tar -xf - -C /src'
# Detached and polled: a streaming exec can hang on the container's leftovers (seen with podman).
"$engine" exec -d $qt sh -c 'sh /src/apps/magister/tools/qt4/inside.sh >/tmp/inside.log 2>&1; echo $? >/tmp/status'
for _ in $(seq 180); do
    "$engine" exec $qt test -f /tmp/status 2>/dev/null && break
    sleep 10
done
"$engine" exec $qt cat /tmp/inside.log
status=$("$engine" exec $qt cat /tmp/status 2>/dev/null || echo 1)
mkdir -p apps/magister/dist/qt4
"$engine" exec $qt sh -c 'cd /tmp/shots 2>/dev/null && tar -cf - .' | tar -xf - -C apps/magister/dist/qt4 || true
exit $status
