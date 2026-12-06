"""Reply, react, edit, delete for everyone and forward: what goes to OpenWA and what the phone sees."""

import time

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
    env.fake.sessions[a.sid]["phone"] = "+31 6 99999999"
    await a.get("/me")  # learns the linked number
    await a.hook("message.reaction", {"messageId": "IN1", "chatId": ALICE, "reaction": "❤️", "senderId": "31699999999@c.us"})
    assert (await messages(a))["IN1"]["reactions"] == [{"e": "❤️", "n": 1, "me": True}]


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
