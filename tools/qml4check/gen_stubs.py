#!/usr/bin/env python3
"""Generate QtQuick 1.1 stand-ins for the phone-only QML modules an app imports.

The phone has Qt Quick Components for Symbian (com.nokia.symbian, com.nokia.extras),
QtMobility and the app's own C++ types. None of them exist on a desktop Qt 4.8, so
check.cpp would stop at "module is not installed". This writes one QML file per type the
app uses, declaring every property and signal handler the app's QML assigns on it, so the
real Qt 4 QML compiler can check the app's own files: syntax, unknown local types, bad
property assignments to built-in types, ES3-only JavaScript.

usage: gen_stubs.py QML_DIR... --out IMPORT_DIR
"""
import argparse
import os
import re
from collections import defaultdict

BUILTIN = set("""
Item Rectangle Text TextInput TextEdit Image BorderImage AnimatedImage MouseArea Flickable ListView
GridView PathView Path PathLine PathQuad PathCubic PathAttribute PathPercent Repeater Row Column Grid
Flow Timer Component Loader QtObject ListModel ListElement XmlListModel XmlRole VisualItemModel
VisualDataModel Connections Binding State StateGroup StateChangeScript PropertyChanges
ParentChange AnchorChanges Transition PropertyAnimation NumberAnimation ColorAnimation
RotationAnimation SequentialAnimation ParallelAnimation PauseAnimation PropertyAction ScriptAction
SmoothedAnimation SpringAnimation Behavior ParentAnimation AnchorAnimation Rotation Scale
Translate FocusScope Gradient GradientStop SystemPalette FontLoader Keys KeyNavigation
LayoutItem WorkerScript DoubleValidator IntValidator RegExpValidator Particles ParticleMotionLinear
ParticleMotionGravity ParticleMotionWander Package ShaderEffectItem ShaderEffectSource
PinchArea Pinch MouseEvent Qt
""".split())

ITEM_PROPS = set("""
x y z width height opacity visible enabled clip focus anchors parent children data resources states
transitions state rotation scale smooth transform transformOrigin implicitWidth implicitHeight
activeFocus baselineOffset childrenRect objectName id
""".split())

JS_RESERVED = set("""
break case catch class const continue debugger default delete do else enum export extends false finally for
function if import in instanceof new null return super switch this throw true try typeof var void while with
abstract boolean byte char double final float goto implements int interface long native package private
protected public short static synchronized throws transient volatile on
""".split())

TEXT_PROPS = set("""
text font color style styleColor horizontalAlignment verticalAlignment wrapMode elide textFormat maximumLineCount
lineCount truncated lineHeight lineHeightMode paintedWidth paintedHeight smooth
""".split())

MODULE_OF = {}
for t in "InfoBanner RatingIndicator Tumbler TumblerColumn DatePickerDialog TimePickerDialog CountBubble PageIndicator".split():
    MODULE_OF[t] = "com.nokia.extras"
for t in "ThemeEffect HapticsEffect FileEffect".split():
    MODULE_OF[t] = "QtMobility.feedback"
for t in "DeviceInfo NetworkInfo GeneralInfo BatteryInfo DisplayInfo StorageInfo ScreenSaver DeviceProfile".split():
    MODULE_OF[t] = "QtMobility.systeminfo"
for t in "Audio Video SoundEffect Camera".split():
    MODULE_OF[t] = "QtMultimediaKit"

TYPE_OPEN = re.compile(r"(?<![\w.])([A-Z]\w*)\s*\{")
IMPORT = re.compile(r"^\s*import\s+([A-Za-z][\w.]*)\s+([\d.]+)", re.M)


def strip_comments_and_strings(text):
    out, i, n = [], 0, len(text)
    while i < n:
        c = text[i]
        if text.startswith("//", i):
            j = text.find("\n", i)
            i = n if j < 0 else j
        elif text.startswith("/*", i):
            j = text.find("*/", i + 2)
            i = n if j < 0 else j + 2
        elif c in "\"'":
            j = i + 1
            while j < n and text[j] != c and text[j] != "\n":  # a quote in a regex literal ends at the line
                j += 2 if text[j] == "\\" else 1
            out.append('""')
            i = j + 1
        else:
            out.append(c)
            i += 1
    return "".join(out)


text_based = set()   # stub types the app sets font.* on: they stand in on Text
rect_based = set()   # ...border.*: Rectangle


def scan(path, local_types, uses, imports_of, local_uses):
    raw = open(path, encoding="utf-8").read()
    for m in IMPORT.finditer(raw):
        imports_of[m.group(1)] = m.group(2)
    text = strip_comments_and_strings(raw)
    # Walk the object tree: a stack of (type, depth_of_brace).
    stack = []
    depth = 0
    tokens = re.finditer(r"([A-Z]\w*)\s*\{|(?<![\w.])([a-z]\w*(?:\.\w+)*)\s*\{|\{|\}|(?:(?<=[{;])|(?m:^))\s*(?:property\s+\S+\s+)?([a-z]\w*)((?:\.\w+)*)\s*:(?!:)\s*(\[\s*)?([A-Z]\w*\s*\{)?", text)
    for m in tokens:
        tok = m.group(0)
        if m.group(1):
            t = m.group(1)
            depth += 1
            stack.append((t, depth))
            if t not in BUILTIN and t not in local_types:
                uses[t]  # touch
        elif tok.strip() == "{":
            depth += 1
            stack.append((None, depth))
        elif tok.strip() == "}":
            if stack:
                stack.pop()
            depth -= 1
        elif m.group(2):  # a grouped property (anchors { ... }) or a JS keyword block: not the type's
            depth += 1
            stack.append(("#group", depth))
        elif m.group(3):
            name = m.group(3)
            dotted = m.group(4) or None
            if name in JS_RESERVED:
                continue
            if tok.lstrip().startswith("property"):
                continue
            # the innermost real QML object
            owner = next((t for t, d in reversed(stack) if t), None)
            if owner in local_types and dotted is None:
                local_uses[owner].setdefault(name, "value")
            if owner and owner != "#group" and owner not in BUILTIN and owner not in local_types:
                if dotted and name == "font":
                    text_based.add(owner)
                    continue
                if dotted and name == "border":
                    rect_based.add(owner)
                    continue
                kind = "list" if m.group(5) else ("object" if m.group(6) else "value")
                prev = uses[owner].get(name)
                if prev and prev != kind:
                    kind = "value" if "value" in (prev, kind) else kind
                uses[owner][name] = kind
            if m.group(6):
                t = m.group(6).split("{")[0].strip()
                depth += 1
                stack.append((t, depth))
                if t not in BUILTIN and t not in local_types:
                    uses[t]


