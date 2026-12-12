"""Setup, pairing, sign-in, browsing, state and commands against a fake Spotify."""

import asyncio
import dataclasses
import json
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import pytest

from symspot_relay.auth import AuthError
from symspot_relay.setup import SetupRoutes

from .conftest import CLIENT_ID, ME, csrf_of


# --- setup page is local-only and CSRF-protected ---------------------------
async def test_setup_refuses_foreign_host_header(client):
    # DNS rebinding: a page on evil.com resolving to 127.0.0.1 sends Host: evil.com.
    resp = await client.get("/setup", headers={"Host": "evil.com:8800"})
    assert resp.status == 403


async def test_setup_post_needs_csrf(client):
    resp = await client.post("/setup/client-id", json={"client_id": CLIENT_ID})
    assert resp.status == 403
    csrf = await csrf_of(client)
    resp = await client.post(
        "/setup/client-id", json={"client_id": CLIENT_ID}, headers={"X-Symspot-CSRF": csrf}
    )
    assert (await resp.json())["ok"] is True


async def test_bad_client_id_is_rejected(client):
    csrf = await csrf_of(client)
    resp = await client.post(
        "/setup/client-id", json={"client_id": "nope"}, headers={"X-Symspot-CSRF": csrf}
    )
    assert resp.status == 400


# --- pairing ---------------------------------------------------------------
async def test_unpaired_phone_is_refused(client):
    resp = await client.get("/v1/state", params={"wait": "0"})
    assert resp.status == 401
    assert (await resp.json())["error"] == "unpaired"


async def test_pairing_flow_and_revoke(client, token, services):
    resp = await client.get("/v1/state", params={"wait": "0"}, headers={"X-Symspot-Token": token})
    assert resp.status == 200
    phones = services.pairing.phones()
    assert len(phones) == 1 and token not in str(phones)  # stored hashed
    key = next(iter(phones))
    csrf = await csrf_of(client)
    await client.post(f"/setup/phones/{key}/revoke", headers={"X-Symspot-CSRF": csrf})
    resp = await client.get("/v1/state", params={"wait": "0"}, headers={"X-Symspot-Token": token})
    assert resp.status == 401


async def test_denied_pairing(client):
    req = await (await client.post("/v1/pair", json={"name": "x"})).json()
    csrf = await csrf_of(client)
    await client.post(f"/setup/pair/{req['id']}/deny", headers={"X-Symspot-CSRF": csrf})
    status = await (await client.get(f"/v1/pair/{req['id']}")).json()
    assert status == {"state": "denied", "code": req["code"]}


# --- Spotify sign-in -------------------------------------------------------
async def test_sign_in_with_pkce(client, services, spotify):
    services.main.auth.set_client_id(CLIENT_ID)
    resp = await client.get("/setup/signin", allow_redirects=False)
    assert resp.status == 302
    url = urlsplit(resp.headers["Location"])
    q = {k: v[0] for k, v in parse_qs(url.query).items()}
    assert q["client_id"] == CLIENT_ID
    assert q["code_challenge_method"] == "S256"
    assert q["redirect_uri"] == "http://127.0.0.1:8800/login"
    resp = await client.get("/login", params={"code": "abc", "state": q["state"]}, allow_redirects=False)
    assert resp.status == 302 and resp.headers["Location"] == "/setup"
    assert services.main.auth.signed_in
    exchange = next(c for c in spotify.calls if c[1] == "/api/token")
    assert exchange[2]["code_verifier"] and exchange[2]["grant_type"] == "authorization_code"
    assert services.main.auth.account_name == "Maaren"
    # The state is single-use.
    resp = await client.get("/login", params={"code": "abc", "state": q["state"]})
    assert "failed" in await resp.text()


async def test_revoked_refresh_token_signs_out(signed_in):
    signed_in.auth.tokens.save({"refresh_token": "revoked"})
    with pytest.raises(AuthError) as err:
        await signed_in.auth.access_token()
    assert err.value.code == "not_signed_in"
    assert not signed_in.auth.signed_in


