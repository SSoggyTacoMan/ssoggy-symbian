"""W2 gateway safety net: kill switch, slow mode, ban-risk watch, status, backup, flush on shutdown."""

import dataclasses
import shutil
import sqlite3
import time

import httpx
import pytest

from belle_relay import admin, limits
from belle_relay.app import create_app

from .conftest import Env, wa_msg
from .test_media_send import jpeg, recording

ALICE = "31600000001@c.us"
GROUP = "1203630@g.us"


async def ready(env, name="ann"):
    a = env.user(name)
    await a.link()
    await a.hook("message.received", wa_msg("IN1", ALICE, "Are you coming tonight?", int(time.time()) - 60))
    return a


def later(env):
    env.db.x("UPDATE sends SET ts=ts-600")


# Every route that sends something to WhatsApp on the user's behalf. A new send-like route goes here too.
SENDS = [
    ("text", lambda a, c: a.post("/messages", json={"chat": ALICE, "text": "hi", "client_id": "k1"})),
    ("photo", lambda a, c: a.post("/messages/photo", params={"chat": ALICE, "client_id": "k2"}, content=c["jpeg"])),
    ("voice", lambda a, c: a.post("/messages/voice", params={"chat": ALICE, "client_id": "k3"}, content=c["voice"])),
    ("react", lambda a, c: a.post("/messages/IN1/react", json={"emoji": "👍"})),
    ("edit", lambda a, c: a.post(f"/messages/{c['own']}/edit", json={"text": "changed"})),
    ("forward", lambda a, c: a.post("/messages/IN1/forward", json={"to": GROUP, "client_id": "k4"})),
    ("delete for everyone", lambda a, c: a.delete(f"/messages/{c['own']}", params={"everyone": "1"})),
]


@pytest.mark.parametrize("what,send", SENDS, ids=[s[0] for s in SENDS])
async def test_kill_switch_stops_every_send(env, tmp_path, what, send):
    a = await ready(env)
    own = (await a.post("/messages", json={"chat": ALICE, "text": "mine", "client_id": "own"})).json()["id"]
    later(env)
    c = {"own": own, "jpeg": jpeg(size=(64, 64), exif=False), "voice": b""}
    if what == "voice":
        if not shutil.which("ffmpeg"):
            pytest.skip("ffmpeg not installed")
        c["voice"] = await recording(tmp_path, "m4a")
    env.db.set_meta("sends", "off")
    sent_before = len(env.fake.sent)
    counted_before = env.db.one("SELECT COUNT(*) n FROM sends")["n"]
    r = await send(a, c)
    assert r.status_code == 429, (what, r.status_code, r.text)
    assert r.json()["reason"] == "paused"
    assert len(env.fake.sent) == sent_before
    # paused is not the phone's fault: no strike, nothing counted against its budget
    assert env.db.one("SELECT COUNT(*) n FROM strikes")["n"] == 0
    assert env.db.one("SELECT COUNT(*) n FROM sends")["n"] == counted_before


async def test_kill_switch_off_again_sends(env):
    a = await ready(env)
    env.db.set_meta("sends", "off")
    assert (await a.post("/messages", json={"chat": ALICE, "text": "hi", "client_id": "c1"})).status_code == 429
    env.db.set_meta("sends", "on")
    r = await a.post("/messages", json={"chat": ALICE, "text": "hi", "client_id": "c1"})
    assert r.status_code == 202 and env.fake.sent[-1]["text"] == "hi"


async def test_kill_switch_from_the_environment(tmp_path):
    env = Env(tmp_path)
    await env.http.aclose()
    env.settings = dataclasses.replace(env.settings, sends=False)
    env.app = create_app(env.settings, wa=env.wa, db=env.db)
    env.http = httpx.AsyncClient(transport=httpx.ASGITransport(app=env.app), base_url="http://relay")
    try:
        a = await ready(env)
        env.db.set_meta("sends", "on")  # the CLI cannot override the environment
        r = await a.post("/messages", json={"chat": ALICE, "text": "hi", "client_id": "c1"})
        assert r.status_code == 429 and r.json()["reason"] == "paused"
        assert not env.fake.sent
        # reading still works while paused
        assert (await a.get("/messages", params={"chat": ALICE})).status_code == 200
    finally:
        await env.http.aclose()
        await env.wa.close()


