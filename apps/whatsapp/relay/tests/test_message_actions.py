"""Reply, react, edit, delete for everyone and forward: what goes to OpenWA and what the phone sees."""

import asyncio
import time
from types import SimpleNamespace

import pytest

from belle_relay import app, convert, media

from .conftest import wa_msg

ALICE = "31600000001@c.us"
GROUP = "1203630@g.us"


async def setup(env, name="ann"):
    a = env.user(name)
    await a.link()
    now = int(time.time())
    await a.hook("message.received", wa_msg("IN1", ALICE, "Are you coming tonight?", now - 60))
    return a


def later(env):
    """As if the user had waited: the per-key gap between sends is part of the policy, not of these tests."""
    env.db.x("UPDATE sends SET ts=ts-60")


async def messages(a, chat=ALICE):
    return {m["id"]: m for m in (await a.get("/messages", params={"chat": chat})).json()["messages"]}


async def test_reply_quotes_the_message(env):
    a = await setup(env)
    r = await a.post("/messages", json={"chat": ALICE, "text": "Yes!", "client_id": "c1", "reply_to": "IN1"})
    assert r.status_code == 202, r.text
    assert r.json()["quoted"] == "Are you coming tonight?"
    assert env.fake.sent[-1]["quotedMessageId"] == "IN1"
    # a reply to a message in another chat is refused before anything goes out
    await a.hook("message.received", wa_msg("G1", GROUP, "group msg", int(time.time()), author="316@c.us"))
    later(env)
    r = await a.post("/messages", json={"chat": ALICE, "text": "x", "client_id": "c2", "reply_to": "G1"})
    assert r.status_code == 400 and len(env.fake.sent) == 1


async def test_reply_retry_survives_local_deletion_of_its_quote(env):
    a = await setup(env)
    payload = {"chat": ALICE, "text": "Yes!", "client_id": "c1", "reply_to": "IN1"}
    first = await a.post("/messages", json=payload)
    assert first.status_code == 202
    assert (await a.delete("/messages/IN1")).status_code == 200

    retry = await a.post("/messages", json=payload)
    assert retry.status_code == 200 and retry.json() == first.json()
    assert len(env.fake.sent) == 1


async def test_react_and_take_it_back(env):
    a = await setup(env)
    r = await a.post("/messages/IN1/react", json={"emoji": "👍"})
    assert r.status_code == 200, r.text
    assert r.json()["reactions"] == [{"e": "👍", "n": 1, "me": True}]
    assert env.fake.actions[-1] == {"chatId": ALICE, "messageId": "IN1", "emoji": "👍", "path": "react"}
    # theirs comes in by webhook and is counted beside ours
    await a.hook("message.reaction", {"messageId": "IN1", "chatId": ALICE, "reaction": "👍", "senderId": ALICE})
    assert (await messages(a))["IN1"]["reactions"] == [{"e": "👍", "n": 2, "me": True}]
    later(env)
    await a.post("/messages/IN1/react", json={"emoji": ""})
    assert (await messages(a))["IN1"]["reactions"] == [{"e": "👍", "n": 1, "me": False}]
    await a.hook("message.reaction", {"messageId": "IN1", "chatId": ALICE, "reaction": "", "senderId": ALICE})
    assert "reactions" not in (await messages(a))["IN1"]


async def test_reaction_from_our_main_phone_counts_as_ours(env):
    a = await setup(env)
    event = {"messageId": "IN1", "chatId": ALICE, "reaction": "❤️", "senderId": "31699999999:2@c.us"}
    await a.hook("message.reaction", event)
    assert env.db.user(a.id)["phone"] == ""
    env.fake.sessions[a.sid]["phone"] = "+31 6 99999999"
    await a.get("/me")
    assert (await messages(a))["IN1"]["reactions"] == [{"e": "❤️", "n": 1, "me": True}]

    assert (await a.post("/messages/IN1/react", json={"emoji": ""})).status_code == 200
    await a.hook("message.reaction", {**event, "reaction": "", "senderId": "31699999999@c.us"})
    assert "reactions" not in (await messages(a))["IN1"]


async def test_reaction_webhook_does_not_resurface_a_locally_deleted_message(env):
    a = await setup(env)
    assert (await a.delete("/messages/IN1")).status_code == 200
    cursor = env.db.last_seq(a.id)
    await a.hook("message.reaction", {"messageId": "IN1", "chatId": ALICE, "reaction": "👍", "senderId": ALICE})

    assert env.db.events_since(a.id, cursor) == []
    assert "IN1" not in await messages(a)