# --- browse ----------------------------------------------------------------
async def test_playlists_mark_mine_and_count(client, auth_headers, signed_in):
    body = await (await client.get("/v1/playlists", headers=auth_headers)).json()
    mine, followed = body["items"]
    assert mine["mine"] is True and mine["count"] == 3  # items.total (Feb 2026)
    assert followed["mine"] is False and followed["count"] == 9  # deprecated tracks.total


async def test_followed_playlist_is_playable_but_not_listable(client, auth_headers, signed_in):
    body = await (await client.get(f"/v1/playlist/{'q' * 22}", headers=auth_headers)).json()
    assert body["listable"] is False and body["items"] == []
    assert body["playlist"]["uri"] == f"spotify:playlist:{'q' * 22}"


async def test_own_playlist_lists_items(client, auth_headers, signed_in):
    body = await (await client.get(f"/v1/playlist/{'p' * 22}", headers=auth_headers)).json()
    assert body["listable"] is True
    assert [t["name"] for t in body["items"]] == ["Song 1", "Song 2"]


async def test_bad_ids_never_reach_spotify(client, auth_headers, signed_in, spotify):
    resp = await client.get("/v1/album/..%2Fme", headers=auth_headers)
    assert resp.status in (400, 404)
    assert not any("/albums" in c[1] for c in spotify.calls)


async def test_search_uses_ten_result_pages(client, auth_headers, signed_in, spotify):
    resp = await client.get("/v1/search", params={"q": "abba", "type": "track"}, headers=auth_headers)
    body = await resp.json()
    call = next(c for c in spotify.calls if c[1] == "/search")
    assert call[2]["limit"] == "10"
    assert body["tracks"]["next"] == 10 and body["tracks"]["total"] == 25


async def test_search_upstream_calls_are_rate_limited_but_cache_hits_are_free(client, auth_headers, signed_in, spotify):
    r = await client.get("/v1/search", params={"q": "abba"}, headers=auth_headers)
    assert r.status == 200
    r = await client.get("/v1/search", params={"q": "abba"}, headers=auth_headers)  # cached
    assert r.status == 200
    r = await client.get("/v1/search", params={"q": "abba2"}, headers=auth_headers)  # new query, no token left
    assert r.status == 429
    assert (await r.json())["error"] == "rate_limited" and r.headers.get("Retry-After") == "2"
    assert sum(1 for c in spotify.calls if c[1] == "/search") == 1


async def test_browse_is_cached(client, auth_headers, signed_in, spotify):
    for _ in range(3):
        await client.get("/v1/playlists", headers=auth_headers)
    assert sum(1 for c in spotify.calls if c[1] == "/me/playlists") == 1
    await client.get("/v1/playlists", params={"fresh": "1"}, headers=auth_headers)
    assert sum(1 for c in spotify.calls if c[1] == "/me/playlists") == 2


async def test_not_signed_in_is_503(client, auth_headers):
    resp = await client.get("/v1/home", headers=auth_headers)
    assert resp.status == 503
    assert (await resp.json())["error"] == "not_signed_in"


# --- state -----------------------------------------------------------------
async def test_long_poll_wakes_on_change(client, auth_headers, services):
    first = await (await client.get("/v1/state", params={"wait": "0"}, headers=auth_headers)).json()
    waiter = asyncio.create_task(
        client.get("/v1/state", params={"since": first["rev"], "wait": "10"}, headers=auth_headers)
    )
    await asyncio.sleep(0.05)
    assert not waiter.done()
    await services.main.hub.update(shuffle=True)
    resp = await asyncio.wait_for(waiter, 2)
    body = await resp.json()
    assert body["rev"] > first["rev"] and body["shuffle"] is True
    assert body["setup"]["device_name"] == "N8"


