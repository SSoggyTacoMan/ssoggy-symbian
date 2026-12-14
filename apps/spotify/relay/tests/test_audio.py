"""Live audio: real-time pacing, the start-up burst, epochs and the stream route."""

import asyncio

from symspot_relay.audio import BYTES_PER_SECOND, LEAD, AudioHub
from symspot_relay.config import Config
from symspot_relay.librespot import Librespot
from symspot_relay.state import StateHub


class FakeTime:
    def __init__(self) -> None:
        self.now = 1000.0
        self.slept: list[float] = []

    def clock(self) -> float:
        return self.now

    async def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.now += seconds


def second() -> bytes:
    return b"\x01\x00" * (BYTES_PER_SECOND // 2)


async def test_feed_is_paced_to_real_time_with_lead():
    t = FakeTime()
    hub = AudioHub(clock=t.clock, sleep=t.sleep)
    for _ in range(int(LEAD)):
        await hub.feed(second())
    assert t.slept == []  # the first LEAD seconds go straight through
    await hub.feed(second())
    assert abs(sum(t.slept) - 1.0) < 1e-6  # then one second of audio per second


async def test_new_client_gets_the_lead_burst_then_live_audio():
    t = FakeTime()
    hub = AudioHub(clock=t.clock, sleep=t.sleep)
    await hub.feed(second())
    await hub.feed(second())
    client = hub.connect()
    assert client.queued_bytes == 2 * BYTES_PER_SECOND
    await hub.feed(second())
    assert client.queued_bytes == 3 * BYTES_PER_SECOND


async def test_partial_frames_are_held_back():
    hub = AudioHub(clock=FakeTime().clock, sleep=FakeTime().sleep)
    client = hub.connect()
    await hub.feed(b"\x00\x01\x02")  # less than one 4-byte frame
    assert client.queued_bytes == 0
    await hub.feed(b"\x03\x04\x05\x06\x07")
    assert client.queued_bytes == 8


async def test_epoch_drops_audio_and_ends_streams():
    t = FakeTime()
    hub = AudioHub(clock=t.clock, sleep=t.sleep)
    await hub.feed(second())
    client = hub.connect()
    hub.new_epoch("test")
    assert client.closed and hub.connect().queued_bytes == 0


async def test_slow_client_is_dropped():
    t = FakeTime()
    hub = AudioHub(clock=t.clock, sleep=t.sleep)
    client = hub.connect()
    for _ in range(10):
        await hub.feed(second())
    assert client.closed and client not in hub.clients


def make_player(tmp_path):
    hub = StateHub()
    audio = AudioHub()
    cfg = Config(config_dir=tmp_path, cache_dir=tmp_path, librespot=None)
    return Librespot(cfg, audio, hub, None, "http://127.0.0.1:1/x"), audio, hub


async def test_begin_login_holds_the_watcher_task(tmp_path, monkeypatch):
    """begin_login spawns librespot and watches its output for the sign-in URL; the
    watcher task must be strongly held (a bare create_task can be GC'd mid-run,
    losing the URL)."""
    player, _, _ = make_player(tmp_path)
    object.__setattr__(player.config, "librespot", "/fake/librespot")  # frozen dataclass

    class FakeStream:
        def __init__(self, lines):
            self._lines = list(lines)

        async def readline(self):
            if self._lines:
                return self._lines.pop(0)
            await asyncio.sleep(3600)   # no more output
            return b""

    class FakeProc:
        def __init__(self):
            self.stdout = FakeStream([b"some log line\n", b"Browse to: https://open.spotify.com/abc\n"])
            self.stderr = FakeStream([])
            self.returncode = None

        def terminate(self):
            self.returncode = 0

        def kill(self):
            self.returncode = 0

        async def wait(self):
            await asyncio.sleep(3600)

    async def fake_exec(*a, **k):
        return FakeProc()

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec)
    url = await player.begin_login()
    assert url == "https://open.spotify.com/abc"
    held = [t for t in player._bg if not t.done()]
    assert held, "the login watcher task is not held anywhere"
    for t in list(player._bg):
        t.cancel()


async def test_skip_elsewhere_bumps_epoch(tmp_path):
    player, audio, hub = make_player(tmp_path)
    await player.on_event({"PLAYER_EVENT": "loading"})
    assert audio.epoch == 1 and hub.state["epoch"] == 1


async def test_natural_track_change_keeps_epoch(tmp_path):
    player, audio, _ = make_player(tmp_path)
    await player.on_event({"PLAYER_EVENT": "end_of_track"})
    await player.on_event({"PLAYER_EVENT": "loading"})
    assert audio.epoch == 0


async def test_phone_skip_is_not_flushed_twice(tmp_path):
    player, audio, _ = make_player(tmp_path)
    player.command_flush("next")
    await player.on_event({"PLAYER_EVENT": "loading"})
    assert audio.epoch == 1


async def test_events_update_state_quickly(tmp_path):
    player, _, hub = make_player(tmp_path)
    await player.on_event(
        {
            "PLAYER_EVENT": "track_changed",
            "URI": "spotify:track:" + "1" * 22,
            "NAME": "Song",
            "ARTISTS": "A\nB",
            "COVERS": "https://i.scdn.co/s\nhttps://i.scdn.co/m\nhttps://i.scdn.co/l",
            "DURATION_MS": "1234",
        }
    )
    assert hub.state["track"]["artists"] == "A, B"
    assert hub.state["track"]["img"] == "https://i.scdn.co/m"
    await player.on_event({"PLAYER_EVENT": "paused", "POSITION_MS": "5000"})
    assert hub.state["playing"] is False and hub.state["pos_ms"] == 5000
    await player.on_event({"PLAYER_EVENT": "session_connected"})
    assert hub.state["phone"]["status"] == "ready"


async def test_hook_endpoint_needs_key(client, services):
    resp = await client.post("/internal/event", json={"PLAYER_EVENT": "playing"})
    assert resp.status == 403
    resp = await client.post(
        "/internal/event",
        json={"PLAYER_EVENT": "session_connected"},
        headers={"X-Hook-Key": services.main.librespot.hook_key},
    )
    assert resp.status == 204 and services.main.librespot.status == "ready"


async def test_stream_route_sends_pcm_and_ends_on_epoch(client, services, token):
    resp = await client.get("/v1/stream", params={"t": token})
    assert resp.status == 200
    assert resp.headers["X-Symspot-Format"] == "s16le;44100;2"
    assert resp.headers["X-Symspot-Epoch"] == "0"
    await services.main.audio.feed(b"\x01\x02\x03\x04" * 1000)
    data = await asyncio.wait_for(resp.content.read(4000), 2)
    assert data[:4] == b"\x01\x02\x03\x04"
    services.main.audio.new_epoch("test")
    rest = await asyncio.wait_for(resp.content.read(), 2)  # stream ends
    assert rest == b""
