"""Answers and requests nobody foresaw. Magister's shapes are unverified (docs/VERIFY-LIVE.md), so a wrong guess about one
field may cost that field, never the whole list, and never the answer the phone already had."""

import asyncio
import copy
import json
import re
from datetime import datetime

import pytest

from symmagister_relay import normalize as n
from symmagister_relay.demo import DemoSchool
from symmagister_relay.errors import RelayError
from symmagister_relay.normalize import AMSTERDAM

from .conftest import Clock

ODD = [None, "", 0, -1, 1e30, float("nan"), True, "x", "9999-12-31T23:59:59.9999999Z", "9999-12-31T00:00:00",
       "0001-01-01T00:00:00Z", "2026-12-15T10:00:00+24:00", [], {}, [None], ["x"], {"a": 1}, "\ud800", 10 ** 40]
PUPIL = 31001


def _spots(value, path=()):
    yield path
    if isinstance(value, (dict, list)):
        for key in value if isinstance(value, dict) else range(min(len(value), 2)):
            yield from _spots(value[key], path + (key,))


def _put(value, path, new):
    if not path:
        return new
    value = copy.deepcopy(value)
    inside = value
    for key in path[:-1]:
        inside = inside[key]
    inside[path[-1]] = new
    return value


def _answers():
    """(name, a raw answer of the demo school, what reads it)"""
    clock = Clock()
    school, now = DemoSchool(clock), datetime.fromtimestamp(clock(), AMSTERDAM)

    def get(path, **params):
        return school.respond("GET", path, params, None)[1]

    def week(raw):
        days = n.schedule(raw)
        return days, n.now_and_next(list(days.values()), now)

    years = get(f"leerlingen/{PUPIL}/aanmeldingen")
    year = n.years(years)[0]["id"]
    grades = get(f"personen/{PUPIL}/aanmeldingen/{year}/cijfers/cijferoverzichtvooraanmelding")
    column = next(g["_column"] for g in n.grade_list(grades)["grades"] if g["_column"])
    guides = get(f"leerlingen/{PUPIL}/studiewijzers")
    guide = next(s for s in n.study_items(guides, "studiewijzer") if s["id"] == "8201")
    detail = get(f"leerlingen/{PUPIL}/studiewijzers/8201")
    section = n.study_detail(detail, guide)["sections"][0]
    return [
        ("schedule", get(f"personen/{PUPIL}/afspraken", van="2026-12-15", tot="2026-12-15"), week),
        ("account", get("account"), n.account),
        ("years", years, lambda raw: n.current_year(n.years(raw), now.date())),
        ("grades", {"Items": grades["Items"][:2]}, lambda raw: n.grades(n.grade_list(raw), {})),
        ("column", get(f"personen/{PUPIL}/aanmeldingen/{year}/cijfers/extracijferkolominfo/{column}"), n.column),
        ("folders", get("berichten/mappen/alle"), n.folders),
        ("messages", {"items": get("berichten/mappen/1/berichten", top="2", skip="0")["items"][:2]}, n.messages),
        ("message", get("berichten/berichten/9012"), n.message),
        ("files", get("berichten/berichten/9012/bijlagen"), n.attachments),
        ("contacts", get("contacten/personen", q="kui"), n.contacts),
        ("assignments", {"Items": get(f"personen/{PUPIL}/opdrachten", startdatum="2026-12-01", einddatum="2026-12-31")["Items"][:2]}, n.assignments),
        ("guides", guides, lambda raw: n.study_items(raw, "studiewijzer")),
        ("guide", detail, lambda raw: n.study_detail(raw, guide)),
        ("section", get(section["_href"].split("/api/")[-1]), lambda raw: n.section_detail(raw, section)),
        ("activities", get(f"personen/{PUPIL}/activiteiten"), lambda raw: n.activities(raw, now)),
        ("elements", get(f"personen/{PUPIL}/activiteiten/8401/onderdelen"), n.activity_elements),
        ("absences", get(f"personen/{PUPIL}/absenties", van="2026-12-01", tot="2026-12-15"), n.absences),
    ]


@pytest.mark.parametrize("name, raw, read", _answers(), ids=lambda v: v if isinstance(v, str) else "")
def test_one_odd_value_never_breaks_an_answer(name, raw, read):
    read(raw)
    seen = set()
    for path in _spots(raw):
        shape = tuple("*" if isinstance(p, int) else p for p in path)
        if shape in seen:
            continue
        seen.add(shape)
        for odd in ODD:
            try:
                json.dumps(n.public(read(_put(raw, path, odd))))
            except RelayError:
                pass                    # said in a way the phone understands