async def test_poll_ignores_position_jitter(signed_in, spotify):
    hub, sync = signed_in.hub, signed_in.sync
    track = {"id": "1" * 22, "uri": "spotify:track:" + "1" * 22, "name": "x", "duration_ms": 1000}
    spotify.player = {"is_playing": True, "progress_ms": 10_000, "item": track, "device": None}
    await sync.poll()
    rev = hub.rev
    spotify.player = dict(spotify.player, progress_ms=10_400)  # within slack of the clock
    await sync.poll()
    assert hub.rev == rev
    spotify.player = dict(spotify.player, progress_ms=60_000)  # a real seek
    await sync.poll()
    assert hub.rev == rev + 1 and hub.state["pos_ms"] == 60_000


# --- commands ----------------------------------------------------------------
async def test_pause_is_optimistic(client, auth_headers, signed_in, spotify):
    await signed_in.hub.update(playing=True)
    resp = await client.post("/v1/cmd", json={"op": "pause"}, headers=auth_headers)
    assert (await resp.json())["ok"] is True
    assert signed_in.hub.state["playing"] is False
    assert ("PUT", "/me/player/pause", {}) in spotify.calls


async def test_play_without_device_falls_back_to_phone(client, auth_headers, signed_in, spotify):
    spotify.devices = [{"id": "dev-n8", "name": "N8", "type": "Smartphone", "is_active": False}]
    spotify.fail_next["PUT /me/player/play"] = (
        404,
        {"error": {"status": 404, "message": "Player command failed: No active device found", "reason": "NO_ACTIVE_DEVICE"}},
    )
    album = f"spotify:album:{'a' * 22}"
    resp = await client.post("/v1/cmd", json={"op": "play", "context_uri": album}, headers=auth_headers)
    assert (await resp.json())["ok"] is True
    retry = [c for c in spotify.calls if c[1] == "/me/player/play"][-1]
    assert retry[2]["device_id"] == "dev-n8"
    assert retry[2]["_body"] == {"context_uri": album}


async def test_no_device_anywhere_is_reported(client, auth_headers, signed_in, spotify):
    spotify.fail_next["PUT /me/player/play"] = (404, {"error": {"status": 404, "message": "No active device found"}})
    resp = await client.post("/v1/cmd", json={"op": "resume"}, headers=auth_headers)
    assert resp.status == 400 and (await resp.json())["error"] == "no_device"


async def test_commands_are_rate_limited_per_account(client, auth_headers, signed_in, spotify):
    codes = []
    last = None
    for _ in range(9):  # burst 8, then 429 — all at the same instant, no refill
        resp = await client.post("/v1/cmd", json={"op": "pause"}, headers=auth_headers)
        codes.append(resp.status)
        last = resp
    assert codes == [200] * 8 + [429]
    body = await last.json()
    assert body["error"] == "rate_limited" and body["retry_after"] > 0
    assert last.headers.get("Retry-After") == "1"


async def test_command_rejects_bad_uri(client, auth_headers, signed_in, spotify):
    resp = await client.post(
        "/v1/cmd", json={"op": "queue", "uri": "spotify:track:x/../../me"}, headers=auth_headers
    )
    assert resp.status == 400
    assert not any(c[1] == "/me/player/queue" for c in spotify.calls)


async def test_prev_restarts_song_after_three_seconds(client, auth_headers, signed_in, spotify):
    await signed_in.hub.update(playing=False, pos_ms=50_000)
    await client.post("/v1/cmd", json={"op": "prev"}, headers=auth_headers)
    assert ("PUT", "/me/player/seek", {"position_ms": "0"}) in spotify.calls
    assert not any(c[1] == "/me/player/previous" for c in spotify.calls)


async def test_skip_on_phone_flushes_audio(client, auth_headers, signed_in):
    await signed_in.hub.update(device={"id": "d", "name": "N8", "is_phone": True, "volume": 50})
    epoch = signed_in.audio.epoch
    await client.post("/v1/cmd", json={"op": "next"}, headers=auth_headers)
    assert signed_in.audio.epoch == epoch + 1


