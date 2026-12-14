"""Parity rule: every relay path the phone calls must be a route the relay registers,
so a renamed route cannot 404 on the phone. Phone QML builds some paths by
concatenation ("/chats/" + chat + "/mute"), so a phone literal also matches a route
when the route continues with a {placeholder} right after it, or ends with the
literal right after a {placeholder}."""

import re
from pathlib import Path

APP = Path(__file__).resolve().parents[2]
ROOT = Path(__file__).resolve().parents[4]
RELAY = APP / "relay" / "belle_relay"
QML = APP / "client" / "app" / "qml"
VERSION_H = APP / "client" / "app" / "src" / "version.h"
DEPLOY = ROOT / ".github" / "workflows" / "whatsapp-deploy-relay.yml"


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


def _tls_port() -> int:
    m = re.search(r"#define BELLE_TLS_PORT (\d+)", VERSION_H.read_text(encoding="utf-8"))
    assert m, "BELLE_TLS_PORT is gone from version.h"
    return int(m.group(1))


def test_builtin_server_is_a_bare_name_on_the_tls_port():
    """normalize() (relay.cpp) turns a bare name into https://<name>:BELLE_TLS_PORT, so the shipped
    default must stay a bare host: a scheme, port or path there would be joined twice."""
    src = VERSION_H.read_text(encoding="utf-8")
    names = dict(re.findall(r'#define (BELLE_(?:DEFAULT|OLD)_SERVER) "([^"]+)"', src))
    assert set(names) == {"BELLE_DEFAULT_SERVER", "BELLE_OLD_SERVER"}
    for define, name in names.items():
        assert name and not re.search(r"[:/]", name), f"{define} must be a bare host name, got {name!r}"
    assert _tls_port() == 9445
    # Installed copies saved the old name and the constructor moves them (Config::Config):
    # the same name in both would make that move a no-op.
    assert names["BELLE_DEFAULT_SERVER"] != names["BELLE_OLD_SERVER"]


def test_deploy_workflow_watches_the_builtin_server_on_the_phones_port():
    """The deploy goes green only when the server the phone itself joins answers, on the
    phone's port; a host or port left behind here would check a server no phone uses."""
    src = DEPLOY.read_text(encoding="utf-8")
    m = re.search(r"url:\s*(https://\S+)", src)
    assert m, "deploy-relay.yml has no health url"
    old = dict(re.findall(r'#define (BELLE_(?:DEFAULT|OLD)_SERVER) "([^"]+)"',
                          VERSION_H.read_text(encoding="utf-8")))["BELLE_OLD_SERVER"]
    assert f":{_tls_port()}/health" in m.group(1)
    assert old not in src, f"deploy-relay.yml still names the old server {old!r}"
