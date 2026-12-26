"""Thin async client for the OpenWA REST API (v0.35.0). Only the calls the relay needs."""

from __future__ import annotations

import base64
import logging
from typing import Any
from urllib.parse import quote, urlsplit

import httpx

from . import redact

HOOK_EVENTS = [
    "message.received",
    "message.sent",
    "message.ack",
    "message.revoked",
    "message.edited",
    "message.reaction",
    "session.status",
    "session.authenticated",
    "session.disconnected",
    "presence.update",   # typing / recording in chats we subscribed to (Baileys engine)
]

CHAT_STATES = ("typing", "recording", "paused")


log = logging.getLogger("belle.openwa")
redact.install_log_mask(log)  # a gateway answer can quote a number or a key


class MediaTooBig(Exception):
    """A media download passed the caller's byte limit and was abandoned."""


class OpenWAError(Exception):
    """`body` is what the gateway answered and can quote a chat, so it is not part of the message:
    messages end up in warnings, and those in error reports."""

    def __init__(self, status: int, body: str):
        super().__init__(f"OpenWA {status}")
        self.status = status
        self.body = body


def _p(s: str) -> str:
    return quote(s, safe="")


PICTURE_HOSTS = (".whatsapp.net", ".fbcdn.net")  # where WhatsApp serves profile pictures
PICTURE_MAX = 1_500_000
STORED_PAGE = 100


def stored_to_message(s: dict) -> dict:
    """A row of OpenWA's message store -> the shape of a live history/webhook message."""
    direction = s.get("direction") or ""  # VERIFY-LIVE: stored-message row shape (Baileys store)
    from_me = direction == "outgoing"
    out = {
        "id": s.get("waMessageId") or s.get("id"),
        "chatId": s.get("chatId"),
        "from": s.get("from") or "",
        "to": s.get("to") or "",
        "fromMe": from_me,
        "author": s.get("author") or "",
        "body": s.get("body") or "",
        "type": s.get("type") or "text",
        "timestamp": s.get("timestamp") or 0,
    }
    if not from_me and s.get("chatName"):
        out["contact"] = {"pushName": s["chatName"]}
    if s.get("mediaMimetype"):
        out["media"] = {"mimetype": s["mediaMimetype"]}
    return out


