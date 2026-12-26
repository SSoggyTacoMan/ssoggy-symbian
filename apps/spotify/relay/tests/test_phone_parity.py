"""Parity rule: every relay path the phone calls must be a route the relay registers,
so a renamed route cannot 404 on the phone. Phone QML/JS builds some paths by
concatenation ("/v1/album/" + id), so a trailing "/" in a phone literal matches the
relay's "/v1/album/{id}" placeholder route."""

import re
from pathlib import Path

APP = Path(__file__).resolve().parents[2]
RELAY = APP / "relay" / "symspot_relay"
PHONE = APP / "phone"


def _code_routes() -> set[str]:
    routes = set()
    for f in sorted(RELAY.rglob("*.py")):
        if "__pycache__" in str(f) or f.name.startswith("test_"):
            continue
        src = f.read_text(encoding="utf-8")
        routes.update(re.findall(r'add_(?:get|post|put|delete)\(\s*"([^"]+)"', src))
    return routes


def _phone_paths() -> set[str]:
    out = set()
    for f in sorted(PHONE.rglob("*")):
        if f.suffix not in (".qml", ".js") or "3rdparty" in f.parts or f.name.startswith("test_"):
            continue
        src = f.read_text(encoding="utf-8")
        out.update(m.group(1) for m in re.finditer(r'"(/v1/[a-z0-9_{}/]*)"', src))
    return out


def test_every_phone_route_exists_in_the_relay():
    routes = _code_routes()
    # "/v1/album/{id}" also answers the phone's concatenated "/v1/album/" prefix
    prefixes = {re.sub(r"/\{[^}]*\}$", "/", r) for r in routes}
    missing = []
    for p in sorted(_phone_paths()):
        if p in routes or p in prefixes:
            continue
        missing.append(p)
    assert not missing, "phone calls routes the relay does not register: " + ", ".join(missing)
