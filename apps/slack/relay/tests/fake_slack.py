"""A fake slack.com for the relay's tests: pins every call shape the relay makes.

Each call is recorded as (method, http verb, params) with the form, query or JSON body
decoded, plus the headers, so tests can assert the exact shapes slacklet uses. Answers
come from `responses[method]` (a dict, a list of dicts served in turn, or a callable
taking the Call), defaulting to {"ok": true}. A WebSocket at /ws lets tests push
gateway events.
"""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass, field

from aiohttp import WSMsgType, web

FAKE_TOKEN = "xoxc-FAKE-TEST-TOKEN-0000000000"     # not a real session
FAKE_D = "xoxd-FAKE-TEST-COOKIE-0000000000000000"


@dataclass
class Call:
    method: str
    verb: str
    params: dict
    headers: dict
    kind: str          # get | form | json


@dataclass
class FakeSlack:
    responses: dict = field(default_factory=dict)
    calls: list[Call] = field(default_factory=list)
    status: dict = field(default_factory=dict)          # method -> list of (status, headers) to serve first
    cookies: dict = field(default_factory=dict)         # method -> Set-Cookie header value
    ws_events: asyncio.Queue | None = None
    ws_connects: int = 0
    ws_fail: int = 0                                     # refuse this many WebSocket connects
    ws_headers: list[dict] = field(default_factory=list)
    uploads: list[bytes] = field(default_factory=list)
    ws_sent: list[dict] = field(default_factory=list)

    def of(self, method: str) -> list[Call]:
        return [c for c in self.calls if c.method == method]

    def last(self, method: str) -> Call:
        found = self.of(method)
        assert found, "no call to " + method + "; calls: " + ", ".join(c.method for c in self.calls)
        return found[-1]

    async def api(self, request: web.Request) -> web.Response:
        method = request.match_info["method"]
        if request.method == "GET":
            params, kind = dict(request.query), "get"
        elif request.content_type == "application/json":
            params, kind = json.loads(await request.text() or "{}"), "json"
        else:
            params, kind = dict(await request.post()), "form"
        call = Call(method, request.method, params, dict(request.headers), kind)
        self.calls.append(call)
        queued = self.status.get(method)
        if queued:
            st, hdrs = queued.pop(0)
            return web.json_response({"ok": False, "error": "ratelimited"}, status=st, headers=hdrs)
        r = self.responses.get(method, {"ok": True})
        if isinstance(r, list):
            r = r.pop(0) if len(r) > 1 else r[0]
        if callable(r):
            r = r(call)
        headers = {}
        if method in self.cookies:
            headers["Set-Cookie"] = self.cookies[method]
        return web.json_response({"ok": True, **r} if "ok" not in r else r, headers=headers)

    async def upload(self, request: web.Request) -> web.Response:
        self.uploads.append(await request.read())
        return web.Response(text="OK")

    async def ws(self, request: web.Request) -> web.StreamResponse:
        self.ws_connects += 1
        self.ws_headers.append({"query": dict(request.query), **dict(request.headers)})
        if self.ws_fail > 0:
            self.ws_fail -= 1
            return web.Response(status=503)
        sock = web.WebSocketResponse()
        await sock.prepare(request)
        if self.ws_events is None:
            self.ws_events = asyncio.Queue()
        await sock.send_str(json.dumps({"type": "hello"}))

        async def reader():
            async for msg in sock:
                if msg.type == WSMsgType.TEXT:
                    self.ws_sent.append(json.loads(msg.data))

        rt = asyncio.get_running_loop().create_task(reader())
        try:
            while not sock.closed:
                ev = await self.ws_events.get()
                if ev is None:
                    break
                await sock.send_str(json.dumps(ev))
        finally:
            rt.cancel()
            await sock.close()
        return sock

    def app(self) -> web.Application:
        app = web.Application()
        app.router.add_route("*", "/api/{method}", self.api)
        app.router.add_post("/upload/{id}", self.upload)
        app.router.add_get("/ws", self.ws)
        return app


def boot_responses(me: str = "U0ME", team: str = "T0TEAM") -> dict:
    """A small workspace: #general (with unread), #dev in a custom section, a DM, a group DM."""
    return {
        "client.userBoot": {
            "self": {"id": me, "name": "me", "profile": {"display_name": "Me", "image_72": "https://avatars.slack-edge.com/me_72.png"}},
            "team": {"id": team, "name": "Acme", "domain": "acme"},
            "prefs": {"muted_channels": "C0MUTED"},
        },
        "client.channels": {
            "channels": {
                "channels": [
                    {"id": "C0GENERAL", "name": "general", "is_member": True, "topic": {"value": "hi"}, "last_read": "100.000000",
                     "latest": "105.000000"},
                    {"id": "C0DEV", "name": "dev", "is_member": True, "is_private": True},
                    {"id": "C0MUTED", "name": "noise", "is_member": True},
                    {"id": "C0GONE", "name": "old", "is_member": True, "is_archived": True},
                    {"id": "C0NOTIN", "name": "elsewhere", "is_member": False},
                ],
                "ims": [{"id": "D0AINO", "is_im": True, "user": "U0AINO", "is_open": True, "latest": {"ts": "110.000000"}},
                        {"id": "D0SHUT", "is_im": True, "user": "U0VILLE", "is_open": False}],
                "mpims": [{"id": "C0GROUP", "is_mpim": True, "name": "mpdm-aino--ville--me-1", "is_open": True}],
            },
            "sections": {"channel_sections": []},
        },
        "users.channelSections.list": {"channel_sections": [
            {"channel_section_id": "S0STAR", "name": "", "type": "stars", "channel_ids_page": {"channel_ids": ["C0DEV"]}},
            {"channel_section_id": "S0CUSTOM", "name": "Work", "type": "standard", "channel_ids_page": {"channel_ids": ["C0MUTED", "C0UNKNOWN"]}},
            {"channel_section_id": "S0CH", "name": "", "type": "channels", "channel_ids_page": {"channel_ids": []}},
        ]},
        "client.dms": {"ims": [{"id": "D0AINO", "message": {"ts": "110.000000", "text": "hey *you*", "user": "U0AINO"}}]},
        "users.info": lambda c: {"user": {"id": c.params["user"], "name": c.params["user"].lower().replace("u0", "", 1),
                                          "profile": {"display_name": {"U0AINO": "Aino", "U0VILLE": "Ville"}.get(c.params["user"], "Bob")}}},
        "client.counts": {"channels": [{"id": "C0GENERAL", "has_unreads": True, "mention_count": 1, "last_read": "100.000000",
                                        "latest": "105.000000"}],
                          "ims": [{"id": "D0AINO", "has_unreads": True, "mention_count": 1, "last_read": "100.000000",
                                   "latest": "110.000000"}],
                          "mpims": [], "threads": {"has_unreads": True, "mention_count": 0}},
        "emoji.list": {"emoji": {"partyparrot": "https://emoji.slack-edge.com/T0TEAM/partyparrot/abc.gif",
                                 "shipit": "alias:partyparrot"}},
        "search.autocomplete.topEmojis": {"user": ["+1", "joy"], "org": ["joy", "partyparrot"]},
        "dnd.info": {"dnd_enabled": False, "snooze_enabled": False},
    }
