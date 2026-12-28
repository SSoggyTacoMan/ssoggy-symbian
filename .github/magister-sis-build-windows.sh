#!/usr/bin/env bash
# Windows runner (Git Bash), after magister-sdk-fetch.sh. The image's three .bat stages
# (qmake -> sbs -> make sis), run natively with full output and a time limit each.
set -uo pipefail
export MSYS2_ARG_CONV_EXCL='*'   # pass C:\ paths and /c to cmd.exe untouched

TOOL=/c/img/opt/toolchain
SDK=/c/QtSDK/Symbian/SDKs/Symbian3Qt474
WORK=/c/work

stage() {  # stage <name> <minutes> <cmd...>
    local name=$1 mins=$2; shift 2
    echo "==> $name (limit ${mins} min)"
    timeout --kill-after=30 "$((mins * 60))" "$@"
    local rc=$?
    [[ $rc -eq 124 ]] && echo "!! $name timed out after ${mins} min"
    echo "==> $name exit $rc"
    return $rc
}

rm -rf "$WORK"; mkdir -p "$WORK" out
cp -r apps/magister/phone/. "$WORK/"
rm -rf "$WORK/build"
# SIS_VERSION (e.g. 0.1.29, CI's build counter last) replaces the .pro's VERSION in the copy that is
# built: a later assignment wins, and qmake writes it into the package header.
if [[ -n "${SIS_VERSION:-}" ]]; then
    printf '\n# Set by CI: the build counter is the third field.\nVERSION = %s\n' "$SIS_VERSION" >> "$WORK/Symmagister.pro"
    printf '#define SYMMAGISTER_VERSION "%s"\n' "$SIS_VERSION" > "$WORK/src/version.h"
fi
cp -f "$TOOL"/regen.bat "$TOOL"/sbsbuild.bat "$TOOL"/sispack.bat "$WORK/"
sed -i 's/\r*$/\r/' "$WORK"/*.bat
cp -f "$TOOL"/devices.xml "$SDK/devices.xml"
echo "------ devices.xml ------"; cat "$TOOL/devices.xml"
echo "------ env.bat ------"; cat "$SDK/env.bat" 2>/dev/null || echo "(no env.bat)"
echo "------ perl ------"; command -v perl && perl -v | head -2

export PRO_NAME=Symmagister.pro
# Like the image's script: judge each stage by what it produced, except a timeout.
stage "qmake"   5  cmd /c 'C:\work\regen.bat';    [[ $? -eq 124 ]] && exit 1
[[ -f "$WORK/Makefile" ]] || { echo "FAILED: qmake made no Makefile"; ls -la "$WORK"; exit 1; }
stage "compile" 12 cmd /c 'C:\work\sbsbuild.bat'; [[ $? -eq 124 ]] && exit 1
stage "package" 5  cmd /c 'C:\work\sispack.bat';  [[ $? -eq 124 ]] && exit 1
ls "$WORK"/*.sis >/dev/null 2>&1 || { echo "FAILED: no .sis made"; ls -la "$WORK"; exit 1; }

cp -f "$WORK"/*.sis "$WORK"/*.sisx out/ 2>/dev/null
ls -la out
