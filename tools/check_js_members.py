"""Every `Alias.member` in a phone app's QML/JS must be declared by the .js file behind the alias.

A misspelt or missing name is not a load error: it throws when that line runs on the phone (or, for
a colour, leaves it white). usage: python3 tools/check_js_members.py [qml dir...] (default: all apps)
"""
import re
import sys
from pathlib import Path


def declared(js: Path, seen=()) -> set:
    text = js.read_text()
    names = set(re.findall(r"^(?:var|function)\s+([A-Za-z_$][\w$]*)", text, re.M))
    for line in re.findall(r"^var\s+([^;\n]*(?:;|$))", text, re.M):
        names |= set(re.findall(r"(?:^|,)\s*([A-Za-z_$][\w$]*)\s*(?==|,|;|$)", line))
    for inc in re.findall(r"""Qt\.include\(["']([^"']+)["']\)""", text):
        p = (js.parent / inc).resolve()
        if p.exists() and p not in seen:
            names |= declared(p, (*seen, js))
    return names


REPO = Path(__file__).resolve().parent.parent
APPS = ["ao3/phone/qml", "discord/phone/qml", "slack/phone/qml", "spotify/phone/qml",
        "store/phone/qml", "whatsapp/client/app/qml",
        "press/phone/qml", "magister/phone/qml"]
bad = 0
for root in [Path(a) for a in sys.argv[1:]] or [REPO / "apps" / a for a in APPS]:
    for f in sorted([*root.rglob("*.qml"), *root.rglob("*.js")]):
        text = f.read_text()
        aliases = re.findall(r"""^\s*(?:\.import|import)\s+["']([^"']+\.js)["']\s+as\s+(\w+)""", text, re.M)
        code = re.sub(r"(?m)//.*$", "", re.sub(r"(?s)/\*.*?\*/", "", text))
        code = re.sub(r'"(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])*\'', '""', code)
        for path, alias in aliases:
            js = (f.parent / path).resolve()
            if not js.exists():
                continue
            have = declared(js)
            for n, line in enumerate(code.split("\n"), 1):
                for member in re.findall(r"(?<![\w$.])" + alias + r"\.([A-Za-z_$][\w$]*)", line):
                    if member not in have:
                        print(f"{f}:{n}: {alias}.{member} is not declared in {js.name}")
                        bad += 1
print(f"js members: {bad} undeclared" if bad else "js members: ok")
sys.exit(1 if bad else 0)
