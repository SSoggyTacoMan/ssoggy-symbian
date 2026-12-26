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

from .conftest import ALL, OPERATOR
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
    assert await r.json() == {"ok": True, "app": "symmagister-relay", "version": "0.1.0", "demo": True, "open": False}
    assert r.headers["X-Content-Type-Options"] == "nosniff"


async def test_session(demo):
    assert await demo.get("/session") == {
        "account": {"name": "Sam de Vries", "school": "demo", "state": "ok", "children": []},
        "capabilities": ALL, "demo": True, "open": False, "last_event_id": 0,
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
    for path in ("/session", "/schedule", "/grades", "/messages", "/messages/9012", "/assignments",
                 "/studiewijzers", "/studiewijzers/8201", "/activities", "/activities/8401", "/absences"):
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
    "/messages?q=" + "a" * 101, "/messages?skip=-1", "/events?since=x", "/events?timeout=nu", "/schedule?from=\u0662026-12-15",
    "/assignments?from=gisteren", "/assignments?from=2026-12-20&to=2026-12-19", "/assignments?child=x",
    "/studiewijzers?child=x", "/activities?child=x", "/contacts", "/contacts?q=a",
    "/absences?from=2026-02-30", "/absences?from=2026-12-20&to=2026-12-19", "/absences?child=x"])
async def test_bad_parameters(demo, path):
    error = (await demo.get(path, 400))["error"]
    assert error["code"] == "bad_request" and error["message"]


async def test_demo_assignments(demo):
    body = await demo.get("/assignments")       # by default two weeks back and two ahead, by due date
    assert [(a["id"], a["status"]) for a in body["items"]] == [
        ("7104", "closed"), ("7103", "graded"), ("7102", "submitted"), ("7101", "open")]
    assert body["items"][3]["title"] == "Werkstuk VOC" and body["items"][3]["can_submit"] is True
    assert body["items"][0]["due"] == "2026-12-03T10:00:00+01:00"
    assert body["stale"] is False and body["updated_at"]
    soon = await demo.get("/assignments?from=2026-12-15&to=2026-12-31")
    assert [a["id"] for a in soon["items"]] == ["7102", "7101"]


async def test_demo_study_guides(demo):
    body = await demo.get("/studiewijzers")
    assert [(g["id"], g["kind"]) for g in body["items"]] == [
        ("8301", "project"), ("8201", "studiewijzer"), ("8202", "studiewijzer")]
    guide = await demo.get("/studiewijzers/8201")
    assert guide["title"] == "Geschiedenis H4" and guide["kind"] == "studiewijzer"
    assert [(s["id"], s["title"]) for s in guide["sections"]] == [
        ("82012", "Paragraaf 4.2"), ("82011", "Paragraaf 4.1")]
    assert "Gouden Eeuw" in guide["sections"][0]["body_markup"]
    project = await demo.get("/studiewijzers/8301")
    assert project["kind"] == "project" and len(project["sections"]) == 2
    assert (await demo.get("/studiewijzers/9999", 404))["error"]["code"] == "not_found"


async def test_demo_activities_and_signup(demo):
    body = await demo.get("/activities")
    assert [(a["id"], a["open"]) for a in body["items"]] == [("8402", False), ("8401", True)]
    activity = await demo.get("/activities/8401")
    assert activity["title"] == "Schoolreis Berlijn" and activity["signups"] == 1
    assert [(e["id"], e["subscribed"], e["places"]) for e in activity["elements"]] == [
        ("8501", False, 40), ("8502", True, 39)]
    assert activity["elements"][0]["can_subscribe"] is True
    assert await demo.post("/activities/8401/elements/8501/subscribe") == {"subscribed": True}
    changed = await demo.get("/activities/8401")
    assert changed["signups"] == 2
    assert [(e["id"], e["subscribed"], e["places"]) for e in changed["elements"]] == [
        ("8501", True, 39), ("8502", True, 39)]
    assert await demo.post("/activities/8401/elements/8501/unsubscribe") == {"subscribed": False}
    assert (await demo.get("/activities/8401"))["signups"] == 1
    assert (await demo.get("/activities/9999", 404))["error"]["code"] == "not_found"
    assert (await demo.post("/activities/8401/elements/9999/subscribe", {}, 404))["error"]["code"] == "not_found"


