"""Streaming quality, buffer settings and stream stats (quality plan S3)."""

from __future__ import annotations

import pytest

from symspot_relay import quality
from symspot_relay.api import _with_bitrate
from symspot_relay.audio import BYTES_PER_SECOND, AudioHub
from symspot_relay.store import JsonStore


class FakeTime:
    def __init__(self) -> None:
        self.now = 1000.0
        self.slept: list[float] = []

    def clock(self) -> float:
        return self.now

    async def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.now += seconds


@pytest.mark.parametrize(
    ("q", "remote", "fmt", "kbps"),
    [("auto", False, "pcm", 1411), ("auto", True, "mp3", 160), ("high", False, "pcm", 1411),
     ("high", True, "mp3", 320), ("low", False, "mp3", 128), ("low", True, "mp3", 128)],
)
def test_quality_means_a_format_per_connection(q, remote, fmt, kbps):
    choice = quality.resolve(q, remote)
    assert (choice.fmt, choice.kbps) == (fmt, kbps)


def test_data_estimate_is_one_plain_line():
    assert quality.resolve("auto", True).estimate() == "about 72 MB per hour"
    assert quality.resolve("low", True).estimate() == "about 58 MB per hour"


def test_settings_are_clamped_and_unknown_values_fall_back():
    s = quality.QualitySettings.from_dict({"quality": "ultra", "lead_s": 99, "max_behind_s": "nan"})
    assert (s.quality, s.lead_s, s.max_behind_s) == ("auto", 6.0, 8.0)
    s = quality.QualitySettings.from_dict({"lead_s": 0.2, "max_behind_s": 1})
    assert (s.lead_s, s.max_behind_s) == (1.0, 4.0)


def test_store_keeps_only_known_keys(tmp_path):
    store = quality.QualityStore(JsonStore(tmp_path / "quality.json"))
    store.set({"quality": "low", "token": "nope"})
    assert store.get().quality == "low"
    assert "token" not in (tmp_path / "quality.json").read_text()


def test_bitrate_only_from_the_offered_list():
    assert quality.bitrate_args("mp3", 320) == ["-b:a", "320k"]
    assert quality.bitrate_args("mp3", 999) == []
    assert quality.bitrate_args("aac", 64) == []  # HE-AAC 64 isn't offered (needs libfdk_aac)
    codec = ["-c:a", "libmp3lame", "-b:a", "160k", "-f", "mp3"]
    assert _with_bitrate(codec, ["-b:a", "320k"]) == ["-c:a", "libmp3lame", "-b:a", "320k", "-f", "mp3"]
    assert _with_bitrate(codec, []) == codec


async def test_quality_route_round_trip_applies_buffers(client, auth_headers, services):
    body = await (await client.get("/v1/quality", headers=auth_headers)).json()
    assert body["quality"] == "auto" and body["format"] == "pcm"  # the test client is on loopback
    resp = await client.post("/v1/quality", json={"quality": "low", "lead_s": 3.5, "max_behind_s": 12},
                             headers=auth_headers)
    body = await resp.json()
    assert (body["format"], body["kbps"], body["lead_s"]) == ("mp3", 128, 3.5)
    assert services.main.audio.lead == 3.5
    assert services.main.audio.max_behind == 12.0


async def test_quality_route_refuses_bad_input(client, auth_headers):
    assert (await client.post("/v1/quality", json={"quality": "best"}, headers=auth_headers)).status == 400
    assert (await client.post("/v1/quality", json=[1], headers=auth_headers)).status == 400
    assert (await client.get("/v1/quality")).status == 401


async def test_auto_is_mp3_behind_nginx(client, auth_headers):
    headers = {**auth_headers, "X-Forwarded-For": "203.0.113.9"}
    body = await (await client.get("/v1/quality", headers=headers)).json()
    assert (body["format"], body["kbps"]) == ("mp3", 160)


async def test_state_carries_stream_stats(client, auth_headers):
    state = await (await client.get("/v1/state?wait=0", headers=auth_headers)).json()
    stream = state["stream"]
    assert stream["clients"] == 0 and stream["degraded"] == ""
    assert stream["lead_s"] == 2.0


async def test_stream_rejects_a_bitrate_that_is_not_a_number(client, auth_headers):
    resp = await client.get("/v1/stream?fmt=mp3&br=lots", headers=auth_headers)
    assert resp.status == 400


async def test_hub_uses_its_own_lead_and_counts_drops():
    t = FakeTime()
    hub = AudioHub(clock=t.clock, sleep=t.sleep)
    hub.configure(lead=1.0, max_behind=4.0)
    second = b"\0" * BYTES_PER_SECOND
    await hub.feed(second)
    assert t.slept == []          # the first `lead` second goes straight through
    await hub.feed(second)
    assert t.slept == [1.0]       # then reading is paced to the clock
    slow = hub.connect("mp3", 160)
    for _ in range(6):            # nobody reads: it falls behind and is dropped
        await hub.feed(second)
    assert slow.closed and slow.fell_behind
    t.now = hub.last_data  # audio still flowing
    stats = hub.stats(playing_here=True)
    assert stats["dropped_behind"] == 1
    assert stats["degraded"] == "no_listener"  # it was the only one
    fresh = hub.connect("aac", 96)
    stats = hub.stats(playing_here=False)
    assert (stats["format"], stats["kbps"], stats["degraded"]) == ("aac", 96, "fell_behind")
    t.now += 31
    assert hub.stats(playing_here=False)["degraded"] == ""
    hub.disconnect(fresh)


async def test_startup_burst_stays_within_max_behind():
    t = FakeTime()
    hub = AudioHub(clock=t.clock, sleep=t.sleep)
    hub.configure(lead=6.0, max_behind=4.0)
    seconds = [bytes([n]) * BYTES_PER_SECOND for n in range(6)]
    for second in seconds:
        await hub.feed(second)
    client = hub.connect()
    assert not client.closed
    assert client.queued_bytes <= 4 * BYTES_PER_SECOND
    # The preload is the newest suffix, continuous with the live chunks that follow.
    parts = []
    while client.queued_bytes:
        parts.append(await client.get())
    assert b"".join(parts) == b"".join(seconds[2:])


async def test_no_audio_while_playing_here_is_degraded():
    t = FakeTime()
    hub = AudioHub(clock=t.clock, sleep=t.sleep)
    hub.connect()
    assert hub.stats(playing_here=True)["degraded"] == "no_audio"
    assert hub.stats(playing_here=False)["degraded"] == ""
