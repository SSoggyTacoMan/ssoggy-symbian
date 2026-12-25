"""The phone's API, over the demo school and over the fake Magister. Plan §6.8 items 5-8."""

import asyncio
import json
import re
from contextlib import asynccontextmanager

import pytest
from aiohttp import ClientError

from symmagister_relay import demo as demo_module
from symmagister_relay.config import Config
from symmagister_relay.errors import RelayError
from symmagister_relay.magister import Governor, Http, relative
from symmagister_relay.service import MAX_FILE

from .conftest import OPERATOR
from .test_sanitize import check


async def settle(env):
    """Let background work (grade weights) finish."""
    for _ in range(200):
        if not env.relay._fills and not env.relay._flights:
            return
        await asyncio.sleep(0.01)
    raise AssertionError("background work never ended")


# ---------------------------------------------------------------- the demo serves everything
async def test_health_is_open(demo):
    r = await demo.client.get("/api/v1/health")
    assert await r.json() == {"ok": True, "app": "symmagister-relay", "version": "0.1.0", "demo": True}
    assert r.headers["X-Content-Type-Options"] == "nosniff"


async def test_session(demo):
    assert await demo.get("/session") == {
        "account": {"name": "Sam de Vries", "school": "demo", "state": "ok", "children": []},
        "capabilities": ["schedule", "grades", "messages"], "demo": True, "last_event_id": 0,
        "now": "2026-12-15T10:00:00+01:00"}


async def test_demo_schedule(demo):
    body = await demo.get("/schedule")
    assert [d["date"] for d in body["days"]] == [f"2026-12-{n}" for n in range(15, 22)]
    assert [d["is_today"] for d in body["days"]] == [True] + [False] * 6
    today = body["days"][0]
    assert [(i["period_label"], i["title"], i["kind"]) for i in today["items"]] == [
        ("2", "Geschiedenis", "homework"), ("3-4", "Informatica", "lesson"), ("5", "Nederlands", "lesson"),
        ("6", "Wiskunde B", "test")]
    assert today["breaks"][0] == {"start": "2026-12-15T10:10:00+01:00", "end": "2026-12-15T10:30:00+01:00"}
    assert (body["now_id"], body["next_id"]) == (today["items"][0]["id"], today["items"][1]["id"])
    assert all(d["known"] for d in body["days"]) and body["stale"] is False
    assert body["days"][4]["items"] == [] and body["days"][6]["items"][-1]["status"] == "cancelled"
    assert body["updated_at"] == body["now"] == "2026-12-15T10:00:00+01:00"


async def test_demo_grades_get_their_weights(demo):
    first = await demo.get("/grades")
    assert first["weights_pending"] and [y["label"] for y in first["years"]] == ["2026/2027 \u00b7 5v2", "2025/2026 \u00b7 4v1"]
    await settle(demo)
    body = await demo.get("/grades")
    assert not body["weights_pending"] and len(body["subjects"]) == 6
    for subject in body["subjects"]:        # the averages agree with the ones "Magister" gives
        assert f"{subject['average']:.1f}".replace(".", ",") == subject["average_magister"], subject
    assert body["grades"] == sorted(body["grades"], key=lambda g: g["date"], reverse=True)
    maths = next(s for s in body["subjects"] if s["name"] == "Wiskunde B")
    assert (maths["average"], maths["points"], maths["weight_sum"]) == (6.6, 46.2, 7.0)
    assert [e["data"].get("reason") for e in demo.events()] == ["weights"]
    old = await demo.get("/grades?year=" + body["years"][1]["id"])
    assert old["selected_year"] == body["years"][1]["id"] and len(old["grades"]) == 6
    assert (await demo.get("/grades?year=1", 404))["error"]["code"] == "not_found"


async def test_demo_messages(demo):
    body = await demo.get("/messages")
    assert [f["name"] for f in body["folders"]] == ["Postvak IN", "Verzonden items", "Verwijderde items"]
    assert len(body["items"]) == 12 and body["folders"][0]["unread"] == 3 and not body["more"]
    assert (await demo.get("/messages?folder=2"))["items"][0]["from"] == "Sam de Vries"
    page = await demo.get("/messages?limit=5&skip=5")
    assert [m["id"] for m in page["items"]] == ["9007", "9006", "9005", "9004", "9003"] and page["more"]
    assert [m["id"] for m in (await demo.get("/messages?q=museum"))["items"]] == ["9012"]
    assert [m["id"] for m in (await demo.get("/messages?since=9010"))["items"]] == ["9012", "9011"]
    assert len((await demo.get("/messages?since=1"))["items"]) == 12


