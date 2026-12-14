"""Replay (F1): plays filed per month from Spotify's recently played, summed per period."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime

from symspot_relay.replay import (
    KEEP_MONTHS,
    ReplayLog,
    listened_ms,
    parse_played_at,
    period_start,
)

from .conftest import sp_track


def played(n: int, at: str, artist: str = "Artist", artist_id: str = "a" * 22, album: str = "alb") -> dict:
    t = sp_track(n, album)
    t["artists"] = [{"id": artist_id, "name": artist}]
    return {"track": t, "played_at": at}


def at(text: str) -> datetime:
    return parse_played_at(text)


class FakeApi:
    def __init__(self, items=None):
        self.items = items or []
        self.calls = []

    async def get(self, path, **params):
        self.calls.append(path)
        if path == "/me/player/recently-played":
            return {"items": self.items}
        return None


def log_at(tmp_path, now: str = "2026-12-07T12:00:00Z", items=None) -> ReplayLog:
    return ReplayLog(tmp_path / "replay", FakeApi(items), clock=lambda: at(now).timestamp())


# --- listened_ms ------------------------------------------------------------

def test_listened_is_capped_by_song_length_and_gap():
    end = at("2026-12-07T08:10:00Z")
    assert listened_ms(None, end, 200_000) == 200_000  # nothing to compare with
    assert listened_ms(at("2026-12-07T08:00:00Z"), end, 200_000) == 200_000  # long gap: whole song
    assert listened_ms(at("2026-12-07T08:09:00Z"), end, 200_000) == 60_000  # skipped after a minute
    # Spotify only lists a song after 30 s, so a tiny gap still counts 30 s.
    assert listened_ms(at("2026-12-07T08:09:55Z"), end, 200_000) == 30_000
    assert listened_ms(at("2026-12-07T08:09:55Z"), end, 20_000) == 20_000  # never past the song


# --- filing -------------------------------------------------------------------

def test_add_files_by_month_once_each(tmp_path):
    log = log_at(tmp_path)
    items = [
        played(2, "2026-12-01T00:05:00Z"),
        played(1, "2026-11-30T23:58:00Z"),
    ]
    assert log.add(items) == 2
    assert log.months() == ["2026-11", "2026-12"]
    assert log.add(items) == 0  # the same list again adds nothing
    dec = log.read_month("2026-12")
    assert [p["name"] for p in dec] == ["Song 2"]
    # Song 2 stopped 7 min after Song 1: its whole length fits in the gap.
    assert dec[0]["ms"] == 200_002
    # Newer plays append; older-than-newest ones are already filed.
    assert log.add([played(3, "2026-12-01T00:06:00Z"), played(1, "2026-11-30T23:58:00Z")]) == 1
    assert log.read_month("2026-12")[-1]["ms"] == 60_000


def test_add_skips_broken_items(tmp_path):
    log = log_at(tmp_path)
    assert log.add([{"track": None, "played_at": "2026-12-01T00:00:00Z"},
                    {"track": sp_track(1), "played_at": "not a time"}]) == 0
    assert log.months() == []


def test_month_files_are_private_json(tmp_path):
    log = log_at(tmp_path)
    log.add([played(1, "2026-12-01T00:05:00Z")])
    path = tmp_path / "replay" / "2026-12.json"
    assert json.loads(path.read_text())["version"] == 1
    assert path.stat().st_mode & 0o077 == 0


def test_old_months_are_pruned(tmp_path):
    log = log_at(tmp_path)
    folder = tmp_path / "replay"
    folder.mkdir()
    for i in range(KEEP_MONTHS + 2):
        y, m = divmod(i, 12)
        (folder / f"{2020 + y}-{m + 1:02d}.json").write_text('{"plays": []}')
    log.add([played(1, "2026-12-01T00:05:00Z")])
    months = log.months()
    assert len(months) == KEEP_MONTHS
    assert months[-1] == "2026-12"
    assert "2020-01" not in months


async def test_sync_is_throttled_unless_forced(tmp_path):
    log = log_at(tmp_path, items=[played(1, "2026-12-01T00:05:00Z")])
    assert await log.sync() == 1
    assert await log.sync() == 0
    assert log.api.calls == ["/me/player/recently-played"]
    await log.sync(force=True)
    assert len(log.api.calls) == 2


async def test_stop_ends_the_sync_loop(tmp_path):
    log = log_at(tmp_path)
    log.api.auth = type("Auth", (), {"signed_in": False})()
    log.start()
    task = log._task
    await log.stop()
    assert task.done()
    assert log._task is None
    await log.stop()  # a second stop is harmless


# --- summary ------------------------------------------------------------------

def test_period_start():
    sunday = date(2026, 12, 6)
    assert period_start("week", sunday) == date(2026, 11, 30)  # weeks start on Monday
    assert period_start("month", sunday) == date(2026, 12, 1)
    assert period_start("year", sunday) == date(2026, 1, 1)
    assert period_start("all", sunday) is None


def test_summary_tops_and_totals(tmp_path):
    log = log_at(tmp_path)
    log.add([
        played(1, "2026-12-07T08:00:00Z", "Big", "b" * 22, "albumone"),
        played(1, "2026-12-07T08:10:00Z", "Big", "b" * 22, "albumone"),
        played(2, "2026-12-07T08:20:00Z", "Big", "b" * 22, "albumone"),
        played(3, "2026-12-07T08:21:00Z", "Small", "s" * 22, "albumtwo"),  # skipped after 1 min
        played(9, "2026-10-01T08:00:00Z", "Old", "o" * 22, "albumold"),  # outside this month
    ])
    month = log.summary("month")
    assert month["label"] == "December 2026"
    counts = {k: month[k] for k in ("plays", "songs", "artists", "albums")}
    assert counts == {"plays": 4, "songs": 3, "artists": 2, "albums": 2}
    assert month["minutes"] == (200_001 * 2 + 200_002 + 60_000) // 60_000
    assert [s["name"] for s in month["top_songs"]] == ["Song 1", "Song 2", "Song 3"]
    assert month["top_songs"][0]["plays"] == 2
    assert month["top_songs"][0]["kind"] == "track"
    assert [a["name"] for a in month["top_artists"]] == ["Big", "Small"]
    assert month["top_artists"][0]["uri"] == "spotify:artist:" + "b" * 22
    assert month["top_albums"][0]["id"] == "albumone".ljust(22, "x")
    assert month["since"] == "10/26"
    assert log.summary("all")["plays"] == 5
    assert log.summary("year")["plays"] == 5
    assert log.summary("week")["plays"] == 4


def test_summary_uses_the_phones_time_zone(tmp_path):
    # 23:30 UTC on Nov 30 is already Dec 1 in UTC+1.
    log = log_at(tmp_path, now="2026-12-01T12:00:00Z")
    log.add([played(1, "2026-11-30T23:30:00Z")])
    assert log.summary("month", tz_minutes=0)["plays"] == 0
    assert log.summary("month", tz_minutes=60)["plays"] == 1


def test_empty_summary(tmp_path):
    body = log_at(tmp_path).summary("week")
    assert body["minutes"] == 0
    assert body["top_songs"] == []
    assert body["since"] == ""


# --- endpoint -------------------------------------------------------------------

async def test_replay_endpoint(client, auth_headers, signed_in, spotify, services):
    now = datetime.now(UTC)
    stamp = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    spotify.recent = [played(4, stamp)]
    resp = await client.get("/v1/replay?period=week&tz=60", headers=auth_headers)
    assert resp.status == 200
    body = await resp.json()
    assert body["plays"] == 1
    assert body["stale"] is False
    assert body["top_songs"][0]["name"] == "Song 4"
    # The artist picture lookup may fail (the fake has no /artists): no picture, no error.
    assert body["top_artists"][0]["img"] == ""
    assert (services.main.config.config_dir / "replay" / f"{now:%Y-%m}.json").exists()


async def test_replay_endpoint_without_spotify_answers_from_disk(client, auth_headers, services):
    resp = await client.get("/v1/replay?period=all", headers=auth_headers)
    assert resp.status == 200
    body = await resp.json()
    assert body["stale"] is True
    assert body["plays"] == 0


async def test_replay_endpoint_checks_input(client, auth_headers):
    assert (await client.get("/v1/replay?period=decade", headers=auth_headers)).status == 400
    assert (await client.get("/v1/replay?tz=east", headers=auth_headers)).status == 400


async def test_replay_needs_pairing(client):
    assert (await client.get("/v1/replay")).status == 401


# --- review fixes -----------------------------------------------------------------

async def test_failed_filing_is_retried_at_once(tmp_path, monkeypatch):
    log = log_at(tmp_path, items=[played(1, "2026-12-01T00:05:00Z")])

    def broken(month, plays):
        raise OSError("disk full")

    monkeypatch.setattr(log, "_write_month", broken)
    try:
        await log.sync()
    except OSError:
        pass
    monkeypatch.undo()
    # Not throttled: the failed batch didn't count as a sync.
    assert await log.sync() == 1


async def test_stop_waits_for_a_batch_being_filed(tmp_path):
    import asyncio
    import threading

    log = log_at(tmp_path, items=[played(1, "2026-12-01T00:05:00Z")])
    release = threading.Event()
    real_add = log._add

    def slow_add(items):
        release.wait(5)
        return real_add(items)

    log._add = slow_add
    syncing = asyncio.create_task(log.sync(force=True))
    await asyncio.sleep(0.05)  # the batch is now in its worker thread
    syncing.cancel()
    stopping = asyncio.create_task(log.stop())
    await asyncio.sleep(0.05)
    assert not stopping.done()  # still waiting for the write
    release.set()
    await stopping
    assert log.months() == ["2026-12"]  # written before stop() returned


async def test_a_cancelled_stop_can_be_retried(tmp_path):
    import asyncio
    import threading

    import pytest

    log = log_at(tmp_path, items=[played(1, "2026-12-01T00:05:00Z")])
    release = threading.Event()
    real_add = log._add

    def slow_add(items):
        release.wait(5)
        return real_add(items)

    log._add = slow_add
    syncing = asyncio.create_task(log.sync(force=True))
    await asyncio.sleep(0.05)  # the batch is now in its worker thread
    syncing.cancel()
    first = asyncio.create_task(log.stop())
    await asyncio.sleep(0.05)
    first.cancel()
    with pytest.raises(asyncio.CancelledError):
        await first  # the cancel of stop() itself gets through
    second = asyncio.create_task(log.stop())
    await asyncio.sleep(0.05)
    assert not second.done()  # still waiting for the same write
    release.set()
    await second
    assert log.months() == ["2026-12"]

def test_since_is_in_the_phones_time_zone(tmp_path):
    log = log_at(tmp_path)
    log.add([played(1, "2026-11-30T23:30:00Z")])
    assert log.summary("all", tz_minutes=0)["since"] == "11/26"
    assert log.summary("all", tz_minutes=60)["since"] == "12/26"


def test_local_files_count_but_are_not_playable(tmp_path):
    log = log_at(tmp_path)
    item = played(1, "2026-12-07T08:00:00Z")
    item["track"].update(id=None, uri="spotify:local:Artist:Album:Song+1:200", is_local=True)
    log.add([item, played(2, "2026-12-07T08:10:00Z")])
    rows = {r["name"]: r for r in log.summary("month")["top_songs"]}
    assert rows["Song 1"]["playable"] is False
    assert rows["Song 1"]["local"] is True
    assert rows["Song 2"]["playable"] is True


async def test_stop_waits_for_a_sync_still_asking_spotify(tmp_path):
    import asyncio

    log = log_at(tmp_path)
    answer = asyncio.Event()

    async def slow_get(path, **params):
        await answer.wait()
        return {"items": [played(1, "2026-12-01T00:05:00Z")]}

    log.api.get = slow_get
    request = asyncio.create_task(log.sync(force=True))  # a phone's /v1/replay
    await asyncio.sleep(0.01)
    stopping = asyncio.create_task(log.stop())
    await asyncio.sleep(0.01)
    assert not stopping.done()  # waits for the request
    answer.set()
    await stopping
    assert await request == 0  # it saw the stop and filed nothing
    assert log.months() == []
    assert await log.sync(force=True) == 0  # and nothing after the stop
