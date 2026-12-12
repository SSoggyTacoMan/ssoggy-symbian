"""In-memory stand-in for the OpenWA v0.35.0 routes the relay uses. Shapes follow OpenWA's openapi.json."""

from __future__ import annotations

import base64
import itertools
import time

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import Response

KEY = "test-master-key-0123456789abcdef0123456789"
_ids = itertools.count(1)


class FakeState:
    def __init__(self) -> None:
        self.sessions: dict[str, dict] = {}
        self.chats: dict[str, list[dict]] = {}
        self.history: dict[tuple[str, str], list[dict]] = {}
        self.media: dict[str, tuple[bytes, str]] = {}
        self.sent: list[dict] = []
        self.read: list[tuple[str, str]] = []
        self.calls: list[str] = []
        self.qr_png = b"\x89PNG\r\n\x1a\nfake-qr"
        self.fail_send = False
        self.live_history = True   # False: behave like the Baileys engine (no on-demand history, 501)
        self.pictures: dict[str, str] = {}   # chat id -> picture URL
        self.groups: dict[str, dict] = {}    # group id -> GroupInfo (OpenWA SDK shape)
        self.group_reads = 0
        self.presence_subs: list[tuple[str, str]] = []
        self.chat_states: list[tuple[str, str, str]] = []
        self.unread: list[tuple[str, str]] = []
        self.actions: list[dict] = []   # react / edit / delete calls
        self.before_send_reply = None   # async fn(message_id), run before send-text answers
        self.before_session_reply = None  # async fn(session_id), run after reading a session, before answering
        self.before_logout_reply = None   # async fn(session_id), run before logout answers


