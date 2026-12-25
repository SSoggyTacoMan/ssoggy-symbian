"""Syntax check for the phone's QML without a Qt install.

Parses each .qml file's object structure (objects, properties, signals,
functions, bindings, handlers) and has Node compile every piece of
JavaScript it finds. Catches unbalanced braces, broken bindings and JS
syntax errors, which would otherwise only show up on the phone as the
"couldn't load" screen. It doesn't know Qt's types, so it can't catch a
misspelled property; the phone's own log does that.

    python3 phone/tools/qmlcheck.py phone/qml       (needs `node` on PATH)
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

# Every QtQuick 1.1 Item already has these. Declaring one again with
# `property` fails at load time ("Cannot override FINAL property"), and the
# whole page goes with it: S7 shipped `property bool right` this way.
ITEM_PROPERTIES = {
    "x", "y", "z", "width", "height", "opacity", "visible", "enabled", "clip", "focus", "activeFocus",
    "parent", "children", "data", "resources", "states", "transitions", "state", "anchors", "left", "right",
    "top", "bottom", "horizontalCenter", "verticalCenter", "baseline", "rotation", "scale", "smooth",
    "transform", "transformOrigin", "transformOriginPoint", "childrenRect", "implicitWidth",
    "implicitHeight", "objectName",
}
PROPERTY_DECL = re.compile(r"^\s*(?:default\s+|readonly\s+)?property\s+\w+\s+(\w+)", re.M)
IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*")
OPEN = "([{"
CLOSE = ")]}"


class QmlError(Exception):
    pass


@dataclass
class Snippet:
    file: str
    line: int
    kind: str  # expr | handler | function | block
    code: str


_REGEX_PRECEDERS = set("(,=:[!&|?{};+-*%<>~^")  # after these, '/' opens a regex, not division


def _regex_likely(out: list) -> bool:
    """True when a '/' at this point opens a regex literal (heuristic on the last significant char)."""
    tail = "".join(out).rstrip()
    if not tail:
        return True
    return tail[-1] in _REGEX_PRECEDERS or tail.split()[-1] in ("return", "typeof", "case", "in", "of", "new", "delete", "void", "do", "else", "yield")


def strip_comments(src: str) -> str:
    """Blank out comments (keeping newlines, so line numbers stay right). Regex literals are
    kept too: a '/' after an operator/keyword opens a regex, and one inside it (e.g. /"/g)
    must not be mistaken for a string or comment start."""
    out = []
    i, n = 0, len(src)
    while i < n:
        c = src[i]
        if c in "\"'":
            j = i + 1
            while j < n and src[j] != c:
                j += 2 if src[j] == "\\" else 1
            out.append(src[i : j + 1])
            i = j + 1
        elif c == "/" and i + 1 < n and src[i + 1] not in "/*" and _regex_likely(out):
            # regex literal: scan to the closing unescaped '/', honoring [..] classes
            j = i + 1
            in_class = False
            while j < n:
                ch = src[j]
                if ch == "\\":
                    j += 2
                    continue
                if ch == "[":
                    in_class = True
                elif ch == "]":
                    in_class = False
                elif ch == "/" and not in_class:
                    break
                elif ch == "\n":
                    break  # not a regex after all; bail out
                j += 1
            if j < n and src[j] == "/":
                out.append(src[i : j + 1])
                i = j + 1
            else:
                out.append(c)
                i += 1
        elif src.startswith("//", i):
            j = src.find("\n", i)
            j = n if j < 0 else j
            out.append(" " * (j - i))
            i = j
        elif src.startswith("/*", i):
            j = src.find("*/", i + 2)
            if j < 0:
                raise QmlError("unclosed /* comment")
            out.append(re.sub(r"[^\n]", " ", src[i : j + 2]))
            i = j + 2
        else:
            out.append(c)
            i += 1
    return "".join(out)


class Parser:
    def __init__(self, name: str, src: str) -> None:
        self.name = name
        self.s = strip_comments(src)
        self.i = 0
        self.snippets: list[Snippet] = []

    # --- helpers -----------------------------------------------------------
    def line(self, pos: int | None = None) -> int:
        return self.s.count("\n", 0, self.i if pos is None else pos) + 1

    def fail(self, msg: str) -> None:
        raise QmlError(f"{self.name}:{self.line()}: {msg}")

    def ws(self, newlines: bool = True) -> None:
        while self.i < len(self.s) and self.s[self.i] in (" \t\r\n;" if newlines else " \t\r"):
            self.i += 1

    def peek(self) -> str:
        return self.s[self.i] if self.i < len(self.s) else ""

    def ident(self) -> str:
        m = IDENT.match(self.s, self.i)
        if not m:
            self.fail(f"expected a name, found {self.s[self.i:self.i + 20]!r}")
        self.i = m.end()
        return m.group(0)

    def balanced(self) -> str:
        """Read from an opening bracket to its match (strings respected)."""
        start = self.i
        stack = []
        while self.i < len(self.s):
            c = self.s[self.i]
            if c in "\"'":
                self.skip_string(c)
                continue
            if c in OPEN:
                stack.append(CLOSE[OPEN.index(c)])
            elif c in CLOSE:
                if not stack or stack.pop() != c:
                    self.fail(f"unexpected {c!r}")
                if not stack:
                    self.i += 1
                    return self.s[start : self.i]
            self.i += 1
        self.fail("unclosed bracket")
        return ""

    def skip_string(self, q: str) -> None:
        j = self.i + 1
        while j < len(self.s) and self.s[j] != q:
            if self.s[j] == "\n":
                self.fail("string runs past the end of the line")
            j += 2 if self.s[j] == "\\" else 1
        self.i = j + 1

    def expression(self) -> str:
        """JS up to the end of the statement: a newline or ';' at depth 0,
        unless the line obviously continues."""
        start = self.i
        depth = 0
        while self.i < len(self.s):
            c = self.s[self.i]
            if c in "\"'":
                self.skip_string(c)
                continue
            if c in OPEN:
                depth += 1
            elif c in CLOSE:
                if depth == 0:
                    break  # the enclosing object's }
                depth -= 1
            elif depth == 0 and c == ";":
                break
            elif depth == 0 and c == "\n":
                before = self.s[start : self.i].rstrip()
                rest = self.s[self.i :].lstrip()
                if before and before[-1] in "?:+-*/%&|=<>!,." and not before.endswith(("++", "--")):
                    self.i += 1
                    continue
                if re.match(r"(\?|:|\.|\+|-|\*|/(?!/)|%|&&|\|\||===?|!==?|<|>)", rest):
                    self.i += 1
                    continue
                break
            self.i += 1
        return self.s[start : self.i].strip()

    # --- grammar -------------------------------------------------------------
    def document(self) -> None:
        self.ws()
        while self.s.startswith("import", self.i) or self.s.startswith(".pragma", self.i):
            j = self.s.find("\n", self.i)
            self.i = len(self.s) if j < 0 else j
            self.ws()
        self.ident()
        self.ws()
        if self.peek() != "{":
            self.fail("expected '{' after the root type")
        self.object_body()
        self.ws()
        if self.i < len(self.s):
            self.fail("text after the root object")

    def object_body(self) -> None:
        self.i += 1  # {
        while True:
            self.ws()
            c = self.peek()
            if c == "":
                self.fail("file ends inside an object")
            if c == "}":
                self.i += 1
                return
            self.member()

    def member(self) -> None:
        line = self.line()
        word = self.ident()
        if word in ("default", "readonly"):
            self.ws(False)
            word = self.ident()
            if word != "property":
                self.fail(f"expected 'property' after a modifier, got {word!r}")
        if word == "property" and self.s[self.i :].lstrip(" \t").startswith(":"):
            # Binding { property: "x" }: an ordinary property named "property"
            self.ws(False)
            self.i += 1
            self.value(word, line)
            return
        if word == "property":
            self.ws(False)
            self.ident()  # type
            self.ws(False)
            name = self.ident()
            self.ws(False)
            if self.peek() == ":":
                self.i += 1
                self.value(name, line)
            return
        if word == "signal":
            self.ws(False)
            self.ident()
            self.ws(False)
            if self.peek() == "(":
                self.balanced()
            return
        if word == "function":
            self.ws(False)
            name = self.ident()
            self.ws(False)
            params = self.balanced()
            self.ws()
            if self.peek() != "{":
                self.fail(f"function {name} has no body")
            body = self.balanced()
            self.snippets.append(Snippet(self.name, line, "function", f"function {name}{params} {body}"))
            return
        self.ws(False)
        if re.match(r"on\s+[A-Za-z_]", self.s[self.i :]) and word[:1].isupper():
            # value source / interceptor: `Behavior on x { ... }`
            self.i += 2
            self.ws(False)
            self.ident()
            self.ws(False)
        c = self.peek()
        if c == "{":
            # a child object, or grouped properties such as `font { bold: true }`
            self.object_body()
            return
        if c == ":":
            self.i += 1
            self.value(word, line)
            return
        self.fail(f"expected ':' or '{{' after {word!r}")

    def value(self, name: str, line: int) -> None:
        self.ws(False)
        m = IDENT.match(self.s, self.i)
        if m and m.group(0).split(".")[-1][:1].isupper():
            j = m.end()
            while j < len(self.s) and self.s[j] in " \t":
                j += 1
            if j < len(self.s) and self.s[j] == "{" and m.group(0) not in ("Math", "Qt", "JSON"):
                self.i = j
                self.object_body()
                return
        if self.peek() == "[" and re.match(r"\[\s*[A-Z][A-Za-z0-9_.]*\s*\{", self.s[self.i :]):
            # a list of objects: states: [ State {...}, State {...} ]
            self.i += 1
            while True:
                self.ws()
                if self.peek() == "]":
                    self.i += 1
                    return
                if self.peek() == ",":
                    self.i += 1
                    continue
                self.ident()
                self.ws()
                self.object_body()
        code = self.expression()
        if not code:
            self.fail(f"empty value for {name!r}")
        last = name.split(".")[-1]
        if re.match(r"on[A-Z]", last):
            kind = "handler"
        elif code.startswith("{"):
            kind = "block"
        else:
            kind = "expr"
        self.snippets.append(Snippet(self.name, line, kind, code))


NODE_CHECK = r"""
const vm = require('vm');
const items = JSON.parse(require('fs').readFileSync(0, 'utf8'));
let bad = 0;
for (const it of items) {
  let src;
  if (it.kind === 'function') src = it.code;
  else if (it.kind === 'handler') src = '(function(){\n' + it.code + '\n})';
  else if (it.kind === 'block') src = '(function()' + it.code + ')';
  else src = '(function(){ return (\n' + it.code + '\n); })';
  try { new vm.Script(src); }
  catch (e) { bad++; console.log(it.file + ':' + it.line + ': ' + e.message + '\n    ' + it.code.split('\n')[0].slice(0, 100)); }
}
process.exit(bad ? 1 : 0);
"""


# A text: binding (not a literal) to data that comes from the Spotify API: track, artist,
# album and playlist names. Qt Quick's default is AutoText, which auto-detects rich text —
# a name like "<a href=…>" would render styled and clickable. Those Texts must be PlainText.
REMOTE_TEXT = re.compile(
    r'text:\s*(?!")[^\n]*(hero\.|store\.|row\.entry|tile\.entry|model\.(label|value|name)'
    r'|entry\.(name|hint)|page\.name|page\.subtitle|topCard\.|rankRow\.|page\.track'
    r'|model\.(name|url|label)|modelData\.title|row\.(entry|subtitle)|section\.title|store\.[a-z]+|page\.(title|error))'
)


def plain_text_violations(rel: str, src: str) -> list[str]:
    bad = []
    for m in re.finditer(r"\b(?:ListItemText|Text|Label|Button)\s*\{", src):
        start = m.end()
        depth, i = 1, start
        while i < len(src) and depth:
            if src[i] == "{":
                depth += 1
            elif src[i] == "}":
                depth -= 1
            i += 1
        block = src[start:i]
        if "textFormat" in block or "StyledText" in block or "RichText" in block:
            continue
        if re.search(r"text:\s*[^\n]*\b(formatTime|formatSize|formatDuration)\(", block):
            continue  # numeric labels, not remote strings
        if REMOTE_TEXT.search(block):
            bad.append(f"{rel}:{src[: m.start()].count(chr(10)) + 1}")
    return bad


# Qt 4.7's JavaScriptCore (the phone) is ES3: no let/const, arrows, template strings,
# spread or the ES5 Object helpers. Node compiles them fine, so qmlcheck must reject them.
ES3_BAD = re.compile(
    r"(^|[^A-Za-z_.])(let|const)\s+[A-Za-z_]|=>|`|\.\.\.[A-Za-z_\[]|Object\.(keys|assign|entries|values)\("
)


# Qt 4's QML parser reads `on` as a keyword (`Behavior on x`), so an unquoted `on:` object key in
# a .qml file is a load error there; Qt 6 and node accept it.
ON_KEY = re.compile(r"[{,]\s*on\s*:")


def es3_violations(rel: str, src: str) -> list[str]:
    bad = []
    code = strip_comments(src)
    for m in ES3_BAD.finditer(code):
        bad.append(f"{rel}:{code[: m.start()].count(chr(10)) + 1}: ES5+/ES6 syntax Qt 4.7 cannot parse: {m.group(0)!r}")
    if rel.endswith(".qml"):
        for m in ON_KEY.finditer(code):
            bad.append(f"{rel}:{code[: m.start()].count(chr(10)) + 1}: unquoted 'on:' key: Qt 4.7 needs \"on\":")
    return bad


# A network Image without sourceSize decodes the full file — expensive on a 680 MHz phone.
REMOTE_IMG = re.compile(r'source:\s*[^\n"]*(relay|base|\/v1\/|https?://|avatar|cover|thumb)', re.I)
SIZED_IMG = re.compile(r'sourceSize|\?[a-z]*s=|&s=|&w=|mesh\(|header\(|coverUrl\(|Emoji\.|/emoji/')


def source_size_violations(rel: str, src: str) -> list[str]:
    bad = []
    for m in re.finditer(r"\bImage\s*\{", src):
        start = m.end()
        depth, i = 1, start
        while i < len(src) and depth:
            if src[i] == "{":
                depth += 1
            elif src[i] == "}":
                depth -= 1
            i += 1
        block = src[start:i]
        if "sourceSize" in block:
            continue
        if REMOTE_IMG.search(block) and not SIZED_IMG.search(block) and not re.search(r'source:\s*"', block):
            bad.append(f"{rel}:{src[: m.start()].count(chr(10)) + 1}")
    return bad


# The phone runs Qt Quick 1.1 / Symbian components only; anything else (QtQuick 2.x,
# a stray module) fails at load on device, not in the Qt 6 harness.
IMPORT_OK = re.compile(
    r'import (QtQuick 1\.1|com\.nokia\.symbian 1\.1|com\.nokia\.extras 1\.1'
    r'|QtMultimediaKit 1\.1|QtMobility\.(feedback|multimedia|systeminfo) 1\.[0-9]+'
    r'|"(?:\.\./)?(?:js|components|pages)(?:/[A-Za-z_]+)*/?(?:\.js" as [A-Za-z]+|")?)$'
)


def import_violations(rel: str, src: str) -> list[str]:
    bad = []
    for line in src.splitlines():
        t = line.strip()
        if t.startswith("import ") and not IMPORT_OK.match(t):
            bad.append(f"{rel}: {t}")
    return bad


# Millisecond timestamps in a `property real`: on Symbian/ARM qreal is a 32-bit float,
# which cannot hold ms-since-epoch (spacing ~2 minutes at 1.7e12) — comparisons go
# garbage on device. They must be `property variant` (JS doubles).
MS_RHS = re.compile(r"getTime\(\)|Date\.now\(\)|=\s*\bnow\s*\(")


def ms_real_violations(rel: str, src: str) -> list[str]:
    code = strip_comments(src)
    names = set(re.findall(r"property\s+real\s+([A-Za-z_]\w*)", code))
    bad = []
    for name in names:
        for m in re.finditer(rf"\b{re.escape(name)}\s*=[^;\n]*", code):
            if MS_RHS.search(m.group(0)):
                bad.append(f"{rel}:{code[: m.start()].count(chr(10)) + 1}: "
                           f"property real '{name}' holds ms — use property variant (qreal is float32 on ARM)")
                break
    return bad


def _block(src: str, start: int) -> str:
    """The text inside the braces that open at START (the char after the '{')."""
    depth, i = 1, start
    while i < len(src) and depth:
        if src[i] == "{":
            depth += 1
        elif src[i] == "}":
            depth -= 1
        i += 1
    return src[start:i]


# Lite mode (quality plan 4.4): while store.liteMode is on (the default until the owner's
# N8 frame numbers say otherwise), every Behavior in a file that has the store must be
# gated on it, and every endless animation must stop. The four store-less control
# components (IconButton, PillSegmented, PlayActions, Scrubber) are exempt: their only
# animations are <= 220 ms press feedback, the "short fades" lite mode keeps.
def lite_violations(rel: str, src: str) -> list[str]:
    bad = []
    has_store = "property Item store" in src or rel.endswith("main.qml")
    if has_store:
        for m in re.finditer(r"\bBehavior on [\w.]+ \{", src):
            block = _block(src, m.end())
            if "liteMode" not in block:
                bad.append(f"{rel}:{src[: m.start()].count(chr(10)) + 1}: Behavior not gated on store.liteMode")
    if not rel.endswith("components/FrameMeter.qml"):  # the meter must animate even in lite mode
        for m in re.finditer(r"\b(?:Sequential|Parallel)Animation(?: on [\w.]+)? \{", src):
            block = _block(src, m.end())
            if "Animation.Infinite" in block and "lite" not in block:
                bad.append(f"{rel}:{src[: m.start()].count(chr(10)) + 1}: endless animation not gated on lite mode")
    return bad


def main(argv: list[str]) -> int:
    root = Path(argv[1] if len(argv) > 1 else "phone/qml")
    files = sorted(root.rglob("*.qml"))
    snippets: list[Snippet] = []
    errors = 0
    for f in files:
        raw = f.read_text(encoding="utf-8")
        rel = str(f.relative_to(root.parent))
        for line in plain_text_violations(rel, raw):
            print(f"{line}: Text showing remote data without textFormat: Text.PlainText")
            errors += 1
        for line in es3_violations(rel, raw):
            print(line)
            errors += 1
        for line in source_size_violations(rel, raw):
            print(f"{line}: remote Image without sourceSize")
            errors += 1
        for line in import_violations(rel, raw):
            print(f"{line}  <- import outside the Qt Quick 1.1 whitelist")
            errors += 1
        for line in ms_real_violations(rel, raw):
            print(line)
            errors += 1
        for line in lite_violations(rel, raw):
            print(f"{line}  <- lite mode (store.liteMode) must gate this animation")
            errors += 1
        p = Parser(rel, raw)
        try:
            p.document()
        except QmlError as exc:
            print(exc)
            errors += 1
            continue
        snippets.extend(p.snippets)
        source = f.read_text(encoding="utf-8")
        for m in PROPERTY_DECL.finditer(source):
            if m.group(1) in ITEM_PROPERTIES:
                line = source.count("\n", 0, m.start()) + 1
                print(f"{f.relative_to(root.parent)}:{line}: property '{m.group(1)}' is already an Item property")
                errors += 1
    # The shipped default must be lite ON (dev builds may flip it, the .sis may not).
    store_qml = root / "components" / "Store.qml"
    store_src = store_qml.read_text(encoding="utf-8") if store_qml.exists() else ""
    if store_qml.exists() and 'settings.value("ui/liteMode", true)' not in store_src and 'parseFlag(settings.value("ui/lite", ""), true)' not in store_src:
        print(f"{store_qml.relative_to(root.parent)}: liteMode must default to true")
        errors += 1
    # Directories imported over HTTP (developer mode) need a complete qmldir.
    for qmldir in sorted(root.rglob("qmldir")):
        listed = {line.split()[-1] for line in qmldir.read_text().splitlines() if line.strip()}
        for f in sorted(qmldir.parent.glob("*.qml")):
            if f.name not in listed:
                print(f"{qmldir.relative_to(root.parent)}: {f.name} is missing")
                errors += 1
    # The .js files are plain JS, except Qt's ".pragma library" line.
    for f in sorted(root.rglob("*.js")):
        raw = f.read_text(encoding="utf-8")
        rel = str(f.relative_to(root.parent))
        for line in es3_violations(rel, raw):
            print(line)
            errors += 1
        code = re.sub(r"^\.pragma library", "", raw, flags=re.M)
        snippets.append(Snippet(rel, 1, "function", code))
    result = subprocess.run(
        ["node", "-e", NODE_CHECK],
        input=json.dumps([s.__dict__ for s in snippets]),
        text=True,
        capture_output=True,
    )
    sys.stdout.write(result.stdout + result.stderr)
    errors += result.returncode != 0
    print(f"qmlcheck: {len(files)} QML files, {len(snippets)} scripts, "
          + ("OK" if not errors else "FAILED"))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