async def test_demo_message_detail_read_and_files(demo):
    await demo.get("/messages")
    body = await demo.get("/messages/9012")
    check(body["body_markup"])
    assert "<b>stadsmuseum</b>" in body["body_markup"] and "telefoon nooit" not in body["body_markup"]
    assert body["links"] == [{"text": "de site van het museum", "url": "https://example.org/museum"}]
    assert body["unread"] and body["to"] == ["Sam de Vries"]            # opening isn't reading
    assert [a["name"] for a in body["attachments"]] == ["inpaklijst.txt", "plattegrond.png"]
    assert await demo.post("/messages/9012/read") == {"read": True}
    listed = await demo.get("/messages")
    assert listed["folders"][0]["unread"] == 2 and not listed["items"][0]["unread"]
    assert listed["items"][0]["preview"].startswith("Beste allemaal, Donderdag")
    assert (await demo.get("/messages/9012"))["unread"] is False
    r = await demo.client.get("/api/v1/messages/9012/attachments/8101", headers=demo.phone)
    assert (await r.read()).startswith(b"Inpaklijst") and r.headers["Content-Type"] == "text/plain"
    assert r.headers["Content-Disposition"].startswith('attachment; filename="inpaklijst.txt"')
    assert (await demo.get("/messages/9012/attachments/9999", 404))["error"]["code"] == "not_found"
    assert (await demo.get("/messages/1", 404))["error"]["code"] == "not_found"


async def test_every_message_in_the_demo_is_clean(demo):
    for number in [m[0] for m in demo_module.MESSAGES]:
        check((await demo.get(f"/messages/{number}"))["body_markup"])


async def test_no_private_keys_reach_the_phone(demo):
    for path in ("/session", "/schedule", "/grades", "/messages", "/messages/9012"):
        assert not re.search(r'"_', json.dumps(await demo.get(path)))


async def test_payloads_fit_the_phone(demo):
    """Plan §7.2: schedule 60 KB, grades 40 KB, messages 60 KB."""
    for path, limit in (("/schedule", 60), ("/grades", 40), ("/messages", 60)):
        r = await demo.client.get("/api/v1" + path, headers=demo.phone)
        body = await r.read()
        assert len(body) < limit * 1024 and body.isascii()


@pytest.mark.parametrize("path", [
    "/schedule?from=gisteren", "/schedule?from=2026-02-30", "/schedule?from=2026-12-20&to=2026-12-19",
    "/schedule?from=2026-01-01&to=2026-12-31", "/schedule?child=x", "/grades?year=../1", "/messages?folder=a", "/messages?q=a",
    "/messages?q=" + "a" * 101, "/messages?skip=-1", "/events?since=x", "/events?timeout=nu", "/schedule?from=\u0662026-12-15"])
async def test_bad_parameters(demo, path):
    error = (await demo.get(path, 400))["error"]
    assert error["code"] == "bad_request" and error["message"]


async def test_unknown_routes_and_bodies(demo):
    assert (await demo.get("/nope", 404))["error"]["code"] == "not_found"
    assert (await demo.post("/schedule", {}, 405))["error"]["code"] == "bad_method"
    assert (await demo.get("/messages/abc", 404))["error"]["code"] == "not_found"
    r = await demo.client.post("/api/v1/refresh", data="{nee", headers={**demo.phone, "Content-Type": "application/json"})
    assert r.status == 400 and (await r.json())["error"]["code"] == "bad_json"
    r = await demo.client.post("/api/v1/pair", data=b"x" * 100_000, headers={"Content-Type": "application/json"})
    assert r.status == 413
    assert (await demo.post("/refresh", {"resources": ["alles"]}, 400))["error"]["code"] == "bad_request"


async def test_an_unexpected_bug_is_a_clean_500(demo, monkeypatch):
    monkeypatch.setattr(demo.relay, "session", lambda: 1 / 0)
    assert (await demo.get("/session", 500))["error"]["code"] == "internal"


