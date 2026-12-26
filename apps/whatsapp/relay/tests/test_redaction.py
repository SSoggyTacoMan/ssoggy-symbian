"""Secrets and phone numbers stay out of logs, recordings and the repository."""

import asyncio
import json
import logging
import re
import subprocess
import sys
from pathlib import Path

import httpx
import pytest

from belle_relay import redact
from belle_relay.app import create_app
from belle_relay.openwa import OpenWA, OpenWAError
from belle_relay.record import route_of

from .conftest import Env, wa_msg

ALICE = "31600000001@c.us"
APP = Path(__file__).resolve().parents[2]  # apps/whatsapp
TOOL = APP / "tools" / "record_openwa.py"
REAL_LOOKING = re.compile(r"\+?\d{7,15}")


def test_mask_shortens_numbers_and_drops_secrets():
    line = ("send to 31612345678@c.us failed, key bc_AbCdEfGhIjKlMnOpQrStUvWx, secret=deadbeef "
            "hook " + "ab" * 32 + " qr data:image/png;base64,iVBORw0KGgoAAAANSUhEUg== X-Api-Key: hunter2")
    out = redact.mask(line)
    assert "31612345678" not in out and "+" not in out.split("send to ")[1][:3]
    assert "31…78" in out
    assert "bc_AbCd" not in out and "deadbeef" not in out and "ab" * 32 not in out
    assert "iVBORw0" not in out and "hunter2" not in out


def test_mask_keeps_ordinary_text():
    assert redact.mask("GET /chats/{chat}/read -> 404 not found (3 s)") == "GET /chats/{chat}/read -> 404 not found (3 s)"


def test_relay_log_lines_are_masked(caplog):
    log = logging.getLogger("belle.relay")
    with caplog.at_level(logging.INFO, logger="belle.relay"):
        log.warning("history failed: OpenWA 500: chat %s gone, key %s", "31698765432@c.us", "bc_" + "x" * 30)
    text = caplog.text
    assert "31698765432" not in text and "x" * 30 not in text
    assert "history failed" in text


def test_gateway_log_lines_are_masked(caplog):
    wa = OpenWA("http://openwa/api", "gateway-key", transport=httpx.MockTransport(
        lambda _: httpx.Response(500, text="no chat 31698765432@c.us, key bc_" + "x" * 30)))

    async def refused():
        with pytest.raises(OpenWAError):
            await wa._req("GET", "/sessions/s")
        await wa.close()

    with caplog.at_level(logging.INFO, logger="belle.openwa"):
        asyncio.run(refused())
    assert "gateway answered 500" in caplog.text
    assert "31698765432" not in caplog.text and "x" * 30 not in caplog.text


def test_redactor_is_stable_and_keeps_the_shape():
    r = redact.Redactor()
    payload = {
        "event": "message.received", "sessionId": "sess-1",
        "data": {"id": "true_31612345678@c.us_3EB0AA", "from": "31612345678@c.us", "chatId": "31612345678@c.us",
                 "body": "see you at 8", "type": "chat", "timestamp": 1765280000,
                 "contact": {"pushName": "Anna de Vries"}, "media": {"mimetype": "image/jpeg", "data": "QUJD" * 100},
                 "author": "31687654321@c.us"},
        "secret": "s3cr3t", "qrCode": "data:image/png;base64,AAAA",
    }
    out = r.walk(payload)
    dumped = json.dumps(out)
    assert "31612345678" not in dumped and "31687654321" not in dumped
    assert "Anna" not in dumped and "see you at 8" not in dumped and "s3cr3t" not in dumped and "QUJD" not in dumped
    d = out["data"]
    # the same number gets the same stand-in everywhere, so the payload still hangs together
    assert d["from"] == d["chatId"] and d["from"].endswith("@c.us") and d["author"] != d["from"]
    assert d["id"].startswith("true_") and d["id"].split("_")[1] == d["from"]
    assert d["type"] == "chat" and d["timestamp"] == 1765280000 and d["media"]["mimetype"] == "image/jpeg"
    assert d["body"] == "[text 12]" and d["contact"]["pushName"] == "Name 1"
    assert out["secret"] == "[redacted]" and out["qrCode"] == "[redacted]"


