#!/bin/sh
# Structural check of the phone's QML and JS for Qt Quick 1.1 on Symbian (same rules as
# apps/slack/phone/tools/check_qml.sh): only whitelisted imports, no ES5+/ES6 syntax the
# Qt 4.7 JavaScript engine can't parse, and every QML/JS/image file listed in app.qrc.
# Run from the repository root:   sh apps/ao3/phone/tools/check_qml.sh
cd "$(dirname "$0")/.." || exit 2
fail=0
say() { echo "check_qml: $*"; fail=1; }

# Imports: Qt Quick 1.1, Symbian components, local js.
bad=$(grep -n '^import ' qml/*.qml | grep -vE 'import (QtQuick 1\.1|com\.nokia\.symbian 1\.1|com\.nokia\.extras 1\.1|"js/[A-Za-z_]+\.js" as [A-Za-z]+|"[A-Za-z]+")$')
[ -n "$bad" ] && say "imports outside the Qt Quick 1.1 whitelist:" && echo "$bad"

# ES6 syntax (comments stripped first, so "let go" in prose doesn't count).
for f in qml/*.qml qml/js/*.js; do
    code=$(sed -e 's|//.*$||' "$f")
    printf "%s\n" "$code" | grep -nE '(^|[^A-Za-z_.])(let|const)[[:space:]]+[A-Za-z_]' >/dev/null && say "$f: let/const"
    printf "%s\n" "$code" | grep -nE '=>' >/dev/null && say "$f: arrow function"
    printf "%s\n" "$code" | grep -n '`' >/dev/null && say "$f: template string"
    printf "%s\n" "$code" | grep -nE '\.\.\.[A-Za-z_\[]' >/dev/null && say "$f: spread"
    printf "%s\n" "$code" | grep -nE 'Object\.(keys|assign|entries|values)\(' >/dev/null && say "$f: ES5+ Object helper"
done

# Every file the app loads is compiled into the .sis through the qrc.
for f in qml/*.qml qml/js/*.js icons/*.svg; do
    grep -q "<file>$f</file>" app.qrc || say "$f is not in app.qrc"
done
# And nothing in the qrc is missing on disk.
grep -o '<file>[^<]*</file>' app.qrc | sed -e 's/<file>//; s|</file>||' | while read -r f; do
    [ -f "$f" ] || say "app.qrc lists $f but it does not exist"
done

[ $fail -eq 0 ] && echo "check_qml: ok ($(ls qml/*.qml | wc -l | tr -d ' ') QML, $(ls qml/js/*.js | wc -l | tr -d ' ') JS files)"
exit $fail
