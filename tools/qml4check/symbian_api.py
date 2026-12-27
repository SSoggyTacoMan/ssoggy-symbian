#!/usr/bin/env python3
"""Write symbian_api.json: what Belle's com.nokia.symbian and com.nokia.extras components really have.

Read from the component sources in the Symbian SDK (names only; the SDK is never committed):
  Belle_SDK_for_QtSDK_v1.2.1_SymbianSR1Qt474.7z (apps/spotify/phone/toolchain/manifest.json),
  folders SymbianSR1Qt474/epoc32/data/z/resource/qt/imports/com/nokia/{symbian,extras}.1.1
usage: symbian_api.py SYMBIAN_FOLDER EXTRAS_FOLDER
"""
import json
import re
import sys
from pathlib import Path

from gen_stubs import strip_comments_and_strings

DECL = re.compile(r"(?:default\s+|readonly\s+)?property\s+(?:alias|[\w<>]+)\s+(\w+)|signal\s+(\w+(?:\s*\([^)]*\))?)|function\s+(\w+)")


def component(text):
    """The root type of a component file and the names its root object declares."""
    text = strip_comments_and_strings(text)
    base = re.search(r"(?m)^([A-Z][\w.]*)\s*\{", text)
    found = {"properties": set(), "signals": set(), "functions": set()}
    depth, pos = 0, base.start()
    for m in re.finditer(r"[{}]|" + DECL.pattern, text[pos:]):
        if m.group(0) == "{":
            depth += 1
        elif m.group(0) == "}":
            depth -= 1
        elif depth == 1:
            for group, key in enumerate(("properties", "signals", "functions"), 1):
                if m.group(group):
                    found[key].add(m.group(group))
    return {"base": base.group(1), **{k: sorted(v) for k, v in found.items()}}


def main():
    api = {}
    for folder in map(Path, sys.argv[1:]):
        module = "com.nokia." + folder.name.split(".")[0]
        # Only what qmldir lists can be used by an app; the rest are bases of those.
        listed = {line.split()[0] for line in (folder / "qmldir").read_text().splitlines() if line.endswith(".qml")}
        for f in sorted(folder.glob("*.qml")):
            api[f.stem] = dict(component(f.read_text(encoding="utf-8", errors="replace")),
                               module=module if f.stem in listed else None)
    out = Path(__file__).with_name("symbian_api.json")
    out.write_text("{\n" + ",\n".join(f' "{n}": {json.dumps(a)}' for n, a in sorted(api.items())) + "\n}\n")
    print(f"{out.name}: {len(api)} components")


if __name__ == "__main__":
    main()
