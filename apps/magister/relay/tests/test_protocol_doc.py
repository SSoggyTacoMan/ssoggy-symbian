"""docs/PROTOCOL.md: every route is in it, and its JSON examples have the fields the demo really sends."""

import json
import re
from pathlib import Path

from symmagister_relay.errors import RelayError
from symmagister_relay.web import RELAY

from .test_api import settle

APP = Path(__file__).resolve().parents[2]
DOC = (APP / "docs" / "PROTOCOL.md").read_text(encoding="utf-8")
SOURCES = "\n".join(f.read_text(encoding="utf-8") for f in (APP / "relay" / "symmagister_relay").glob("*.py"))


def _norm(path: str) -> str:
    return re.sub(r"\{(?:[^{}]|\{[^{}]*\})*\}", "{}", path.split("?", 1)[0])      # {id} and {id:\d{1,18}}


def test_every_route_is_documented_and_exists():
    routes = {(m.upper(), _norm(p)) for m, p in re.findall(r'r\.add_(get|post)\(r?"([^"]+)"', SOURCES)}
    rows = {(m, _norm(p)) for m, p in re.findall(r"^\| (GET|POST) \| `([^`]+)`", DOC, re.M)}
    assert len(routes) == 36
    assert routes == rows


def test_every_error_code_is_documented():
    codes = set(re.findall(r'RelayError\(\s*\d{3}, "(\w+)"', SOURCES)) | set(re.findall(r'login_error\([^)]*?"(\w+)"\)', SOURCES, re.S))
    assert {"needs_login", "rate_limited", "bad_state", "code_used", "too_big"} <= codes
    assert not {c for c in codes if f"`{c}`" not in DOC and f" {c}`" not in DOC}
    assert issubclass(RelayError, Exception)


def _example(heading: str, kind: str = "") -> dict:
    return json.loads(re.search(rf"### `/api/v1/{re.escape(heading)}`{re.escape(kind)}\n.*?```json\n(.*?)```", DOC, re.S).group(1))


def _shape(value):
    """Field names and kinds; a list is as its first row, null matches anything."""
    if isinstance(value, dict):
        return {k: _shape(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_shape(value[0])] if value else []
    return {bool: "bool", int: "number", float: "number", str: "text", type(None): None}[type(value)]


def _same(doc, real, where=""):
    if isinstance(doc, dict) and isinstance(real, dict):
        assert set(doc) == set(real), where
        for key in doc:
            _same(doc[key], real[key], f"{where}.{key}")
    elif isinstance(doc, list) and isinstance(real, list):
        if doc and real:
            _same(doc[0], real[0], where + "[]")
    elif doc is not None and real is not None:
        assert doc == real, where


async def test_examples_match_the_demo(demo):
    await demo.get("/grades")
    await settle(demo)
    for heading, path in (("session", "/session"), ("schedule", "/schedule"), ("grades", "/grades"),
                          ("messages", "/messages"), ("messages/{id}", "/messages/9012"), ("contacts", "/contacts?q=kui"),
                          ("assignments", "/assignments"), ("studiewijzers", "/studiewijzers"),
                          ("studiewijzers/{id}", "/studiewijzers/8201"),
                          ("studiewijzers/{id}/sections/{section}", "/studiewijzers/8201/sections/82011"),
                          ("activities", "/activities"), ("activities/{id}", "/activities/8401"), ("absences", "/absences")):
        _same(_shape(_example(heading)), _shape(await demo.get(path)), heading)
    assert await demo.post("/messages", _example("messages", " (POST)")) == {"sent": True}
    demo.client.app[RELAY].events.publish("message.new", id="1", subject="x", **{"from": "y"})
    _same(_shape(_example("events")), _shape(await demo.get("/events?since=1")), "events")
