"""S6: podcasts (shows, episodes, resume), autoplay and per-device volume."""

from __future__ import annotations

import pytest

from symspot_relay import diag, shapes
from symspot_relay.auth import OPTIONAL_SCOPES, SCOPES
from symspot_relay.config import Config
from symspot_relay.librespot import Librespot
from symspot_relay.state import StateHub

SHOW = "s" * 22


@pytest.fixture
def ready(signed_in, auth_headers):
    return auth_headers


async def test_saved_podcasts(client, ready):
    body = await (await client.get("/v1/shows", headers=ready)).json()
    show = body["items"][0]
    assert show == {"kind": "show", "id": SHOW, "uri": f"spotify:show:{SHOW}", "name": "Pod",
                    "owner": "Pod People", "img": "https://i.scdn.co/image/s", "count": 2, "desc": "About"}


async def test_show_page_has_episodes_with_resume_points(client, ready):
    body = await (await client.get(f"/v1/show/{SHOW}", headers=ready)).json()
    assert body["show"]["name"] == "Pod"
    first, second = body["items"]
    # The list leaves out each episode's show: the page's own stands in.
    assert first["kind"] == "episode" and first["artists"] == "Pod" and first["img"]
    assert first["resume_ms"] == 600_000 and first["done"] is False
    assert second["done"] is True and second["date"] == "2026-11-02"


async def test_later_pages_skip_the_header_call(client, ready, spotify):
    await client.get(f"/v1/show/{SHOW}?offset=50", headers=ready)
    paths = [c[1] for c in spotify.calls if c[1].startswith("/shows")]
    assert paths == [f"/shows/{SHOW}/episodes"]


async def test_search_includes_podcasts(client, ready, spotify, monkeypatch):
    monkeypatch.setattr(diag.RateLimits, "allow", lambda *_: True)   # two searches in a row
    body = await (await client.get("/v1/search?q=pod", headers=ready)).json()
    assert body["shows"]["items"][0]["kind"] == "show"
    assert "show" in [c for c in spotify.calls if c[1] == "/search"][-1][2]["type"]
    only = await client.get("/v1/search?q=pod&type=show", headers=ready)
    assert only.status == 200


def test_episode_without_resume_scope_is_plain():
    ep = shapes.episode({"uri": "spotify:episode:x", "name": "E", "show": {"name": "S"}})
    assert ep["resume_ms"] == 0 and ep["done"] is False and ep["artists"] == "S"


async def test_play_episode_from_where_you_stopped(client, ready, spotify, services):
    ep = "spotify:episode:" + "1".zfill(22)
    resp = await client.post(
        "/v1/cmd",
        json={"op": "play", "context_uri": f"spotify:show:{SHOW}", "offset_uri": ep, "position_ms": 600_000},
        headers=ready,
    )
    assert (await resp.json())["ok"] is True
    call = [c for c in spotify.calls if c[1] == "/me/player/play"][-1]
    assert call[2]["_body"]["position_ms"] == 600_000
    assert services.main.hub.state["pos_ms"] == 600_000


async def test_bad_position_is_refused(client, ready):
    resp = await client.post(
        "/v1/cmd", json={"op": "play", "uris": ["spotify:episode:" + "1" * 22], "position_ms": "soon"}, headers=ready
    )
    assert (await resp.json())["error"] == "bad_args"


async def test_volume_of_another_device(client, ready, spotify, services):
    await services.main.hub.update(device={"id": "dev-n8", "name": "N8", "volume": 80})
    resp = await client.post("/v1/cmd", json={"op": "volume", "pct": 30, "device_id": "speaker-1"}, headers=ready)
    assert (await resp.json())["ok"] is True
    call = [c for c in spotify.calls if c[1] == "/me/player/volume"][-1]
    assert call[2]["device_id"] == "speaker-1" and call[2]["volume_percent"] == "30"
    # The playing device's volume on the phone is left alone.
    assert services.main.hub.state["device"]["volume"] == 80


async def test_volume_device_id_is_checked(client, ready):
    resp = await client.post("/v1/cmd", json={"op": "volume", "pct": 30, "device_id": "../x"}, headers=ready)
    assert (await resp.json())["error"] == "bad_args"


def test_resume_scope_is_optional():
    assert "user-read-playback-position" in OPTIONAL_SCOPES
    assert "user-read-playback-position" not in SCOPES  # old sign-ins are not "missing" it


@pytest.mark.parametrize(("value", "flag"), [("on", ["--autoplay", "on"]), ("off", ["--autoplay", "off"]), ("", [])])
def test_autoplay_flag(tmp_path, value, flag):
    cfg = Config(config_dir=tmp_path, cache_dir=tmp_path, librespot="/bin/librespot", autoplay=value)
    args = Librespot(cfg, None, StateHub(), None, "http://127.0.0.1:1/x")._player_args()
    tail = args[args.index("--onevent") + 2:]
    assert tail == flag


def test_autoplay_defaults_on():
    assert Config().autoplay == "on"