@pytest.mark.parametrize("name, field", [("schedule", "Start"), ("messages", "id"), ("assignments", "Id"), ("absences", "Id"), ("contacts", "id")])
def test_a_row_that_says_nothing_costs_only_itself(name, field):
    _, raw, read = next(a for a in _answers() if a[0] == name)
    key = "Items" if "Items" in raw else "items"
    raw = {key: [*raw[key], {**raw[key][0], field: "?"}, None, 5]}

    def count(answer):
        return sum(len(day["items"]) for day in answer[0].values()) if name == "schedule" else len(answer)

    assert count(read(raw)) == count(read({key: raw[key][:-3]})) > 0


def test_nets_last_moment_means_never():
    assert n.when("9999-12-31T23:59:59.9999999Z") is None


async def test_an_unreadable_answer_leaves_the_old_one(live, monkeypatch, caplog):
    before = await live.get("/schedule")
    live.clock.forward(minutes=6)

    def broken(_raw):
        raise KeyError("Sam de Vries")

    monkeypatch.setattr(n, "schedule", broken)
    after = await live.get("/schedule")
    assert after["stale"] is True and after["days"] == before["days"]
    assert "KeyError at " in caplog.text and "test_robust.py" in caplog.text and "Sam" not in caplog.text


BODIES = [(b'{"name":"\\ud800"}', "application/json"), (b"\xff\xfe", "application/json"), (b"{}", "application/json; charset=nope"),
          (b"a=b", "application/x-www-form-urlencoded; charset=nope"), (b"xx", "multipart/form-data"),
          (b"xx", "multipart/form-data; boundary=q"), (b"code=%ED%A0%80&redirect=%FF&school=%00", "application/x-www-form-urlencoded")]
QUERIES = ["", "?child=9", "?from=2026-99-99", "?since=999999999999999999", "?q=%00%ED%A0%80", "?limit=0&skip=999999999",
           "?from=2099-12-31&to=2099-12-31", "?year=1", "?from=2000-01-01&to=2099-01-01"]


async def test_no_request_makes_the_relay_fail(demo):
    headers = {**demo.phone, "X-Relay-Key": "operator-key-for-tests"}
    failed = []
    for route in demo.client.app.router.routes():
        path = re.sub(r"\{[^}]*\}+", "9012", route.resource.canonical)
        if path == "/api/v1/unpair":
            continue
        if route.method == "POST":
            for body, kind in BODIES:
                r = await demo.client.post(path, data=body, headers={**headers, "Content-Type": kind}, allow_redirects=False)
                failed += [(path, body, kind, r.status)] if r.status == 500 else []
        elif route.method == "GET":
            for query in QUERIES:
                url = path + query + (("&" if query else "?") + "timeout=0" if path.endswith("/events") else "")
                r = await demo.client.get(url, headers=headers)
                failed += [(url, r.status)] if r.status == 500 else []
    assert failed == []


async def test_a_message_is_sent_without_what_json_alone_can_carry(live):
    await live.post("/messages", {"nonce": "abcdefgh", "to": ["601"], "subject": "Hoi\x00", "body": "Dag\ud800\nTot \U0001f600 morgen\x07"})
    sent = live.fake.of("berichten/berichten")[-1].body
    assert (sent["onderwerp"], sent["inhoud"]) == ("Hoi", "Dag<br>Tot \U0001f600 morgen")


async def test_a_parents_refresh_shares_one_deadline(live, monkeypatch):
    limits = []

    async def slow(child=None, force=False, limit=0.0):
        limits.append(limit)
        await asyncio.sleep(0.05)
        return {"stale": False}

    monkeypatch.setattr(live.relay, "grades", slow)
    monkeypatch.setattr(live.relay, "_account", lambda: {"children": [{"id": "1"}, {"id": "2"}]})
    await live.relay._hot("grades", 0.2)
    assert limits[0] > 0.19 and limits[1] < 0.16


def test_the_cache_has_an_end(live_store):
    from symmagister_relay.store import MAX_CACHED
    live_store.cache_put("columns:1:1", {"kept": True})
    for i in range(MAX_CACHED + 20):
        live_store.cache_put(f"messages:1:1:0:25:zoek{i}", {"items": []})
    assert len(live_store.cache_keys("messages:")) == MAX_CACHED
    assert live_store.cache_get("messages:1:1:0:25:zoek0") is None
    assert live_store.cache_get(f"messages:1:1:0:25:zoek{MAX_CACHED + 19}") and live_store.cache_get("columns:1:1")


async def test_marking_as_read_survives_a_full_cache(live, monkeypatch):
    from symmagister_relay import store
    await live.get("/messages")
    await live.get("/messages/9012")
    monkeypatch.setattr(store, "MAX_CACHED", 1)
    assert await live.post("/messages/9012/read") == {"read": True}


@pytest.fixture
def live_store(clock):
    from symmagister_relay.store import Store
    store = Store(":memory:", clock=clock)
    yield store
    store.close()