async def test_demo_absences(demo):
    body = await demo.get("/absences")
    assert [(a["id"], a["type"]) for a in body["items"]] == [("8601", "late"), ("8602", "sick"), ("8603", "absent")]
    assert body["items"][0]["start"] == "2026-12-15T08:25:00+01:00" and body["items"][0]["allowed"] is True
    assert body["items"][2]["allowed"] is False and body["items"][2]["lesson"] == 2
    one = await demo.get("/absences?from=2026-12-12&to=2026-12-12")
    assert [a["id"] for a in one["items"]] == ["8602"]
    assert (await demo.get("/absences?from=2026-12-15&to=2026-12-15"))["items"][0]["description"] == "Te laat"


async def test_the_demo_has_enough_to_page_through(demo):
    seen, skip = [], 0
    while True:
        body = await demo.get(f"/messages?folder=3&skip={skip}")
        seen += [m["id"] for m in body["items"]]
        skip = len(seen)
        if not body["more"]:
            break
    assert len(seen) == len(set(seen)) == 60 and seen[0] == "8960"
    assert (await demo.get("/messages/8960"))["truncated"] is True


async def test_errors_in_the_body_for_qt4(demo):
    """Qt 4's XMLHttpRequest hides most error answers, so the phone asks for them inside a 200."""
    asks = {"X-Status-In-Body": "1"}
    for path, status, code in (("/contacts?q=a", 400, "bad_request"), ("/messages/1", 404, "not_found"), ("/nope", 404, "not_found")):
        r = await demo.client.get("/api/v1" + path, headers={**demo.phone, **asks})
        body = await r.json()
        assert (r.status, body["status"], body["error"]["code"]) == (200, status, code) and body["error"]["message"]
    r = await demo.client.get("/api/v1/session", headers=asks)
    assert r.status == 200 and (await r.json())["status"] == 401
    r = await demo.client.get("/api/v1/session", headers={**demo.phone, **asks})
    assert "status" not in await r.json()
    r = await demo.client.get("/api/v1/events?timeout=0", headers={**demo.phone, **asks})
    assert r.status == 204
    for _ in range(6):
        r = await demo.client.post("/api/v1/pair", json={"code": "000000", "name": "x"}, headers=asks)
    assert r.status == 200 and (await r.json())["status"] in (403, 429)
    assert (await demo.client.get("/api/v1/contacts?q=a", headers=demo.phone)).status == 400       # only when asked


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
    await live.get("/assignments?from=2026-12-15&to=2026-12-16")
    call = live.fake.of("opdrachten")[0]
    assert (call.path, call.query) == ("personen/31001/opdrachten",
                                       {"startdatum": "2026-12-15", "einddatum": "2026-12-16"})
    await live.get("/studiewijzers")
    assert live.fake.of("studiewijzers")[0].query == {"peildatum": "2026-12-15"}
    assert live.fake.of("projecten")[0].query == {"peildatum": "2026-12-15"}
    await live.get("/studiewijzers/8201")
    assert live.fake.of("studiewijzers/8201")[0].path == "leerlingen/31001/studiewijzers/8201"
    await live.get("/activities")
    assert live.fake.of("activiteiten")[0].path == "personen/31001/activiteiten"
    await live.get("/activities/8401")
    assert live.fake.of("activiteiten/8401/onderdelen")[0].path == "personen/31001/activiteiten/8401/onderdelen"
    assert await live.post("/activities/8401/elements/8501/subscribe") == {"subscribed": True}
    call = live.fake.calls[-1]
    assert (call.method, call.path) == ("POST", "inschrijvingen/8401/8501/aanmelden")
    assert call.body == {"persoonId": 31001, "activiteitId": 8401, "onderdeelId": 8501}
    assert await live.post("/activities/8401/elements/8501/unsubscribe") == {"subscribed": False}
    call = live.fake.calls[-1]
    assert (call.method, call.path) == ("DELETE", "inschrijvingen/8401/8501/aanmelden")
    await live.get("/absences?from=2026-12-12&to=2026-12-15")
    call = live.fake.of("absenties")[0]
    assert (call.path, call.query) == ("personen/31001/absenties", {"van": "2026-12-12", "tot": "2026-12-15"})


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


