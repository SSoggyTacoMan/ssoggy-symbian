"""Open sign-up, typing indicators (both ways), mark as unread, search."""

import asyncio
import dataclasses
import io
import sqlite3
import time
from contextlib import closing
from pathlib import Path

import httpx
import pytest
from PIL import Image

from belle_relay import media
from belle_relay.app import create_app
from belle_relay.db import DB
from belle_relay.openwa import HOOK_EVENTS, OpenWAError

from .conftest import User, wa_msg

ALICE = "31600000001@c.us"
GROUP = "1203630@g.us"


def reopen(env, **settings):
    """Same database and gateway, relay restarted with other settings."""
    env.settings = dataclasses.replace(env.settings, **settings)
    env.app = create_app(env.settings, wa=env.wa, db=env.db)
    env.http = httpx.AsyncClient(transport=httpx.ASGITransport(app=env.app), base_url="http://relay")


async def settle():
    await asyncio.sleep(0.05)  # fire-and-forget gateway calls


# -- open sign-up ------------------------------------------------------------------------------

async def test_signup_closed_by_default(env):
    assert (await env.http.get("/health")).json()["signup"] == "invite"
    r = await env.http.post("/signup")
    assert r.status_code == 403 and r.json()["signup"] == "invite"


async def test_open_signup_goes_straight_to_linking(env):
    reopen(env, signup="open")
    assert (await env.http.get("/health")).json()["signup"] == "open"
    r = await env.http.post("/signup")
    assert r.status_code == 200
    got = r.json()
    assert got["name"].startswith("phone-") and got["key"].startswith("bc_")
    u = User(env, got["name"], got["key"])
    assert (await u.get("/me")).json()["state"] == "unlinked"
    await u.post("/link/start")
    await settle()
    assert (await u.get("/link/qr.png")).status_code == 200


async def test_link_qr_is_served_from_cache_within_the_gap(env):
    reopen(env, signup="open")
    got = (await env.http.post("/signup")).json()
    u = User(env, got["name"], got["key"])
    await u.post("/link/start")
    await settle()
    env.fake.calls.clear()
    r1 = await u.get("/link/qr.png")
    r2 = await u.get("/link/qr.png")  # the phone re-asks on a retry: same PNG, no new gateway fetch
    assert r1.status_code == r2.status_code == 200 and r1.content == r2.content
    assert [c for c in env.fake.calls if c.startswith("qr ")] == [f"qr {u.sid}"]


async def test_open_signup_caps(env):
    reopen(env, signup="open", max_users=5)
    for _ in range(3):
        assert (await env.http.post("/signup", headers={"X-Real-IP": "1.1.1.1"})).status_code == 200
    env.db.x("UPDATE users SET created=created-7200")  # outside the global hourly window
    env.db.conn.close()
    env.db = DB(env.settings.db_path)
    reopen(env)
    r = await env.http.post("/signup", headers={"X-Real-IP": "1.1.1.1"})
    assert r.status_code == 429  # daily per-IP limit survives reopening the DB and app
    assert (await env.http.post("/signup", headers={"X-Real-IP": "2.2.2.2"})).status_code == 200
    assert (await env.http.post("/signup", headers={"X-Real-IP": "3.3.3.3"})).status_code == 200
    r = await env.http.post("/signup", headers={"X-Real-IP": "4.4.4.4"})
    assert r.status_code == 403 and r.json()["signup"] == "full"


async def test_stale_open_signups_are_removed(env):
    reopen(env, signup="open")
    stale = (await env.http.post("/signup")).json()
    linked = (await env.http.post("/signup", headers={"X-Real-IP": "9.9.9.9"})).json()
    s, done = User(env, stale["name"], stale["key"]), User(env, linked["name"], linked["key"])
    await s.post("/link/start")
    await done.link()
    sid = s.sid
    invited = env.user("ann")  # invite users are never pruned, linked or not
    env.db.x("UPDATE users SET created=created-90000")
    await env.app.state.drop_stale_signups(int(time.time()))
    assert (await s.get("/me")).status_code == 401
    assert sid not in env.fake.sessions and f"logout {sid}" in env.fake.calls
    assert (await done.get("/me")).json()["state"] == "ready"
    assert (await invited.get("/me")).status_code == 200