def build(state: FakeState) -> FastAPI:
    app = FastAPI()

    def auth(key: str) -> None:
        if key != KEY:
            raise HTTPException(401, "bad key")

    def sess(sid: str) -> dict:
        if sid not in state.sessions:
            raise HTTPException(404, "no session")
        return state.sessions[sid]

    @app.get("/api/health")
    async def health():
        return {"status": "ok", "version": "0.0.0-fake", "engine": "baileys"}

    @app.post("/api/sessions")
    async def create(request: Request, x_api_key: str = Header("")):
        auth(x_api_key)
        body = await request.json()
        sid = f"sess-{next(_ids)}"
        state.sessions[sid] = {"id": sid, "name": body["name"], "status": "created", "engineLoaded": False, "webhooks": []}
        state.calls.append(f"create {sid}")
        return {"id": sid, "name": body["name"], "status": "created"}

    @app.get("/api/sessions/{sid}")
    async def get(sid: str, x_api_key: str = Header("")):
        auth(x_api_key)
        s = {k: v for k, v in sess(sid).items() if k != "webhooks"}
        if state.before_session_reply:
            await state.before_session_reply(sid)
        return s

    @app.post("/api/sessions/{sid}/start")
    async def start(sid: str, x_api_key: str = Header("")):
        auth(x_api_key)
        s = sess(sid)
        state.calls.append(f"start {sid}")
        s["engineLoaded"], s["status"] = True, "qr_ready"
        return {"ok": True}

    @app.post("/api/sessions/{sid}/logout")
    async def logout(sid: str, x_api_key: str = Header("")):
        auth(x_api_key)
        s = sess(sid)
        state.calls.append(f"logout {sid}")
        if state.before_logout_reply:
            await state.before_logout_reply(sid)
        s["engineLoaded"], s["status"] = False, "disconnected"
        return {"ok": True}

    @app.get("/api/sessions/{sid}/qr")
    async def qr(sid: str, x_api_key: str = Header("")):
        auth(x_api_key)
        s = sess(sid)
        state.calls.append(f"qr {sid}")
        if s["status"] != "qr_ready":
            raise HTTPException(400, "not in qr state")
        return {"qrCode": "data:image/png;base64," + base64.b64encode(state.qr_png).decode(), "status": s["status"]}

    @app.post("/api/sessions/{sid}/pairing-code")
    async def pairing(sid: str, request: Request, x_api_key: str = Header("")):
        auth(x_api_key)
        s = sess(sid)
        body = await request.json()
        assert body["phoneNumber"].isdigit()
        state.calls.append(f"pair {sid} {body['phoneNumber']}")
        return {"pairingCode": "ABCD1234", "status": s["status"]}

    @app.get("/api/sessions/{sid}/webhooks")
    async def hooks(sid: str, x_api_key: str = Header("")):
        auth(x_api_key)
        return [{"id": str(i), "url": h["url"], "events": h["events"]} for i, h in enumerate(sess(sid)["webhooks"])]

    @app.post("/api/sessions/{sid}/webhooks")
    async def add_hook(sid: str, request: Request, x_api_key: str = Header("")):
        auth(x_api_key)
        sess(sid)["webhooks"].append(await request.json())
        return {"ok": True}

    @app.put("/api/sessions/{sid}/webhooks/{hid}")
    async def update_hook(sid: str, hid: str, request: Request, x_api_key: str = Header("")):
        auth(x_api_key)
        hooks = sess(sid)["webhooks"]
        if not hid.isdigit() or int(hid) >= len(hooks):
            raise HTTPException(404, "no webhook")
        hooks[int(hid)].update(await request.json())
        return {"id": hid, **hooks[int(hid)]}

    @app.delete("/api/sessions/{sid}")
    async def delete_session(sid: str, x_api_key: str = Header("")):
        auth(x_api_key)
        sess(sid)
        state.calls.append(f"delete {sid}")
        del state.sessions[sid]
        return {"success": True}

    @app.post("/api/sessions/{sid}/presence/subscribe")
    async def presence_subscribe(sid: str, request: Request, x_api_key: str = Header("")):
        auth(x_api_key)
        sess(sid)
        state.presence_subs.append((sid, (await request.json())["chatId"]))
        return {"success": True}

    @app.post("/api/sessions/{sid}/chats/typing")
    async def chat_state(sid: str, request: Request, x_api_key: str = Header("")):
        auth(x_api_key)
        sess(sid)
        body = await request.json()
        if body.get("state") not in ("typing", "recording", "paused"):
            raise HTTPException(400, "bad state")
        state.chat_states.append((sid, body["chatId"], body["state"]))
        return {"success": True}

    @app.post("/api/sessions/{sid}/chats/unread")
    async def unread(sid: str, request: Request, x_api_key: str = Header("")):
        auth(x_api_key)
        sess(sid)
        state.unread.append((sid, (await request.json())["chatId"]))
        return {"success": True}

    @app.get("/api/sessions/{sid}/chats")
    async def chats(sid: str, limit: int = 100, x_api_key: str = Header("")):
        auth(x_api_key)
        sess(sid)
        return state.chats.get(sid, [])[:limit]

    @app.get("/api/sessions/{sid}/messages/{chat}/history")
    async def history(sid: str, chat: str, limit: int = 50, deep: bool = False, x_api_key: str = Header("")):
        auth(x_api_key)
        sess(sid)
        if not state.live_history:
            raise HTTPException(501, "Operation not supported by the active engine: getChatHistory")
        if limit > 100 and not deep:
            raise HTTPException(400, "limit > 100 needs deep")
        items = state.history.get((sid, chat), [])
        return items[-limit:]

    @app.get("/api/sessions/{sid}/messages")
    async def stored(sid: str, chatId: str = "", limit: int = 50, offset: int = 0, x_api_key: str = Header("")):
        auth(x_api_key)
        sess(sid)
        items = list(reversed(state.history.get((sid, chatId), [])))[offset:offset + limit]  # newest first
        return {"messages": [{
            "id": f"row-{m['id']}", "waMessageId": m["id"], "chatId": chatId, "from": m.get("from"), "to": m.get("to"),
            "author": m.get("author") or "", "chatName": (m.get("contact") or {}).get("pushName") or "",
            "body": m.get("body") or "", "type": m.get("type"), "timestamp": m.get("timestamp"),
            "direction": "outgoing" if m.get("fromMe") else "incoming",
            **({"mediaMimetype": m["media"]["mimetype"]} if m.get("media") else {}),
        } for m in items], "total": len(state.history.get((sid, chatId), []))}

    @app.get("/api/sessions/{sid}/groups/{cid}")
    async def group(sid: str, cid: str, x_api_key: str = Header("")):
        auth(x_api_key)
        sess(sid)
        state.group_reads += 1
        if cid not in state.groups:
            raise HTTPException(404, "not a group")
        return state.groups[cid]

    @app.get("/api/sessions/{sid}/contacts/{cid}/profile-picture")
    @app.get("/api/sessions/{sid}/groups/{cid}/picture")
    async def picture(sid: str, cid: str, x_api_key: str = Header("")):
        auth(x_api_key)
        sess(sid)
        if cid not in state.pictures:
            raise HTTPException(404, "no picture")
        return {"url": state.pictures[cid]}

    @app.post("/api/sessions/{sid}/messages/send-audio")
    @app.post("/api/sessions/{sid}/messages/send-image")
    async def send_media(sid: str, request: Request, x_api_key: str = Header(""), idempotency_key: str = Header("")):
        auth(x_api_key)
        sess(sid)
        body = await request.json()
        mid = f"true_{body['chatId']}_OUT{next(_ids)}"
        state.sent.append({**body, "idem": idempotency_key, "id": mid, "path": request.url.path.rsplit("/", 1)[1]})
        return {"messageId": mid, "timestamp": int(time.time())}

    @app.post("/api/sessions/{sid}/messages/send-text")
    async def send_text(sid: str, request: Request, x_api_key: str = Header(""), idempotency_key: str = Header("")):
        auth(x_api_key)
        sess(sid)
        if state.fail_send:
            raise HTTPException(500, "engine error")
        body = await request.json()
        mid = f"true_{body['chatId']}_OUT{next(_ids)}"
        state.sent.append({**body, "idem": idempotency_key, "id": mid})
        if state.before_send_reply:
            await state.before_send_reply(mid)
        return {"messageId": mid, "timestamp": int(time.time())}

    @app.post("/api/sessions/{sid}/messages/forward")
    async def forward(sid: str, request: Request, x_api_key: str = Header(""), idempotency_key: str = Header("")):
        auth(x_api_key)
        sess(sid)
        body = await request.json()
        mid = f"true_{body['toChatId']}_OUT{next(_ids)}"
        state.sent.append({**body, "idem": idempotency_key, "id": mid, "path": "forward"})
        return {"messageId": mid, "timestamp": int(time.time())}

    @app.post("/api/sessions/{sid}/messages/react")
    @app.post("/api/sessions/{sid}/messages/edit")
    @app.post("/api/sessions/{sid}/messages/delete")
    async def message_action(sid: str, request: Request, x_api_key: str = Header("")):
        auth(x_api_key)
        sess(sid)
        if state.fail_send:
            raise HTTPException(500, "engine error")
        state.actions.append({**(await request.json()), "path": request.url.path.rsplit("/", 1)[1]})
        return {"success": True}

    @app.post("/api/sessions/{sid}/chats/read")
    async def read(sid: str, request: Request, x_api_key: str = Header("")):
        auth(x_api_key)
        sess(sid)
        state.read.append((sid, (await request.json())["chatId"]))
        return {"success": True}

    @app.get("/api/sessions/{sid}/messages/{chat}/{mid}/media")
    async def media(sid: str, chat: str, mid: str, x_api_key: str = Header("")):
        auth(x_api_key)
        sess(sid)
        if mid not in state.media:
            raise HTTPException(404, "no media")
        data, mime = state.media[mid]
        return Response(data, media_type=mime)

    return app
