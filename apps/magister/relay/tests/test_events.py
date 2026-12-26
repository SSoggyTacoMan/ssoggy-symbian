"""News and the long-poll. Plan §6.8 item 7."""

import asyncio
import time

import pytest

from symmagister_relay.events import MAX_WAITERS, grade_changes, new_messages, schedule_changes

from .conftest import ALL, OPERATOR
from .test_api import settle


async def _all(live):
    """Fill the cache, so that later answers have something to differ from."""
    await live.get("/schedule")
    await live.get("/grades")
    await live.get("/messages")
    await settle(live)
    return live.store.event_bounds()[1]


async def test_new_grade_message_and_change(live, clock):
    since = await _all(live)
    school = live.fake.school
    school.grades[3].insert(0, ("8,3", 2, 0, 2, "SO kettingregel", {}))
    school.messages.append([9013, 1, "J. Kuipers", "Toets verplaatst", 0, True, [], "<p>Naar vrijdag.</p>"])
    school.special[(1, 5)] = {"Status": 4}
    clock.forward(minutes=11)
    assert await live.relay.poll_once() is True
    news = {e["type"]: e["data"] for e in live.events(since)}
    assert news["grade.new"]["value"] == "8.3" and news["grade.new"]["subject"] == "Wiskunde B"
    assert news["message.new"] == {"id": "9013", "subject": "Toets verplaatst", "from": "J. Kuipers"}
    assert [e["data"]["dates"] for e in live.events(since) if e["type"] == "schedule.changed"] == [
        ["2026-12-15"], ["2026-12-22"]]         # the lesson is off on both Tuesdays
    await settle(live)
    since = live.store.event_bounds()[1]
    clock.forward(minutes=11)
    await live.relay.poll_once()
    assert live.events(since) == []                 # nothing new, nothing said


async def test_first_fetch_is_not_news(live):
    since = live.store.event_bounds()[1]
    await _all(live)
    assert [e["type"] for e in live.events(since)] == ["grade.changed"]         # only "the weights are in"


async def test_background_polling_only_while_a_phone_is_around(live, clock):
    clock.forward(minutes=31)
    assert await live.relay.poll_once() is False and live.fake.calls == []
    await live.get("/session")
    assert await live.relay.poll_once() is True and live.fake.of("afspraken")


async def test_background_polling_stops_when_signed_out(live):
    live.store.set_state("needs_login", "invalid_grant")
    assert await live.relay.poll_once() is False
    await live.client.post("/account/forget", headers=OPERATOR)
    assert await live.relay.poll_once() is False and live.fake.calls == []


async def test_background_polling_notices_new_rights(live):
    del live.fake.school.rights["Cijfers"]
    await live.relay.poll_once()
    assert (await live.get("/session"))["capabilities"] == [c for c in ALL if c != "grades"]


async def test_background_polling_survives_errors(live):
    live.fake.fail["account"] = [(500, "")]
    assert await live.relay.poll_once() is True


async def test_poll_loop(live, monkeypatch):
    seen = []

    async def once():
        seen.append(1)
        raise RuntimeError("oeps")
    monkeypatch.setattr(live.relay, "poll_once", once)
    live.relay.config.poll_seconds = 0
    task = asyncio.create_task(live.relay.poll())
    while len(seen) < 3:
        await asyncio.sleep(0)
    task.cancel()


# ---------------------------------------------------------------- long-poll
async def test_long_poll_wakes_up(demo):
    waiting = asyncio.create_task(demo.get("/events?timeout=20"))
    while not demo.relay.events.waiters:
        await asyncio.sleep(0.01)
    start = time.monotonic()
    event_id = demo.relay.events.publish("message.new", id="1", subject="x", **{"from": "y"})
    body = await waiting
    assert time.monotonic() - start < 2 and body["last_id"] == event_id
    assert body["events"][0]["type"] == "message.new" and body["events"][0]["data"]["id"] == "1"
    assert demo.relay.events.waiters == 0


async def test_long_poll_times_out_with_204(demo):
    await demo.get("/events?timeout=0", 204)
    await demo.get("/events?since=0&timeout=1", 204)


async def test_long_poll_catches_up(demo):
    for n in range(3):
        demo.relay.events.publish("grade.new", id=str(n))
    assert [e["data"]["id"] for e in (await demo.get("/events?since=1"))["events"]] == ["1", "2"]
    assert (await demo.get("/session"))["last_event_id"] == 3


async def test_long_poll_reset(demo):
    assert await demo.get("/events?since=50") == {"events": [], "last_id": 0, "reset": True}    # another database
    for n in range(520):
        demo.store.add_event("grade.new", {"id": str(n)})
    demo.store.sweep()
    assert (await demo.get("/events?since=3"))["reset"] is True         # those have been dropped
    assert len((await demo.get("/events?since=20"))["events"]) == 100
    assert (await demo.get("/events?since=519"))["last_id"] == 520


