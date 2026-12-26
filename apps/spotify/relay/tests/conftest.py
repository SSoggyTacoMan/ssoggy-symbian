"""Shared fixtures: a fake Spotify (accounts + Web API) and a paired relay client."""

from __future__ import annotations

import io
import re
from dataclasses import dataclass, field
from typing import Any

import pytest
from aiohttp import web
from PIL import Image

from symspot_relay.app import SERVICES_KEY, create_app
from symspot_relay.config import Config

ME = "me_user"
CLIENT_ID = "0123456789abcdef0123456789abcdef"


def png_bytes(size: int = 640) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (size, size), (29, 185, 84)).save(out, "PNG")
    return out.getvalue()


def sp_track(n: int, album: str = "alb") -> dict[str, Any]:
    return {
        "id": f"{n:022d}",
        "uri": f"spotify:track:{n:022d}",
        "name": f"Song {n}",
        "duration_ms": 200_000 + n,
        "explicit": False,
        "artists": [{"id": "a" * 22, "name": "Artist"}],
        "album": {"id": album.ljust(22, "x"), "name": "Album", "images": [{"url": "https://i.scdn.co/image/a", "width": 300}]},
    }


def sp_show(sid: str = "s" * 22) -> dict[str, Any]:
    return {"id": sid, "uri": f"spotify:show:{sid}", "name": "Pod", "publisher": "Pod People",
            "images": [{"url": "https://i.scdn.co/image/s", "width": 300}], "total_episodes": 2,
            "description": "<p>About</p>"}


def sp_episode(n: int, resume_ms: int, done: bool = False) -> dict[str, Any]:
    # As in a show's episode list: no "show" field.
    return {"id": f"{n:022d}", "uri": f"spotify:episode:{n:022d}", "name": f"Ep {n}", "type": "episode",
            "duration_ms": 3_600_000, "release_date": "2026-11-0" + str(n), "images": [],
            "resume_point": {"resume_position_ms": resume_ms, "fully_played": done}}


@dataclass
class FakeSpotify:
    calls: list[tuple[str, str, dict]] = field(default_factory=list)
    player: dict[str, Any] | None = None
    devices: list[dict[str, Any]] = field(default_factory=list)
    queue: list[dict[str, Any]] = field(default_factory=list)
    recent: list[dict[str, Any]] = field(default_factory=list)
    token_count: int = 0
    fail_next: dict[str, tuple] = field(default_factory=dict)
    base: str = ""
    # The playlist version tag Spotify reports; a test bumps it to "edit" it.
    snapshot: str = "snap-1"

    def app(self) -> web.Application:
        app = web.Application()
        app.router.add_post("/api/token", self.token)
        app.router.add_route("*", "/v1/{path:.*}", self.api)
        return app

    async def token(self, request: web.Request) -> web.Response:
        form = await request.post()
        self.calls.append(("POST", "/api/token", dict(form)))
        if form.get("grant_type") == "refresh_token" and form.get("refresh_token") == "revoked":
            return web.json_response({"error": "invalid_grant"}, status=400)
        self.token_count += 1
        return web.json_response(
            {
                "access_token": f"access-{self.token_count}",
                "refresh_token": "refresh-1",
                "expires_in": 3600,
                "scope": "x",
            }
        )

    async def api(self, request: web.Request) -> web.Response:
        path = "/" + request.match_info["path"]
        body: dict = {}
        if request.can_read_body:
            try:
                body = await request.json()
            except ValueError:
                body = {}
        self.calls.append((request.method, path, {**request.query, **({"_body": body} if body else {})}))
        key = f"{request.method} {path}"
        if key in self.fail_next:
            # (status, payload) or (status, payload, headers), e.g. Retry-After.
            status, payload, *extra = self.fail_next.pop(key)
            return web.json_response(payload, status=status, headers=extra[0] if extra else None)
        if not request.headers.get("Authorization", "").startswith("Bearer access-"):
            return web.json_response({"error": {"status": 401, "message": "bad token"}}, status=401)
        return await self.route(request.method, path, request.query)

    async def route(self, method: str, path: str, q) -> web.Response:
        if method == "POST" and path == "/me/playlists":
            new_id = "n" * 22
            return web.json_response(
                {"id": new_id, "uri": f"spotify:playlist:{new_id}", "name": "New", "owner": {"id": ME},
                 "items": {"total": 0}, "images": []},
                status=201,
            )
        if method != "GET":
            return web.Response(status=204)
        if path == "/me":
            return web.json_response({"id": ME, "display_name": "Maaren"})
        if path == "/me/player":
            if self.player is None:
                return web.Response(status=204)
            return web.json_response(self.player)
        if path == "/me/player/queue":
            return web.json_response({"currently_playing": sp_track(100), "queue": self.queue})
        if path == "/me/player/devices":
            return web.json_response({"devices": self.devices})
        if path == "/me/playlists":
            return web.json_response(
                {
                    "total": 2,
                    "items": [
                        {"id": "p" * 22, "name": "Mine", "owner": {"id": ME}, "items": {"total": 3}, "images": []},
                        {"id": "q" * 22, "name": "Followed", "owner": {"id": "other"}, "tracks": {"total": 9}, "images": []},
                    ],
                }
            )
        m = re.fullmatch(r"/playlists/(\w+)", path)
        if m:
            owner = ME if m.group(1) == "p" * 22 else "other"
            if q.get("fields") == "snapshot_id":
                return web.json_response({"snapshot_id": self.snapshot})
            return web.json_response(
                {"id": m.group(1), "name": "PL", "owner": {"id": owner}, "items": {"total": 2},
                 "snapshot_id": self.snapshot}
            )
        m = re.fullmatch(r"/playlists/(\w+)/items", path)
        if m:
            if m.group(1) != "p" * 22:
                return web.json_response({"error": {"status": 403, "message": "Forbidden"}}, status=403)
            return web.json_response(
                {"total": 2, "items": [{"item": sp_track(1)}, {"item": sp_track(2)}]}
            )
        m = re.fullmatch(r"/tracks/(\d{22})", path)
        if m:
            return web.json_response(sp_track(int(m.group(1))))
        if path == "/search":
            body = {"tracks": {"total": 25, "items": [sp_track(i) for i in range(int(q.get("limit", 5)))]}}
            if "show" in q.get("type", "").split(","):
                body["shows"] = {"total": 1, "items": [sp_show()]}
            return web.json_response(body)
        if path == "/me/shows":
            return web.json_response({"total": 1, "items": [{"show": sp_show()}]})
        m = re.fullmatch(r"/shows/(\w+)", path)
        if m:
            return web.json_response(sp_show(m.group(1)))
        m = re.fullmatch(r"/shows/(\w+)/episodes", path)
        if m:
            return web.json_response({"total": 2, "items": [sp_episode(1, 600_000), sp_episode(2, 0, done=True)]})
        if path == "/me/player/recently-played":
            return web.json_response({"items": self.recent})
        if path in ("/me/top/artists", "/me/albums"):
            return web.json_response({"items": []})
        return web.json_response({"error": {"status": 404, "message": "nope"}}, status=404)


