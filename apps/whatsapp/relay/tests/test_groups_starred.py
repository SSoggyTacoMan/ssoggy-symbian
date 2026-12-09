"""W6: group info (read only), local stars, search over the new kinds."""

from __future__ import annotations

from .conftest import wa_msg

ALICE = "31600000001@c.us"
GROUP = "1203630@g.us"


async def setup(env, phone="31699999999"):
    a = env.user("ann")
    await a.link()
    env.db.x("UPDATE users SET phone=? WHERE id=?", (phone, a.id))
    return a


async def test_group_info_is_read_only_sorted_and_cached(env):
    a = await setup(env)
    env.fake.groups[GROUP] = {
        "id": GROUP, "name": "Group of ann", "description": "Weekend plans", "createdAt": 1_600_000_000,
        "participants": [
            {"id": "31611111111@c.us", "number": "31611111111", "name": "Zoe", "isAdmin": False, "isSuperAdmin": False},
            {"id": "31622222222@c.us", "number": "31622222222", "name": "Bob", "isAdmin": True, "isSuperAdmin": True},
            {"id": "31699999999@c.us", "number": "31699999999", "isAdmin": False, "isSuperAdmin": False},
            {"id": "31633333333@c.us", "number": "31633333333", "isAdmin": False, "isSuperAdmin": False},
            {"id": "31644444444@c.us", "number": "31644444444", "name": "anna", "isAdmin": False, "isSuperAdmin": False},
        ]}
    r = await a.get(f"/groups/{GROUP}")
    assert r.status_code == 200, r.text
    g = r.json()
    assert g["name"] == "Group of ann" and g["desc"] == "Weekend plans" and g["count"] == 5
    assert [m["name"] for m in g["members"]] == ["Bob", "+31633333333", "anna", "Zoe", "You"]
    assert g["members"][0]["admin"] and g["members"][0]["owner"] and g["members"][-1]["me"]
    await a.get(f"/groups/{GROUP}")
    assert env.fake.group_reads == 1  # second look within 10 min: cached
    assert env.fake.sent == [] and env.fake.actions == []


async def test_group_info_only_for_own_groups(env):
    a = await setup(env)
    b = env.user("bob")
    await b.link(chats=[])
    env.fake.groups[GROUP] = {"id": GROUP, "name": "x", "participants": []}
    assert (await b.get(f"/groups/{GROUP}")).status_code == 404   # not bob's chat
    assert (await a.get(f"/groups/{ALICE}")).status_code == 404   # not a group
    assert (await a.get("/groups/nope@g.us")).status_code == 404


async def test_star_is_local_and_listed(env):
    a = await setup(env)
    await a.hook("message.received", wa_msg("S1", ALICE, "the address is Main St 5", 100))
    await a.hook("message.received", wa_msg("S2", GROUP, "bring snacks", 200, author="31611111111@c.us"))
    for mid in ("S1", "S2"):
        r = await a.post(f"/messages/{mid}/star", json={"on": True})
        assert r.status_code == 200 and r.json()["starred"] is True
    got = (await a.get("/starred")).json()["messages"]
    assert {m["id"] for m in got} == {"S1", "S2"}
    assert got[0]["chat_name"] and "chat_initials" in got[0]
    assert env.fake.sent == [] and env.fake.actions == []  # nothing went to WhatsApp
    # and it costs no send budget: a text right after twenty stars still goes out
    for _ in range(10):
        await a.post("/messages/S1/star", json={"on": True})
    assert (await a.post("/messages", json={"chat": ALICE, "text": "hi", "client_id": "c1"})).status_code == 202
    r = await a.post("/messages/S1/star", json={"on": False})
    assert "starred" not in r.json()
    assert [m["id"] for m in (await a.get("/starred")).json()["messages"]] == ["S2"]
    assert (await a.post("/messages/S2/star", json={"on": "yes"})).status_code == 400
    # deleted messages drop out of the list
    await a.delete("/messages/S2")
    assert (await a.get("/starred")).json()["messages"] == []


async def test_stars_are_per_user(env):
    a = await setup(env)
    b = env.user("bob")
    await b.link()
    await a.hook("message.received", wa_msg("S1", ALICE, "mine", 100))
    assert (await b.post("/messages/S1/star", json={"on": True})).status_code == 404
    assert (await b.get("/starred")).json()["messages"] == []


async def test_search_finds_documents_and_places_not_view_once(env):
    a = await setup(env)
    await a.hook("message.received", wa_msg("D1", ALICE, "", 10, type_="document",
                                             media={"mimetype": "application/pdf", "filename": "Invoice March.pdf"}))
    await a.hook("message.received", wa_msg("L1", ALICE, "", 11, type_="location",
                                             location={"latitude": 1, "longitude": 2, "description": "Invoice office"}))
    await a.hook("message.received", wa_msg("V1", ALICE, "invoice secret", 12, type_="image", isViewOnce=True,
                                             media={"mimetype": "image/jpeg"}))
    await a.hook("message.received", wa_msg("D2", ALICE, "", 13, type_="document",
                                             media={"mimetype": "application/pdf", "filename": "viewonce invoice.pdf"}))
    hits = {m["id"] for m in (await a.get("/search", params={"q": "invoice"})).json()["messages"]}
    assert hits == {"D1", "L1", "D2"}  # a name that merely contains "viewonce" is still found