SAFE_NAME = re.compile(r"^[A-Za-z]\w*$")


def within(root, path):
    """PATH resolved, refused unless it lies inside ROOT (the checkout the tool runs from)."""
    real = os.path.realpath(path)
    if os.path.commonpath([root, real]) != root:
        raise SystemExit("refusing a path outside %s: %s" % (root, path))
    return real


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("dirs", nargs="+")
    ap.add_argument("--out", required=True)
    ap.add_argument("--app-module", default="", help="module name of the app's C++ types")
    ap.add_argument("--app-types", default="", help="comma separated C++ type names")
    a = ap.parse_args()
    root = os.path.realpath(os.getcwd())
    a.dirs = [within(root, d) for d in a.dirs]
    a.out = within(root, a.out)

    local_types = set()
    files = []
    for d in a.dirs:
        for root, _, fs in os.walk(d):
            for f in fs:
                if f.endswith(".qml"):
                    local_types.add(f[:-4])
                    files.append(os.path.join(root, f))
    uses = defaultdict(dict)
    imports_of = {}
    root_of = {}
    for f in files:
        m = TYPE_OPEN.search(strip_comments_and_strings(open(f, encoding="utf-8").read()))
        if m:
            root_of[os.path.basename(f)[:-4]] = m.group(1)
    local_uses = defaultdict(dict)
    for f in files:
        scan(f, local_types, uses, imports_of, local_uses)
    # Properties set on an instance of a local type (ChatDelegate { onPressAndHold: ... }) land on
    # the stub its file's root comes from (ListItem), unless the file declares them itself.
    for t, props in local_uses.items():
        base, seen = root_of.get(t), set()
        while base in local_types and base not in seen:
            seen.add(base)
            base = root_of.get(base)
        if base and base not in BUILTIN:
            for name, kind in props.items():
                uses[base].setdefault(name, kind)
    app_types = [t for t in a.app_types.split(",") if t]
    for t in app_types:
        MODULE_OF[t] = a.app_module
        uses[t]

    modules = defaultdict(list)
    for t in sorted(uses):
        if t in BUILTIN or t in local_types:
            continue
        modules[MODULE_OF.get(t, "com.nokia.symbian")].append(t)
    # Every phone module the app imports must exist, even with no type used from it.
    for mod in imports_of:
        if mod != "QtQuick":
            modules.setdefault(mod, [])

    for mod, types in modules.items():
        # Module and type names come from the app's QML: only plain identifiers become paths.
        parts = mod.split(".")
        types[:] = [t for t in types if SAFE_NAME.match(t)]
        if not all(SAFE_NAME.match(part) for part in parts):
            continue
        d = os.path.join(a.out, *parts)
        os.makedirs(d, exist_ok=True)  # NOSONAR: a.out is confined to the checkout by within(), parts are plain identifiers
        ver = imports_of.get(mod, "1.1")
        with open(os.path.join(d, "qmldir"), "w") as q:  # NOSONAR: same directory as above
            for t in types:
                q.write("%s %s %s.qml\n" % (t, ver, t))
        for t in types:
            base = "Text" if t in text_based else "Rectangle" if t in rect_based else "Item"
            lines = ["import QtQuick 1.1", "", base + " {"]
            for name, kind in sorted(uses[t].items()):
                if name in ITEM_PROPS or (t in text_based and name in TEXT_PROPS) or (t in rect_based and name in ("color", "radius", "gradient", "border")):
                    continue
                if name.startswith("on") and len(name) > 2 and name[2].isupper():
                    sig = name[2].lower() + name[3:]
                    if sig.endswith("Changed"):
                        base = sig[: -len("Changed")]
                        if base in ITEM_PROPS or base in uses[t]:
                            continue
                        lines.append("    property variant %s" % base)
                    else:
                        lines.append("    signal %s" % sig)
                    continue
                typ = {"object": "QtObject", "list": "list<QtObject>"}.get(kind, "variant")
                lines.append("    property %s %s" % (typ, name))
            lines.append("}")
            # A property and a signal must not share a name (onFooChanged vs foo).
            seen, uniq = set(), []
            for ln in lines:
                key = ln.split()[-1] if ln.startswith("    ") else ln
                if ln.startswith("    ") and key in seen:
                    continue
                seen.add(key)
                uniq.append(ln)
            with open(os.path.join(d, t + ".qml"), "w") as f:  # NOSONAR: t is a plain identifier (SAFE_NAME), d is inside the checkout
                f.write("\n".join(uniq) + "\n")
    print("stubs:", {m: len(t) for m, t in modules.items()})


if __name__ == "__main__":
    main()