async def test_forged_real_ip_is_ignored_without_a_proxy(env):
    reopen(env, signup="open", trust_proxy=False)  # home server: phones reach the relay directly
    for ip in ("1.1.1.1", "2.2.2.2", "3.3.3.3"):
        assert (await env.http.post("/signup", headers={"X-Real-IP": ip})).status_code == 200
    r = await env.http.post("/signup", headers={"X-Real-IP": "4.4.4.4"})
    assert r.status_code == 429  # all four came from the same peer, whatever the header says


async def test_signup_linked_at_the_last_moment_is_kept(env):
    reopen(env, signup="open")
    got = (await env.http.post("/signup")).json()
    u = User(env, got["name"], got["key"])
    await u.post("/link/start")
    await settle()
    env.fake.sessions[u.sid]["status"] = "ready"  # scanned, but our webhook hasn't arrived yet
    env.db.x("UPDATE users SET created=created-90000")
    await env.app.state.drop_stale_signups(int(time.time()))
    assert u.sid in env.fake.sessions and not any(c.startswith("logout") for c in env.fake.calls)
    assert (await u.get("/me")).status_code == 200


async def test_admin_revoke_during_pruning_sticks(env):
    reopen(env, signup="open")
    got = (await env.http.post("/signup")).json()
    u = User(env, got["name"], got["key"])
    await u.post("/link/start")
    await settle()
    env.fake.sessions[u.sid]["status"] = "ready"  # pruning will find it linked and back off...
    env.db.x("UPDATE users SET created=created-90000")
    real = env.wa.session

    async def admin_revokes_meanwhile(sid):
        env.db.x("UPDATE users SET revoked=1 WHERE id=?", (u.id,))  # ...but the admin ran `revoke` just now
        return await real(sid)

    env.wa.session = admin_revokes_meanwhile
    try:
        await env.app.state.drop_stale_signups(int(time.time()))
    finally:
        env.wa.session = real
    assert env.db.user(u.id)["revoked"] == 1
    assert (await u.get("/me")).status_code == 401

async def test_stale_signup_delete_failure_retries(env, monkeypatch):
    reopen(env, signup="open")
    got = (await env.http.post("/signup")).json()
    u = User(env, got["name"], got["key"])
    await u.post("/link/start")
    await settle()
    sid = u.sid
    env.db.x("UPDATE users SET created=created-90000")

    async def fail_delete(_sid):
        raise OpenWAError(503, "temporarily unavailable")

    with monkeypatch.context() as m:
        m.setattr(env.wa, "delete_session", fail_delete)
        await env.app.state.drop_stale_signups(int(time.time()))
    assert f"logout {sid}" in env.fake.calls
    assert env.db.user(u.id)["session_id"] == sid
    assert (await u.get("/me")).status_code == 401

    reopen(env)
    await env.app.state.drop_stale_signups(int(time.time()))
    assert sid not in env.fake.sessions
    assert env.db.user(u.id)["session_id"] is None
    assert (await u.get("/me")).status_code == 401


async def test_signup_becoming_ready_during_cleanup_keeps_data(env, monkeypatch):
    reopen(env, signup="open")
    got = (await env.http.post("/signup")).json()
    u = User(env, got["name"], got["key"])
    await u.post("/link/start")
    await settle()
    sid = u.sid
    await u.hook("message.received", wa_msg("saved", ALICE, "keep me", 1))
    env.db.x("UPDATE users SET created=created-90000")

    async def link_during_logout(_sid):
        env.fake.sessions[sid]["status"] = "ready"
        assert (await u.hook("session.authenticated", {})).status_code == 200

    monkeypatch.setattr(env.wa, "logout", link_during_logout)
    await env.app.state.drop_stale_signups(int(time.time()))
    assert sid in env.fake.sessions
    assert (await u.get("/me")).json()["state"] == "ready"
    assert env.db.one("SELECT 1 FROM chats WHERE user_id=?", (u.id,))
    assert env.db.one("SELECT 1 FROM messages WHERE user_id=?", (u.id,))


# -- typing --------------------------------------------------------------------------------------

async def test_opening_a_chat_subscribes_to_its_typing(env):
    a = env.user("ann")
    await a.link()
    await a.get("/messages", params={"chat": ALICE})
    await a.get("/messages", params={"chat": ALICE})  # renewed at most once a minute
    await settle()
    assert env.fake.presence_subs == [(a.sid, ALICE)]