async def test_save_uses_library_endpoint(client, auth_headers, signed_in, spotify):
    uri = f"spotify:track:{'1' * 22}"
    await client.post("/v1/cmd", json={"op": "save", "uri": uri, "on": True}, headers=auth_headers)
    assert ("PUT", "/me/library", {"uris": uri}) in spotify.calls


async def test_devices_always_lists_the_phone(client, auth_headers, signed_in, spotify):
    spotify.devices = [{"id": "mac", "name": "MacBook", "type": "Computer", "is_active": True}]
    body = await (await client.get("/v1/devices", headers=auth_headers)).json()
    names = [d["name"] for d in body["devices"]]
    assert names[0] == "N8" and body["devices"][0]["offline"] is True
    assert "MacBook" in names


def test_one_open_pairing_request_per_address(services):
    pairing = services.pairing
    first = pairing.request("Nokia N8", "198.51.100.7")
    again = pairing.request("Nokia N8", "198.51.100.7")
    other = pairing.request("Nokia N8", "192.0.2.4")
    open_ids = {r.id for r in pairing.pending()}
    assert first.id not in open_ids  # replaced by the newer request
    assert {again.id, other.id} <= open_ids


def test_repeated_requests_cant_push_out_another_phone(services):
    pairing = services.pairing
    mine = pairing.request("Nokia N8", "192.0.2.4")
    for _ in range(50):
        pairing.request("spam", "198.51.100.7")
    assert mine.id in {r.id for r in pairing.pending()}


async def test_setup_page_shows_where_a_request_came_from(client):
    await client.post("/v1/pair", json={"name": "Nokia N8"})
    status = await (await client.get("/setup/status")).json()
    assert status["pending"][0]["source"] == "127.0.0.1"


@pytest.mark.parametrize(("previous", "outcome", "expected"), [
    (ME, "match", "ready"),
    ("old-user", "success", "starting"),
    ("old-user", "rejected", "needs_login"),
    ("old-user", "spawn_error", "error"),
])
async def test_player_sign_in_reconciles_library_account(
    client, services, monkeypatch, tmp_path, previous, outcome, expected,
):
    account = services.main
    lib = account.librespot
    credentials = lib.system_cache / "credentials.json"
    credentials.parent.mkdir(parents=True)
    credentials.write_text(json.dumps({"username": previous}))
    await lib._set_status("ready", "")
    account.api._me = {"id": previous}  # cached profile from before this sign-in
    account.auth.set_client_id(CLIENT_ID)
    monkeypatch.setattr(account.auth, "has_scope", lambda scope: scope == "streaming")
    executable = tmp_path / "librespot"
    calls = tmp_path / "login-attempted"
    if outcome != "spawn_error":
        action = f"printf '%s' '{json.dumps({'username': ME})}' > '{credentials}'" if outcome == "success" else "exit 1"
        executable.write_text(f"#!/bin/sh\ntouch '{calls}'\n{action}\n")
        executable.chmod(0o700)
    account.config = lib.config = dataclasses.replace(account.config, librespot=str(executable))

    response = await client.get("/setup/signin", allow_redirects=False)
    state = parse_qs(urlsplit(response.headers["Location"]).query)["state"][0]
    response = await client.get("/login", params={"code": "abc", "state": state}, allow_redirects=False)
    assert response.status == 302 and response.headers["Location"] == "/setup"
    assert await account.api.my_id() == ME
    async with asyncio.timeout(5):
        while lib.status != expected:
            await asyncio.sleep(0.01)

    if outcome == "match":
        # Give any incorrectly scheduled attempt a chance to start.
        await asyncio.sleep(0)
        assert lib.status == "ready" and not calls.exists()
    elif outcome in ("success", "rejected"):
        assert calls.exists()
    assert lib.credential_username == (ME if outcome in ("match", "success") else None)
    if outcome == "spawn_error":
        assert "Approve playback" in lib.detail and not lib.login_url


