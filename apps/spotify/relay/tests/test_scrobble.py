"""Scrobbling: when a song counts, keeping listens until they are delivered, and connecting
accounts on the setup page, against fake ListenBrainz and Last.fm servers."""

from __future__ import annotations

import asyncio
import dataclasses
import hashlib
import json
import logging

import pytest
from aiohttp import web

from symspot_relay import scrobble
from symspot_relay.scrobble import KEEP_S, RETRY_S, Scrobbler, threshold_ms
from symspot_relay.state import StateHub
from symspot_relay.store import JsonStore

from .conftest import csrf_of

LB_TOKEN = "0a1b2c3d-1111-2222-3333-444455556666"
KEY, SECRET = "a" * 32, "b" * 32
NOW = 1_766_000_000.0


@dataclasses.dataclass
class FakeServices:
    lb: list = dataclasses.field(default_factory=list)      # (path, token, body)
    lf: list = dataclasses.field(default_factory=list)      # the form of each call
    lb_status: int = 200
    lf_error: int | None = None
    allowed: bool = True
    base: str = ""

    def app(self) -> web.Application:
        app = web.Application()
        app.router.add_get("/lb/1/validate-token", self.validate)
        app.router.add_post("/lb/1/submit-listens", self.submit)
        app.router.add_post("/lf/", self.lastfm)
        return app

    async def validate(self, request):
        ok = request.headers.get("Authorization") == f"Token {LB_TOKEN}"
        return web.json_response({"code": 200, "valid": ok, **({"user_name": "alice"} if ok else {})})

    async def submit(self, request):
        self.lb.append((request.path, request.headers["Authorization"], await request.json()))
        return web.json_response({"status": "ok"}, status=self.lb_status)

    async def lastfm(self, request):
        assert not request.query, "nothing secret in the address"
        form = dict(await request.post())
        signature = form.pop("api_sig")
        assert form.pop("format") == "json"
        assert signature == hashlib.md5(("".join(k + form[k] for k in sorted(form)) + SECRET).encode()).hexdigest()
        self.lf.append(form)
        if form["api_key"] != KEY:
            return web.json_response({"error": 10, "message": "Invalid API key"}, status=403)
        if self.lf_error:
            return web.json_response({"error": self.lf_error, "message": "no"}, status=403)
        if form["method"] == "auth.getToken":
            return web.json_response({"token": "pending-token"})
        if form["method"] == "auth.getSession":
            if not self.allowed:
                return web.json_response({"error": 14, "message": "not authorized"}, status=403)
            return web.json_response({"session": {"name": "bob", "key": "session-key", "subscriber": 0}})
        return web.json_response({"scrobbles": {"@attr": {"accepted": 1, "ignored": 0}}})

    def listens(self) -> list[dict]:
        return [b["payload"][0] for _, _, b in self.lb if b["listen_type"] == "single"]

    def scrobbles(self) -> list[dict]:
        return [f for f in self.lf if f["method"] == "track.scrobble"]


@pytest.fixture
async def fake(aiohttp_server):
    f = FakeServices()
    server = await aiohttp_server(f.app())
    f.base = str(server.make_url("/")).rstrip("/")
    return f


@pytest.fixture
def config(config, fake):
    return dataclasses.replace(config, listenbrainz_base=fake.base + "/lb", lastfm_base=fake.base + "/lf/",
                               lastfm_auth_url="https://last.example/auth/")


class Clock:
    def __init__(self):
        self.now = NOW

    def __call__(self):
        return self.now


@pytest.fixture
async def rig(tmp_path, config, monkeypatch):
    """A scrobbler with both accounts connected, and a clock both it and the hub read."""
    from aiohttp import ClientSession

    clock = Clock()
    monkeypatch.setattr("symspot_relay.state.now_ms", lambda: int(clock.now * 1000))
    async with ClientSession() as session:
        s = Scrobbler(StateHub(), JsonStore(tmp_path / "scrobble.json"), JsonStore(tmp_path / "queue.json"),
                      config, lambda: session, clock)
        s.store.save({"listenbrainz": {"token": LB_TOKEN, "user": "alice"},
                      "lastfm": {"key": KEY, "secret": SECRET, "session": "session-key", "user": "bob"}})
        s.clock_ = clock
        yield s
        await s.stop()


def song(n=1, ms=200_000, **more):
    return {"kind": "track", "uri": f"spotify:track:{n}", "name": f"Song {n}", "artists": "Band, Guest",
            "album": "Album", "ms": ms, **more}


