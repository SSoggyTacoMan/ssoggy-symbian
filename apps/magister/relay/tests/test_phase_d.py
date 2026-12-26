"""The parts of the plan's phase D that change something at Magister, and study guides in full."""

import asyncio

import pytest

from symmagister_relay import normalize as n
from symmagister_relay.demo import ACTIVITY_SPECS, SUMMARY
from symmagister_relay.errors import RelayError, unavailable
from symmagister_relay.service import MAX_TEXT, SENDS

from .test_sanitize import check

NONCE = "nonce-0000-0001"


def message(**kw):
    return {"nonce": NONCE, "to": ["603"], "subject": "Vraag", "body": "Moet 27c ook?", **kw}


def sends(env):
    return [c for c in env.fake.of("berichten/berichten") if c.method == "POST"]


# ---------------------------------------------------------------- writing
async def test_contacts(demo):
    assert await demo.get("/contacts?q=kui") == {"items": [{"id": "603", "name": "Joris Kuipers", "info": "KUI"}]}
    assert await demo.get("/contacts?q=zzz") == {"items": []}


async def test_send_in_the_demo_shows_up_in_sent(demo):
    assert (await demo.get("/messages?folder=2"))["items"][0]["id"] != "9103"
    assert await demo.post("/messages", message()) == {"sent": True}
    first = (await demo.get("/messages?folder=2"))["items"][0]          # the cached list was dropped
    assert (first["id"], first["subject"], first["from"]) == ("9103", "Vraag", "Sam de Vries")
    assert (await demo.get("/messages/9103"))["body_markup"] == "Moet 27c ook?"


async def test_what_is_sent_to_magister(live):
    live.fake.school.rights["Berichten"] = ["Read", "Update", "Create"]
    await live.post("/messages", message(body="  Regel <1> & 2\r\nregel 3  ", subject=" Een \n onderwerp ", to=["603", "603", "601"]))
    call = sends(live)[0]
    assert call.body == {
        "ontvangers": [{"id": 603, "type": "persoon"}, {"id": 601, "type": "persoon"}], "kopieOntvangers": [],
        "blindeKopieOntvangers": [], "heeftPrioriteit": False, "bijlagen": [], "verzendOptie": "standaard",
        "onderwerp": "Een onderwerp", "inhoud": "Regel &lt;1&gt; &amp; 2<br>regel 3"}


async def test_reply_goes_to_the_sender(live):
    await live.post("/messages", {"nonce": NONCE, "body": "Ik kom.", "reply_to": "9010"})
    body = sends(live)[0].body
    assert (body["verzendOptie"], body["gerelateerdBerichtId"], body["onderwerp"]) == (
        "beantwoord", 9010, "RE: Uitleguur wiskunde B")
    assert body["ontvangers"] == [{"id": 603, "type": "persoon"}]       # J. Kuipers wrote it
    await live.post("/messages", {"nonce": NONCE + "b", "body": "x", "reply_to": "9010", "subject": "Ander", "to": ["601"]})
    assert sends(live)[1].body["onderwerp"] == "Ander" and sends(live)[1].body["ontvangers"][0]["id"] == 601


@pytest.mark.parametrize("change", [
    {"to": []}, {"to": "603"}, {"to": [603]}, {"to": ["x"]}, {"to": [str(i) for i in range(21)]}, {"subject": ""},
    {"body": "  "}, {"body": "x" * (MAX_TEXT + 1)}, {"body": 5}, {"subject": "x" * 201}, {"nonce": "kort"},
    {"nonce": None}, {"nonce": "met spatie in"}, {"reply_to": "x"}, {"reply_to": 9010}])
async def test_bad_messages_are_not_sent(live, change):
    await live.post("/messages", message(**change), 400)
    assert sends(live) == []


async def test_the_same_nonce_sends_once(live):
    await asyncio.gather(*(live.post("/messages", message()) for _ in range(3)))
    await live.post("/messages", message())
    assert len(sends(live)) == 1
    other = live.phone
    live.phone = await live.pair("tweede")
    await live.post("/messages", message())                 # another phone's nonce is its own
    assert len(sends(live)) == 2
    live.phone = other


@pytest.mark.parametrize("fault", [(500, ""), (503, "")])
async def test_an_unclear_send_is_never_repeated(live, fault):
    live.fake.fail["berichten/berichten"] = [fault]
    assert (await live.post("/messages", message(), 409))["error"]["code"] == "send_unsure"
    live.governor.blocked_until = 0
    assert (await live.post("/messages", message(), 409))["error"]["code"] == "send_unsure"
    assert len(sends(live)) == 1
    await live.post("/messages", message(nonce=NONCE + "new"))          # the user looked, and sends anew
    assert len(sends(live)) == 2


@pytest.mark.parametrize("fault, status, code", [
    ((403, ""), 403, "not_allowed"), ((429, {"secondsLeft": 1}), 503, "rate_limited"), ((400, ""), 502, "upstream_changed")])