async def test_edit_own_text_only_and_in_time(env):
    a = await setup(env)
    sent = (await a.post("/messages", json={"chat": ALICE, "text": "On my way", "client_id": "c1"})).json()
    later(env)
    r = await a.post(f"/messages/{sent['id']}/edit", json={"text": "On my way, 10 min"})
    assert r.status_code == 200 and r.json()["body"] == "On my way, 10 min" and r.json()["edited"]
    assert env.fake.actions[-1]["path"] == "edit"
    later(env)
    assert (await a.post("/messages/IN1/edit", json={"text": "nope"})).status_code == 403
    env.db.x("UPDATE messages SET ts=ts-3600 WHERE id=?", (sent["id"],))
    later(env)
    assert (await a.post(f"/messages/{sent['id']}/edit", json={"text": "late"})).status_code == 409


async def test_incoming_edit_is_marked(env):
    a = await setup(env)
    await a.hook("message.edited", {"messageId": "IN1", "chatId": ALICE, "body": "Are you coming tomorrow?"})
    m = (await messages(a))["IN1"]
    assert m["body"] == "Are you coming tomorrow?" and m["edited"]


async def test_delete_for_everyone(env):
    a = await setup(env)
    sent = (await a.post("/messages", json={"chat": ALICE, "text": "oops", "client_id": "c1"})).json()
    later(env)
    assert (await a.delete("/messages/IN1", params={"everyone": "true"})).status_code == 403
    later(env)
    r = await a.delete(f"/messages/{sent['id']}", params={"everyone": "true"})
    assert r.status_code == 200 and r.json()["body"] == "You deleted this message" and r.json()["type"] == "other"
    assert env.fake.actions[-1] == {"chatId": ALICE, "messageId": sent["id"], "forEveryone": True, "path": "delete"}
    # "for me" still only hides it here
    n = len(env.fake.actions)
    later(env)
    assert (await a.delete("/messages/IN1")).status_code == 200
    assert len(env.fake.actions) == n and "IN1" not in await messages(a)


async def test_forward_to_an_existing_chat(env):
    a = await setup(env)
    r = await a.post("/messages/IN1/forward", json={"to": GROUP, "client_id": "f1"})
    assert r.status_code == 202, r.text
    assert r.json()["chat"] == GROUP and r.json()["body"] == "Are you coming tonight?"
    assert env.fake.sent[-1]["path"] == "forward" and env.fake.sent[-1]["fromChatId"] == ALICE
    later(env)
    again = await a.post("/messages/IN1/forward", json={"to": GROUP, "client_id": "f1"})
    assert again.status_code == 200 and len(env.fake.sent) == 1  # same client_id: not sent twice
    # never to a number that has no chat here
    later(env)
    assert (await a.post("/messages/IN1/forward", json={"to": "31655555555@c.us", "client_id": "f2"})).status_code == 404


async def test_actions_are_rate_limited_and_isolated(env):
    a = await setup(env)
    b = env.user("bob")
    await b.link()
    assert (await b.post("/messages/IN1/react", json={"emoji": "👍"})).status_code == 404
    assert (await b.post("/messages/IN1/forward", json={"to": GROUP, "client_id": "f1"})).status_code == 404
    before = env.db.one("SELECT COUNT(*) AS n FROM sends WHERE user_id=?", (a.id,))["n"]
    await a.post("/messages/IN1/react", json={"emoji": "👍"})
    assert env.db.one("SELECT COUNT(*) AS n FROM sends WHERE user_id=?", (a.id,))["n"] == before + 1


@pytest.mark.parametrize(("reply_to", "status"), [(42, 400), ("missing", 404), ("deleted", 404)])
async def test_reply_rejects_invalid_or_unavailable_targets(env, reply_to, status):
    a = await setup(env)
    if reply_to == "deleted":
        await a.hook("message.received", wa_msg("deleted", ALICE, "hidden", int(time.time())))
        assert (await a.delete("/messages/deleted")).status_code == 200

    r = await a.post("/messages", json={"chat": ALICE, "text": "Reply", "client_id": "c1", "reply_to": reply_to})

    assert r.status_code == status, r.text
    assert not env.fake.sent


async def test_reply_persists_a_bounded_quote(env):
    a = await setup(env)
    original = "x" * 300 + "truncated"
    await a.hook("message.received", wa_msg("long", ALICE, original, int(time.time())))
    r = await a.post("/messages", json={"chat": ALICE, "text": "Reply", "client_id": "c1", "reply_to": "long"})

    assert r.status_code == 202, r.text
    mid = r.json()["id"]
    assert r.json()["quoted"] == "x" * 300
    assert (await messages(a))[mid]["quoted"] == r.json()["quoted"]
    assert (await messages(a))["long"]["body"] == original


