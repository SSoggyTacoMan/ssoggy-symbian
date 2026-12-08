"""GET /v1/history: recently played songs (BitChord's HistoryScreen)."""

from __future__ import annotations

from .conftest import sp_track


def played(n: int, at: str) -> dict:
    return {"track": sp_track(n), "played_at": at}


async def test_history_lists_songs_newest_first(client, auth_headers, signed_in, spotify):
    spotify.recent = [
        played(3, "2026-12-07T08:03:00Z"),
        played(3, "2026-12-07T08:00:00Z"),  # the same song again, back to back
        played(2, "2026-12-07T07:55:00Z"),
        played(3, "2026-12-07T07:50:00Z"),  # again, but not back to back
    ]
    resp = await client.get("/v1/history", headers=auth_headers)
    assert resp.status == 200
    body = await resp.json()
    assert [r["name"] for r in body["items"]] == ["Song 3", "Song 2", "Song 3"]
    first = body["items"][0]
    assert first["kind"] == "track" and first["played_at"] == "2026-12-07T08:03:00Z"
    assert body["next"] is None and body["total"] == 3
    asked = [c for c in spotify.calls if c[1] == "/me/player/recently-played"][-1]
    assert asked[2]["limit"] == "50"


async def test_history_skips_broken_rows(client, auth_headers, signed_in, spotify):
    spotify.recent = [{"track": None, "played_at": "x"}, played(1, "y")]
    body = await (await client.get("/v1/history", headers=auth_headers)).json()
    assert [r["name"] for r in body["items"]] == ["Song 1"]


async def test_history_needs_pairing(client):
    assert (await client.get("/v1/history")).status == 401