# ---------------------------------------------------------------- against the fake Magister
async def test_what_the_relay_asks_magister(live):
    await live.get("/schedule?from=2026-12-15&to=2026-12-16")
    call = live.fake.of("afspraken")[0]
    assert (call.path, call.query) == ("personen/31001/afspraken", {"van": "2026-12-14", "tot": "2026-12-20"})
    await live.get("/grades")
    await settle(live)
    assert live.fake.of("leerlingen")[0].query == {"begin": "2013-01-01", "einde": "2027-01-01"}
    call = live.fake.of("cijferoverzicht")[0]
    assert call.path == "personen/31001/aanmeldingen/9026/cijfers/cijferoverzichtvooraanmelding"
    assert call.query == {"actievePerioden": "false", "alleenBerekendeKolommen": "false", "alleenPTAKolommen": "false",
                          "peildatum": "2027-07-31"}
    await live.get("/messages?q=het+museum")
    assert live.fake.of("mappen/1/berichten")[0].query == {"top": "25", "skip": "0", "trefwoorden": "het museum"}
    await live.post("/messages/9012/read")
    call = live.fake.calls[-1]
    assert (call.method, call.path) == ("PATCH", "berichten/berichten")
    assert call.body == {"berichten": [{"berichtId": 9012, "operations": [
        {"op": "replace", "path": "/IsGelezen", "value": True}]}]}


async def test_attachment_download_leaves_the_token_at_home(live):
    r = await live.client.get("/api/v1/messages/9012/attachments/8102", headers=live.phone)
    assert (await r.read()).startswith(b"\x89PNG") and r.headers["Content-Type"] == "image/png"
    assert "Authorization" not in live.fake.file_headers[0]


async def test_attachment_size_cap(live, monkeypatch):
    big = live.fake.school.files
    big[8101] = ("text/plain", b"x" * (MAX_FILE + 1))
    r = await live.client.get("/api/v1/messages/9012/attachments/8101", headers=live.phone)
    assert r.status == 413 and live.fake.file_headers == []             # the announced size is enough to refuse
    real = live.fake.school._files

    def liar(number):
        status, body = real(number)
        body["items"][0]["grootte"] = 5
        return status, body
    monkeypatch.setattr(live.fake.school, "_files", liar)
    live.clock.forward(hours=1)
    r = await live.client.get("/api/v1/messages/9012/attachments/8101", headers=live.phone)
    assert r.status == 413                                              # and so is the real one


async def test_attachment_that_grows_past_the_cap_is_cut_off(live, monkeypatch):
    """Without a Content-Length the cap is only known halfway: the phone must see a failure, not a short file."""
    monkeypatch.setattr("symmagister_relay.web.MAX_FILE", 100_000)
    sent = []

    @asynccontextmanager
    async def growing(lane, link):
        async def chunks():
            for _ in range(50):
                sent.append(1)
                yield b"x" * 32_000
        yield None, chunks()
    monkeypatch.setattr(live.relay.upstream, "download", growing)
    with pytest.raises(ClientError):
        r = await live.client.get("/api/v1/messages/9012/attachments/8101", headers=live.phone)
        await r.read()
    assert len(sent) == 4


async def test_attachment_host_down(live):
    live.fake.school.files.clear()          # the storage answers 500
    monkey = live.fake.school
    monkey._files = lambda number: (200, {"items": [{"id": 8101, "naam": "a.txt", "grootte": 5, "links": {
        "download": {"href": "/api/berichten/bijlagen/8101/download"}}}]})
    r = await live.client.get("/api/v1/messages/9012/attachments/8101", headers=live.phone)
    assert r.status == 502 and (await r.json())["error"]["code"] == "upstream_unavailable"


@pytest.mark.parametrize("url, fine", [
    ("https://store.blob.example.net/a?sig=1", True), ("http://store.example.net/a", False), ("https://10.0.0.5/a", False),
    ("https://[::1]/a", False), ("https://localhost/a", False), ("https://router.lan/a", False), ("file:///etc/passwd", False),
    (None, False), ("https://[::1", False)])
def test_attachment_addresses(url, fine):
    http = Http(Config())
    if fine:
        assert http.file_url(url) == url
    else:
        with pytest.raises(RelayError):
            http.file_url(url)


@pytest.mark.parametrize("href, base", [
    ("https://mijnschool.magister.net/", "https://mijnschool.magister.net/api/"),
    ("https://MijnSchool.magister.net/api", "https://mijnschool.magister.net/api/"),
    ("http://mijnschool.magister.net/", None), ("https://magister.net/", None), ("https://x.magister.net.evil.example/", None),
    ("https://x.magister.net:8443/", None), ("https://u@x.magister.net/", None), (None, None), ("https://[::1", None)])
def test_api_base(href, base):
    http = Http(Config())
    if base:
        assert http.api_base(href) == base
    else:
        with pytest.raises(RelayError):
            http.api_base(href)


@pytest.mark.parametrize("link, path", [
    ("/api/berichten/mappen/1/berichten", "berichten/mappen/1/berichten"), ("/api/x?a=1", "x?a=1"),
    ("https://s.magister.net/api/berichten/1", "berichten/1"), ("https://t.magister.net/api/x", None),
    ("https://s.magister.net.evil.example/api/x", None), ("//evil.example/api/x", None), ("/api//evil.example/x", None),
    ("/api/../connect/token", None), ("/api/a\\b", None), ("berichten/1", None), ("", None), (None, None)])