@pytest.mark.parametrize("payload", [{"emoji": 42}, {"emoji": "👍 👍"}, {"emoji": "👍" * 17}, []])
async def test_invalid_reaction_leaves_message_and_send_budget_unchanged(env, payload):
    a = await setup(env)
    before = await messages(a)

    r = await a.post("/messages/IN1/react", json=payload)

    assert r.status_code == 400, r.text
    assert await messages(a) == before
    assert not env.fake.actions
    assert not env.db.q("SELECT ts FROM sends WHERE user_id=?", (a.id,))


@pytest.mark.parametrize("action", ["react", "edit", "delete", "forward"])
async def test_actions_share_the_text_send_limit(env, monkeypatch, action):
    a = await setup(env)
    now = time.time()
    # Keep both requests within the send gap without relying on wall-clock timing.
    monkeypatch.setattr(app, "time", SimpleNamespace(time=lambda: now, monotonic=time.monotonic))
    sent = await a.post("/messages", json={"chat": ALICE, "text": "Original", "client_id": "c1"})
    assert sent.status_code == 202, sent.text
    mid = sent.json()["id"]
    before = await messages(a)

    if action == "delete":
        r = await a.delete(f"/messages/{mid}", params={"everyone": "true"})
    else:
        payloads = {"react": {"emoji": "👍"}, "edit": {"text": "Changed"},
                    "forward": {"to": GROUP, "client_id": "f1"}}
        r = await a.post(f"/messages/{mid}/{action}", json=payloads[action])

    assert r.status_code == 429, r.text
    assert r.json()["reason"] == "too_fast"
    assert not env.fake.actions
    assert len(env.fake.sent) == 1
    assert await messages(a) == before


@pytest.mark.parametrize("action", ["react", "edit", "delete"])
async def test_gateway_rejection_does_not_change_the_message(env, action):
    a = await setup(env)
    sent = await a.post("/messages", json={"chat": ALICE, "text": "Original", "client_id": "c1"})
    assert sent.status_code == 202, sent.text
    mid = sent.json()["id"]
    later(env)
    before = (await messages(a))[mid]
    env.fake.fail_send = True

    if action == "delete":
        r = await a.delete(f"/messages/{mid}", params={"everyone": "true"})
    else:
        payload = {"emoji": "👍"} if action == "react" else {"text": "Changed"}
        r = await a.post(f"/messages/{mid}/{action}", json=payload)

    assert r.status_code == 502, r.text
    assert (await messages(a))[mid] == before


@pytest.mark.parametrize("seconds_past_window", [0, 1], ids=["at-limit", "expired"])
@pytest.mark.parametrize("action", ["edit", "delete"])
async def test_own_message_action_time_boundary(env, monkeypatch, action, seconds_past_window):
    a = await setup(env)
    now = int(time.time())
    window = 15 * 60 if action == "edit" else 2 * 86400
    original = wa_msg("out", ALICE, "Original", now - window - seconds_past_window, from_me=True)
    assert (await a.hook("message.sent", original)).status_code == 200
    monkeypatch.setattr(app, "time", SimpleNamespace(time=lambda: now, monotonic=time.monotonic))

    if action == "delete":
        r = await a.delete("/messages/out", params={"everyone": "true"})
    else:
        r = await a.post("/messages/out/edit", json={"text": "Changed"})

    if seconds_past_window:
        assert r.status_code == 409, r.text
        assert not env.fake.actions
        assert (await messages(a))["out"]["body"] == "Original"
    else:
        assert r.status_code == 200, r.text
        assert [call["path"] for call in env.fake.actions] == [action]


@pytest.mark.parametrize("tie", [False, True])
async def test_edit_refreshes_only_the_latest_message_preview(env, tie):
    a = await setup(env)
    now = int(time.time())
    # Deliver the lower ID last to verify the preview uses the same ordering as the chat.
    for mid, body, ts in [("z-latest", "Latest", now - 10), ("old", "Old", now - (10 if tie else 20))]:
        assert (await a.hook("message.sent", wa_msg(mid, ALICE, body, ts, from_me=True))).status_code == 200

    async def preview():
        chats = (await a.get("/chats")).json()["chats"]
        return next(chat["snippet"] for chat in chats if chat["id"] == ALICE)

    r = await a.post("/messages/old/edit", json={"text": "Older, edited"})
    assert r.status_code == 200, r.text
    assert await preview() == "Latest"
    later(env)
    r = await a.post("/messages/z-latest/edit", json={"text": "Latest, edited"})
    assert r.status_code == 200, r.text
    assert await preview() == "Latest, edited"
    events = (await a.get("/events", params={"since": 0})).json()["events"]
    edits = [e["data"] for e in events if e["kind"] == "msg" and e["data"].get("edited")]
    assert [(m["id"], m["body"]) for m in edits] == [("old", "Older, edited"), ("z-latest", "Latest, edited")]


