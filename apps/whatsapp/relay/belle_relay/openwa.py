"""Thin async client for the OpenWA REST API (v0.35.0). Only the calls the relay needs."""

from __future__ import annotations

import base64
from typing import Any
from urllib.parse import quote

import httpx

HOOK_EVENTS = [
    "message.received",
    "message.sent",
    "message.ack",
    "message.revoked",
    "message.edited",
    "session.status",
    "session.authenticated",
    "session.disconnected",
]


class OpenWAError(Exception):
    def __init__(self, status: int, body: str):
        super().__init__(f"OpenWA {status}: {body[:200]}")
        self.status = status
        self.body = body


def _p(s: str) -> str:
    return quote(s, safe="")


class OpenWA:
    def __init__(self, base_url: str, key: str, transport: httpx.AsyncBaseTransport | None = None):
        self.http = httpx.AsyncClient(
            base_url=base_url,
            headers={"X-API-Key": key},
            timeout=httpx.Timeout(60.0, connect=5.0),
            transport=transport,
        )

    async def close(self) -> None:
        await self.http.aclose()

    async def _req(self, method: str, path: str, **kw: Any) -> httpx.Response:
        try:
            r = await self.http.request(method, path, **kw)
        except httpx.HTTPError as e:  # gateway down or timed out
            raise OpenWAError(503, f"{type(e).__name__}: {e}") from e
        if r.status_code >= 400:
            raise OpenWAError(r.status_code, r.text)
        return r

    async def _json(self, method: str, path: str, **kw: Any) -> Any:
        r = await self._req(method, path, **kw)
        return r.json() if r.content else None

    # -- sessions --------------------------------------------------------
    async def create_session(self, name: str) -> str:
        return (await self._json("POST", "/sessions", json={"name": name}))["id"]

    async def session(self, sid: str) -> dict:
        return await self._json("GET", f"/sessions/{_p(sid)}")

    async def start(self, sid: str) -> None:
        await self._req("POST", f"/sessions/{_p(sid)}/start")

    async def stop(self, sid: str) -> None:
        await self._req("POST", f"/sessions/{_p(sid)}/stop")

    async def logout(self, sid: str) -> None:
        await self._req("POST", f"/sessions/{_p(sid)}/logout")

    async def qr_png(self, sid: str) -> bytes:
        data = await self._json("GET", f"/sessions/{_p(sid)}/qr")
        url = data.get("qrCode") or ""
        if not url.startswith("data:image/png;base64,"):
            raise OpenWAError(404, "no QR available")
        return base64.b64decode(url.split(",", 1)[1])

    async def pairing_code(self, sid: str, phone: str) -> str:
        data = await self._json("POST", f"/sessions/{_p(sid)}/pairing-code", json={"phoneNumber": phone})
        return data["pairingCode"]

    async def webhooks(self, sid: str) -> list[dict]:
        return await self._json("GET", f"/sessions/{_p(sid)}/webhooks") or []

    async def add_webhook(self, sid: str, url: str, secret: str) -> None:
        await self._req(
            "POST",
            f"/sessions/{_p(sid)}/webhooks",
            json={"url": url, "events": HOOK_EVENTS, "secret": secret, "retryCount": 5},
        )

    # -- chats & messages --------------------------------------------------
    async def chats(self, sid: str, limit: int = 100) -> list[dict]:
        return await self._json("GET", f"/sessions/{_p(sid)}/chats", params={"limit": limit})

    async def history(self, sid: str, chat: str, limit: int) -> list[dict]:
        params: dict[str, Any] = {"limit": limit}
        if limit > 100:
            params["deep"] = "true"
        return await self._json("GET", f"/sessions/{_p(sid)}/messages/{_p(chat)}/history", params=params)

    async def send_text(self, sid: str, chat: str, text: str, idem: str) -> dict:
        return await self._json(
            "POST",
            f"/sessions/{_p(sid)}/messages/send-text",
            json={"chatId": chat, "text": text},
            headers={"Idempotency-Key": idem},
        )

    async def mark_read(self, sid: str, chat: str) -> None:
        await self._req("POST", f"/sessions/{_p(sid)}/chats/read", json={"chatId": chat})

    async def media(self, sid: str, chat: str, msg: str) -> tuple[bytes, str]:
        r = await self._req("GET", f"/sessions/{_p(sid)}/messages/{_p(chat)}/{_p(msg)}/media")
        return r.content, r.headers.get("content-type", "application/octet-stream")