def test_relative(link, path):
    if path:
        assert relative(link, "https://s.magister.net/api/") == path
    else:
        with pytest.raises(RelayError):
            relative(link, "https://s.magister.net/api/")


async def test_links_to_elsewhere_are_refused(live, monkeypatch):
    real = live.fake.school._folder
    for link in ("https://evil.example/api/x", "//evil.example/api/", "/files/8101", "/api/../connect/token", None):
        monkeypatch.setattr(live.fake.school, "_folder", lambda f, link=link: {
            **real(f), "links": {"berichten": {"href": link}}})
        live.clock.forward(minutes=3)
        assert (await live.get("/messages", 502))["error"]["code"] == "upstream_changed"


async def test_answers_come_from_the_cache(live, clock):
    for _ in range(3):
        await live.get("/schedule?from=2026-12-15&to=2026-12-15")
        await live.get("/schedule?from=2026-12-16&to=2026-12-20")       # same week, same answer
        await live.get("/messages")
    assert len(live.fake.of("afspraken")) == 1 and len(live.fake.of("mappen/alle")) == 1
    clock.forward(minutes=2)
    await live.get("/messages")
    await live.get("/schedule?from=2026-12-15&to=2026-12-15")
    assert len(live.fake.of("mappen/alle")) == 2 and len(live.fake.of("afspraken")) == 1


async def test_a_new_day_expires_the_schedule(live, clock):
    clock.forward(hours=13, minutes=58)
    await live.get("/schedule")
    calls = len(live.fake.of("afspraken"))
    clock.forward(minutes=3)            # well within the TTL, but it is Wednesday now
    assert (await live.get("/schedule"))["days"][0]["date"] == "2026-12-16"
    assert len(live.fake.of("afspraken")) == 2 * calls


async def test_simultaneous_requests_are_one_call(live):
    await asyncio.gather(*(live.get("/messages") for _ in range(8)))
    assert len(live.fake.of("mappen/alle")) == len(live.fake.of("mappen/1/berichten")) == 1


# ---------------------------------------------------------------- limits and faults
async def test_429_pauses_and_serves_the_cache(live, clock):
    await live.get("/messages")
    clock.forward(minutes=3)
    live.fake.fail["mappen/alle"] = [(429, {"secondsLeft": 2})]
    body = await live.get("/messages")
    assert body["stale"] and body["updated_at"] == "2026-12-15T10:00:00+01:00" and len(body["items"]) == 12
    calls = len(live.fake.calls)
    r = await live.client.get("/api/v1/grades", headers=live.phone)     # nothing cached: say how long
    assert r.status == 503 and (await r.json())["error"]["code"] == "rate_limited"
    assert (await r.json())["error"]["retry_after"] == int(r.headers["Retry-After"]) == 3
    assert len(live.fake.calls) == calls            # and Magister heard nothing of it
    live.governor.blocked_until = 0
    assert (await live.get("/messages"))["stale"] is False


async def test_5xx_serves_the_cache_and_backs_off(live, clock):
    await live.get("/messages")
    clock.forward(minutes=3)
    live.fake.fail["berichten"] = [(500, ""), (502, "<html>"), (503, "")]
    waits = []
    for _ in range(3):
        assert (await live.get("/messages"))["stale"]
        waits.append(round(live.governor.blocked_until - live.governor.clock()))
        assert (await live.get("/grades", 502))["error"]["code"] == "upstream_unavailable"
        live.governor.blocked_until = 0
    assert waits == [1, 2, 4] and len(live.fake.of("mappen/alle")) == 4
    assert (await live.get("/messages"))["stale"] is False and live.governor.failures == 0


async def test_magister_unreachable(live, clock):
    await live.get("/schedule")
    clock.forward(hours=30)
    live.auth.config.accounts_url = "http://127.0.0.1:1"
    body = await live.get("/schedule?from=2026-12-15&to=2026-12-20")
    assert body["stale"] and body["days"][0]["items"]
    assert (await live.get("/grades", 502))["error"]["code"] == "upstream_unavailable"


async def test_a_week_that_failed_is_unknown_not_empty(live):
    await live.get("/schedule?from=2026-12-15&to=2026-12-20")
    live.fake.fail["afspraken"] = [(500, "")]
    body = await live.get("/schedule")
    assert [d["known"] for d in body["days"]] == [True] * 6 + [False] and body["stale"]


