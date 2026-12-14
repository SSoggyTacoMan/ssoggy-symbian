import asyncio

import belle_relay.hooks as hooks_mod
from .conftest import fake_clock, wa_msg

ALICE = "31600000001@c.us"
GROUP = "1203630@g.us"


async def test_health_needs_no_key(env):
    r = await env.http.get("/health")
    assert r.status_code == 200 and r.json()["ok"] is True


async def test_key_only_in_header(env):
    a = env.user("ann")
    assert (await env.http.get("/me")).status_code == 401
    assert (await env.http.get(f"/me?key={a.key}")).status_code == 401
    assert (await env.http.get("/me", headers={"X-Api-Key": "bc_wrong"})).status_code == 401
    r = await a.get("/me")
    assert r.status_code == 200 and r.json()["state"] == "unlinked"


async def test_link_with_qr(env):
    a = env.user("ann")
    r = await a.post("/link/start")
    assert r.status_code == 200
    await asyncio.sleep(0.05)
    s = env.fake.sessions[a.sid]
    assert s["engineLoaded"] and s["webhooks"][0]["url"] == f"http://relay:8080/hook/{a.id}"
    assert s["webhooks"][0]["secret"] == env.db.user(a.id)["hook_secret"]
    assert (await a.get("/me")).json()["state"] == "linking"
    r = await a.get("/link/qr.png")
    assert r.status_code == 200 and r.headers["content-type"] == "image/png"
    assert r.content == env.fake.qr_png
    # second start doesn't create a second session or webhook
    await a.post("/link/start")
    assert len(env.fake.sessions) == 1 and len(s["webhooks"]) == 1
    s["status"] = "ready"
    await a.hook("session.authenticated", {"sessionId": a.sid, "phone": "316", "pushName": "Ann"})
    assert (await a.get("/me")).json()["state"] == "ready"


async def test_link_with_phone_number(env):
    a = env.user("ann")
    await a.post("/link/start")
    await asyncio.sleep(0.05)
    assert (await a.post("/link/code", json={"phone": "+31 6"})).status_code == 400
    r = await a.post("/link/code", json={"phone": "+31 6 12345678"})
    assert r.status_code == 200 and r.json() == {"code": "ABCD-1234"}
    assert env.fake.calls[-1] == f"pair {a.sid} 31612345678"
    r = await a.post("/link/code", json={"phone": "31612345678"})
    assert r.status_code == 429  # one code per 30 s


async def test_chat_list(env):
    a = env.user("ann")
    await a.link()
    chats = (await a.get("/chats")).json()["chats"]
    assert [c["id"] for c in chats] == [ALICE, GROUP]  # status + archived hidden, newest first
    alice, group = chats
    assert alice["initials"] == "AO" and alice["unread"] == 2 and alice["snippet"] == "hi there"
    assert group["group"] and group["muted"] and group["snippet"] == "Photo"


async def test_history_and_paging(env):
    a = env.user("ann")
    await a.link()
    env.fake.history[(a.sid, ALICE)] = [wa_msg(f"m{i:03}", ALICE, f"msg {i}", 1_700_000_000 + i, from_me=i % 2 == 0) for i in range(120)]
    r = (await a.get("/messages", params={"chat": ALICE, "limit": 30})).json()
    msgs = r["messages"]
    assert [m["body"] for m in msgs] == [f"msg {i}" for i in range(90, 120)] and r["more"]
    assert msgs[-1]["me"] is False and msgs[-2]["ack"] == "sent"
    older = (await a.get("/messages", params={"chat": ALICE, "before": msgs[0]["id"], "limit": 30})).json()
    assert [m["body"] for m in older["messages"]] == [f"msg {i}" for i in range(60, 90)]
    # beyond the first 50 cached messages the relay pulls deeper history
    oldest = (await a.get("/messages", params={"chat": ALICE, "before": older["messages"][0]["id"], "limit": 50})).json()
    assert [m["body"] for m in oldest["messages"]] == [f"msg {i}" for i in range(10, 60)]


async def test_send_idempotent_and_existing_chats_only(env):
    a = env.user("ann")
    await a.link()
    r = await a.post("/messages", json={"chat": ALICE, "text": "hello", "client_id": "c1"})
    assert r.status_code == 202, r.text
    sent = r.json()
    assert sent["client_id"] == "c1" and sent["ack"] == "pending" and sent["me"]
    assert env.fake.sent[-1]["chatId"] == ALICE and env.fake.sent[-1]["idem"] == f"belle-{a.id}-c1"
    again = await a.post("/messages", json={"chat": ALICE, "text": "hello", "client_id": "c1"})
    assert again.status_code == 200 and again.json()["id"] == sent["id"] and len(env.fake.sent) == 1
    # a number with no existing chat can't be messaged
    r = await a.post("/messages", json={"chat": "31699999999@c.us", "text": "spam", "client_id": "c2"})
    assert r.status_code == 404
    assert (await a.post("/messages", json={"chat": ALICE, "text": "  ", "client_id": "c3"})).status_code == 400
    assert (await a.post("/messages", json={"chat": ALICE, "text": "x" * 5000, "client_id": "c4"})).status_code == 400