async def test_long_poll_waiters_are_capped_and_released(demo):
    polls = [asyncio.create_task(demo.client.get("/api/v1/events?timeout=30", headers=demo.phone))
             for _ in range(MAX_WAITERS)]
    while demo.relay.events.waiters < MAX_WAITERS:
        await asyncio.sleep(0.01)
    assert (await demo.get("/events", 429))["error"]["code"] == "busy"
    for poll in polls:                  # the phones hang up
        poll.cancel()
    await asyncio.gather(*polls, return_exceptions=True)
    for _ in range(300):
        if demo.relay.events.waiters == 0:
            break
        await asyncio.sleep(0.01)
    assert demo.relay.events.waiters == 0
    await demo.get("/events?timeout=0", 204)


async def test_removing_a_phone_ends_its_poll(demo):
    waiting = asyncio.create_task(demo.get("/events?timeout=30", 401))
    while not demo.relay.events.waiters:
        await asyncio.sleep(0.01)
    r = await demo.client.post("/devices/revoke", json={"id": demo.store.devices()[0]["id"]}, headers=OPERATOR)
    assert r.status == 200
    assert (await asyncio.wait_for(waiting, 3))["error"]["code"] == "unpaired"


# ---------------------------------------------------------------- refresh button
async def test_refresh(live):
    await _all(live)
    live.fake.calls.clear()
    assert await live.post("/refresh", {"resources": ["messages", "schedule"]}) == {
        "refreshed": ["messages", "schedule"], "failed": {}}
    assert live.fake.of("mappen/1/berichten") and live.fake.of("afspraken") and not live.fake.of("cijfer")
    error = (await live.post("/refresh", {}, 429))["error"]
    assert error["code"] == "slow_down" and error["retry_after"] == 30


async def test_refresh_reports_what_failed(live):
    await live.get("/messages")
    live.fake.fail["mappen/alle"] = [(500, "")]
    live.fake.fail["aanmeldingen"] = [(403, "")]
    body = await live.post("/refresh")
    assert body["failed"]["messages"]["code"] == "stale" and body["failed"]["grades"]["code"] == "not_allowed"


# ---------------------------------------------------------------- what counts as news
def _week(**lessons):
    return {"2026-12-17": {"items": [{"id": k, "start": "s", "end": "e", "location": v, "status": "normal"}
                                     for k, v in lessons.items()]}}


@pytest.mark.parametrize("old, new, dates", [
    (_week(a="A1"), _week(a="A1"), []), (_week(a="A1"), _week(a="B2"), ["2026-12-17"]),
    (_week(a="A1"), _week(a="A1", b="A1"), ["2026-12-17"]), (_week(a="A1"), {}, ["2026-12-17"]), ({}, {}, [])])
def test_schedule_changes(old, new, dates):
    assert schedule_changes(old, new, "2026-12-15") == ([{"dates": dates}] if dates else [])
    assert schedule_changes(old, new, "2026-12-18") == []               # yesterday's news


def test_grade_changes():
    def grades(**kw):
        return {"grades": [{"id": k, "value": v, "counts": True, "subject": "x", "subject_id": "1"} for k, v in kw.items()]}
    fresh, changed = grade_changes(grades(a="6.0", b="7.0", c="8.0"), grades(a="6.0", b="7.5", d="9.0"))
    assert [g["id"] for g in fresh] == ["d"] and [g["id"] for g in changed] == ["b"]


def test_a_message_that_moved_up_after_a_delete_is_not_new():
    def m(number, day, unread=True):
        return {"id": str(number), "date": f"2026-12-{day:02d}", "unread": unread, "subject": "s", "from": "f"}
    old = [m(5, 15), m(4, 14), m(3, 13)]
    assert new_messages(old, [m(5, 15), m(3, 13), m(2, 12)]) == []
    assert [x["id"] for x in new_messages(old, [m(6, 16), m(5, 15), m(4, 14)])] == ["6"]
    assert new_messages(old, [m(7, 16, unread=False)]) == []
    assert len(new_messages([], [m(1, 1)])) == 1


async def test_news_that_comes_close_together_is_one_answer(demo):
    waiting = asyncio.create_task(demo.get("/events?timeout=20"))
    await asyncio.sleep(0.1)
    demo.relay.events.publish("message.new", subject="a")
    await asyncio.sleep(0.1)
    demo.relay.events.publish("grade.new", subject="b")
    answer = await waiting
    assert [e["type"] for e in answer["events"]] == ["message.new", "grade.new"]
    assert answer["last_id"] == answer["events"][-1]["id"]


async def test_a_phone_removed_while_news_settles_gets_nothing(demo):
    waiting = asyncio.create_task(demo.get("/events?timeout=20", 401))
    await asyncio.sleep(0.1)
    demo.relay.events.publish("message.new", subject="a")
    await asyncio.sleep(0.1)
    demo.store.remove_device(demo.store.devices()[0]["id"])
    assert (await waiting)["error"]["code"] == "unpaired"