def test_slow_mode_is_stricter_never_looser():
    t0 = 1_000_000.0
    assert limits.check_send_allowed([t0], t0 + 5).allowed
    d = limits.check_send_allowed([t0], t0 + 5, slow=True)
    assert not d.allowed and d.reason == "too_fast" and d.retry_after == 5
    hour = [t0 + i * 60 for i in range(limits.SLOW_PER_HOUR)]
    assert limits.check_send_allowed(hour, hour[-1] + 60).allowed
    assert limits.check_send_allowed(hour, hour[-1] + 60, slow=True).reason == "hourly_cap"
    for slow_value, normal in ((limits.SLOW_MIN_GAP, limits.MIN_GAP), (limits.SLOW_PER_HOUR, limits.PER_HOUR),
                               (limits.SLOW_PER_DAY, limits.PER_DAY)):
        assert (slow_value >= normal) if slow_value == limits.SLOW_MIN_GAP else (slow_value <= normal)


async def test_slow_mode_applies_to_one_user_only(env):
    a = await ready(env, "ann")
    b = await ready(env, "bob")
    env.db.x("UPDATE users SET slow=1 WHERE id=?", (a.id,))
    assert (await a.post("/messages", json={"chat": ALICE, "text": "1", "client_id": "a1"})).status_code == 202
    assert (await b.post("/messages", json={"chat": ALICE, "text": "1", "client_id": "b1"})).status_code == 202
    env.db.x("UPDATE sends SET ts=ts-5")  # 5 s later: fine at the normal pace, too soon in slow mode
    r = await a.post("/messages", json={"chat": ALICE, "text": "2", "client_id": "a2"})
    assert r.status_code == 429 and r.json()["reason"] == "too_fast"
    assert (await b.post("/messages", json={"chat": ALICE, "text": "2", "client_id": "b2"})).status_code == 202


async def test_watch_counts_disconnects_logouts_and_refusals(env):
    a = await ready(env)
    await a.hook("session.disconnected", {"sessionId": a.sid})
    await a.hook("session.status", {"sessionId": a.sid, "status": "ready"})
    await a.hook("session.status", {"sessionId": a.sid, "status": "failed"})
    rows = {r["name"]: r for r in admin.watch_rows(env.db, int(time.time()))}
    assert rows["ann"]["disconnects"] == 1 and rows["ann"]["logouts7d"] == 1
    assert any("ended the session" in n for n in rows["ann"]["notes"])
    assert rows["ann"]["last_hook"] >= int(time.time()) - 5

    b = await ready(env, "bob")
    await b.post("/messages", json={"chat": ALICE, "text": "1", "client_id": "b1"})
    r = await b.post("/messages", json={"chat": ALICE, "text": "2", "client_id": "b2"})
    assert r.status_code == 429
    rows = {r["name"]: r for r in admin.watch_rows(env.db, int(time.time()))}
    assert rows["bob"]["refused"] == 1 and rows["bob"]["notes"] == []


def test_risk_notes_thresholds():
    assert admin.risk_notes({}, 0, 0) == []
    assert admin.risk_notes({"disconnect": admin.RISK_DISCONNECTS_24H - 1}, 0, 0) == []
    assert len(admin.risk_notes({"disconnect": admin.RISK_DISCONNECTS_24H}, 0, 0)) == 1
    assert len(admin.risk_notes({"refused": admin.RISK_REFUSED_24H}, int(limits.PER_DAY * 0.8), 1)) == 3


async def test_watch_rows_are_pruned_after_30_days(env):
    a = await ready(env)
    now = int(time.time())
    env.db.watch(a.id, "disconnect", now - 31 * 86400)
    env.db.watch(a.id, "disconnect", now)
    env.db.prune(now)
    assert env.db.one("SELECT COUNT(*) n FROM watch")["n"] == 1


async def test_strikes_are_pruned_but_recent_ones_stay(env):
    a = await ready(env)
    now = int(time.time())
    env.db.x("INSERT INTO strikes (user_id, ts, reason) VALUES (?,?,?)", (a.id, now - 8 * 86400, "x"))
    env.db.x("INSERT INTO strikes (user_id, ts, reason) VALUES (?,?,?)", (a.id, now, "x"))
    env.db.prune(now)
    assert env.db.one("SELECT COUNT(*) n FROM strikes")["n"] == 1  # cooldowns only read the last 10 min


