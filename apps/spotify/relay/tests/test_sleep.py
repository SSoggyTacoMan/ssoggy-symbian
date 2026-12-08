"""Sleep timer (ported from BitChord's SleepTimer.kt): deadline, fade, end of song, cancel."""

from __future__ import annotations

import asyncio

import pytest

from symspot_relay import sleep as sleep_mod
from symspot_relay.sleep import FADE_MS, SleepTimer, fade_volume
from symspot_relay.state import StateHub, now_ms


class FakeClock:
    def __init__(self) -> None:
        self.t = 1000.0

    def __call__(self) -> float:
        return self.t

    def advance(self, seconds: float) -> None:
        self.t += seconds


class FakeCommands:
    """Records what the timer asked for, the way Commands.run() would get it."""

    def __init__(self, hub: StateHub) -> None:
        self.hub = hub
        self.calls: list[tuple[str, dict]] = []

    async def run(self, op: str, args: dict) -> dict:
        self.calls.append((op, dict(args)))
        if op == "pause":
            await self.hub.update(playing=False)
        if op == "volume":
            device = self.hub.state.get("device")
            if device:
                await self.hub.update(device=dict(device, volume=args["pct"]))
        return {"ok": True}

    def volumes(self) -> list[int]:
        return [a["pct"] for op, a in self.calls if op == "volume"]

    def pauses(self) -> int:
        return sum(1 for op, _ in self.calls if op == "pause")


TRACK = {"uri": "spotify:track:" + "1" * 22, "name": "Song", "ms": 200_000}


@pytest.fixture
async def rig():
    hub = StateHub()
    await hub.update(playing=True, device={"name": "N8", "volume": 60}, track=TRACK,
                     pos_ms=0, at_ms=now_ms())
    commands = FakeCommands(hub)
    clock = FakeClock()
    timer = SleepTimer(hub, commands, clock=clock)
    # Drive tick() by hand: no background loop, no real waiting.
    timer._run = lambda: None
    return hub, commands, clock, timer


def test_fade_curve():
    assert fade_volume(60, FADE_MS + 1) == 60
    assert fade_volume(60, FADE_MS) == 60
    assert fade_volume(60, FADE_MS / 2) == 30
    assert fade_volume(60, 0) == 0
    assert fade_volume(60, -5000) == 0


async def test_deadline_pauses_then_puts_volume_back(rig):
    hub, commands, clock, timer = rig
    await timer.start(15)
    assert hub.state["sleep"]["mode"] == "timer"
    assert hub.state["sleep"]["minutes"] == 15
    clock.advance(15 * 60 - 20)  # 20 s left: fading
    await timer.tick()
    assert commands.volumes() == [40]
    clock.advance(20)
    await timer.tick()
    assert commands.pauses() == 1
    # Paused first, then the starting volume restored.
    assert commands.calls[-2][0] == "pause"
    assert commands.volumes()[-1] == 60
    assert hub.state["sleep"] is None
    assert timer.mode is None


async def test_small_moves_send_nothing(rig):
    _hub, commands, clock, timer = rig
    await timer.start(1)
    clock.advance(60 - 20)
    await timer.tick()  # 40
    clock.advance(0.5)  # 19.5 s left → 39: under VOLUME_STEP
    await timer.tick()
    assert commands.volumes() == [40]
    clock.advance(1.5)  # 18 s left → 36
    await timer.tick()
    assert commands.volumes() == [40, 36]


async def test_no_fade_without_device_volume(rig):
    hub, commands, clock, timer = rig
    await hub.update(device={"name": "Speaker", "volume": None})
    await timer.start(1)
    clock.advance(50)
    await timer.tick()
    assert commands.volumes() == []
    clock.advance(10)
    await timer.tick()
    assert commands.pauses() == 1
    assert commands.volumes() == []


async def test_no_fade_while_paused_and_no_pause_needed(rig):
    hub, commands, clock, timer = rig
    await hub.update(playing=False)
    await timer.start(1)
    clock.advance(50)
    await timer.tick()
    assert commands.volumes() == []
    clock.advance(10)
    await timer.tick()
    assert commands.pauses() == 0
    assert hub.state["sleep"] is None


