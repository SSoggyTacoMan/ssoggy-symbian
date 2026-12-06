"""Tapping a song on the phone's Queue page jumps to it."""

import asyncio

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


async def test_overlapping_jumps_read_the_queue_after_the_first_finishes(signed_in, monkeypatch):
    commands = signed_in.commands
    upcoming = [{"uri": song(i)} for i in (1, 2, 3)]
    skipping = asyncio.Event()
    release = asyncio.Event()
    queue_reads = []

    async def queue():
        queue_reads.append([item["uri"] for item in upcoming])
        return {"items": upcoming[:]}

    async def request(method, path):
        assert (method, path) == ("POST", "/me/player/next")
        if not skipping.is_set():
            skipping.set()
            await release.wait()
        upcoming.pop(0)

    monkeypatch.setattr(commands.api, "queue", queue)
    monkeypatch.setattr(commands.api, "request", request)
    first = asyncio.create_task(commands.op_skip_to({"uri": song(2), "index": 1}))
    await skipping.wait()
    second = asyncio.create_task(commands.op_skip_to({"uri": song(3), "index": 2}))
    await asyncio.sleep(0)
    release.set()
    assert await asyncio.gather(first, second) == [{"skipped": 2}, {"skipped": 1}]
    assert queue_reads == [[song(1), song(2), song(3)], [song(3)]]
