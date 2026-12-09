"""Characterization: a scripted session's answers on every phone-facing route, compared with a recorded copy.

Written before app.py was split into modules (quality plan 4.6), so the move can be shown to change no JSON.
Values that differ per run (clock, generated ids and keys) are replaced with placeholders first.
After an intended change of a route's answer: UPDATE_GOLDEN=1 python -m pytest tests/test_routes_golden.py
and review the diff of tests/golden/routes.json like code.
"""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path

from .conftest import wa_msg
from .test_media_send import jpeg, recording

GOLDEN = Path(__file__).parent / "golden" / "routes.json"
ALICE = "31600000001@c.us"
GROUP = "1203630@g.us"


RANDOM_KEYS = {"code", "token", "key"}  # generated per run: only their shape is kept


def normal(v, now: int):
    if isinstance(v, dict):
        return {k: (f"<{k}>" if k in RANDOM_KEYS and isinstance(x, str) else normal(x, now)) for k, x in sorted(v.items())}
    if isinstance(v, list):
        return [normal(x, now) for x in v]
    if isinstance(v, bool) or v is None:
        return v
    if isinstance(v, (int, float)) and abs(v - now) < 86400:
        return "<now>"
    if isinstance(v, str):
        v = re.sub(r"OUT\d+", "OUT#", v)
        v = re.sub(r"bc_[A-Za-z0-9_-]+", "<key>", v)
        v = re.sub(r"\d+\.\d+\.\d+(-[a-z0-9.]+)?", "<version>", v) if v.count(".") == 2 and len(v) < 20 else v
    return v


async def script(env, tmp_path) -> dict:
    now = int(time.time())
    a = env.user("ann")
    await a.link()
    out: dict = {}

    async def grab(name, r):
        ctype = r.headers.get("content-type", "")
        # binary and HTML answers: only their type (sizes can change with a library update)
        body = r.json() if "json" in ctype else {"type": ctype.split(";")[0]}
        out[name] = {"status": r.status_code, "body": body}

    await a.hook("message.received", wa_msg("IN1", ALICE, "hello ann", now - 50))
    await a.hook("message.received", wa_msg("IN2", ALICE, "see https://example.com/x", now - 40))
    await a.hook("message.received", wa_msg("G1", GROUP, "group hi", now - 30, author="31655555555@c.us",
                                             contact={"pushName": "Jonas"}))
    await a.hook("message.received", wa_msg("IMG1", ALICE, "", now - 20, type_="image", media={"mimetype": "image/jpeg"}))
    await grab("health", await env.http.get("/health"))
    await grab("me", await a.get("/me"))
    await grab("chats", await a.get("/chats"))
    await grab("send", await a.post("/messages", json={"chat": ALICE, "text": "hi back", "client_id": "c1",
                                                         "reply_to": "IN1"}))
    await grab("photo", await a.post("/messages/photo", params={"chat": ALICE, "client_id": "p1", "caption": "pic"},
                                     content=jpeg((300, 200))))
    await a.hook("message.ack", {"messageId": env.fake.sent[0]["id"], "chatId": ALICE, "ack": 3, "status": "read"})
    await a.hook("message.reaction", {"messageId": "IN1", "chatId": ALICE, "senderId": ALICE, "reaction": "👍"})
    await a.hook("message.edited", {"messageId": "IN2", "chatId": ALICE, "body": "see this instead"})
    await grab("react", await a.post("/messages/IN1/react", json={"emoji": "❤"}))
    await grab("messages", await a.get("/messages", params={"chat": ALICE}))
    await grab("messages-group", await a.get("/messages", params={"chat": GROUP}))
    await grab("search", await a.get("/search", params={"q": "hello"}))
    await grab("read", await a.post(f"/chats/{ALICE}/read"))
    await grab("unread", await a.post(f"/chats/{ALICE}/unread"))
    await grab("mute", await a.post(f"/chats/{GROUP}/mute", json={"muted": False}))
    await grab("events", await a.get("/events", params={"since": 0}))
    mine = env.fake.sent[0]["id"]
    await grab("edit", await a.post(f"/messages/{mine}/edit", json={"text": "hi back!"}))
    await grab("forward", await a.post("/messages/IN1/forward", json={"to": GROUP, "client_id": "f1"}))
    await grab("voice", await a.post("/messages/voice", params={"chat": ALICE, "client_id": "v1"}, content=await recording(tmp_path, "m4a")))
    await grab("unsend", await a.delete(f"/messages/{mine}", params={"everyone": 1}))
    env.fake.media["IMG1"] = (jpeg((640, 480)), "image/jpeg")
    await grab("media", await a.get("/media/IMG1", params={"w": 200}))
    await grab("media-missing", await a.get("/media/NOPE"))
    await grab("emoji", await a.get("/emoji/1f984.png", params={"s": 32}))
    await grab("emoji-bad", await a.get("/emoji/zz.png"))
    await grab("qr-none", await a.get("/link/qr.png"))
    await grab("invite-wrong", await env.http.post("/invite", json={"code": "000000000"}))
    await grab("signup-closed", await env.http.post("/signup"))
    await grab("dl", await env.http.get("/dl"))
    await grab("dl-sis", await env.http.get("/dl/app.sis"))
    await grab("pair", await env.http.post("/pair", headers={"X-Real-IP": "198.51.100.7"}))
    await grab("pair-poll-bad", await env.http.post("/pair/poll", json={"token": "x"}))
    await grab("delete-local", await a.delete("/messages/G1"))
    await grab("not-mine", await a.get("/messages", params={"chat": "31699999999@c.us"}))
    await grab("no-key", await env.http.get("/me"))
    return normal(out, now)


async def test_routes_answer_as_recorded(env, monkeypatch, tmp_path):
    from belle_relay import emoji, limits
    monkeypatch.setattr(emoji, "font", lambda: None)  # recorded without an emoji font; CI has one installed
    monkeypatch.setattr(limits, "MIN_GAP", 0.0)  # the script sends back to back; spacing has its own tests
    monkeypatch.setattr(limits, "BUCKET_SIZE", 50.0)
    got = await script(env, tmp_path)
    if os.environ.get("UPDATE_GOLDEN"):
        GOLDEN.write_text(json.dumps(got, indent=1, ensure_ascii=False, sort_keys=True) + "\n")
    want = json.loads(GOLDEN.read_text())
    for name in want:
        assert got.get(name) == want[name], name
    assert set(got) == set(want)