def set_player(rig, track, pos_s=0.0, playing=True):
    rig.hub.state.update(track=track, playing=playing, pos_ms=int(pos_s * 1000), at_ms=int(rig.clock_.now * 1000))


def listen_for(rig, seconds, tick=5):
    for _ in range(int(seconds / tick)):
        rig.clock_.now += tick
        rig.step()


# --- when a song counts ----------------------------------------------------------------------------
@pytest.mark.parametrize(("ms", "wait"), [
    (30_000, None), (31_000, 15_500), (200_000, 100_000), (480_000, 240_000), (3_600_000, 240_000), (0, None)])
def test_half_the_song_or_four_minutes(ms, wait):
    assert threshold_ms(ms) == wait


async def test_a_song_counts_once_after_half_of_it(rig, fake):
    set_player(rig, song())
    rig.step()
    listen_for(rig, 95)
    await rig.deliver()
    assert fake.listens() == [] and fake.scrobbles() == []
    listen_for(rig, 90)
    await rig.deliver()
    assert fake.listens() == [{"listened_at": int(NOW), "track_metadata": {
        "artist_name": "Band", "track_name": "Song 1", "release_name": "Album", "additional_info": {
            "duration_ms": 200_000, "music_service": "spotify.com", "media_player": "Symspot",
            "submission_client": "Symspot", "submission_client_version": scrobble.__version__}}}]
    (sent,) = fake.scrobbles()
    assert {k: sent[k] for k in ("artist", "track", "album", "duration", "timestamp", "sk")} == {
        "artist": "Band", "track": "Song 1", "album": "Album", "duration": "200", "timestamp": str(int(NOW)), "sk": "session-key"}
    assert rig.status()[0]["waiting"] == 0


async def test_paused_and_skipped_time_is_not_heard(rig):
    set_player(rig, song())
    rig.step()
    listen_for(rig, 60)
    set_player(rig, song(), pos_s=60, playing=False)
    listen_for(rig, 600)
    set_player(rig, song(), pos_s=150)   # skipped ahead to near the end
    listen_for(rig, 35)
    assert rig._listens() == []
    listen_for(rig, 10)
    assert len(rig._listens()) == 2


async def test_a_laptop_that_slept_heard_nothing(rig):
    set_player(rig, song(ms=600_000))
    rig.step()
    rig.clock_.now += 3600
    rig.step()
    assert rig._listens() == []


async def test_repeat_counts_again_but_seeking_back_does_not(rig):
    set_player(rig, song())
    rig.step()
    listen_for(rig, 110)
    assert len(rig._listens()) == 2
    set_player(rig, song(), pos_s=80)
    listen_for(rig, 110)
    assert len(rig._listens()) == 2
    set_player(rig, song(), pos_s=1)
    listen_for(rig, 110)
    assert len(rig._listens()) == 4


@pytest.mark.parametrize("track", [
    None, song(ms=20_000), song(kind="episode"), song(name=""), song(artists="")])
async def test_what_never_counts(rig, track):
    set_player(rig, track)
    rig.step()
    listen_for(rig, 400)
    assert rig._listens() == []


async def test_a_comma_in_the_artists_name(rig):
    set_player(rig, song(artists="Tyler, The Creator, Guest", artist="Tyler, The Creator"))
    rig.step()
    listen_for(rig, 110)
    assert rig._listens()[0]["artist"] == "Tyler, The Creator"


async def test_now_playing_is_announced_once(rig, fake):
    import asyncio

    set_player(rig, song())
    rig.step()
    listen_for(rig, 20)
    await asyncio.gather(*rig._tasks)
    assert [b["listen_type"] for _, _, b in fake.lb] == ["playing_now"]
    assert "listened_at" not in fake.lb[0][2]["payload"][0]
    assert [f["method"] for f in fake.lf] == ["track.updateNowPlaying"]


async def test_nothing_is_watched_without_an_account(rig):
    rig.store.save({})
    set_player(rig, song())
    rig.step()
    listen_for(rig, 200)
    assert rig._listens() == [] and not rig._tasks and not rig.queue.path.exists()


# --- keeping listens until they are delivered -------------------------------------------------------
async def one_waiting(rig):
    set_player(rig, song())
    rig.step()
    listen_for(rig, 110)
    set_player(rig, song(), playing=False)


async def test_an_outage_loses_nothing_and_is_not_hammered(rig, fake):
    await one_waiting(rig)
    fake.lb_status = 503
    for _ in range(3):
        await rig.deliver()
    assert len(fake.listens()) == 1
    assert len(fake.scrobbles()) == 1, "the other service isn't held up"
    # Another process reads the same files: the listen survived a restart.
    again = Scrobbler(rig.hub, rig.store, rig.queue, rig.config, rig.services["lastfm"]._session, rig.clock_)
    fake.lb_status = 200
    await again.deliver()
    assert len(fake.listens()) == 2 and again.status()[0]["waiting"] == 0