async def test_changed_answers(live):
    live.fake.fail["afspraken"] = [(200, {"iets": "anders"}), (200, "geen json"), (302, ""), (400, "")]
    for _ in range(4):
        assert (await live.get("/schedule?from=2026-12-15&to=2026-12-15", 502))["error"]["code"] == "upstream_changed"
    await live.get("/schedule?from=2026-12-15&to=2026-12-15")


async def test_forbidden(live):
    live.fake.fail["afspraken"] = [(403, {"Fouttype": "OngeldigeSessieStatus"})]
    assert (await live.get("/schedule?from=2026-12-15&to=2026-12-15", 403))["error"]["code"] == "not_allowed"


async def test_rights_hide_what_the_school_switched_off(fresh):
    del fresh.fake.school.rights["Cijfers"]
    fresh.fake.school.rights["Berichten"] = ["Read"]
    await fresh.sign_in()
    fresh.phone = await fresh.pair()
    assert (await fresh.get("/session"))["capabilities"] == ["schedule", "messages"]
    calls = len(fresh.fake.calls)
    assert (await fresh.get("/grades", 403))["error"]["code"] == "not_allowed"
    assert (await fresh.post("/messages/9012/read", {}, 403))["error"]["code"] == "not_allowed"
    assert len(fresh.fake.calls) == calls


async def test_nobody_signed_in(fresh):
    fresh.phone = await fresh.pair()
    assert (await fresh.get("/session"))["account"] is None
    for path in ("/schedule", "/grades", "/messages", "/messages/1"):
        assert (await fresh.get(path, 409))["error"]["code"] == "no_account"


async def test_slow_magister(live, monkeypatch, clock):
    await live.get("/messages")
    clock.forward(minutes=3)
    monkeypatch.setattr("symmagister_relay.service.REPLY", 0.05)
    gate = asyncio.Event()
    real = live.relay.upstream.get

    async def slow(*args, **kw):
        await gate.wait()
        return await real(*args, **kw)
    monkeypatch.setattr(live.relay.upstream, "get", slow)
    body = await live.relay.messages(limit=0.05)
    assert body["stale"]
    gate.set()                          # the answer that came too late still counts for the next request
    await settle(live)
    live.fake.calls.clear()
    assert (await live.get("/messages"))["stale"] is False and not live.fake.of("mappen/alle")


async def test_signing_out_while_magister_answers(live, monkeypatch):
    gate = asyncio.Event()
    real = live.relay.upstream.get

    async def slow(*args, **kw):
        answer = await real(*args, **kw)
        await gate.wait()
        return answer
    monkeypatch.setattr(live.relay.upstream, "get", slow)
    waiting = asyncio.create_task(live.relay.messages())
    while not live.fake.calls:
        await asyncio.sleep(0.01)
    await live.client.post("/account/forget", headers=OPERATOR)
    gate.set()
    with pytest.raises(Exception, match="upstream_unavailable"):
        await waiting
    assert live.store.cache_keys("") == []


# ---------------------------------------------------------------- grade weights in the background
async def test_weights_leave_room_for_the_phone(live):
    live.governor.tokens = 8.0          # fewer than the reserve plus one: background work has to wait
    await live.get("/grades")
    await asyncio.sleep(0.05)
    assert live.fake.of("extracijferkolominfo") == [] and live.relay._fills
    live.governor.tokens = 20.0


async def test_weights_survive_a_pause_and_a_gap(live, monkeypatch):
    monkeypatch.setattr(live.relay.upstream, "spare", lambda: asyncio.sleep(0))
    live.fake.fail["extracijferkolominfo"] = [(404, ""), (429, {"secondsLeft": 1})]
    await live.get("/grades")
    await settle(live)
    assert len(live.fake.of("extracijferkolominfo")) == 2
    live.governor.blocked_until = 0
    assert (await live.get("/grades"))["weights_pending"]
    await settle(live)
    body = await live.get("/grades")
    assert not body["weights_pending"] and [g["weight"] for g in body["grades"]].count(None) == 1
    count = len(live.fake.of("extracijferkolominfo"))
    await live.get("/grades")
    await settle(live)
    assert len(live.fake.of("extracijferkolominfo")) == count           # the gap isn't asked for again


def test_governor_bucket():
    now = [0.0]
    g = Governor(burst=3, per_minute=60, clock=lambda: now[0])
    for _ in range(3):
        g.admit()
    with pytest.raises(Exception, match="rate_limited"):
        g.admit()
    now[0] = 1.0
    g.admit()
    for _ in range(8):
        g.failed()
    assert g.blocked_until - now[0] == 30