async def test_typing_comes_in(env):
    a = env.user("ann")
    await a.link()
    seq = (await a.get("/me")).json()["last_seq"]
    await a.hook("presence.update", {"chatId": ALICE, "participants": [{"id": ALICE, "state": "composing"}]})
    await a.hook("presence.update", {"chatId": ALICE, "participants": [{"id": ALICE, "state": "recording"}]})
    await a.hook("presence.update", {"chatId": ALICE, "participants": [{"id": ALICE, "state": "paused"}]})
    await a.hook("presence.update", {"chatId": "31699999999@c.us", "participants": [{"id": "x", "state": "composing"}]})
    evs = (await a.get("/events", params={"since": seq})).json()["events"]
    assert [(e["kind"], e["data"]["state"]) for e in evs] == [("typing", "typing"), ("typing", "recording"), ("typing", "")]
    assert all(e["data"]["chat"] == ALICE for e in evs)  # unknown chats are ignored


async def test_typing_in_a_group_names_who(env):
    a = env.user("ann")
    await a.link()
    await a.hook("message.received", wa_msg("g1", GROUP, "hoi", 1_700_000_500, author="31611111111@c.us",
                                            contact={"pushName": "Bob Builder"}))
    seq = (await a.get("/me")).json()["last_seq"]
    await a.hook("presence.update", {"chatId": GROUP, "participants": [
        {"id": "31622222222@c.us", "state": "available"}, {"id": "31611111111@c.us", "state": "composing"}]})
    ev = (await a.get("/events", params={"since": seq})).json()["events"][0]
    assert ev["data"] == {"chat": GROUP, "state": "typing", "who": "Bob"}


async def test_typing_goes_out_throttled(env):
    a = env.user("ann")
    await a.link()
    assert (await a.post(f"/chats/{ALICE}/typing", json={"state": "shouting"})).status_code == 400
    assert (await a.post(f"/chats/{ALICE}/typing", json={"state": "typing"})).json() == {"ok": True}
    r = await a.post(f"/chats/{ALICE}/typing", json={"state": "typing"})
    assert r.json().get("skipped")
    assert (await a.post(f"/chats/{ALICE}/typing", json={"state": "recording"})).json().get("skipped")
    assert (await a.post(f"/chats/{ALICE}/typing", json={"state": "paused"})).json() == {"ok": True}
    assert (await a.post(f"/chats/{ALICE}/typing", json={"state": "paused"})).json().get("skipped")
    await settle()
    assert env.fake.chat_states == [(a.sid, ALICE, "typing"), (a.sid, ALICE, "paused")]
    assert not env.db.q("SELECT * FROM sends")  # not a message: no send budget used


async def test_alternating_paused_is_throttled(env):
    a = env.user("ann")
    await a.link()
    assert (await a.post(f"/chats/{ALICE}/typing", json={"state": "typing"})).json() == {"ok": True}
    assert (await a.post(f"/chats/{ALICE}/typing", json={"state": "paused"})).json() == {"ok": True}  # clears at once
    for chat in (GROUP, ALICE, GROUP, ALICE):  # paused that clears nothing we just started: 1 s gap applies
        assert (await a.post(f"/chats/{chat}/typing", json={"state": "paused"})).json().get("skipped")
    await settle()
    assert env.fake.chat_states == [(a.sid, ALICE, "typing"), (a.sid, ALICE, "paused")]


async def test_account_being_cleaned_up_keeps_its_seat(env):
    reopen(env, signup="open", max_users=1)
    got = (await env.http.post("/signup")).json()
    env.db.x("UPDATE users SET revoked=2 WHERE name=?", (got["name"],))  # cleanup in progress
    r = await env.http.post("/signup", headers={"X-Real-IP": "8.8.8.8"})
    assert r.status_code == 403 and r.json()["signup"] == "full"


async def test_old_webhooks_get_the_new_events(env, monkeypatch):
    a = env.user("ann")
    await a.link()
    hook = env.fake.sessions[a.sid]["webhooks"][0]
    hook["events"] = [e for e in HOOK_EVENTS if e != "presence.update"]  # made by an older relay
    reopen(env)

    async def fail_update(*args):
        raise OpenWAError(503, "temporarily unavailable")

    with monkeypatch.context() as m:
        m.setattr(env.wa, "update_webhook_events", fail_update)
        await a.get("/me")
        await settle()
    assert "presence.update" not in hook["events"]

    await a.get("/me")
    await settle()
    assert set(hook["events"]) == set(HOOK_EVENTS)
    assert len(env.fake.sessions[a.sid]["webhooks"]) == 1


