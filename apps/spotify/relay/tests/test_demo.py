"""--demo: the real relay against demo.DemoSpotify (S1). Also what the UI harness talks to."""

from __future__ import annotations

import pytest

from symspot_relay import demo
from symspot_relay.app import SERVICES_KEY, create_app
from symspot_relay.config import Config


@pytest.fixture
async def relay(aiohttp_client, tmp_path):
    fake, runner, base = await demo.start_upstream()
    qml = tmp_path / "qml"
    qml.mkdir()
    (qml / "main.qml").write_text("import QtQuick 1.1\nItem {}\n")
    config = demo.demo_config(Config(qml_dir=qml), base, tmp_path)
    client = await aiohttp_client(create_app(config, fetch=demo.demo_fetch, background=False))
    services = client.app[SERVICES_KEY]
    demo.sign_in(services)
    token = demo.pair_phone(services)
    yield fake, client, {"X-Symspot-Token": token}
    await runner.cleanup()


async def test_demo_config_never_points_at_spotify(tmp_path):
    config = demo.demo_config(Config(qml_dir=tmp_path), "http://127.0.0.1:9", tmp_path)
    for url in (config.accounts_base, config.api_base, config.lrclib_base):
        assert url.startswith("http://127.0.0.1:9")
    assert config.librespot is None


async def test_home_playlists_and_state(relay):
    _fake, client, headers = relay
    home = await client.get("/v1/home", headers=headers)
    assert home.status == 200
    playlists = await (await client.get("/v1/playlists", headers=headers)).json()
    assert len(playlists["items"]) == 3
    state = await (await client.get("/v1/state", headers=headers)).json()
    assert state["setup"]["signed_in"] is True


async def test_next_moves_the_made_up_player(relay):
    fake, client, headers = relay
    before = fake.current
    resp = await client.post("/v1/cmd", json={"op": "next"}, headers=headers)
    assert resp.status == 200, await resp.text()
    assert fake.current == (before + 1) % len(demo.SONGS)


async def test_followed_playlist_items_are_forbidden_like_spotify(relay):
    fake, _client, _headers = relay
    pl = demo._playlist(2)
    resp = fake.read(f"/playlists/{pl['id']}/items", {})
    assert resp.status == 403


async def test_synced_lyrics_come_from_fake_lrclib(relay):
    _fake, client, headers = relay
    track_id = demo._track(0)["id"]
    body = await (await client.get(f"/v1/lyrics/{track_id}", headers=headers)).json()
    assert body.get("synced") is True
    assert body["lines"]


async def test_cover_is_resized_jpeg(relay):
    _fake, client, headers = relay
    resp = await client.get("/v1/img", params={"u": demo.cover_url("album0"), "s": "64", "t": headers["X-Symspot-Token"]})
    assert resp.status == 200
    assert (await resp.read())[:2] == b"\xff\xd8"


async def test_search_is_capped_at_ten(relay):
    _fake, client, headers = relay
    body = await (await client.get("/v1/search", params={"q": "a"}, headers=headers)).json()
    for key in ("tracks", "albums", "artists", "playlists"):
        if key in body:
            assert len(body[key].get("items", body[key])) <= 10


async def test_search_offset_returns_the_rest(relay):
    first = demo.DemoSpotify._search({"q": "e i", "limit": "10", "offset": "0"})["tracks"]
    rest = demo.DemoSpotify._search({"q": "e i", "limit": "10", "offset": "10"})["tracks"]
    assert first["total"] > 10
    assert len(rest["items"]) == first["total"] - 10
    assert {t["id"] for t in rest["items"]}.isdisjoint(t["id"] for t in first["items"])
    artists = demo.DemoSpotify._search({"q": "e i", "limit": "10", "offset": "10"})["artists"]
    assert artists["total"] == 3 and artists["items"] == []


def test_transfer_and_playlist_create_return_consistent_device_and_uri(relay):
    import json

    fake, _client, _headers = relay
    fake.command("PUT", "/me/player", {}, {"device_ids": ["living"]})
    assert fake.device == "living"
    body = json.loads(fake.command("POST", "/me/playlists", {}, {}).text)
    assert body["uri"] == f"spotify:playlist:{body['id']}"


def test_track_ids_are_distinct():
    assert demo._id("tr", 1) != demo._id("tr", 10)
    assert demo.DemoSpotify._index_of(len(demo.SONGS), demo._id("tr", 10), lambda k: demo._id("tr", k)) == 10


async def test_needs_the_pairing_token(relay):
    _fake, client, _headers = relay
    resp = await client.get("/v1/state")
    assert resp.status == 401


async def test_every_playlist_album_and_artist_opens(relay):
    _fake, client, headers = relay
    for kind, n, make in (("playlist", 2, demo._playlist), ("album", 3, demo._album), ("artist", 3, demo._artist)):
        for i in range(n):
            resp = await client.get(f"/v1/{kind}/{make(i)['id']}", headers=headers)
            assert resp.status == 200, (kind, i, await resp.text())
