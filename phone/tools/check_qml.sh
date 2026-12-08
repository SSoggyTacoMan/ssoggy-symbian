#!/bin/sh
# Structural check of the phone's QML and JS for Qt Quick 1.1 on Symbian (plan section 8.4):
# only whitelisted imports, no ES5+/ES6 syntax the Qt 4.7 JavaScript engine can't parse,
# and every QML/JS/image file listed in symbslack.qrc. Run from the repository root.
#   sh phone/tools/check_qml.sh
cd "$(dirname "$0")/.." || exit 2
fail=0
say() { echo "check_qml: $*"; fail=1; }

# Imports: Qt Quick 1.1, Symbian components, QtMobility feedback/multimedia, local js.
bad=$(grep -n '^import ' qml/*.qml | grep -vE 'import (QtQuick 1\.1|com\.nokia\.symbian 1\.1|com\.nokia\.extras 1\.1|QtMobility\.(feedback|multimedia) 1\.[0-9]+|QtMultimediaKit 1\.1|"js/[a-z_]+\.js" as [A-Za-z]+|"[A-Za-z]+")$')
[ -n "$bad" ] && say "imports outside the Qt Quick 1.1 whitelist:" && echo "$bad"

# ES6 syntax (comments stripped first, so "let go" in prose doesn't count).
for f in qml/*.qml qml/js/*.js; do
    code=$(sed -e 's|//.*$||' "$f")
    echo "$code" | grep -nE '(^|[^A-Za-z_.])(let|const)[[:space:]]+[A-Za-z_]' >/dev/null && say "$f: let/const"
    echo "$code" | grep -nE '=>' >/dev/null && say "$f: arrow function"
    echo "$code" | grep -n '`' >/dev/null && say "$f: template string"
    echo "$code" | grep -nE '\.\.\.[A-Za-z_\[]' >/dev/null && say "$f: spread"
    echo "$code" | grep -nE 'Object\.(keys|assign|entries|values)\(' >/dev/null && say "$f: ES5+ Object helper"
done

# Every file the app loads is compiled into the .sis through the qrc.
for f in qml/*.qml qml/js/*.js qml/images/*.png qml/sounds/*.wav; do
    [ "$f" = qml/js/emoji.js ] && continue     # direct mode only (Phase 2), not loaded yet
    grep -q "<file>$f</file>" symbslack.qrc || say "$f is not in symbslack.qrc"
done

[ $fail -eq 0 ] && echo "check_qml: ok ($(ls qml/*.qml | wc -l | tr -d ' ') QML, $(ls qml/js/*.js | wc -l | tr -d ' ') JS files)"
exit $fail