class OpenWA:
    def __init__(self, base_url: str, key: str, transport: httpx.AsyncBaseTransport | None = None,
                 picture_transport: httpx.AsyncBaseTransport | None = None):
        self.http = httpx.AsyncClient(
            base_url=base_url,
            headers={"X-API-Key": key},
            timeout=httpx.Timeout(60.0, connect=5.0),
            transport=transport,
        )
        # Profile pictures come from WhatsApp's CDN, not from OpenWA: a separate client with no key.
        self.pictures = httpx.AsyncClient(timeout=httpx.Timeout(20.0, connect=5.0), transport=picture_transport,
                                          follow_redirects=False)
        self.recording = None   # record.Recording when RELAY_RECORD_DIR is set: every reply, redacted

    async def close(self) -> None:
        await self.http.aclose()
        await self.pictures.aclose()

    async def _req(self, method: str, path: str, **kw: Any) -> httpx.Response:
        try:
            r = await self.http.request(method, path, **kw)
        except httpx.HTTPError as e:  # gateway down or timed out
            log.info("gateway request failed: %s: %s", type(e).__name__, e)
            raise OpenWAError(503, f"{type(e).__name__}: {e}") from e
        if self.recording is not None:
            self._record(method, path, r)
        if r.status_code >= 400:
            log.info("gateway answered %s: %s", r.status_code, r.text[:200])   # local log only
            raise OpenWAError(r.status_code, r.text)
        return r

    def _record(self, method: str, path: str, r: httpx.Response) -> None:
        ctype = r.headers.get("content-type", "")
        try:
            body: Any = r.json() if ctype.startswith("application/json") and r.content else r.content
        except ValueError:
            body = r.text
        try:
            self.recording.rest(method, path, r.status_code, body, ctype)
        except OSError:  # a full disk must not break a send
            pass

    async def _json(self, method: str, path: str, **kw: Any) -> Any:
        r = await self._req(method, path, **kw)
        return r.json() if r.content else None

    async def health(self) -> dict:
        """The gateway's own health reply, for `admin status`. VERIFY-LIVE: OpenWA's fields (version, engine)."""
        r = await self._json("GET", "/health")
        return r if isinstance(r, dict) else {}

    # -- sessions --------------------------------------------------------
    async def create_session(self, name: str) -> str:
        return (await self._json("POST", "/sessions", json={"name": name}))["id"]  # VERIFY-LIVE: reply has "id"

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
        url = data.get("qrCode") or ""  # VERIFY-LIVE: data-URL PNG in "qrCode"
        if not url.startswith("data:image/png;base64,"):
            raise OpenWAError(404, "no QR available")
        return base64.b64decode(url.split(",", 1)[1])

    async def pairing_code(self, sid: str, phone: str) -> str:
        data = await self._json("POST", f"/sessions/{_p(sid)}/pairing-code", json={"phoneNumber": phone})
        return data["pairingCode"]  # VERIFY-LIVE: 8 characters, with or without "-"

    async def webhooks(self, sid: str) -> list[dict]:
        return await self._json("GET", f"/sessions/{_p(sid)}/webhooks") or []

    async def delete_session(self, sid: str) -> None:
        await self._req("DELETE", f"/sessions/{_p(sid)}")

    async def update_webhook_events(self, sid: str, hook_id: str) -> None:
        await self._req("PUT", f"/sessions/{_p(sid)}/webhooks/{_p(hook_id)}", json={"events": HOOK_EVENTS})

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
        """Oldest first. Live from WhatsApp where the engine can (whatsapp-web.js); the Baileys engine
        can't fetch on demand (501), so there it's OpenWA's store: what was synced at link time and since."""
        params: dict[str, Any] = {"limit": limit}
        if limit > 100:
            params["deep"] = "true"
        try:
            return await self._json("GET", f"/sessions/{_p(sid)}/messages/{_p(chat)}/history", params=params)
        except OpenWAError as e:
            if e.status != 501:
                raise
        rows: list[dict] = []
        while len(rows) < limit:
            page = await self._json("GET", f"/sessions/{_p(sid)}/messages", params={
                "chatId": chat, "limit": min(STORED_PAGE, limit - len(rows)), "offset": len(rows),
                "orderBy": "timestamp", "inlineMedia": "false"})
            got = (page or {}).get("messages") or []
            rows += got
            if len(got) < STORED_PAGE:
                break
        return [stored_to_message(s) for s in reversed(rows)]  # the store answers newest first

    async def group(self, sid: str, chat: str) -> dict:
        """Name, description and participants of a group (read only). VERIFY-LIVE: GroupInfo shape."""
        return await self._json("GET", f"/sessions/{_p(sid)}/groups/{_p(chat)}") or {}

    async def picture(self, sid: str, chat: str) -> bytes | None:
        """The chat's profile picture, or None when it has none / hides it."""
        path = (f"/sessions/{_p(sid)}/groups/{_p(chat)}/picture" if chat.endswith("@g.us")
                else f"/sessions/{_p(sid)}/contacts/{_p(chat)}/profile-picture")
        try:
            url = ((await self._json("GET", path)) or {}).get("url") or ""  # VERIFY-LIVE: CDN host list
        except OpenWAError as e:
            if e.status in (400, 403, 404, 409):
                return None
            raise
        u = urlsplit(url)
        host = (u.hostname or "").lower()
        if u.scheme != "https" or not host.endswith(PICTURE_HOSTS):
            return None  # only ever fetch from WhatsApp's own image servers
        try:
            r = await self.pictures.get(url)
        except httpx.HTTPError as e:
            raise OpenWAError(503, f"picture: {type(e).__name__}") from e
        if r.status_code != 200 or len(r.content) > PICTURE_MAX:
            return None
        return r.content

    async def send_voice(self, sid: str, chat: str, ogg: bytes, idem: str) -> dict:
        return await self._json(
            "POST",
            f"/sessions/{_p(sid)}/messages/send-audio",
            json={"chatId": chat, "base64": base64.b64encode(ogg).decode(), "mimetype": "audio/ogg; codecs=opus",
                  "ptt": True},
            headers={"Idempotency-Key": idem},
        )

    async def send_image(self, sid: str, chat: str, jpeg: bytes, caption: str, idem: str) -> dict:
        body: dict[str, Any] = {"chatId": chat, "base64": base64.b64encode(jpeg).decode(), "mimetype": "image/jpeg",
                                "filename": "photo.jpg"}
        if caption:
            body["caption"] = caption
        return await self._json("POST", f"/sessions/{_p(sid)}/messages/send-image", json=body,
                                headers={"Idempotency-Key": idem})

    async def send_text(self, sid: str, chat: str, text: str, idem: str, reply_to: str = "") -> dict:
        body: dict[str, Any] = {"chatId": chat, "text": text}
        if reply_to:
            body["quotedMessageId"] = reply_to
        return await self._json("POST", f"/sessions/{_p(sid)}/messages/send-text", json=body,
                                headers={"Idempotency-Key": idem})

    async def forward(self, sid: str, from_chat: str, msg: str, to_chat: str, idem: str) -> dict:
        return await self._json("POST", f"/sessions/{_p(sid)}/messages/forward",
                                json={"fromChatId": from_chat, "toChatId": to_chat, "messageId": msg},
                                headers={"Idempotency-Key": idem})

    async def react(self, sid: str, chat: str, msg: str, emoji: str) -> None:
        """An empty emoji takes our reaction away."""
        await self._req("POST", f"/sessions/{_p(sid)}/messages/react",
                        json={"chatId": chat, "messageId": msg, "emoji": emoji})

    async def edit(self, sid: str, chat: str, msg: str, text: str) -> None:
        await self._req("POST", f"/sessions/{_p(sid)}/messages/edit",
                        json={"chatId": chat, "messageId": msg, "body": text})

    async def delete_for_everyone(self, sid: str, chat: str, msg: str) -> None:
        await self._req("POST", f"/sessions/{_p(sid)}/messages/delete",
                        json={"chatId": chat, "messageId": msg, "forEveryone": True})

    async def mark_read(self, sid: str, chat: str) -> None:
        await self._req("POST", f"/sessions/{_p(sid)}/chats/read", json={"chatId": chat})

    async def mark_unread(self, sid: str, chat: str) -> None:
        await self._req("POST", f"/sessions/{_p(sid)}/chats/unread", json={"chatId": chat})

    async def subscribe_presence(self, sid: str, chat: str) -> None:
        """Ask WhatsApp for this chat's typing/online updates; they arrive as presence.update webhooks.
        The subscription ends when the session reconnects, so the relay renews it whenever a chat opens."""
        await self._req("POST", f"/sessions/{_p(sid)}/presence/subscribe", json={"chatId": chat})

    async def send_chat_state(self, sid: str, chat: str, state: str) -> None:
        """Show (typing/recording) or clear (paused) our own indicator in a chat."""
        if state not in CHAT_STATES:
            raise ValueError(state)
        await self._req("POST", f"/sessions/{_p(sid)}/chats/typing", json={"chatId": chat, "state": state})

    async def media(self, sid: str, chat: str, msg: str, limit: int | None = None) -> tuple[bytes, str]:  # VERIFY-LIVE: raw bytes + content-type
        """The message's media. With LIMIT, streamed and given up (MediaTooBig) as soon as it passes LIMIT
        bytes, so an oversized video never sits in memory or on disk."""
        path = f"/sessions/{_p(sid)}/messages/{_p(chat)}/{_p(msg)}/media"
        if limit is None:
            r = await self._req("GET", path)
            return r.content, r.headers.get("content-type", "application/octet-stream")
        try:
            async with self.http.stream("GET", path) as r:
                if r.status_code >= 400:
                    await r.aread()
                    raise OpenWAError(r.status_code, r.text)
                declared = r.headers.get("content-length", "")
                if declared.isdigit() and int(declared) > limit:
                    raise MediaTooBig()
                body = bytearray()
                async for chunk in r.aiter_bytes():
                    body += chunk
                    if len(body) > limit:
                        raise MediaTooBig()
                return bytes(body), r.headers.get("content-type", "application/octet-stream")
        except httpx.HTTPError as e:
            raise OpenWAError(503, f"{type(e).__name__}: {e}") from e