async def test_delete_updates_only_the_latest_preview(env):
    a = await setup(env)
    now = int(time.time())
    for mid in ["old", "z-latest"]:
        await a.hook("message.sent", wa_msg(mid, ALICE, mid, now, from_me=True))
    cursor = env.db.last_seq(a.id)
    assert (await a.delete("/messages/old", params={"everyone": "true"})).status_code == 200
    assert [e["kind"] for e in env.db.events_since(a.id, cursor)] == ["msg"]
    later(env)
    cursor = env.db.last_seq(a.id)
    assert (await a.delete("/messages/z-latest", params={"everyone": "true"})).status_code == 200
    msg, chat = env.db.events_since(a.id, cursor)
    assert msg["data"]["type"] == "other"
    assert chat["kind"] == "chat" and chat["data"]["snippet"] == "You deleted this message"


async def test_edit_does_not_overwrite_a_revocation_during_gateway_request(env, monkeypatch):
    a = await setup(env)
    now = int(time.time())
    await a.hook("message.sent", wa_msg("out", ALICE, "Original", now, from_me=True))

    async def revoke(*args):
        await a.hook("message.revoked", {"revokedId": "out"})

    monkeypatch.setattr(env.wa, "edit", revoke)
    cursor = env.db.last_seq(a.id)
    resp = await a.post("/messages/out/edit", json={"text": "Changed"})

    assert resp.status_code == 200 and resp.json()["body"] == "This message was deleted"
    assert resp.json()["type"] == "other" and not resp.json().get("edited")
    assert all(e["kind"] == "msg" for e in env.db.events_since(a.id, cursor))


@pytest.mark.parametrize("echo_during_request", [False, True])
async def test_forward_preserves_cached_media_when_gateway_returns_no_id(env, monkeypatch, echo_during_request):
    a = await setup(env)
    await a.hook("message.received", wa_msg("photo", ALICE, "Caption", int(time.time()), type_="image"))
    root = env.settings.media_dir
    photo = b"cached original media"
    media.cache_path(root, a.id, "photo", ".raw").write_bytes(photo)
    forward = env.wa.forward

    echo = None
    result = None

    async def without_message_id(*args):
        nonlocal echo, result
        result = await forward(*args)
        if echo_during_request:
            echo = asyncio.create_task(send_echo())
            await asyncio.sleep(0)
        return {"timestamp": result["timestamp"]}

    async def send_echo(forwarded=True, mid=None):
        return await a.hook("message.sent", wa_msg(
            mid or result["messageId"], GROUP, "Caption", result["timestamp"],
            from_me=True, type_="image", isForwarded=forwarded,
        ))

    monkeypatch.setattr(env.wa, "forward", without_message_id)
    request = {"to": GROUP, "client_id": "f1"}
    first = await a.post("/messages/photo/forward", json=request)
    assert first.status_code == 202, first.text
    copy = first.json()
    assert copy["id"] != "photo"
    assert (copy["chat"], copy["type"], copy["body"]) == (GROUP, "image", "Caption")
    if echo is None:
        assert (await messages(a, GROUP))[copy["id"]]["type"] == "image"
        assert media.cache_path(root, a.id, copy["id"], ".raw").read_bytes() == photo
        assert (await a.post("/messages", json={"chat": GROUP, "client_id": "q1", "text": "reply",
                                                "reply_to": copy["id"]})).status_code == 409
        assert (await a.post(f"/messages/{copy['id']}/forward", json={"to": ALICE, "client_id": "f2"})).status_code == 409
        assert (await a.post(f"/messages/{copy['id']}/react", json={"emoji": "👍"})).status_code == 409
        assert (await send_echo(False, "unrelated")).status_code == 200
        assert (await messages(a, GROUP))["unrelated"].get("client_id") is None
        echo = asyncio.create_task(send_echo())
    assert (await echo).status_code == 200
    retry = await a.post("/messages/photo/forward", json=request)
    mid = result["messageId"]
    rows = await messages(a, GROUP)
    assert retry.status_code == 200 and retry.json() == rows[mid]
    assert rows[mid]["client_id"] == "f1" and rows[mid]["ack"] == "sent"
    assert copy["id"] not in rows and len(env.fake.sent) == 1 and not env.fake.actions
    assert media.cache_path(root, a.id, mid, ".raw").read_bytes() == photo


def test_reaction_summary_groups_by_emoji_and_sorts_by_count():
    raw = '{"peer1": "😂", "me": "👍", "peer2": "👍", "peer3": ""}'

    assert convert.reactions_out(raw) == [
        {"e": "👍", "n": 2, "me": True},
        {"e": "😂", "n": 1, "me": False},
    ]


@pytest.mark.parametrize("raw", ["", "{}", "invalid JSON"])
def test_reaction_summary_tolerates_empty_or_corrupt_storage(raw):
    assert convert.reactions_out(raw) == []
