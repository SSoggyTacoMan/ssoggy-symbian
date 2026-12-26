#!/bin/sh
# Checks the phone's QML and JS for Qt Quick 1.1 on Symbian: imports, syntax the Qt 4.7 JavaScript
# engine can't parse, app.qrc, and this app's own rules (CLAUDE.md). Needs no Qt.
#   sh apps/press/phone/tools/check_qml.sh
cd "$(dirname "$0")/.." || exit 2
fail=0
say() { echo "check_qml: $*"; fail=1; }
qml=$(ls qml/*.qml qml/pages/*.qml qml/components/*.qml)
js=$(ls qml/js/*.js)

bad=$(grep -n '^import ' $qml | grep -vE 'import (QtQuick 1\.1|com\.nokia\.symbian 1\.1|com\.nokia\.extras 1\.1|QtMultimediaKit 1\.1|"(\.\./)?js/[a-z]+\.js" as [A-Za-z]+|"(\.\./)?components")$')
[ -n "$bad" ] && say "imports outside the Qt Quick 1.1 whitelist:" && echo "$bad"

for f in $qml $js; do
    code=$(sed -e 's|^[[:space:]]*//.*$||' -e 's|[[:space:]]//.*$||' "$f")
    found() { printf "%s\n" "$code" | grep -nE "$1" >/dev/null; }
    found '(^|[^A-Za-z_.])(let|const)[[:space:]]+[A-Za-z_]' && say "$f: let/const"
    found '=>' && say "$f: arrow function"
    found '`' && say "$f: template string"
    found '\.\.\.[A-Za-z_\[]' && say "$f: spread"
    found 'Object\.(keys|assign|entries|values)\(|Date\.now\(|\.trim\(|\.bind\(|Qt\.binding' && say "$f: a function Qt 4.7 doesn't have"
    # Lite mode: motion must be switched by it. The only animations allowed are gated Behaviors.
    printf "%s\n" "$code" | grep 'Behavior on' | grep -v 'enabled:.*liteMode' | grep . && say "$f: Behavior without liteMode"
    # The frame meter measures by animating, and only exists while it is switched on.
    [ "$f" != qml/components/FrameMeter.qml ] && printf "%s\n" "$code" | grep -E 'Animation( on [a-z.]+)? *\{|Transition *\{|BusyIndicator' | grep -v 'Behavior on' | grep . && say "$f: animation outside a gated Behavior"
    # 32-bit qreal on the phone can't hold a time in milliseconds.
    found 'property (real|int) [A-Za-z]*(At|Time|Until)\b' && say "$f: a time in a real or int property"
    [ "$f" != qml/js/api.js ] && found 'XMLHttpRequest' && say "$f: XMLHttpRequest belongs in js/api.js"
done
# A null kept in a `property variant` reads back as undefined on Qt 4: compare by truth, not with null.
grep -nE '[!=]==? *null\b' $qml && say "compare with truth, not null: Qt 4 gives undefined"
grep -nE '"PATCH"|"PUT"' $qml $js && say "Qt 4.7's XMLHttpRequest has no PATCH: use POST"

# Rows are repeated a hundred times: nothing in them that loads, moves or ticks.
grep -nE '\b(Loader|Timer|Behavior|clip: true|asynchronous)\b' qml/components/EntryRow.qml | grep -v '^[0-9]*://' && say "EntryRow.qml must stay flat"

# Every Image has a sourceSize, or the phone decodes the full picture.
for f in $qml; do
    images=$(grep -cE '(^|[[:space:]])Image \{' "$f")
    sizes=$(grep -c 'sourceSize.width' "$f")
    [ "$images" -gt "$sizes" ] && say "$f: $images Image, $sizes with sourceSize"
done

grep -q 'source: client.showMeter ? "components/FrameMeter.qml" : ""' qml/main.qml || say "main.qml: the frame meter may only exist while it is switched on"
grep -q 'Cache.flag("meter", false)' qml/components/Client.qml || say "Client.qml: the frame meter must be off by default"
grep -q 'Cache.flag("lite", true)' qml/components/Client.qml || say "Client.qml: Lite mode must be on by default"

for f in $qml $js qml/images/*.png icons/*.svg; do
    grep -q "<file>$f</file>" app.qrc || say "$f is not in app.qrc"
done
for f in $(grep -o '<file>[^<]*</file>' app.qrc | sed -e 's/<file>//; s|</file>||'); do
    [ -f "$f" ] || say "app.qrc lists $f, which does not exist"
done

[ $fail -eq 0 ] && echo "check_qml: ok ($(echo "$qml" | wc -l | tr -d ' ') QML, $(echo "$js" | wc -l | tr -d ' ') JS files)"
exit $fail