async def test_rate_limit_and_cooldown(env):
    a = env.user("ann")
    await a.link()
    assert (await a.post("/messages", json={"chat": ALICE, "text": "1", "client_id": "r1"})).status_code == 202
    # The first refusal only says wait; coming back before that wait is over earns strikes.
    for i in range(3):
        r = await a.post("/messages", json={"chat": ALICE, "text": "x", "client_id": f"r{i + 2}"})
        assert r.status_code == 429 and r.json()["reason"] == "too_fast" and r.json()["retry_after"] >= 1
    assert len(env.db.q("SELECT * FROM strikes")) == 2
    r = await a.post("/messages", json={"chat": ALICE, "text": "x", "client_id": "r9"})
    assert r.status_code == 429 and r.json()["reason"] == "cooldown" and r.json()["retry_after"] > 800
    assert len(env.fake.sent) == 1


async def test_a_phone_that_waits_as_told_is_never_cooled_down(env, monkeypatch):
    """The phone can't see the token bucket, so it hits it now and then; if it waits each time as
    told, every message goes out and no cool-down ever starts."""


    clock = [1_800_000_000.0]
    fake_clock(monkeypatch, lambda: clock[0])
    a = env.user("ann")
    await a.link()
    sent, refusals = 0, 0
    while sent < 15:
        r = await a.post("/messages", json={"chat": ALICE, "text": f"m{sent}", "client_id": f"p{sent}"})
        if r.status_code == 429:
            assert r.json()["reason"] != "cooldown"
            refusals += 1
            clock[0] += r.json()["retry_after"]
            continue
        assert r.status_code == 202, r.text
        sent += 1
        clock[0] += 3.2  # the phone's own pacing
    assert refusals > 0  # it did run into the bucket
    assert not env.db.q("SELECT * FROM strikes")
    assert len(env.fake.sent) == 15


async def test_gateway_send_failure_is_502(env):
    a = env.user("ann")
    await a.link()
    env.fake.fail_send = True
    r = await a.post("/messages", json={"chat": ALICE, "text": "hi", "client_id": "f1"})
    assert r.status_code == 502


async def test_hook_body_is_capped_before_reading(env, monkeypatch):
    """An oversized webhook is refused 413 by the declared Content-Length alone —
    it is never read into memory just to check its signature."""
    a = env.user("ann")
    await a.link()
    monkeypatch.setattr(hooks_mod, "MAX_HOOK_BODY", 128)
    m = wa_msg("big1", ALICE, "x" * 512, 1_700_000_700)
    r = await a.hook("message.received", m)
    assert r.status_code == 413
    monkeypatch.setattr(hooks_mod, "MAX_HOOK_BODY", 4096)
    r = await a.hook("message.received", m, delivery="d-big")
    assert r.status_code == 200


async def test_hook_survives_malformed_events(env):
    """A signed but malformed hook must answer 200 (dropped, logged), not 500 —
    a 500 would make the gateway retry the same broken event forever."""
    import hashlib
    import hmac as hmac_mod

    a = env.user("ann")
    await a.link()
    secret = env.db.user(a.id)["hook_secret"].encode()

    def post_raw(body: bytes, event=""):
        sig = "sha256=" + hmac_mod.new(secret, body, hashlib.sha256).hexdigest()
        return env.http.post(
            f"/hook/{a.id}", content=body,
            headers={"Content-Type": "application/json", "X-OpenWA-Signature": sig, "X-OpenWA-Event": event},
        )

    import json as json_mod
    base = {"sessionId": a.sid, "deliveryId": "dlv-bad1"}
    r = await post_raw(json_mod.dumps({**base, "event": "message.received", "data": "not-a-dict"}).encode())
    assert r.status_code == 200
    r = await post_raw(json_mod.dumps({**base, "deliveryId": "dlv-bad2", "event": "message.received",
                                       "data": {"kind": "individual"}}).encode())
    assert r.status_code == 200          # missing id: dropped by handle_event's guard
    r = await post_raw(b"this is not json")
    assert r.status_code == 400
    # the relay is still alive and serving
    assert (await a.get("/me")).status_code == 200


async def test_webhook_signature_and_dedupe(env):
    a = env.user("ann")
    await a.link()
    m = wa_msg("in1", ALICE, "yo", 1_700_000_500)
    assert (await a.hook("message.received", m, secret="wrong")).status_code == 401
    assert (await a.hook("message.received", m, delivery="d1")).status_code == 200
    assert (await a.hook("message.received", m, delivery="d1")).json().get("dup")
    evs = (await a.get("/events", params={"since": 0})).json()["events"]
    msg_events = [e for e in evs if e["kind"] == "msg"]
    assert len(msg_events) == 1 and msg_events[0]["data"]["body"] == "yo" and msg_events[0]["data"]["new"]
    chat = [c for c in (await a.get("/chats")).json()["chats"] if c["id"] == ALICE][0]
    assert chat["snippet"] == "yo"


