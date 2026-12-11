"""S8: ListenBrainz scrobbling on the relay (BitChord plan C4)."""

from __future__ import annotations

import dataclasses
import logging
import os
import stat

import pytest
from aiohttp import web

from symspot_relay import scrobble
from symspot_relay.scrobble import ListenTracker, threshold_ms

from .conftest import csrf_of

TOKEN = "0123abcd-4567-89ef-0123-456789abcdef"
SONG = {"kind": "track", "id": "7" * 22, "name": "Keypad Hymn", "artists": "Nokia Tune Orchestra",
        "album": "Belle", "ms": 200_000}


def state(track=SONG, playing=True, pos=0):
    return {"track": track, "playing": playing, "pos_ms": pos}


def play(tracker, seconds, start_ms=0, step=15, track=SONG):
    out = []
    for t in range(0, seconds + 1, step):
        got = tracker.observe(state(track, pos=t * 1000), start_ms + t * 1000)
        if got:
            out.append(got)
    return out


def test_threshold_is_half_or_four_minutes():
    assert threshold_ms(200_000) == 100_000
    assert threshold_ms(600_000) == 240_000


def test_listen_after_half_the_song_and_only_once():
    tr = ListenTracker()
    assert play(tr, 90) == []
    tr2 = ListenTracker()
    listens = play(tr2, 190, start_ms=1_700_000_000_000)
    assert len(listens) == 1
    meta = listens[0]["track_metadata"]
    assert listens[0]["listened_at"] == 1_700_000_000
    assert meta["track_name"] == "Keypad Hymn" and meta["artist_name"] == "Nokia Tune Orchestra"
    assert meta["release_name"] == "Belle"
    assert meta["additional_info"]["spotify_id"].endswith("7" * 22)


def test_paused_time_does_not_count():
    tr = ListenTracker()
    tr.observe(state(), 0)
    tr.observe(state(pos=50_000), 50_000)
    tr.observe(state(playing=False, pos=50_000), 50_000)
    # An hour paused, then 30 s more: 80 s heard, under the 100 s needed.
    tr.observe(state(pos=50_000), 3_650_000)
    assert tr.observe(state(pos=80_000), 3_680_000) is None
    assert tr.heard_ms == 80_000


def test_a_long_gap_between_looks_is_not_a_listen():
    tr = ListenTracker()
    tr.observe(state(), 0)
    assert tr.observe(state(pos=150_000), 3_600_000) is None  # relay was asleep
    assert tr.heard_ms == scrobble.MAX_STEP_MS


def test_short_songs_and_episodes_are_not_sent():
    assert play(ListenTracker(), 25, track=dict(SONG, ms=25_000)) == []
    assert play(ListenTracker(), 300, track=dict(SONG, kind="episode")) == []


def test_song_on_repeat_counts_again_from_the_top():
    tr = ListenTracker()
    assert len(play(tr, 195)) == 1
    tr.observe(state(pos=1_000), 196_000)  # back to the start
    got = [tr.observe(state(pos=t * 1000), 196_000 + t * 1000) for t in range(15, 120, 15)]
    assert sum(1 for g in got if g) == 1


def test_skipping_to_another_song_starts_over():
    tr = ListenTracker()
    play(tr, 60)
    other = dict(SONG, id="8" * 22)
    assert tr.observe(state(other), 61_000) is None
    assert tr.heard_ms == 0 and tr.track_id == other["id"]


async def test_quiet_wait_is_not_a_watcher(services):
    hub = services.main.hub
    hub.last_watch = 0.0
    await hub.wait_quietly(hub.rev, 0.01)
    assert not hub.watched


