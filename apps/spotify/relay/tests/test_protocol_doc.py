"""Parity rule: every route the relay registers must be named in docs/PROTOCOL.md,
so a new route cannot ship undocumented. Placeholders are normalized on both sides
({id} in code, {id} or <id> in the doc; [..] optional params and ?query are prose;
a trailing * in the doc is a prefix match)."""

import re
from pathlib import Path

APP = Path(__file__).resolve().parents[2]
RELAY = APP / "relay" / "symspot_relay"
DOC = (APP / "docs" / "PROTOCOL.md").read_text(encoding="utf-8")


def _code_routes() -> set[str]:
    routes = set()
    for f in sorted(RELAY.rglob("*.py")):
        if "__pycache__" in str(f) or f.name.startswith("test_"):
            continue
        src = f.read_text(encoding="utf-8")
        routes.update(re.findall(r'@app\.(?:get|post)\("([^"]+)"', src))
        routes.update(re.findall(r'add_(?:get|post|put|delete)\("([^"]+)"', src))
    return routes


def _norm(path: str) -> str:
    path = re.sub(r"\[.*?\]", "", path)   # optional-parameter brackets: /gifs[?q=text]
    path = path.split("?", 1)[0]           # query strings are documented in prose
    return re.sub(r"\{[^}]*\}|<[^>]*>", "<p>", path)


def _doc_paths() -> list[str]:
    # backticked tokens may be a bare path (`/events`) or "METHOD /path?query"
    out = []
    for line in DOC.splitlines():  # per line: one stray backtick in prose must not swallow a table
        for token in re.findall(r"`([^`\n]+)`", line):
            m = re.search(r"(/[^\s`]*)", token)
            if m:
                out.append(_norm(m.group(1)))
    return out


def test_every_relay_route_is_documented():
    docs = _doc_paths()
    prefixes = [d[:-1] for d in docs if d.endswith("*")]
    missing = []
    for r in sorted(_code_routes()):
        n = _norm(r)
        if n in docs or any(n.startswith(p) for p in prefixes):
            continue
        missing.append(r)
    assert not missing, "routes missing from docs/PROTOCOL.md: " + ", ".join(missing)