async def test_long_poll_wakes_on_new_message(env):
    a = env.user("ann")
    await a.link()
    seq = (await a.get("/me")).json()["last_seq"]
    poll = asyncio.create_task(a.get("/events", params={"since": seq}))
    await asyncio.sleep(0.2)
    assert not poll.done()
    await a.hook("message.received", wa_msg("in2", ALICE, "ping", 1_700_000_600))
    r = await asyncio.wait_for(poll, 2)
    assert r.json()["events"][0]["data"]["body"] == "ping"
    # nothing new: returns empty after the timeout
    r = await a.get("/events", params={"since": r.json()["seq"] + 1000})
    assert r.json()["reset"] is True


async def test_ack_flow(env):
    a = env.user("ann")
    await a.link()
    sent = (await a.post("/messages", json={"chat": ALICE, "text": "hi", "client_id": "k1"})).json()
    await a.hook("message.sent", wa_msg(sent["id"], ALICE, "hi", sent["ts"], from_me=True))
    await a.hook("message.ack", {"id": sent["id"], "messageId": sent["id"], "status": "read", "ack": 3, "chatId": ALICE})
    await a.hook("message.ack", {"id": sent["id"], "messageId": sent["id"], "status": "delivered", "ack": 2, "chatId": ALICE})
    acks = [e["data"]["ack"] for e in (await a.get("/events", params={"since": 0})).json()["events"] if e["kind"] == "ack"]
    assert acks == ["sent", "read"] or acks == ["read"]
    msgs = (await a.get("/messages", params={"chat": ALICE})).json()["messages"]
    assert [m for m in msgs if m["id"] == sent["id"]][0]["ack"] == "read"


async def test_read_mute_hide_delete(env):
    a = env.user("ann")
    await a.link()
    env.fake.history[(a.sid, ALICE)] = [wa_msg("h1", ALICE, "old", 1_700_000_001)]
    await a.get("/messages", params={"chat": ALICE})
    assert (await a.post(f"/chats/{ALICE}/read")).status_code == 200
    assert env.fake.read[-1] == (a.sid, ALICE)
    assert (await a.post(f"/chats/{ALICE}/mute", json={"muted": True})).json()["muted"]
    assert (await a.delete("/messages/h1")).status_code == 200
    assert (await a.get("/messages", params={"chat": ALICE})).json()["messages"] == []
    assert (await a.delete(f"/chats/{ALICE}")).status_code == 200
    ids = [c["id"] for c in (await a.get("/chats")).json()["chats"]]
    assert ALICE not in ids
    await a.hook("message.received", wa_msg("new1", ALICE, "back", 1_700_000_900))
    ids = [c["id"] for c in (await a.get("/chats")).json()["chats"]]
    assert ALICE in ids


async def test_link_reset_is_rate_limited(env):
    a = env.user("ann")
    await a.link()
    assert (await a.post("/link/reset")).status_code == 200
    r = await a.post("/link/reset")
    assert r.status_code == 429 and r.json()["retry_after"] == 30   # one unlink per 30 s, like /link/code


async def test_link_reset_forgets_cache(env):
    a = env.user("ann")
    await a.link()
    r = await a.post("/link/reset")
    assert r.json()["state"] == "unlinked"
    assert (await a.get("/chats")).json()["chats"] == []
    assert f"logout {a.sid}" in env.fake.calls


async def test_gateway_down_me_still_answers(env):
    a = env.user("ann")
    await a.link()
    env.fake.sessions.clear()  # gateway lost everything -> 404 on session
    r = await a.get("/me")
    assert r.status_code == 200 and r.json()["gateway"] == "down"


async def test_group_message_author(env):
    a = env.user("ann")
    await a.link()
    await a.hook("message.received", wa_msg("g1", GROUP, "hey all", 1_700_000_700, author="31611111111@c.us",
                                            contact={"pushName": "Bob"}))
    msgs = (await a.get("/messages", params={"chat": GROUP})).json()["messages"]
    assert msgs[-1]["author"] == "Bob"


async def test_group_preview_names_the_sender(env):
    u = env.user("gina")
    group = "120363000000001@g.us"
    await u.link(chats=[{"id": group, "name": "Crew", "isGroup": True, "kind": "group", "unreadCount": 0,
                         "timestamp": 1_700_000_000, "lastMessage": "", "lastMessageType": "text",
                         "archived": False, "pinned": False, "muted": False}])
    await u.get("/chats")
    msg = wa_msg("gm1", group, "Pizza after?", 1_700_000_100, author="31655555555@c.us", contact={"pushName": "Jonas Berg"})
    msg["from"] = group
    await u.hook("message.received", msg)
    chats = (await u.get("/chats")).json()["chats"]
    assert [c["snippet"] for c in chats if c["id"] == group] == ["Jonas: Pizza after?"]
    msgs = (await u.get("/messages", params={"chat": group})).json()["messages"]
    assert msgs[-1]["author"] == "Jonas Berg"