# -- read / unread -------------------------------------------------------------------------------

async def test_mark_unread_until_opened(env):
    a = env.user("ann")
    await a.link()
    await a.post(f"/chats/{ALICE}/read")
    assert (await a.post(f"/chats/{ALICE}/unread")).status_code == 200
    await settle()
    assert env.fake.unread == [(a.sid, ALICE)]
    env.fake.chats[a.sid][0]["unreadCount"] = -1  # how WhatsApp reports a chat marked unread
    alice = next(c for c in (await a.get("/chats")).json()["chats"] if c["id"] == ALICE)
    assert alice["unread"] == 1
    await a.post(f"/chats/{ALICE}/read")
    env.fake.chats[a.sid][0]["unreadCount"] = 0
    alice = next(c for c in (await a.get("/chats")).json()["chats"] if c["id"] == ALICE)
    assert alice["unread"] == 0


# -- search --------------------------------------------------------------------------------------

async def test_search_chats_and_messages(env):
    a = env.user("ann")
    await a.link()
    env.fake.history[(a.sid, ALICE)] = [
        wa_msg("s1", ALICE, "Pizza tonight?", 1_700_000_001),
        wa_msg("s2", ALICE, "100% sure", 1_700_000_002, from_me=True),
        wa_msg("s3", ALICE, "nope", 1_700_000_003),
    ]
    await a.get("/messages", params={"chat": ALICE})
    r = (await a.get("/search", params={"q": "pizza"})).json()
    assert [m["id"] for m in r["messages"]] == ["s1"] and r["messages"][0]["chat_name"] == "Alice of ann"
    assert [m["id"] for m in (await a.get("/search", params={"q": "%"})).json()["messages"]] == ["s2"]
    assert (await a.get("/search", params={"q": "_"})).json()["messages"] == []
    r = (await a.get("/search", params={"q": "group"})).json()
    assert [c["id"] for c in r["chats"]] == [GROUP]
    assert (await a.get("/search", params={"q": "  "})).json() == {"chats": [], "messages": []}


