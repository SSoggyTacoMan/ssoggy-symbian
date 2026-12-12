"""A dropped socket that Baileys recovers from must not leave the account "not linked".

OpenWA announces session.disconnected for every socket drop, but a quick reconnect never moves the
session row off `ready`, and OpenWA never repeats an unchanged status, so no `ready` follows. The
relay used to stay in `connecting` and refuse every send and read receipt with 409.
"""

import asyncio
import io

from PIL import Image

from .conftest import wa_msg

ALICE = "31600000001@c.us"


async def test_send_after_a_recovered_disconnect(env):
    a = env.user("ann")
    await a.link()
    await a.hook("session.disconnected", {"sessionId": a.sid, "reason": "connection lost"})
    assert env.db.user(a.id)["state"] == "connecting"
    # The gateway's session is still ready: the send goes out instead of a 409.
    r = await a.post("/messages", json={"chat": ALICE, "text": "still here", "client_id": "r1"})
    assert r.status_code == 202, r.text
    assert env.db.user(a.id)["state"] == "ready"
    assert env.fake.sent[-1]["text"] == "still here"


async def test_read_receipt_after_a_recovered_disconnect(env):
    a = env.user("ann")
    await a.link()
    await a.hook("session.disconnected", {"sessionId": a.sid, "reason": "connection lost"})
    r = await a.post(f"/chats/{ALICE}/read")
    assert r.status_code == 200
    assert (a.sid, ALICE) in env.fake.read


async def test_still_refused_when_really_down(env):
    a = env.user("ann")
    await a.link()
    env.fake.sessions[a.sid]["status"] = "disconnected"
    await a.hook("session.disconnected", {"sessionId": a.sid, "reason": "connection lost"})
    r = await a.post("/messages", json={"chat": ALICE, "text": "nope", "client_id": "r2"})
    assert r.status_code == 409
    assert not any(s.get("text") == "nope" for s in env.fake.sent)


async def test_waiting_phone_sees_the_account_come_back(env):
    a = env.user("ann")
    await a.link()
    seq = env.db.last_seq(a.id)
    env.db.x("UPDATE users SET state='connecting' WHERE id=?", (a.id,))  # a disconnect nobody followed up
    await a.get("/events", params={"since": seq})
    await asyncio.sleep(0.05)
    assert env.db.user(a.id)["state"] == "ready"


async def test_ack_before_the_send_returns(env):
    a = env.user("ann")
    await a.link()

    async def ack_first(mid):  # WhatsApp's delivery receipt beats the gateway's answer
        await a.hook("message.ack", {"id": mid, "messageId": mid, "status": "delivered", "chatId": ALICE})

    env.fake.before_send_reply = ack_first
    sent = (await a.post("/messages", json={"chat": ALICE, "text": "fast", "client_id": "e1"})).json()
    assert sent["ack"] == "delivered"


async def test_late_failure_does_not_undo_read(env):
    a = env.user("ann")
    await a.link()
    sent = (await a.post("/messages", json={"chat": ALICE, "text": "hi", "client_id": "f1"})).json()
    await a.hook("message.sent", wa_msg(sent["id"], ALICE, "hi", sent["ts"], from_me=True))
    await a.hook("message.ack", {"id": sent["id"], "messageId": sent["id"], "status": "read", "chatId": ALICE})
    await a.hook("message.failed", {"id": sent["id"], "messageId": sent["id"], "status": "failed", "chatId": ALICE})
    msgs = (await a.get("/messages", params={"chat": ALICE})).json()["messages"]
    assert [m for m in msgs if m["id"] == sent["id"]][0]["ack"] == "read"


async def test_early_read_is_not_undone_by_an_early_failure(env):
    a = env.user("ann")
    await a.link()

    async def acks_first(mid):  # both receipts beat the gateway's answer, the failure last
        await a.hook("message.ack", {"id": mid, "messageId": mid, "status": "read", "chatId": ALICE})
        await a.hook("message.failed", {"id": mid, "messageId": mid, "status": "failed", "chatId": ALICE})

    env.fake.before_send_reply = acks_first
    sent = (await a.post("/messages", json={"chat": ALICE, "text": "quick", "client_id": "e2"})).json()
    assert sent["ack"] == "read"


async def test_state_check_from_before_an_unlink_is_dropped(env):
    a = env.user("ann")
    await a.link()
    env.db.x("UPDATE users SET state='connecting' WHERE id=?", (a.id,))

    async def unlink_meanwhile(sid):  # the gateway said "ready", then the user unlinked
        env.fake.before_session_reply = None
        r = await a.post("/link/reset")
        assert r.status_code == 200

    env.fake.before_session_reply = unlink_meanwhile
    r = await a.post("/messages", json={"chat": ALICE, "text": "late", "client_id": "s1"})
    assert r.status_code == 409
    assert env.db.user(a.id)["state"] == "unlinked"


async def test_state_check_started_during_logout_is_dropped(env):
    a = env.user("ann")
    await a.link()
    env.db.x("UPDATE users SET state='connecting' WHERE id=?", (a.id,))
    answer = asyncio.Event()
    started = {}

    async def slow_session(sid):  # the gateway still says "ready", but answers after the reset
        await answer.wait()

    async def send_during_logout(sid):
        env.fake.before_session_reply = slow_session
        started["send"] = asyncio.create_task(
            a.post("/messages", json={"chat": ALICE, "text": "mid", "client_id": "s2"}))
        await asyncio.sleep(0.05)

    env.fake.before_logout_reply = send_during_logout
    r = await a.post("/link/reset")
    assert r.status_code == 200
    env.fake.before_session_reply = None
    answer.set()
    assert (await started["send"]).status_code == 409
    assert env.db.user(a.id)["state"] == "unlinked"


async def test_reset_returns_the_event_cursor(env):
    a = env.user("ann")
    await a.link()
    r = await a.post("/link/reset")
    assert r.json()["seq"] == env.db.last_seq(a.id)


async def test_queued_message_only_leaves_from_its_own_number(env):
    a = env.user("ann")
    await a.link()
    env.fake.sessions[a.sid]["phone"] = "31600000001"
    number = (await a.get("/me")).json()["number"]
    assert number and "31600000001" not in number
    queued = {"chat": ALICE, "text": "written under the first number", "client_id": "n1", "number": number}
    assert (await a.post("/messages", json=queued)).status_code == 202

    env.fake.sessions[a.sid]["phone"] = "31600000002"  # linked again, as another number
    sent = len(env.fake.sent)
    r = await a.post("/messages", json={**queued, "client_id": "n2"})
    assert (r.status_code, r.json()["error"]) == (403, "written for another WhatsApp number")
    r = await a.post("/messages/photo", params={"chat": ALICE, "client_id": "n3", "number": number},
                     content=_png())
    assert r.status_code == 403, r.text
    assert len(env.fake.sent) == sent
    # What did go out before still answers its retry; an app without the stamp sends as before.
    assert (await a.post("/messages", json=queued)).status_code == 200
    env.db.x("DELETE FROM sends")
    r = await a.post("/messages", json={"chat": ALICE, "text": "old app", "client_id": "n4"})
    assert r.status_code == 202, r.text
    assert (await a.get("/me")).json()["number"] != number


def _png() -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (8, 8)).save(out, "PNG")
    return out.getvalue()
