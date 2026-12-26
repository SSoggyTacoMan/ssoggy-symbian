#!/usr/bin/env python3
"""Generate QtQuick 1.1 stand-ins for the phone-only QML modules an app imports.

The phone has Qt Quick Components for Symbian (com.nokia.symbian, com.nokia.extras),
QtMobility and the app's own C++ types. None of them exist on a desktop Qt 4.8, so
check.cpp would stop at "module is not installed". This writes one QML file per type the
app uses, so the real Qt 4 QML compiler can check the app's own files: syntax, unknown
local types, bad property assignments, ES3-only JavaScript.

A com.nokia.symbian or com.nokia.extras stand-in declares what Belle's component has
(symbian_api.json), so assigning a property it lacks fails here as it would on the phone. The others declare
whatever the app assigns on them.

usage: gen_stubs.py APP   (writes dist/qml4check/stubs-APP; APP is one of APPS below)
"""
import argparse
import json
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

# Only names known here (or in the other modules below, or given as the app's C++ types) get a
# stub: any other unknown name, a typo such as QuickTIle or a component another app defines, is
# left for the QML compiler to report as "is not a type".
with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "symbian_api.json"), encoding="utf-8") as _f:
    SYMBIAN_API = json.load(_f)
MODULE_OF = {name: c["module"] for name, c in SYMBIAN_API.items() if c.get("module")}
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


REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
STUB_ROOT = os.path.join(REPO, "dist", "qml4check")

# Per app: its QML folder, where its stubs go, and its C++ module and types. Fixed here, so
# no path comes from the command line.
APPS = {
    "discord": ("apps/discord/phone/qml", "stubs-discord", "Symbiscord", "DirectSocket,PairServer,VoiceRecorder"),
    "slack": ("apps/slack/phone/qml", "stubs-slack", "", ""),
    "spotify": ("apps/spotify/phone/qml", "stubs-spotify", "", ""),
    "whatsapp": ("apps/whatsapp/client/app/qml", "stubs-whatsapp", "", ""),
    "store": ("apps/store/phone/qml", "stubs-store", "", ""),
    "ao3": ("apps/ao3/phone/qml", "stubs-ao3", "", ""),
    "press": ("apps/press/phone/qml", "stubs-press", "", ""),
    "magister": ("apps/magister/phone/qml", "stubs-magister", "", ""),
}


def qml_files(dirs):
    """Every .qml file under DIRS, and the local type names they define."""
    local_types, files = set(), []
    for d in dirs:
        for root, _, fs in os.walk(d):
            for f in fs:
                if f.endswith(".qml"):
                    local_types.add(f[:-4])
                    files.append(os.path.join(root, f))
    return local_types, files


def root_types(files):
    """File's type name -> the type at the root of that file."""
    root_of = {}
    for f in files:
        with open(f, encoding="utf-8") as src:
            m = TYPE_OPEN.search(strip_comments_and_strings(src.read()))
        if m:
            root_of[os.path.basename(f)[:-4]] = m.group(1)
    return root_of


def platform_base(t, root_of, local_types):
    """The non-local type a local type T is built on (ChatDelegate -> ListItem), or None."""
    base, seen = root_of.get(t), set()
    while base in local_types and base not in seen:
        seen.add(base)
        base = root_of.get(base)
    return base if base and base not in BUILTIN else None


def group_by_module(uses, local_types, imports_of):
    """Module name -> the platform types to stub in it."""
    modules = defaultdict(list)
    for t in sorted(uses):
        if t in BUILTIN or t in local_types:
            continue
        if t not in MODULE_OF:
            print("not stubbed (unknown type):", t)
            continue
        modules[MODULE_OF[t]].append(t)
    # Every phone module the app imports must exist, even with no type used from it.
    for mod in imports_of:
        if mod != "QtQuick":
            modules.setdefault(mod, [])
    return modules


def is_builtin_member(t, name):
    if name in ITEM_PROPS:
        return True
    if t in text_based and name in TEXT_PROPS:
        return True
    return t in rect_based and name in ("color", "radius", "gradient", "border")