# --- one sign-in: the phone player uses it too ------------------------------------------
async def test_page_skips_the_playback_step_while_the_player_uses_the_sign_in(services, signed_in, monkeypatch):
    """Right after "Sign in with Spotify" the player signs in with that same
    login; until that has failed, the page must not ask for an approval."""
    a = signed_in
    a.auth.tokens.update(scope="streaming")
    monkeypatch.setattr(a, "config", dataclasses.replace(a.config, librespot="/usr/bin/true"))
    a.librespot.status = "needs_login"
    release = asyncio.Event()

    async def login_with_token(token, *, replace=False):
        await release.wait()
        return False  # Spotify said no

    monkeypatch.setattr(a.librespot, "login_with_token", login_with_token)
    routes = SetupRoutes(services)
    routes._start_player_sign_in(a, None)
    assert routes.snapshot(a)["playback"]["auto"] is True
    release.set()
    for _ in range(50):
        if not routes._tasks:
            break
        await asyncio.sleep(0.01)
    assert routes.snapshot(a)["playback"]["auto"] is False


async def test_auto_playback_stays_pending_until_the_last_attempt_finishes(
    services, signed_in, monkeypatch,
):
    account = signed_in
    account.auth.tokens.update(scope="streaming")
    monkeypatch.setattr(account, "config", dataclasses.replace(account.config, librespot="librespot"))
    account.librespot.status = "needs_login"
    routes = SetupRoutes(services)
    loop = asyncio.get_running_loop()
    first_result, second_result = loop.create_future(), loop.create_future()
    results = iter((first_result, second_result))

    async def try_player_token(account, *, replace=False):
        return await next(results)

    monkeypatch.setattr(routes, "_try_player_token", try_player_token)
    routes._start_player_sign_in(account, None)
    first, = routes._tasks
    routes._start_player_sign_in(account, None)
    second, = routes._tasks - {first}
    try:
        first_result.set_result(False)
        await first
        assert routes.snapshot(account)["playback"]["auto"] is True

        second.cancel()
        with pytest.raises(asyncio.CancelledError):
            await second
        assert routes.snapshot(account)["playback"]["auto"] is False
    finally:
        for task in (first, second):
            task.cancel()
        await asyncio.gather(first, second, return_exceptions=True)


@pytest.mark.parametrize("outcome", ["rejected", "spawn_error", "cancelled"])
async def test_status_reports_an_active_token_login_without_a_scheduled_attempt(
    client, signed_in, monkeypatch, outcome,
):
    lib = signed_in.librespot
    monkeypatch.setattr(lib, "config", dataclasses.replace(lib.config, librespot="librespot"))
    spawning = asyncio.Event()
    release = asyncio.Event()

    async def spawn(*args, **kwargs):
        spawning.set()
        await release.wait()
        if outcome == "spawn_error":
            raise OSError("player unavailable")
        stderr = asyncio.StreamReader()
        stderr.feed_eof()
        return SimpleNamespace(returncode=1, stderr=stderr)

    monkeypatch.setattr(asyncio, "create_subprocess_exec", spawn)

    async def playback_status():
        response = await client.get("/setup/status")
        assert response.status == 200
        return (await response.json())["playback"]

    task = asyncio.create_task(lib.login_with_token("test-token"))
    try:
        await asyncio.wait_for(spawning.wait(), timeout=2)
        busy = await playback_status()
        assert (busy["status"], busy["auto"]) == ("logging_in", True)

        if outcome == "cancelled":
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
        else:
            release.set()
            if outcome == "spawn_error":
                with pytest.raises(OSError, match="player unavailable"):
                    await task
            else:
                assert await task is False
        finished = await playback_status()
        assert finished["status"] == ("needs_login" if outcome == "rejected" else "error")
        assert finished["auto"] is False

        # Manual OAuth also uses logging_in, but the page still needs approval.
        lib.status = "logging_in"
        assert (await playback_status())["auto"] is False
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)

