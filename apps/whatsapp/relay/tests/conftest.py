from __future__ import annotations

import asyncio
import hmac
import itertools
import json
from hashlib import sha256

import httpx
import pytest

from belle_relay.app import create_app
from belle_relay.config import Settings
from belle_relay.db import DB
from belle_relay.openwa import OpenWA

from . import fake_openwa

_delivery = itertools.count(1)


def relay_client(app) -> httpx.AsyncClient:
    """Test client for the relay, behind the cloud nginx's TLS front by default
    (enrollment routes refuse to hand out a key without X-Forwarded-Proto: https)."""
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://relay",
                             headers={"X-Forwarded-Proto": "https"})


class Env:
    def __init__(self, tmp_path):
        self.fake = fake_openwa.FakeState()
        self.picture_hits: list[str] = []

        def cdn(request: httpx.Request) -> httpx.Response:  # stands in for WhatsApp's image servers
            self.picture_hits.append(str(request.url))
            return httpx.Response(200, content=self.fake.picture_bytes, headers={"content-type": "image/jpeg"})

        self.fake.picture_bytes = b""
        self.wa = OpenWA("http://openwa/api", fake_openwa.KEY, transport=httpx.ASGITransport(app=fake_openwa.build(self.fake)),
                         picture_transport=httpx.MockTransport(cdn))
        self.settings = Settings(
            openwa_url="http://openwa/api", openwa_key=fake_openwa.KEY, hook_base="http://relay:8080",
            data_dir=tmp_path, tls=False, poll_timeout=1.5, trust_proxy=True,  # as behind the cloud nginx
            signup="invite",  # most tests predate open sign-up; those for it switch with reopen()
        )
        self.db = DB(tmp_path / "relay.db")
        self.app = create_app(self.settings, wa=self.wa, db=self.db)
        self.http = relay_client(self.app)

    def user(self, name: str) -> "User":
        return User(self, name, self.db.issue(name))


class User:
    def __init__(self, env: Env, name: str, key: str):
        self.env, self.name, self.key = env, name, key
        self.id = env.db.user_by_name(name)["id"]

    @property
    def h(self) -> dict:
        return {"X-Api-Key": self.key}

    @property
    def sid(self) -> str:
        return self.env.db.user(self.id)["session_id"]

    async def get(self, path, **kw):
        return await self.env.http.get(path, headers=self.h, **kw)

    async def post(self, path, **kw):
        return await self.env.http.post(path, headers=self.h, **kw)

    async def delete(self, path, **kw):
        return await self.env.http.delete(path, headers=self.h, **kw)

    async def hook(self, event: str, data: dict, *, secret: str | None = None, session: str | None = None, delivery=None):
        body = json.dumps({
            "event": event, "timestamp": "2026-12-04T10:00:00.000Z",
            "sessionId": session or self.sid, "idempotencyKey": f"k{next(_delivery)}",
            "deliveryId": delivery or f"dlv_{next(_delivery)}", "data": data,
        }).encode()
        secret = secret or self.env.db.user(self.id)["hook_secret"]
        sig = "sha256=" + hmac.new(secret.encode(), body, sha256).hexdigest()
        return await self.env.http.post(
            f"/hook/{self.id}", content=body,
            headers={"Content-Type": "application/json", "X-OpenWA-Signature": sig, "X-OpenWA-Event": event},
        )

    async def link(self, chats: list[dict] | None = None) -> None:
        """Runs the real link flow against the fake gateway and ends in state ready."""
        r = await self.post("/link/start")
        assert r.status_code == 200, r.text
        await asyncio.sleep(0.05)  # background engine start
        self.env.fake.sessions[self.sid]["status"] = "ready"
        assert (await self.hook("session.status", {"sessionId": self.sid, "status": "ready"})).status_code == 200
        self.env.fake.chats[self.sid] = chats if chats is not None else default_chats(self.name)
        r = await self.get("/chats")
        assert r.status_code == 200, r.text


def fake_clock(monkeypatch, now) -> None:
    """The relay's time.time() returns now() in app.py and in every route module (they each import time)."""
    import time as _time
    from types import SimpleNamespace

    from belle_relay import app, hooks
    from belle_relay.routes import chats, events, link, media, messages, public

    fake = SimpleNamespace(time=now, monotonic=_time.monotonic)
    for module in (app, hooks, chats, events, link, media, messages, public):
        monkeypatch.setattr(module, "time", fake)


def default_chats(tag: str) -> list[dict]:
    return [
        {"id": "31600000001@c.us", "name": f"Alice of {tag}", "isGroup": False, "kind": "individual", "unreadCount": 2,
         "timestamp": 1_700_000_100, "lastMessage": "hi there", "lastMessageType": "text",
         "archived": False, "pinned": False, "muted": False},
        {"id": "1203630@g.us", "name": f"Group of {tag}", "isGroup": True, "kind": "group", "unreadCount": 0,
         "timestamp": 1_700_000_050, "lastMessage": "", "lastMessageType": "image",
         "archived": False, "pinned": False, "muted": True},
        {"id": "status@broadcast", "name": "Status", "isGroup": False, "kind": "status", "unreadCount": 9,
         "timestamp": 1_700_000_200, "archived": False, "pinned": False, "muted": False},
        {"id": "31600000009@c.us", "name": "Archived", "isGroup": False, "kind": "individual", "unreadCount": 0,
         "timestamp": 1_700_000_300, "archived": True, "pinned": False, "muted": False},
    ]


def wa_msg(mid: str, chat: str, body: str, ts: int, from_me=False, type_="text", **extra) -> dict:
    return {
        "id": mid, "from": "me@c.us" if from_me else chat, "to": chat if from_me else "me@c.us", "chatId": chat,
        "body": body, "type": type_, "timestamp": ts, "fromMe": from_me, "isGroup": chat.endswith("@g.us"),
        "kind": "group" if chat.endswith("@g.us") else "individual", **extra,
    }


@pytest.fixture
async def env(tmp_path):
    e = Env(tmp_path)
    yield e
    await e.http.aclose()
    await e.wa.close()