async def test_a_refused_send_can_be_tried_again(live, fault, status, code):
    live.fake.fail["berichten/berichten"] = [fault]
    assert (await live.post("/messages", message(), status))["error"]["code"] == code
    live.governor.blocked_until = 0
    assert await live.post("/messages", message()) == {"sent": True}


async def test_a_send_with_no_answer_at_all_is_unsure(live, monkeypatch):
    real = live.relay.upstream.http.send

    async def lost(method, url, **kwargs):
        if method == "POST":
            await real(method, url, **kwargs)           # it arrived, the answer didn't
            raise unavailable()
        return await real(method, url, **kwargs)
    monkeypatch.setattr(live.relay.upstream.http, "send", lost)
    assert (await live.post("/messages", message(), 409))["error"]["code"] == "send_unsure"
    live.governor.blocked_until = 0
    await live.post("/messages", message(), 409)
    assert len(sends(live)) == 1


async def test_an_accepted_send_does_not_depend_on_what_magister_says(live):
    live.fake.fail["berichten/berichten"] = [(200, "<html>klaar</html>")]
    assert await live.post("/messages", message()) == {"sent": True}


async def test_a_send_that_never_left_can_be_tried_again(live):
    live.governor.failed()                              # backing off: nothing goes out
    assert (await live.post("/messages", message(), 502))["error"]["code"] == "upstream_unavailable"
    assert sends(live) == []
    live.governor.blocked_until = 0
    await live.post("/messages", message())


async def test_a_hung_up_phone_does_not_cut_a_send_in_half(live, monkeypatch):
    gate = asyncio.Event()
    real = live.relay.upstream.post

    async def slow(*args):
        await gate.wait()
        await real(*args)
    monkeypatch.setattr(live.relay.upstream, "post", slow)
    waiting = asyncio.create_task(live.client.post("/api/v1/messages", json=message(), headers=live.phone))
    while not live.relay._writes:
        await asyncio.sleep(0.01)
    waiting.cancel()
    await asyncio.gather(waiting, return_exceptions=True)
    await asyncio.sleep(0.05)
    gate.set()
    while live.relay._writes:
        await asyncio.sleep(0.01)
    assert await live.post("/messages", message()) == {"sent": True} and len(sends(live)) == 1


async def test_sending_is_limited(demo):
    for i in range(SENDS):
        await demo.post("/messages", message(nonce=f"{NONCE}-{i}"))
    error = (await demo.post("/messages", message(nonce=NONCE + "x"), 429))["error"]
    assert error["code"] == "slow_down" and error["retry_after"] > 500


async def test_compose_needs_the_right(fresh):
    fresh.fake.school.rights["Berichten"] = ["Read", "Update"]
    await fresh.sign_in()
    fresh.phone = await fresh.pair()
    assert "compose" not in (await fresh.get("/session"))["capabilities"]
    calls = len(fresh.fake.calls)
    assert (await fresh.get("/contacts?q=kui", 403))["error"]["code"] == "not_allowed"
    assert (await fresh.post("/messages", message(), 403))["error"]["code"] == "not_allowed"
    assert len(fresh.fake.calls) == calls


def test_old_send_records_are_swept(demo):
    demo.store.kv_set("sent:1:abc", f"sent {demo.store.now() - 90_000}")
    demo.store.kv_set("sent:1:def", f"unsure {demo.store.now()}")
    demo.store.sweep()
    assert [k for k, _ in demo.store.kv_items("sent:")] == ["sent:1:def"]


# ---------------------------------------------------------------- study guide parts
async def test_study_section_in_full(demo):
    guide = await demo.get("/studiewijzers/8201")
    section = await demo.get("/studiewijzers/8201/sections/82011")
    assert section["title"] == guide["sections"][1]["title"] == "Paragraaf 4.1"
    assert "steunuur" in section["body_markup"] and "steunuur" not in guide["sections"][1]["body_markup"]
    check(section["body_markup"])
    assert section["attachments"] == [
        {"id": "8801", "name": "samenvatting.txt", "size": len(SUMMARY.encode()), "mime": "text/plain"}]
    assert section["links"] == [{"text": "Filmpje over de VOC", "url": "https://example.org/voc"}]
    assert not any(k.startswith("_") for k in [*section, *section["attachments"][0]])
    r = await demo.client.get("/api/v1/studiewijzers/8201/sections/82011/attachments/8801", headers=demo.phone)
    assert r.status == 200 and (await r.read()).startswith(b"Samenvatting")
    project = await demo.get("/studiewijzers/8301/sections/83012")
    assert project["attachments"] == [] and "zip" in project["body_markup"]
    assert (await demo.get("/studiewijzers/8201/sections/1", 404))["error"]["code"] == "not_found"
    assert (await demo.get("/studiewijzers/1/sections/82011", 404))["error"]["code"] == "not_found"
    assert (await demo.get("/studiewijzers/8201/sections/82012/attachments/8801", 404))["error"]["code"] == "not_found"