# --- against a fake ListenBrainz ------------------------------------------------------
@dataclasses.dataclass
class FakeListenBrainz:
    up: bool = True
    calls: list = dataclasses.field(default_factory=list)

    def app(self) -> web.Application:
        app = web.Application()
        app.router.add_get("/1/validate-token", self.validate)
        app.router.add_post("/1/submit-listens", self.submit)
        return app

    def _ok(self, request) -> bool:
        return request.headers.get("Authorization") == f"Token {TOKEN}"

    async def validate(self, request: web.Request) -> web.Response:
        self.calls.append(("validate", None))
        if self._ok(request):
            return web.json_response({"code": 200, "valid": True, "user_name": "belle"})
        return web.json_response({"code": 200, "valid": False})

    async def submit(self, request: web.Request) -> web.Response:
        if not self.up:
            return web.json_response({"error": "down"}, status=503)
        if not self._ok(request):
            return web.json_response({"error": "bad token"}, status=401)
        self.calls.append(("submit", await request.json()))
        return web.json_response({"status": "ok"})


@pytest.fixture
async def lb(aiohttp_server):
    fake = FakeListenBrainz()
    server = await aiohttp_server(fake.app())
    fake.base = str(server.make_url(""))
    return fake


@pytest.fixture
def config(config, lb):
    return dataclasses.replace(config, listenbrainz_base=lb.base)


async def test_token_set_on_setup_page_and_never_shown(client, services, lb, caplog):
    caplog.set_level(logging.DEBUG)
    csrf = await csrf_of(client)
    bad = await (await client.post("/setup/scrobble", json={"token": "x" * 36},
                                   headers={"X-Symspot-CSRF": csrf})).json()
    assert bad["ok"] is False
    good = await (await client.post("/setup/scrobble", json={"token": TOKEN},
                                    headers={"X-Symspot-CSRF": csrf})).json()
    assert good == {"ok": True, "user": "belle"}
    status = await (await client.get("/setup/status")).text()
    assert TOKEN not in status and '"user": "belle"' in status.replace('":"', '": "')
    path = services.main.config.config_dir / "listenbrainz.json"
    assert stat.S_IMODE(os.stat(path).st_mode) == 0o600
    assert TOKEN not in caplog.text


async def test_setup_scrobble_needs_csrf(client):
    assert (await client.post("/setup/scrobble", json={"token": TOKEN})).status == 403


async def test_listen_is_sent_and_survives_an_outage(services, lb, caplog):
    caplog.set_level(logging.DEBUG)
    s = services.main.scrobble
    await s.set_token(TOKEN)
    lb.up = False
    s.pending.append(scrobble.listen(SONG, 1_700_000_000))
    assert await s.flush() == 0
    assert s.snapshot()["pending"] == 1 and "503" in s.error
    lb.up = True
    assert await s.flush() == 1
    kind, body = lb.calls[-1]
    assert kind == "submit" and body["listen_type"] == "single"
    assert body["payload"][0]["track_metadata"]["track_name"] == "Keypad Hymn"
    assert s.pending == [] and s.error == ""
    assert TOKEN not in caplog.text


async def test_many_waiting_listens_go_as_an_import(services, lb):
    s = services.main.scrobble
    await s.set_token(TOKEN)
    s.pending.extend(scrobble.listen(SONG, 1_700_000_000 + i) for i in range(3))
    assert await s.flush() == 3
    assert lb.calls[-1][1]["listen_type"] == "import"


async def test_no_token_means_nothing_queued_or_sent(services, lb):
    s = services.main.scrobble
    s.tracker.observe(state(), 0)
    s.hub.state.update(state(pos=200_000))
    s.clock = lambda: 30.0
    for t in range(15, 200, 15):
        s.clock = lambda t=t: float(t)
        s.observe()
    assert s.pending == [] and lb.calls == []


async def test_forget_drops_token_and_queue(services, lb):
    s = services.main.scrobble
    await s.set_token(TOKEN)
    s.pending.append(scrobble.listen(SONG, 1))
    s.forget()
    assert s.snapshot() == {"on": False, "user": "", "pending": 0, "sent": 0, "error": ""}
    assert TOKEN not in (services.main.config.config_dir / "listenbrainz.json").read_text()
