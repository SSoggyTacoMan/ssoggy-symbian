"""Editing playlists from the phone: add, remove, and make new ones."""

from unittest.mock import Mock

import pytest
from aiohttp import ClientConnectionError

from symspot_relay.auth import SCOPES
from symspot_relay.webapi import ApiError

SONG = "spotify:track:" + "1" * 22
MINE = "p" * 22


# --- playlists ----------------------------------------------------------------------
async def cmd(client, headers, **body):
    resp = await client.post("/v1/cmd", json=body, headers=headers)
    return resp.status, await resp.json()


async def test_add_to_playlist(client, auth_headers, signed_in, spotify):
    status, body = await cmd(client, auth_headers, op="playlist_add", playlist=MINE, uri=SONG)
    assert status == 200 and body["added"] == 1
    call = [c for c in spotify.calls if c[0] == "POST" and c[1] == f"/playlists/{MINE}/items"][-1]
    assert call[2]["_body"] == {"uris": [SONG]}


async def test_add_accepts_a_playlist_uri(client, auth_headers, signed_in, spotify):
    status, _ = await cmd(client, auth_headers, op="playlist_add", playlist=f"spotify:playlist:{MINE}", uri=SONG)
    assert status == 200


async def test_remove_from_playlist(client, auth_headers, signed_in, spotify):
    status, body = await cmd(client, auth_headers, op="playlist_remove", playlist=MINE, uris=[SONG])
    assert status == 200 and body["removed"] == 1
    call = [c for c in spotify.calls if c[0] == "DELETE" and c[1] == f"/playlists/{MINE}/items"][-1]
    assert call[2]["_body"] == {"items": [{"uri": SONG}]}


async def test_create_playlist_with_a_first_song(client, auth_headers, signed_in, spotify):
    status, body = await cmd(client, auth_headers, op="playlist_create", name="  Road trip ", uri=SONG)
    assert status == 200
    assert body["playlist"]["id"] == "n" * 22 and body["playlist"]["mine"] is True
    create = [c for c in spotify.calls if c[:2] == ("POST", "/me/playlists")][-1]
    assert create[2]["_body"] == {"name": "Road trip", "public": False}
    add = [c for c in spotify.calls if c[:2] == ("POST", f"/playlists/{'n' * 22}/items")][-1]
    assert add[2]["_body"] == {"uris": [SONG]}


@pytest.mark.parametrize("body", [
    {"op": "playlist_add", "playlist": MINE, "uri": "spotify:album:" + "a" * 22},  # not a song
    {"op": "playlist_add", "playlist": "../me", "uri": SONG},
    {"op": "playlist_add", "playlist": MINE},
    {"op": "playlist_create", "name": "   "},
])
async def test_playlist_commands_check_their_input(client, auth_headers, signed_in, spotify, body):
    resp = await client.post("/v1/cmd", json=body, headers=auth_headers)
    assert resp.status == 400
    assert not any(c[0] in ("POST", "DELETE") and "playlists" in c[1] for c in spotify.calls)


async def test_old_sign_in_is_told_to_sign_in_again(client, auth_headers, signed_in, spotify):
    signed_in.auth.tokens.save({"refresh_token": "refresh-0", "access_token": "access-9",
                                "expires_at": 9e12, "scope": "playlist-read-private streaming"})
    spotify.fail_next[f"POST /playlists/{MINE}/items"] = (403, {"error": {"status": 403, "message": "Insufficient client scope"}})
    status, body = await cmd(client, auth_headers, op="playlist_add", playlist=MINE, uri=SONG)
    assert status == 400 and body["error"] == "needs_new_sign_in"


async def test_playlist_change_clears_the_browse_cache(client, auth_headers, signed_in, spotify):
    def listings():
        return len([c for c in spotify.calls if c[0] == "GET" and c[1] == f"/playlists/{MINE}/items"])

    await client.get(f"/v1/playlist/{MINE}", headers=auth_headers)
    await client.get(f"/v1/playlist/{MINE}", headers=auth_headers)
    assert listings() == 1  # cached
    await cmd(client, auth_headers, op="playlist_add", playlist=MINE, uri=SONG)
    await client.get(f"/v1/playlist/{MINE}", headers=auth_headers)
    assert listings() == 2  # the change shows at once


def test_missing_scopes(signed_in):
    signed_in.auth.tokens.save({"refresh_token": "r", "scope": " ".join(s for s in SCOPES if "modify" not in s)})
    assert set(signed_in.auth.missing_scopes()) == {
        "playlist-modify-public", "playlist-modify-private", "user-modify-playback-state", "user-library-modify"}
    signed_in.auth.tokens.save({"refresh_token": "r", "scope": " ".join(SCOPES)})
    assert signed_in.auth.missing_scopes() == []
    signed_in.auth.tokens.save({})
    assert signed_in.auth.missing_scopes() == []  # not signed in: nothing to add


async def test_failed_first_add_returns_created_playlist_and_clears_cache(
    client, auth_headers, signed_in, spotify,
):
    await client.get("/v1/playlists", headers=auth_headers)
    created = "n" * 22
    add_path = f"/playlists/{created}/items"
    spotify.fail_next[f"POST {add_path}"] = (503, {})
    status, body = await cmd(client, auth_headers, op="playlist_create", name="New", uri=SONG)
    assert status == 200 and body["ok"]
    assert body["playlist"]["id"] == created and body["add_error"]["code"] == "spotify_error"
    await client.get("/v1/playlists", headers=auth_headers)
    assert sum(c[:2] == ("GET", "/me/playlists") for c in spotify.calls) == 2
    assert sum(c[:2] == ("POST", add_path) for c in spotify.calls) == 1

    status, body = await cmd(client, auth_headers, op="playlist_add", playlist=created, uri=SONG)
    assert status == 200 and body["added"] == 1
    assert sum(c[:2] == ("POST", "/me/playlists") for c in spotify.calls) == 1
    assert sum(c[:2] == ("POST", add_path) for c in spotify.calls) == 2


@pytest.mark.parametrize("failure", [503, 429])
async def test_playlist_create_only_retries_rate_limit(client, auth_headers, signed_in, spotify, failure):
    spotify.fail_next["POST /me/playlists"] = (failure, {})
    status, _ = await cmd(client, auth_headers, op="playlist_create", name="New")
    assert status == (200 if failure == 429 else 400)
    assert sum(c[:2] == ("POST", "/me/playlists") for c in spotify.calls) == (2 if failure == 429 else 1)


async def test_playlist_add_does_not_retry_lost_response(signed_in, monkeypatch):
    session = Mock()
    session.request.side_effect = ClientConnectionError("response lost")
    await signed_in.auth.access_token()
    monkeypatch.setattr(signed_in.api, "_session_getter", lambda: session)
    with pytest.raises(ApiError, match="network"):
        await signed_in.api.playlist_add(MINE, [SONG])
    session.request.assert_called_once()