async def test_study_section_against_magister(live):
    await live.get("/studiewijzers/8201/sections/82011")
    call = live.fake.of("studiewijzers/8201/82011")[0]
    assert (call.path, call.query) == ("leerlingen/31001/studiewijzers/8201/82011", {"gebruikMappenStructuur": "true"})
    r = await live.client.get("/api/v1/studiewijzers/8201/sections/82011/attachments/8801", headers=live.phone)
    assert r.status == 200 and "Authorization" not in live.fake.file_headers[-1]


def test_section_bronnen():
    raw = {"Omschrijving": "<p>Tekst</p>", "Bronnen": [
        {"Id": 1, "Naam": "map", "BronSoort": 0},
        {"Id": 2, "Naam": "kwaad", "BronSoort": 3, "Links": [{"Rel": "Contents", "Href": "javascript:alert(1)"}]},
        {"Id": 3, "Naam": "a.pdf", "ContentType": "application/pdf", "BronSoort": 1, "Grootte": 5,
         "links": {"download": {"href": "/api/a/3/download"}}},
        {"Id": 4, "Naam": "b", "Links": [{"Rel": "Self", "Href": "/api/b"}, {"Rel": "Contents", "Href": "/api/b/long/download"}]}]}
    out = n.section_detail(raw, {"id": "9"})
    assert out["links"] == [] and [(f["id"], f["_href"]) for f in out["attachments"]] == [
        ("3", "/api/a/3/download"), ("4", "/api/b/long/download")]
    with pytest.raises(RelayError):
        n.section_detail([], {})


# ---------------------------------------------------------------- activities
async def test_signup_is_checked_against_fresh_data(live):
    await live.get("/activities/8401")
    live.fake.calls.clear()
    assert await live.post("/activities/8401/elements/8502/subscribe") == {"subscribed": True}      # already is
    assert await live.post("/activities/8401/elements/8501/unsubscribe") == {"subscribed": False}
    assert [c.method for c in live.fake.calls if c.method != "GET"] == []
    assert live.fake.of("onderdelen")                       # asked again, not taken from the cache


async def test_signup_closed_or_required(demo, monkeypatch):
    spec = demo.relay.upstream.school
    monkeypatch.setitem(ACTIVITY_SPECS[0]["elements"][0], "open", False)
    monkeypatch.setitem(ACTIVITY_SPECS[0]["elements"][1], "required", True)
    assert (await demo.post("/activities/8401/elements/8501/subscribe", {}, 409))["error"]["code"] == "signup_closed"
    assert (await demo.post("/activities/8401/elements/8502/unsubscribe", {}, 409))["error"]["code"] == "signup_required"
    assert spec.activity_state[(8401, 8502)] is True


async def test_a_signup_link_elsewhere_is_not_followed(live, monkeypatch):
    real = live.fake.school._activity_elements

    def elsewhere(activity_id):
        status, body = real(activity_id)
        for row in body["Items"]:
            row["Links"] = [{"Rel": "Subscriptions", "Href": "https://evil.example/api/inschrijvingen/x"}]
        return status, body
    monkeypatch.setattr(live.fake.school, "_activity_elements", elsewhere)
    calls = []
    real_send = live.relay.upstream.http.send

    async def spy(method, url, **kwargs):
        calls.append((method, url))
        return await real_send(method, url, **kwargs)
    monkeypatch.setattr(live.relay.upstream.http, "send", spy)
    assert (await live.post("/activities/8401/elements/8501/subscribe", {}, 502))["error"]["code"] == "upstream_changed"
    assert [m for m, _ in calls if m != "GET"] == [] and not any("evil" in url for _, url in calls)


async def test_a_failed_signup_forgets_the_cached_answer(live):
    await live.get("/activities/8401")
    live.fake.fail["aanmelden"] = [(500, "")]
    await live.post("/activities/8401/elements/8501/subscribe", {}, 502)
    assert not live.store.cache_keys("activity:") and not live.store.cache_keys("activities:")


async def test_background_polling_leaves_the_quiet_lists_alone(live):
    await live.relay.poll_once()
    assert live.fake.of("afspraken") and live.fake.of("cijfer") and live.fake.of("berichten")
    for quiet in ("opdrachten", "studiewijzers", "activiteiten", "absenties"):
        assert not live.fake.of(quiet)


async def test_a_message_that_went_out_meanwhile_is_not_sent_again(live):
    live.fake.school.rights["Berichten"] = ["Read", "Update", "Create"]
    await live.sign_in()
    body = await live.relay._letter("Hoi", ["601"], "Vraag", None)
    for _ in range(2):
        assert await live.relay._deliver(1, "sent:1:abcdefgh", body) == {"sent": True}
    assert len([c for c in live.fake.of("berichten/berichten") if c.method == "POST"]) == 1