async def test_status_report_has_no_keys_or_numbers(env):
    a = await ready(env)
    key = a.key
    health = await env.wa.health()
    lines = admin.status_lines(env.settings, env.db, health, int(time.time()))
    text = "\n".join(lines)
    assert "0.0.0-fake" in text and "baileys" in text
    assert "ann" in text and "ready" in text
    assert key not in text and "316" not in text and env.db.user(a.id)["hook_secret"] not in text
    down = "\n".join(admin.status_lines(env.settings, env.db, None, int(time.time())))
    assert "not reachable" in down
    env.db.set_meta("sends", "off")
    assert "PAUSED" in "\n".join(admin.status_lines(env.settings, env.db, health, int(time.time())))


async def test_backup_while_running_is_complete_and_private(env, tmp_path):
    a = await ready(env)
    await a.post("/messages", json={"chat": ALICE, "text": "kept", "client_id": "c1"})
    (env.settings.media_dir / str(a.id)).mkdir(parents=True, exist_ok=True)
    (env.settings.media_dir / str(a.id) / "x.jpg").write_bytes(b"jpeg")

    full = tmp_path / "out" / "relay-full.db"
    files = admin.backup(env.settings, env.db, full, media=True)
    assert [f.name for f in files] == ["relay-full.db", "relay-full.db.media.tar.gz"]
    for f in files:
        assert f.stat().st_mode & 0o077 == 0, f
    c = sqlite3.connect(full)
    assert c.execute("SELECT name FROM users").fetchall() == [("ann",)]
    assert c.execute("SELECT COUNT(*) FROM messages").fetchone()[0] >= 2
    assert c.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    c.close()

    slim = tmp_path / "out" / "relay-slim.db"
    assert admin.backup(env.settings, env.db, slim) == [slim]
    c = sqlite3.connect(slim)
    assert c.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 1
    c.close()
    slimmer = tmp_path / "out" / "relay-slimmer.db"
    admin.backup(env.settings, env.db, slimmer, slim=True)
    c = sqlite3.connect(slimmer)
    assert c.execute("SELECT COUNT(*) FROM messages").fetchone()[0] == 0
    assert c.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 1
    c.close()
    assert not list((tmp_path / "out").glob("*.part"))


async def test_restore_from_backup_keeps_the_phone_working(env, tmp_path):
    """The restore note in gateway/README.md: stop, copy the backup over relay.db, start. The old key still works."""
    a = await ready(env)
    copy = tmp_path / "b.db"
    admin.backup(env.settings, env.db, copy)
    restored = Env(tmp_path / "restored")
    try:
        restored.db.conn.close()
        restored_path = restored.settings.db_path
        restored_path.write_bytes(copy.read_bytes())
        from belle_relay.db import DB
        restored.db = DB(restored_path)
        restored.app = create_app(restored.settings, wa=restored.wa, db=restored.db)
        await restored.http.aclose()
        restored.http = httpx.AsyncClient(transport=httpx.ASGITransport(app=restored.app), base_url="http://relay")
        r = await restored.http.get("/me", headers={"X-Api-Key": a.key})
        assert r.status_code == 200, r.text
    finally:
        await restored.http.aclose()
        await restored.wa.close()


async def test_shutdown_flushes_the_database(env):
    async with env.app.router.lifespan_context(env.app):
        assert int(env.db.meta("started")) >= int(time.time()) - 5
        env.db.set_meta("probe", "x" * 4000)
    wal = env.settings.db_path.with_name("relay.db-wal")
    assert not wal.exists() or wal.stat().st_size == 0


async def test_health_reports_the_protocol_level(env):
    body = (await env.http.get("/health")).json()
    assert body["proto"] >= 1 and "sends" not in body  # paused is told per send, not to the world


def test_admin_cli_switches(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("OPENWA_KEY", "test-master-key")
    monkeypatch.setenv("RELAY_DATA", str(tmp_path))
    from belle_relay.db import DB
    DB(tmp_path / "relay.db").issue("ann")
    assert admin.main(["sends", "off"]) == 0
    assert DB(tmp_path / "relay.db").meta("sends") == "off"
    assert admin.main(["sends"]) == 0 and "paused" in capsys.readouterr().out
    assert admin.main(["slow", "ann", "on"]) == 0
    assert DB(tmp_path / "relay.db").user_by_name("ann")["slow"] == 1
    assert admin.main(["backup", str(tmp_path / "b.db")]) == 0
    assert (tmp_path / "b.db").exists()
    assert admin.main(["watch"]) == 0
    out = capsys.readouterr().out
    assert "ann" in out and "test-master-key" not in out
