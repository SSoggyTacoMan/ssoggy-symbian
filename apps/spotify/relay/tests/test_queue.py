"""Tapping a song on the phone's Queue page jumps to it."""

import pytest

from .conftest import sp_track


def song(n):
    return f"spotify:track:{n:022d}"


async def skip_to(client, headers, uri, index):
    resp = await client.post("/v1/cmd", json={"op": "skip_to", "uri": uri, "index": index}, headers=headers)
    return resp.status, await resp.json()


def nexts(spotify):
    return len([c for c in spotify.calls if c[:2] == ("POST", "/me/player/next")])


async def test_jump_skips_to_the_song(client, auth_headers, signed_in, spotify):
    spotify.queue = [sp_track(1), sp_track(2), sp_track(3)]
    status, body = await skip_to(client, auth_headers, song(3), 2)
    assert status == 200 and body["skipped"] == 3
    assert nexts(spotify) == 3
    assert signed_in.hub.state["track"]["uri"] == song(3)  # shown at once


async def test_a_moved_song_is_found_again(client, auth_headers, signed_in, spotify):
    # The phone saw song 3 fourth; one song has played since.
    spotify.queue = [sp_track(1), sp_track(3), sp_track(4)]
    status, body = await skip_to(client, auth_headers, song(3), 3)
    assert status == 200 and body["skipped"] == 2


async def test_repeated_song_picks_the_one_the_phone_showed(client, auth_headers, signed_in, spotify):
    spotify.queue = [sp_track(5), sp_track(1), sp_track(2), sp_track(5)]
    _, body = await skip_to(client, auth_headers, song(5), 3)
    assert body["skipped"] == 4


async def test_gone_song_does_nothing(client, auth_headers, signed_in, spotify):
    spotify.queue = [sp_track(1)]
    status, body = await skip_to(client, auth_headers, song(9), 0)
    assert status == 400 and body["error"] == "not_in_queue"
    assert nexts(spotify) == 0


async def test_only_looks_a_little_way_ahead(client, auth_headers, signed_in, spotify):
    spotify.queue = [sp_track(i) for i in range(1, 30)]
    status, _ = await skip_to(client, auth_headers, song(25), 24)
    assert status == 400
    assert nexts(spotify) == 0


@pytest.mark.parametrize("uri", ["", "spotify:track:x/../me", 5])
async def test_bad_uri(client, auth_headers, signed_in, spotify, uri):
    status, _ = await skip_to(client, auth_headers, uri, 0)
    assert status == 400