async def test_attachment_without_a_length_is_measured_first(live, monkeypatch):
    """The phone only trusts a download with a Content-Length: Qt 4 can't see that a chunked one was cut."""
    monkeypatch.setattr("symmagister_relay.web.MAX_FILE", 100_000)
    sent, parts = [], [2]

    @asynccontextmanager
    async def unannounced(lane, link):
        async def chunks():
            for _ in range(parts[0]):
                sent.append(1)
                yield b"x" * 32_000
        yield None, chunks()
    monkeypatch.setattr(live.relay.upstream, "download", unannounced)
    r = await live.client.get("/api/v1/messages/9012/attachments/8101", headers=live.phone)
    assert r.status == 200 and r.content_length == 64_000 and len(await r.read()) == 64_000
    sent.clear()
    parts[0] = 50
    r = await live.client.get("/api/v1/messages/9012/attachments/8101", headers=live.phone)
    assert r.status == 413 and (await r.json())["error"]["code"] == "too_big" and len(sent) == 4


async def test_attachment_that_stops_halfway_is_cut_off(live, monkeypatch):
    """With the length already promised, the only honest ending is a cut connection."""
    @asynccontextmanager
    async def broken(lane, link):
        async def chunks():
            yield b"x" * 1000
            raise ConnectionResetError
        yield 5000, chunks()
    monkeypatch.setattr(live.relay.upstream, "download", broken)
    with pytest.raises(ClientError):
        r = await live.client.get("/api/v1/messages/9012/attachments/8101", headers=live.phone)
        await r.read()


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
    assert (await fresh.get("/session"))["capabilities"] == [c for c in ALL if c not in ("grades", "compose")]
    calls = len(fresh.fake.calls)
    assert (await fresh.get("/grades", 403))["error"]["code"] == "not_allowed"
    assert (await fresh.post("/messages/9012/read", {}, 403))["error"]["code"] == "not_allowed"
    assert len(fresh.fake.calls) == calls


async def test_phase_d_rights_hide_tabs(fresh):
    del fresh.fake.school.rights["EloOpdracht"]
    del fresh.fake.school.rights["Studiewijzers"]
    del fresh.fake.school.rights["Activiteiten"]
    await fresh.sign_in()
    fresh.phone = await fresh.pair()
    assert (await fresh.get("/session"))["capabilities"] == ["schedule", "grades", "messages", "absences", "compose"]
    calls = len(fresh.fake.calls)
    for path in ("/assignments", "/studiewijzers", "/activities"):
        assert (await fresh.get(path, 403))["error"]["code"] == "not_allowed"
    assert (await fresh.post("/activities/8401/elements/8501/subscribe", {}, 403))["error"]["code"] == "not_allowed"
    assert len(fresh.fake.calls) == calls
    assert (await fresh.get("/absences"))["items"]


async def test_nobody_signed_in(fresh):
    fresh.phone = await fresh.pair()
    assert (await fresh.get("/session"))["account"] is None
    for path in ("/schedule", "/grades", "/messages", "/messages/1", "/assignments", "/studiewijzers",
                 "/studiewijzers/8201", "/activities", "/activities/8401", "/absences"):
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