async def test_message_window_includes_an_older_search_hit(env):
    a = env.user("ann")
    await a.link()
    env.fake.history[(a.sid, ALICE)] = [
        wa_msg(f"m{i:02}", ALICE, "pizza" if i == 2 else "other", 1_700_000_000 + i // 2)
        for i in range(40)
    ]
    latest = (await a.get("/messages", params={"chat": ALICE})).json()
    assert [m["id"] for m in latest["messages"]] == [f"m{i:02}" for i in range(10, 40)]
    hit = (await a.get("/search", params={"q": "pizza"})).json()["messages"][0]
    around = (await a.get("/messages", params={"chat": ALICE, "around": hit["id"], "limit": 3})).json()
    assert [m["id"] for m in around["messages"]] == ["m01", "m02", "m03"]
    assert around["more"] and around["newer_more"]  # m04..m39 are still to come: the phone offers "latest"
    near_end = (await a.get("/messages", params={"chat": ALICE, "around": "m38", "limit": 5})).json()
    assert [m["id"] for m in near_end["messages"]] == ["m36", "m37", "m38", "m39"] and not near_end["newer_more"]
    assert (await a.get("/messages", params={"chat": GROUP, "around": hit["id"]})).status_code == 404


async def test_new_endpoints_are_isolated(env):
    a, b = env.user("ann"), env.user("bob")
    await a.link()
    await b.link(chats=[])
    env.fake.history[(a.sid, ALICE)] = [wa_msg("p1", ALICE, "secret pizza", 1_700_000_001)]
    await a.get("/messages", params={"chat": ALICE})
    assert (await b.post(f"/chats/{ALICE}/typing", json={"state": "typing"})).status_code == 404
    assert (await b.post(f"/chats/{ALICE}/unread")).status_code == 404
    assert (await b.get("/search", params={"q": "pizza"})).json() == {"chats": [], "messages": []}
    seq = (await b.get("/me")).json()["last_seq"]
    await a.hook("presence.update", {"chatId": ALICE, "participants": [{"id": ALICE, "state": "composing"}]})
    assert (await b.get("/events", params={"since": seq})).json()["events"] == []


def test_open_signup_is_the_default(monkeypatch):
    from belle_relay import config
    monkeypatch.setenv("OPENWA_KEY", "k")
    for value, want in ((None, "open"), ("", "open"), (" Open ", "open"), ("invite", "invite"), (" Invite ", "invite")):
        if value is None:
            monkeypatch.delenv("RELAY_SIGNUP", raising=False)
        else:
            monkeypatch.setenv("RELAY_SIGNUP", value)
        assert config.load().signup == want, value


@pytest.mark.parametrize("value", ["invte", "   "])
def test_invalid_signup_mode_fails_at_startup(monkeypatch, value):
    from belle_relay import config
    monkeypatch.setenv("OPENWA_KEY", "k")
    monkeypatch.setenv("RELAY_SIGNUP", value)
    with pytest.raises(SystemExit, match="RELAY_SIGNUP"):
        config.load()


async def test_download_page_matches_the_signup_mode(env):
    assert "invite code" in (await env.http.get("/dl")).text   # conftest runs an invite server
    reopen(env, signup="open")
    page = (await env.http.get("/dl")).text
    assert "scan the code" in page and "invite" not in page


# -- archived chats ----------------------------------------------------------------------------

async def test_archived_chats_are_listed_apart(env):
    a = env.user("ann")
    await a.link()
    got = (await a.get("/chats")).json()
    assert [c["name"] for c in got["archived"]] == ["Archived"]
    assert got["archived"][0]["archived"] is True
    assert "Archived" not in [c["name"] for c in got["chats"]]


async def test_archiving_later_moves_a_chat_and_a_new_message_keeps_it_there(env):
    a = env.user("ann")
    await a.link()
    alice = env.fake.chats[a.sid][0]
    alice["archived"] = True
    got = (await a.get("/chats")).json()
    assert ALICE in [c["id"] for c in got["archived"]]
    assert ALICE not in [c["id"] for c in got["chats"]]

    await a.hook("message.received", wa_msg("late1", ALICE, "still archived", 1_700_000_900))
    got = (await a.get("/chats")).json()
    assert ALICE in [c["id"] for c in got["archived"]]
    events = (await a.get("/events?since=0")).json()["events"]
    assert [e["data"]["archived"] for e in events if e["kind"] == "chat" and e["data"]["id"] == ALICE][-1] is True

    alice["archived"] = False
    got = (await a.get("/chats")).json()
    assert ALICE in [c["id"] for c in got["chats"]]


def test_archive_migration_defaults_existing_chats_to_active(tmp_path):
    path = tmp_path / "relay.db"
    with closing(sqlite3.connect(path)) as legacy:
        # Only the legacy columns needed for this migration and its assertions.
        legacy.execute("CREATE TABLE chats (user_id INTEGER, id TEXT, name TEXT, PRIMARY KEY (user_id, id))")
        legacy.execute("INSERT INTO chats VALUES (?, ?, ?)", (1, ALICE, "Alice"))
        legacy.commit()

    with closing(DB(path).conn) as upgraded:
        assert tuple(upgraded.execute("SELECT id, name, archived FROM chats").fetchone()) == (ALICE, "Alice", 0)
        upgraded.execute("UPDATE chats SET archived=1")

    with closing(DB(path).conn) as restarted:
        assert restarted.execute("SELECT archived FROM chats").fetchone()[0] == 1


async def test_chat_sync_and_list_limits_allow_room_for_both_lists(env):
    a = env.user("ann")

    def gateway_chats(prefix, count, archived):
        return [
            {"id": f"316{prefix}{i:07d}@c.us", "kind": "individual",
             "timestamp": 1_700_000_000 + i, "archived": archived}
            for i in range(count)
        ]

    # The gateway applies its limit before the relay splits the lists. Put all
    # archived rows first so the old gateway limit would omit every active chat.
    archived = gateway_chats(1, 101, True)
    active = gateway_chats(2, 151, False)
    await a.link(archived + active)
    got = (await a.get("/chats")).json()

    assert [c["id"] for c in got["chats"]] == [c["id"] for c in reversed(active[1:])]
    assert [c["id"] for c in got["archived"]] == [c["id"] for c in reversed(archived[1:])]
    assert all(c["archived"] is False for c in got["chats"])
    assert all(c["archived"] is True for c in got["archived"])


async def test_archiving_does_not_restore_a_hidden_chat_until_a_newer_message(env):
    a = env.user("ann")
    await a.link()
    assert (await a.delete(f"/chats/{ALICE}")).status_code == 200

    alice = env.fake.chats[a.sid][0]
    alice["archived"] = True
    got = (await a.get("/chats")).json()
    assert ALICE not in {c["id"] for c in got["chats"] + got["archived"]}

    alice["timestamp"] += 1
    alice["lastMessage"] = "After hiding"
    got = (await a.get("/chats")).json()
    restored = next(c for c in got["archived"] if c["id"] == ALICE)
    assert restored["snippet"] == "After hiding"
    assert ALICE not in {c["id"] for c in got["chats"]}


async def test_archived_list_uses_only_the_current_users_cached_chats(env, monkeypatch):
    ann, bob = env.user("ann"), env.user("bob")
    await ann.link([{"id": ALICE, "kind": "individual", "name": "Ann's Alice", "archived": True},
                    {"id": "status@broadcast", "kind": "status", "archived": True}])
    await bob.link([{"id": ALICE, "kind": "individual", "name": "Bob's Alice"}])

    async def unavailable(*args):
        raise OpenWAError(503, "temporarily unavailable")

    monkeypatch.setattr(env.wa, "chats", unavailable)
    anns = (await ann.get("/chats")).json()
    bobs = (await bob.get("/chats")).json()
    assert anns["chats"] == []
    assert [(c["id"], c["name"]) for c in anns["archived"]] == [(ALICE, "Ann's Alice")]
    assert bobs["archived"] == []
    assert [(c["id"], c["name"], c["archived"]) for c in bobs["chats"]] == [(ALICE, "Bob's Alice", False)]


async def test_a_message_after_unarchiving_is_not_marked_archived_before_the_phone_asks(env):
    a = env.user("ann")
    await a.link()
    alice = env.fake.chats[a.sid][0]
    alice["archived"] = True
    await a.get("/chats")
    alice["archived"] = False  # on the main phone; no /chats since

    await a.hook("message.received", wa_msg("back1", ALICE, "hello again", 1_700_000_900))
    events = (await a.get("/events?since=0")).json()["events"]
    assert [e["data"]["archived"] for e in events if e["kind"] == "msg"] == [False]
    assert [e["data"]["archived"] for e in events if e["kind"] == "chat" and e["data"]["id"] == ALICE][-1] is False


@pytest.mark.parametrize("unarchived_again", [False, True])
async def test_a_slow_archive_check_retries_after_a_newer_chats_sync(env, monkeypatch, unarchived_again):
    a = env.user("ann")
    await a.link()
    alice = env.fake.chats[a.sid][0]
    alice["archived"] = True
    await a.get("/chats")
    alice["archived"] = False  # the hook's check will read this ...

    real, calls = env.wa.chats, []

    async def chats_then_a_sync_lands(sid, limit):
        calls.append(1)
        snapshot = [dict(c) for c in await real(sid, limit)]
        if len(calls) == 1:  # ... but the chat is archived again, and /chats stores that, before it answers
            alice["archived"] = True
            await a.get("/chats")
            alice["archived"] = not unarchived_again  # only a fresh check sees this
        return snapshot

    monkeypatch.setattr(env.wa, "chats", chats_then_a_sync_lands)
    await a.hook("message.received", wa_msg("race1", ALICE, "hello", 1_700_000_900))
    assert len(calls) == 3  # initial hook check, /chats sync, retried hook check
    row = env.db.one("SELECT archived FROM chats WHERE id=?", (ALICE,))
    assert bool(row["archived"]) is not unarchived_again
    events = (await a.get("/events?since=0")).json()["events"]
    assert [e["data"]["archived"] for e in events if e["kind"] == "msg"] == [not unarchived_again]


@pytest.mark.parametrize("concurrent_refresh", ["other-user", "failed-same-user"])
async def test_archive_check_still_unarchives_without_a_newer_successful_sync(
    env, monkeypatch, concurrent_refresh,
):
    ann, bob = env.user("ann"), env.user("bob")
    archived_alice = {"id": ALICE, "name": "Alice", "kind": "individual", "archived": True}
    await ann.link([dict(archived_alice)])
    await bob.link([dict(archived_alice)])
    env.fake.chats[ann.sid][0]["archived"] = False
    real_chats = env.wa.chats
    refresh_started = False

    async def chats(sid, limit):
        nonlocal refresh_started
        if refresh_started:
            if concurrent_refresh == "failed-same-user" and sid == ann.sid:
                raise OpenWAError(503, "temporarily unavailable")
            return await real_chats(sid, limit)
        assert sid == ann.sid
        snapshot = await real_chats(sid, limit)
        refresh_started = True
        refreshing = bob if concurrent_refresh == "other-user" else ann
        response = await refreshing.get("/chats")
        assert response.status_code == 200
        assert [chat["id"] for chat in response.json()["archived"]] == [ALICE]
        return snapshot

    monkeypatch.setattr(env.wa, "chats", chats)
    message_id = "unarchive-after-refresh"
    response = await ann.hook("message.received", wa_msg(message_id, ALICE, "hello", 1_700_000_900))
    assert response.status_code == 200
    assert refresh_started
    events = (await ann.get("/events?since=0")).json()["events"]
    assert [e["data"]["archived"] for e in events
            if e["kind"] == "msg" and e["data"]["id"] == message_id] == [False]
    assert [e["data"]["archived"] for e in events
            if e["kind"] == "chat" and e["data"]["id"] == ALICE][-1:] == [False]


async def test_a_cached_picture_swept_while_being_read_is_fetched_again(env, monkeypatch):
    a = env.user("ann")
    await a.link()
    jpeg = io.BytesIO()
    Image.new("RGB", (800, 600), (200, 30, 30)).save(jpeg, "JPEG")
    env.fake.media["pic1"] = (jpeg.getvalue(), "image/jpeg")
    await a.hook("message.received", wa_msg("pic1", ALICE, "", int(time.time()), type_="image"))
    first = await a.get("/media/pic1?w=320")
    assert first.status_code == 200
    raw = media.cache_path(env.settings.media_dir, a.id, "pic1", ".raw")
    for cached in raw.parent.glob("*.jpg"):  # drop the resized copy, so the original is read again
        cached.unlink()
    read = Path.read_bytes

    def swept(self):
        if self == raw:
            monkeypatch.setattr(Path, "read_bytes", read)
            self.unlink()
        return read(self)

    monkeypatch.setattr(Path, "read_bytes", swept)
    again = await a.get("/media/pic1?w=320")
    assert (again.status_code, again.content) == (200, first.content)
    assert raw.exists()  # refetched and cached again


async def test_messages_and_search_hits_say_when_their_chat_is_archived(env):
    a = env.user("ann")
    await a.link()
    archived = "31600000009@c.us"
    await a.hook("message.received", wa_msg("a1", archived, "spare key", 1_700_000_900))
    await a.hook("message.received", wa_msg("m1", ALICE, "spare room", 1_700_000_901))
    events = (await a.get("/events?since=0")).json()["events"]
    assert {e["data"]["chat"]: e["data"]["archived"] for e in events if e["kind"] == "msg"} == {
        archived: True, ALICE: False}
    hits = (await a.get("/search?q=spare")).json()["messages"]
    assert {h["chat"]: h["archived"] for h in hits} == {archived: True, ALICE: False}


async def test_hub_waiter_cap(monkeypatch):
    import asyncio

    import pytest
    from fastapi import HTTPException

    from belle_relay.app import Hub

    monkeypatch.setattr(Hub, "MAX_WAITERS", 2)
    h = Hub()
    t1 = asyncio.create_task(h.wait(1, 5))
    t2 = asyncio.create_task(h.wait(1, 5))
    await asyncio.sleep(0.05)               # both are parked in wait()
    with pytest.raises(HTTPException) as ei:
        await h.wait(1, 5)
    assert ei.value.status_code == 429
    h.notify(1)                            # wakes the two parked waits
    await asyncio.gather(t1, t2)
    assert h._waiting == 0                   # the counter is released


async def test_every_response_carries_nosniff(env):
    r = await env.http.get("/health")
    assert r.status_code == 200 and r.headers["X-Content-Type-Options"] == "nosniff"
    r = await env.http.get("/me")                    # 401 from the api-key dependency
    assert r.status_code == 401 and r.headers["X-Content-Type-Options"] == "nosniff"
    r = await env.http.get("/no-such-route")        # 404 from the router
    assert r.status_code == 404 and r.headers["X-Content-Type-Options"] == "nosniff"