async def test_end_of_track_pauses_near_the_end(rig):
    hub, commands, _clock, timer = rig
    assert await timer.start_after_track()
    assert hub.state["sleep"] == {"mode": "track"}
    await hub.update(pos_ms=100_000, at_ms=now_ms())
    await timer.tick()
    assert commands.pauses() == 0
    await hub.update(pos_ms=199_700, at_ms=now_ms())
    await timer.tick()
    assert commands.pauses() == 1
    assert hub.state["sleep"] is None


async def test_end_of_track_pauses_at_once_if_the_song_changed(rig):
    hub, commands, _clock, timer = rig
    await timer.start_after_track()
    await hub.update(track=dict(TRACK, uri="spotify:track:" + "2" * 22), pos_ms=0, at_ms=now_ms())
    await timer.tick()
    assert commands.pauses() == 1


async def test_end_of_track_needs_a_song(rig):
    hub, _commands, _clock, timer = rig
    await hub.update(track=None)
    assert await timer.start_after_track() is False
    assert hub.state["sleep"] is None


async def test_cancel_mid_fade_restores_volume(rig):
    hub, commands, clock, timer = rig
    await timer.start(1)
    clock.advance(45)
    await timer.tick()
    assert commands.volumes() == [30]
    await timer.cancel()
    assert commands.volumes() == [30, 60]
    assert hub.state["sleep"] is None
    assert commands.pauses() == 0


async def test_new_timer_replaces_the_old_one(rig):
    hub, commands, clock, timer = rig
    await timer.start(1)
    clock.advance(45)
    await timer.tick()  # faded to 30
    await timer.start(30)
    assert commands.volumes() == [30, 60]  # the fade was undone
    assert hub.state["sleep"]["minutes"] == 30
    clock.advance(60)
    await timer.tick()
    assert commands.pauses() == 0


async def test_minutes_are_clamped(rig):
    _hub, _commands, clock, timer = rig
    await timer.start(10_000)
    assert timer.minutes == sleep_mod.MAX_MINUTES
    assert timer.deadline == clock() + sleep_mod.MAX_MINUTES * 60


async def test_loop_ends_itself_at_the_deadline(monkeypatch):
    """cancel() from inside the loop must not cancel its own task."""
    monkeypatch.setattr(sleep_mod, "TICK_S", 0.01)
    hub = StateHub()
    await hub.update(playing=True, device={"name": "N8", "volume": None}, track=TRACK)
    commands = FakeCommands(hub)
    clock = FakeClock()
    timer = SleepTimer(hub, commands, clock=clock)
    await timer.start(1)
    task = timer._task
    assert task is not None
    clock.advance(61)
    await asyncio.wait_for(task, 1.0)
    assert not task.cancelled()
    assert commands.pauses() == 1
    assert hub.state["sleep"] is None


# --- through the phone's API --------------------------------------------------


async def test_sleep_command(client, auth_headers, signed_in, spotify):
    resp = await client.post("/v1/cmd", json={"op": "sleep", "minutes": 30}, headers=auth_headers)
    body = await resp.json()
    assert resp.status == 200 and body["sleep"]["mode"] == "timer"
    state = await (await client.get("/v1/state", headers=auth_headers)).json()
    assert state["sleep"]["mode"] == "timer"
    ahead = state["sleep"]["ends_at_ms"] - now_ms()
    assert 29 * 60_000 < ahead <= 30 * 60_000

    resp = await client.post("/v1/cmd", json={"op": "sleep", "off": True}, headers=auth_headers)
    assert (await resp.json())["sleep"] is None
    state = await (await client.get("/v1/state", headers=auth_headers)).json()
    assert state["sleep"] is None


async def test_sleep_command_rejects_bad_minutes(client, auth_headers, signed_in, spotify):
    resp = await client.post("/v1/cmd", json={"op": "sleep", "minutes": "x"}, headers=auth_headers)
    assert resp.status == 400 and (await resp.json())["error"] == "bad_args"


async def test_sleep_end_of_track_needs_a_song(client, auth_headers, signed_in, spotify):
    resp = await client.post("/v1/cmd", json={"op": "sleep", "end_of_track": True}, headers=auth_headers)
    assert resp.status == 400 and (await resp.json())["error"] == "bad_args"