def member_line(t, name, kind, props):
    """The stub's declaration for one member the app assigns, or None."""
    if is_builtin_member(t, name):
        return None
    if name.startswith("on") and len(name) > 2 and name[2].isupper():
        sig = name[2].lower() + name[3:]
        if not sig.endswith("Changed"):
            return "    signal %s" % sig
        prop = sig[: -len("Changed")]
        if prop in ITEM_PROPS or prop in props:
            return None
        return "    property variant %s" % prop
    typ = {"object": "QtObject", "list": "list<QtObject>"}.get(kind, "variant")
    return "    property %s %s" % (typ, name)


def symbian_source(t):
    """A stand-in with exactly the members Belle's component has, on the same built-in base."""
    base, props, signals, functions = t, set(), set(), set()
    while base in SYMBIAN_API:
        c = SYMBIAN_API[base]
        props.update(c["properties"])
        signals.update(c["signals"])
        functions.update(c["functions"])
        base = c["base"]
    base = {"FocusScopeItem": "FocusScope", "Magnifier": "Item"}.get(base, base)
    if "font" in props:
        base = "Text"   # so that font.pixelSize: and friends work
    builtin = ITEM_PROPS | (TEXT_PROPS if base == "Text" else set())
    lines = ["import QtQuick 1.1", "", base + " {"]
    lines += ["    property variant %s" % p for p in sorted(props - builtin) if not p.startswith("_")]
    lines += ["    signal %s" % s for s in sorted(signals)
              if not s.startswith("_") and not (s.endswith("Changed") and s[:-7] in props | builtin)]
    lines += ["    function %s() {}" % f for f in sorted(functions - props) if not f.startswith("_")]
    lines.append("}")
    return "\n".join(lines) + "\n"


def stub_source(t, props):
    if t in text_based:
        base = "Text"
    elif t in rect_based:
        base = "Rectangle"
    else:
        base = "Item"
    lines = ["import QtQuick 1.1", "", base + " {"]
    seen = set()
    for name, kind in sorted(props.items()):
        line = member_line(t, name, kind, props)
        # A property and a signal must not share a name (onFooChanged vs foo).
        if line is None or line.split()[-1] in seen:
            continue
        seen.add(line.split()[-1])
        lines.append(line)
    lines.append("}")
    return "\n".join(lines) + "\n"


def write_module(out, mod, types, version, uses):
    # Module and type names come from the app's QML: only plain identifiers become paths.
    parts = mod.split(".")
    types[:] = [t for t in types if SAFE_NAME.match(t)]
    if not all(SAFE_NAME.match(part) for part in parts):
        return
    d = os.path.join(out, *parts)
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, "qmldir"), "w") as q:
        for t in types:
            q.write("%s %s %s.qml\n" % (t, version, t))
    for t in types:
        with open(os.path.join(d, t + ".qml"), "w") as f:
            f.write(symbian_source(t) if t in SYMBIAN_API else stub_source(t, uses[t]))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("app", choices=sorted(APPS))
    a = ap.parse_args()
    qml_dir, stub_dir, app_module, app_types = APPS[a.app]
    out = os.path.join(STUB_ROOT, stub_dir)

    local_types, files = qml_files([os.path.join(REPO, qml_dir)])
    root_of = root_types(files)
    uses = defaultdict(dict)
    imports_of = {}
    local_uses = defaultdict(dict)
    for f in files:
        scan(f, local_types, uses, imports_of, local_uses)
    # Properties set on an instance of a local type (ChatDelegate { onPressAndHold: ... }) land on
    # the stub its file's root comes from (ListItem), unless the file declares them itself.
    for t, props in local_uses.items():
        base = platform_base(t, root_of, local_types)
        if base:
            for name, kind in props.items():
                uses[base].setdefault(name, kind)
    for t in (t for t in app_types.split(",") if t):
        MODULE_OF[t] = app_module
        uses[t]

    modules = group_by_module(uses, local_types, imports_of)
    for mod, types in modules.items():
        write_module(out, mod, types, imports_of.get(mod, "1.1"), uses)
    print("stubs:", {m: len(t) for m, t in modules.items()})

if __name__ == "__main__":
    main()