async def test_retries_slow_down(rig, fake):
    await one_waiting(rig)
    fake.lb_status, waits = 500, []
    for _ in range(5):
        await rig.deliver()
        waits.append(rig._waits["listenbrainz"][1] - rig.clock_.now)
        rig.clock_.now += waits[-1]
    assert waits == [*RETRY_S, RETRY_S[-1]]


async def test_a_refused_account_stops_and_says_so(rig, fake):
    await one_waiting(rig)
    fake.lb_status, fake.lf_error = 401, 9
    await rig.deliver()
    assert [(r["user"], r["rejected"], r["waiting"]) for r in rig.status()] == [("alice", True, 1), ("bob", True, 1)]
    assert rig.connected() == []
    fake.lb_status = 200
    await rig.connect_listenbrainz(LB_TOKEN)
    await rig.deliver()
    assert [r["waiting"] for r in rig.status()] == [0, 1]


async def test_a_listen_nobody_wants_is_dropped(rig, fake):
    await one_waiting(rig)
    fake.lb_status, fake.lf_error = 400, 6
    await rig.deliver()
    assert rig._listens() == []


@pytest.mark.parametrize("error", [11, 16, 29, 8])
async def test_last_fm_having_a_bad_day_is_temporary(rig, fake, error):
    await one_waiting(rig)
    fake.lf_error = error
    await rig.deliver()
    assert [r["waiting"] for r in rig.status()] == [0, 1]


async def test_old_listens_expire_and_the_file_is_bounded(rig, monkeypatch):
    monkeypatch.setattr(scrobble, "KEEP_LISTENS", 3)
    rig._save([{"to": "lastfm", "at": NOW + n} for n in range(5)])
    assert [x["at"] - NOW for x in rig._listens()] == [2, 3, 4]
    rig.clock_.now += KEEP_S + 3
    assert [x["at"] - NOW for x in rig._listens()] == [4]
    rig.queue.save({"listens": "broken"})
    assert rig._listens() == []


async def test_disconnecting_forgets_the_account_and_its_listens(rig):
    await one_waiting(rig)
    rig.disconnect("lastfm")
    assert "lastfm" not in rig.store.load()
    assert {x["to"] for x in rig._listens()} == {"listenbrainz"}


# --- the setup page and the phone -------------------------------------------------------------------
async def post(client, path, body=None):
    headers = {"X-Symspot-CSRF": await csrf_of(client)}
    resp = await client.post("/setup/scrobble/" + path, json=body or {}, headers=headers)
    return resp.status, await resp.json() if resp.content_type == "application/json" else None


async def test_connecting_listenbrainz(client, services, auth_headers):
    for bad in ("", "short", "x" * 40):
        status, body = await post(client, "listenbrainz", {"token": bad})
        assert status == 400 and "token" in body["error"]
    assert await post(client, "listenbrainz", {"token": f" {LB_TOKEN} "}) == (200, {"ok": True})
    shown = (await (await client.get("/setup/status")).json())["scrobble"]
    assert shown[0] == {"name": "listenbrainz", "user": "alice", "rejected": False, "approving": False, "waiting": 0}
    phone = await client.get("/v1/scrobble/status", headers=auth_headers)
    assert (await phone.json())["services"] == shown
    assert services.main.scrobbler.store.path.stat().st_mode & 0o777 == 0o600
    assert (await post(client, "listenbrainz/off"))[0] == 200
    assert services.main.scrobbler.connected() == []


async def test_connecting_last_fm_takes_two_steps(client, services, fake):
    assert (await post(client, "lastfm/finish"))[0] == 400
    assert (await post(client, "lastfm", {"key": KEY, "secret": "no"}))[0] == 400
    status, body = await post(client, "lastfm", {"key": KEY.upper(), "secret": SECRET})
    assert (status, body["url"]) == (200, f"https://last.example/auth/?api_key={KEY}&token=pending-token")
    fake.allowed = False
    status, body = await post(client, "lastfm/finish")
    assert status == 400 and "allowed" in body["error"]
    fake.allowed = True
    assert (await post(client, "lastfm/finish"))[0] == 200
    assert services.main.scrobbler.connected() == ["lastfm"]
    assert "pending" not in services.main.scrobbler.store.load()["lastfm"]