def test_redactor_keeps_vcards_and_links_parseable():
    r = redact.Redactor()
    assert r.walk({"body": "BEGIN:VCARD\nFN:Real Person\nTEL:+31612345678\nEND:VCARD"})["body"].startswith("BEGIN:VCARD")
    assert "Real Person" not in json.dumps(r.walk({"body": "BEGIN:VCARD\nFN:Real Person\nEND:VCARD"}))
    assert r.walk({"body": "https://maps.example/?q=52.1,4.3"})["body"] == "https://example.com/redacted"


def test_redactor_catches_what_hides_under_unknown_keys():
    """Fields the redactor has no rule for: links with tokens, credentials, places, free text."""
    r = redact.Redactor()
    out = r.walk({
        "profilePicUrl": "https://pps.whatsapp.net/v/t61/123_456.jpg?oh=SIGNEDTOKEN&oe=6789",
        "debug": "Authorization: Bearer abcdefghijkl and token=zyxwvu987654",
        "location": {"degreesLatitude": 52.37, "degreesLongitude": "4.89", "lat": 1.5},
        "notify": "Alice Realname",
        "status": "Hey there! I am using WhatsApp",
        "comment": "a private note",
        "someNewField": "words somebody typed",
        "messageId": "3EB0ABCDEF",
        "where": "52.370216,4.895168",
        "loc": "Dam Square 1",
        "trailer": "https://wa.me/x and then private words",
    })
    flat = json.dumps(out)
    for leak in ("SIGNEDTOKEN", "pps.whatsapp", "abcdefghijkl", "zyxwvu987654", "52.37", "4.89", "Alice",
                 "Hey there", "private note", "somebody", "Dam Square", "private words"):
        assert leak not in flat, leak
    assert out["location"] == {"degreesLatitude": 0.0, "degreesLongitude": "0.0", "lat": 0.0}
    assert out["profilePicUrl"] == "https://example.com/redacted"
    assert out["messageId"] == "3EB0ABCDEF"  # ids stay: fixtures need them to hang together


def test_tool_check_flags_links_credentials_places_and_free_text(tmp_path):
    rec = tmp_path / "rec"
    rec.mkdir()
    rows = [
        {"kind": "hook", "event": "x", "body": {"url": "https://mmg.whatsapp.net/d/f/abc?token=1"}},
        {"kind": "hook", "event": "x", "body": {"note": "api_key=supersecretvalue"}},
        {"kind": "hook", "event": "x", "body": {"latitude": 52.1}},
        {"kind": "hook", "event": "x", "body": {"body": "not a placeholder"}},
        {"kind": "hook", "event": "x", "body": {"id": "52.370216,4.895168"}},
    ]
    for n, row in enumerate(rows):
        (rec / f"openwa-{n}.jsonl").write_text(json.dumps(row) + "\n")
    out = subprocess.run([sys.executable, str(TOOL), "check", str(rec)], capture_output=True, text=True)
    assert out.returncode == 1
    for what in ("web address", "credential", "location", "free text", "coordinates"):
        assert what in out.stdout, (what, out.stdout)
    assert "supersecretvalue" not in out.stdout and "mmg.whatsapp" not in out.stdout


def test_route_of_hides_ids():
    assert route_of("/sessions/abc-123/messages/31612345678@c.us/3EB0AA/media") == "/sessions/{sid}/messages/{chat}/{msg}/media"
    assert route_of("/sessions/abc/contacts/31612345678@c.us/profile-picture") == "/sessions/{sid}/contacts/{chat}/profile-picture"


@pytest.fixture
async def recording_env(tmp_path):
    env = Env(tmp_path)
    await env.http.aclose()
    import dataclasses
    settings = dataclasses.replace(env.settings, record_dir=tmp_path / "record")
    env.settings = settings
    env.app = create_app(settings, wa=env.wa, db=env.db)
    import httpx
    env.http = httpx.AsyncClient(transport=httpx.ASGITransport(app=env.app), base_url="http://relay")
    yield env
    await env.http.aclose()
    await env.wa.close()


