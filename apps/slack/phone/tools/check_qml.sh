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
    printf "%s\n" "$code" | grep -nE '(^|[^A-Za-z_.])(let|const)[[:space:]]+[A-Za-z_]' >/dev/null && say "$f: let/const"
    printf "%s\n" "$code" | grep -nE '=>' >/dev/null && say "$f: arrow function"
    printf "%s\n" "$code" | grep -n '`' >/dev/null && say "$f: template string"
    printf "%s\n" "$code" | grep -nE '\.\.\.[A-Za-z_\[]' >/dev/null && say "$f: spread"
    printf "%s\n" "$code" | grep -nE 'Object\.(keys|assign|entries|values)\(' >/dev/null && say "$f: ES5+ Object helper"
done

# Lite mode (You tab > "Reduce animation"): every Behavior must be gated with enabled:
# ...lite..., and every endless animation must live in a file that also references lite,
# so the switch can turn all motion off at once.
for f in qml/*.qml; do
    bad=$(grep -n 'Behavior on' "$f" | grep -v 'enabled:')
    [ -n "$bad" ] && say "lite mode: ungated Behavior:" && echo "$bad"
    if grep -q 'Animation.Infinite' "$f" && ! grep -q 'lite' "$f"; then
        say "$f: endless animation not gated on lite"
    fi
done


# ms timestamps in a `property real` are mangled on Symbian/ARM (qreal = 32-bit float,
# ~2 min spacing at ms-epoch): they must be `property variant` (JS doubles).
for f in qml/*.qml; do
    code=$(sed -e 's|//.*$||' "$f")
    for name in $(printf "%s\n" "$code" | grep -oE 'property real [A-Za-z_][A-Za-z0-9_]*' | awk '{print $3}'); do
        if printf "%s\n" "$code" | grep -qE "\b${name}[[:space:]]*=[^;]*(getTime\(\)|Date\.now\(\)|=[[:space:]]*now\()"; then
            say "$f: property real $name holds ms - use property variant (qreal is float32 on ARM)"
        fi
    done
done

# The shipped default must be lite ON (the .sis ships it; harnesses may not test it).
grep -q 'setting("liteMode", "1")' qml/Client.qml || say "Client.qml: liteMode must default to on"

# Every file the app loads is compiled into the .sis through the qrc — and no qrc entry
# may point at a file that does not exist.
for f in qml/*.qml qml/js/*.js qml/images/*.png qml/sounds/*.wav; do
    grep -q "<file>$f</file>" symbslack.qrc || say "$f is not in symbslack.qrc"
done
grep -o '<file>[^<]*</file>' symbslack.qrc | sed 's/<file>//;s|</file>||' | while read -r f; do
    [ -f "$f" ] || say "symbslack.qrc lists $f, which does not exist"
done

[ $fail -eq 0 ] && echo "check_qml: ok ($(ls qml/*.qml | wc -l | tr -d ' ') QML, $(ls qml/js/*.js | wc -l | tr -d ' ') JS files)"
exit $fail