async def test_wrong_last_fm_key(client, fake):
    fake.lf_error = 10
    status, body = await post(client, "lastfm", {"key": KEY, "secret": SECRET})
    assert status == 400 and "doesn't accept" in body["error"]


async def test_nothing_secret_reaches_the_page_the_phone_or_the_log(client, services, auth_headers, caplog, fake):
    caplog.set_level(logging.DEBUG)
    await post(client, "listenbrainz", {"token": LB_TOKEN})
    await post(client, "lastfm", {"key": KEY, "secret": SECRET})
    await post(client, "lastfm/finish")
    s = services.main.scrobbler
    s._save([{"to": n, "at": s.clock(), "artist": "A", "track": "T", "album": "", "ms": 60_000} for n in s.services])
    fake.lb_status, fake.lf_error = 401, 9
    await s.deliver()
    seen = caplog.text + await (await client.get("/setup/status")).text()
    seen += await (await client.get("/v1/scrobble/status", headers=auth_headers)).text()
    for secret in (LB_TOKEN, KEY, SECRET, "session-key", "pending-token"):
        assert secret not in seen
    assert json.loads(s.store.path.read_text())["lastfm"]["session"] == "session-key"


async def test_only_the_owner_can_connect_and_only_real_services_exist(client):
    assert (await client.post("/setup/scrobble/listenbrainz", json={"token": LB_TOKEN})).status == 403
    assert (await client.get("/v1/scrobble/status")).status == 401
    assert (await post(client, "myspace/off"))[0] == 404


# --- review fixes -----------------------------------------------------------------------------------
def waiting(*tracks):
    return [{"to": "listenbrainz", "artist": "Band", "track": t, "album": "", "ms": 200_000, "at": int(NOW)}
            for t in tracks]


async def test_a_suspended_gap_is_not_listening(rig):
    set_player(rig, song(ms=60_000))
    rig.step()
    rig.clock_.now += 3600
    rig.step()
    assert rig._listens() == []


async def test_a_listen_that_could_not_be_written_is_tried_again(rig, monkeypatch):
    def full(_data):
        raise OSError("disk full")

    set_player(rig, song())
    rig.step()
    with monkeypatch.context() as m:
        m.setattr(rig.queue, "save", full)
        with pytest.raises(OSError):
            listen_for(rig, 110)
    rig.step()
    assert len(rig._listens()) == 2


async def test_listens_removed_while_sending_are_not_sent(rig, fake, monkeypatch):
    rig._save(waiting("A", "B"))
    send = rig.services["listenbrainz"].scrobble

    async def then_reconnect(listen):
        await send(listen)
        rig.disconnect("listenbrainz")
        await rig.connect_listenbrainz(LB_TOKEN)

    monkeypatch.setattr(rig.services["listenbrainz"], "scrobble", then_reconnect)
    await rig.deliver()
    assert [x["track_metadata"]["track_name"] for x in fake.listens()] == ["A"]


async def test_disconnecting_beats_a_connection_on_its_way(rig, monkeypatch):
    async def check(_token):
        rig.disconnect("listenbrainz")
        return "alice"

    async def call(_method, _app, **_more):
        rig.disconnect("lastfm")
        return {"session": {"name": "bob", "key": "session-key"}}

    monkeypatch.setattr(rig.services["listenbrainz"], "check", check)
    monkeypatch.setattr(rig.services["lastfm"], "call", call)
    with pytest.raises(scrobble.ConnectError):
        await rig.connect_listenbrainz(LB_TOKEN)
    rig.store.update(lastfm={"key": KEY, "secret": SECRET, "pending": "pending-token"})
    with pytest.raises(scrobble.ConnectError):
        await rig.finish_lastfm()
    assert rig.connected() == []


async def test_an_old_refusal_does_not_reject_a_new_account(rig, monkeypatch):
    rig._save(waiting("A"))

    async def refused(_listen):
        await rig.connect_listenbrainz(LB_TOKEN)
        raise scrobble.Rejected

    monkeypatch.setattr(rig.services["listenbrainz"], "scrobble", refused)
    await rig.deliver()
    assert "listenbrainz" in rig.connected()


async def test_a_slow_service_does_not_stop_the_watching(rig, monkeypatch):
    async def hang(_listen):
        await asyncio.Event().wait()

    steps = []
    rig._save(waiting("A"))
    monkeypatch.setattr(rig.services["listenbrainz"], "scrobble", hang)
    monkeypatch.setattr(scrobble, "TICK_S", 0.001)
    monkeypatch.setattr(rig, "step", lambda: steps.append(1))
    rig.start()
    await asyncio.sleep(0.05)
    assert len(steps) > 3