async def test_recording_holds_no_numbers_names_text_or_secrets(recording_env, tmp_path):
    env = recording_env
    ann = env.user("ann")
    await ann.link()
    env.fake.history[(ann.sid, ALICE)] = [wa_msg("h1", ALICE, "private words", 1_700_000_001,
                                                 contact={"pushName": "Alice Realname"})]
    await ann.get("/messages", params={"chat": ALICE})
    await ann.hook("message.received", wa_msg("m1", ALICE, "another secret line", 1_700_000_002,
                                               contact={"pushName": "Alice Realname"}))
    r = await ann.post("/messages", json={"chat": ALICE, "text": "my reply", "client_id": "c1"})
    assert r.status_code == 202

    files = list((tmp_path / "record").glob("*.jsonl"))
    assert files
    raw = "".join(f.read_text() for f in files)
    entries = [json.loads(line) for line in raw.splitlines()]
    assert {e["kind"] for e in entries} == {"rest", "hook"}
    assert any(e["kind"] == "hook" and e["event"] == "message.received" for e in entries)
    for leak in ("31600000001", "Alice Realname", "private words", "another secret line", ann.key,
                 env.db.user(ann.id)["hook_secret"]):
        assert leak not in raw, leak
    # the tool's own leak check agrees
    out = subprocess.run([sys.executable, str(TOOL), "check", str(tmp_path / "record")], capture_output=True, text=True)
    assert out.returncode == 0, out.stdout + out.stderr


def test_tool_check_flags_a_leak_without_printing_it(tmp_path):
    (tmp_path / "openwa-x.jsonl").write_text(json.dumps({"kind": "hook", "body": {"data": {"from": "31699999999@c.us"}}}) + "\n")
    out = subprocess.run([sys.executable, str(TOOL), "check", str(tmp_path)], capture_output=True, text=True)
    assert out.returncode == 1
    assert "phone-like number" in out.stdout and "31699999999" not in out.stdout


def test_tool_fixtures_one_per_kind(tmp_path):
    r = redact.Redactor()
    lines = [
        {"kind": "hook", "event": "message.received", "body": r.walk({"data": {"type": "chat", "from": "31611111111@c.us"}})},
        {"kind": "hook", "event": "message.received", "body": r.walk({"data": {"type": "chat", "from": "31622222222@c.us"}})},
        {"kind": "hook", "event": "message.received", "body": r.walk({"data": {"type": "location"}})},
        {"kind": "rest", "method": "GET", "route": "/sessions/{sid}/chats", "status": 200, "body": []},
    ]
    (tmp_path / "rec").mkdir()
    (tmp_path / "rec" / "openwa-x.jsonl").write_text("".join(json.dumps(x) + "\n" for x in lines))
    out = subprocess.run([sys.executable, str(TOOL), "fixtures", str(tmp_path / "rec"), str(tmp_path / "fx"),
                          "--version", "0.35.0"], capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    names = sorted(p.name for p in (tmp_path / "fx" / "0.35.0").iterdir())
    assert names == ["hook-message.received-chat.json", "hook-message.received-location.json",
                     "rest-get-sessions-sid-chats-200.json"]


def _tracked_files():
    try:
        out = subprocess.run(["git", "ls-files", "-z"], cwd=APP, capture_output=True, check=True)
    except (OSError, subprocess.CalledProcessError):
        pytest.skip("not a git checkout")
    return [APP / p for p in out.stdout.decode().split("\0") if p]


def test_no_keys_or_secrets_committed():
    """Relay keys, private keys and filled-in master keys never belong in the repository."""
    bad = []
    patterns = [re.compile(r"\bbc_[A-Za-z0-9_-]{32}\b"), re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
                re.compile(r"^(API_MASTER_KEY|OPENWA_KEY)=(?!change-me)\S{16,}", re.M)]
    for f in _tracked_files():
        if f.suffix in (".png", ".jpg", ".svg", ".sis", ".ttf") or not f.is_file():
            continue
        text = f.read_text(errors="ignore")
        for rx in patterns:
            if rx.search(text):
                bad.append(f"{f.relative_to(APP)}: {rx.pattern[:30]}")
    assert not bad, bad
