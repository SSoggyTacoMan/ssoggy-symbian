"""Parity rule: every relay path the phone calls must be a route the relay registers,
so a renamed route cannot 404 on the phone. Phone QML builds some paths by
concatenation ("/chats/" + chat + "/mute"), so a phone literal also matches a route
when the route continues with a {placeholder} right after it, or ends with the
literal right after a {placeholder}."""

import re
from pathlib import Path

APP = Path(__file__).resolve().parents[2]
RELAY = APP / "relay" / "belle_relay"
QML = APP / "client" / "app" / "qml"


def _code_routes() -> set[str]:
    routes = set()
    for f in sorted(RELAY.rglob("*.py")):
        if "__pycache__" in str(f):
            continue
        src = f.read_text(encoding="utf-8")
        routes.update(re.findall(r'@app\.(?:get|post|put|delete)\("([^"]+)"', src))
    return routes


def _phone_paths() -> set[str]:
    out = set()
    for f in sorted(QML.rglob("*")):
        if f.suffix not in (".qml", ".js"):
            continue
        src = f.read_text(encoding="utf-8")
        out.update(m.group(1) for m in re.finditer(r'"(/[a-z_][a-z0-9_/-]*)"', src))
    return out


def _matches(lit: str, route: str) -> bool:
    if lit == route:
        return True
    if route.startswith(lit) and route[len(lit):].startswith("{"):
        return True   # "/chats/" + chat  vs  "/chats/{chat}"
    if route.endswith(lit) and route[: len(route) - len(lit)].rstrip("/").endswith("}"):
        return True   # "/mute"  vs  "/chats/{chat}/mute"
    return False


def test_every_phone_route_exists_in_the_relay():
    routes = _code_routes()
    missing = [p for p in sorted(_phone_paths()) if not any(_matches(p, r) for r in routes)]
    assert not missing, "phone calls routes the relay does not register: " + ", ".join(missing)