@pytest.fixture
async def spotify(aiohttp_server):
    fake = FakeSpotify()
    server = await aiohttp_server(fake.app())
    fake.base = str(server.make_url(""))
    return fake


@pytest.fixture
def qml_dir(tmp_path):
    d = tmp_path / "qml"
    d.mkdir()
    (d / "main.qml").write_text("import QtQuick 1.1\nItem {}\n")
    (tmp_path / "secret.txt").write_text("nope")
    return d


@pytest.fixture
def fetch_calls():
    return []


@pytest.fixture
def config(tmp_path, qml_dir, spotify):
    base = spotify.base.rstrip("/")
    return Config(
        qml_dir=qml_dir,
        cache_dir=tmp_path / "cache",
        config_dir=tmp_path / "config",
        tls_port=0,  # test_tls.py turns it on; RSA keygen is slow
        librespot=None,
        accounts_base=base,
        api_base=base + "/v1",
    )


@pytest.fixture
async def client(aiohttp_client, config, fetch_calls):
    async def fake_fetch(url: str) -> bytes:
        fetch_calls.append(url)
        return png_bytes()

    return await aiohttp_client(create_app(config, fetch=fake_fetch, background=False))


@pytest.fixture
def services(client):
    return client.app[SERVICES_KEY]


async def csrf_of(client) -> str:
    page = await (await client.get("/setup")).text()
    return re.search(r'const CSRF = "([^"]+)"', page).group(1)


@pytest.fixture
async def token(client):
    """Pair a phone the way a user would; returns its token."""
    req = await (await client.post("/v1/pair", json={"name": "N8"})).json()
    csrf = await csrf_of(client)
    resp = await client.post(f"/setup/pair/{req['id']}/approve", headers={"X-Symspot-CSRF": csrf})
    assert (await resp.json())["ok"]
    status = await (await client.get(f"/v1/pair/{req['id']}")).json()
    assert status["state"] == "approved"
    return status["token"]


@pytest.fixture
def auth_headers(token):
    return {"X-Symspot-Token": token}


@pytest.fixture
def signed_in(services):
    """Pretend the browser sign-in happened."""
    services.main.auth.settings.update(client_id=CLIENT_ID)
    services.main.auth.tokens.save({"refresh_token": "refresh-0"})
    return services.main
