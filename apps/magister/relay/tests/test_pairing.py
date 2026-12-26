"""Phones, codes and the operator's page. Plan §6.8 item 4."""

import re

import pytest

from symmagister_relay.pairing import Failures, Operator, Pairing
from symmagister_relay.store import Store, token_hash

from .conftest import KEY, OPERATOR


async def _code(env):
    return (await (await env.client.post("/pair/new", headers=OPERATOR)).json())["code"]


async def _pair(env, code, **headers):
    r = await env.client.post("/api/v1/pair", json={"code": code, "name": "N8"}, headers=headers)
    return r.status, await r.json()


async def test_pair_and_unpair(fresh):
    assert (await fresh.client.get("/api/v1/session")).status == 401
    code = await _code(fresh)
    assert re.fullmatch(r"\d{6}", code)
    status, body = await _pair(fresh, f"{code[:3]} {code[3:]}")
    assert status == 200 and set(body) == {"device_token", "relay_name"}
    fresh.phone = {"Authorization": "Bearer " + body["device_token"]}
    assert (await fresh.get("/session"))["account"] is None
    dump = "\n".join(fresh.store.db.iterdump())
    assert body["device_token"] not in dump and token_hash(body["device_token"]) in dump
    await fresh.post("/unpair")
    assert (await fresh.get("/session", 401))["error"]["code"] == "unpaired"
    assert fresh.store.devices() == []


async def test_code_works_once(fresh):
    code = await _code(fresh)
    assert (await _pair(fresh, code))[0] == 200
    status, body = await _pair(fresh, code)
    assert status == 403 and body["error"]["code"] == "code_expired"


async def test_code_runs_out(fresh, clock):
    code = await _code(fresh)
    clock.forward(minutes=5)
    assert (await _pair(fresh, code))[1]["error"]["code"] == "code_expired"


def _wrong(code):
    return f"{(int(code) + 1) % 10 ** 6:06d}"


async def test_five_wrong_codes_kill_the_code(fresh):
    code = await _code(fresh)
    for n in range(5):      # from different addresses, so the per-address limit isn't what stops it
        status, body = await _pair(fresh, _wrong(code), **{"X-Real-IP": f"192.0.2.{n}"})
        assert status == 403 and body["error"]["code"] == "code_invalid"
    status, body = await _pair(fresh, code, **{"X-Real-IP": "192.0.2.99"})
    assert status == 403 and body["error"]["code"] == "code_expired"


async def test_one_address_is_slowed_down(fresh):
    for _ in range(5):
        await _pair(fresh, "000000")
    code = await _code(fresh)
    status, body = await _pair(fresh, code)
    assert status == 429 and body["error"]["retry_after"] == 600
    assert (await _pair(fresh, code, **{"X-Real-IP": "192.0.2.7"}))[0] == 200


async def test_code_from_the_command_line(fresh):
    """`--pair` writes to the same database as the running relay."""
    other = Store(fresh.relay.config.data_dir / "symmagister.db", clock=fresh.clock)
    code = Pairing(other).new_code()
    other.close()
    assert (await _pair(fresh, code))[0] == 200


async def test_malformed_tokens(fresh):
    for value in ("", "Bearer", "Bearer ", "Basic abc", "Bearer \u00e9\u00e9", "Bearer " + "x" * 5000):
        assert (await fresh.client.get("/api/v1/session", headers={"Authorization": value})).status == 401


# ---------------------------------------------------------------- the page
async def _open(env):
    r = await env.client.post("/unlock", data={"key": KEY})
    page = await r.text()
    return page, re.search(r'name="csrf" value="([^"]+)"', page).group(1)


async def test_page_is_locked_without_the_key(fresh):
    page = await (await fresh.client.get("/")).text()
    assert "Relaysleutel" in page and "Koppel" not in page and "csrf" not in page
    r = await fresh.client.post("/unlock", data={"key": "wrong"})
    assert r.status == 403 and "klopt niet" in await r.text()
    assert (await fresh.client.post("/pair/new", headers={"X-Relay-Key": "wrong"})).status == 403
    r = await fresh.client.post("/pair/new")            # no session, no key: back to the locked page
    assert "Relaysleutel" in await r.text() and fresh.store.kv_get("pair") is None


async def test_key_guessing_is_slowed_down(fresh):
    for _ in range(5):
        await fresh.client.post("/unlock", data={"key": "wrong"})
    assert (await fresh.client.post("/unlock", data={"key": KEY})).status == 429


async def test_page_login_pair_and_revoke(fresh):
    page, csrf = await _open(fresh)
    assert "nog niemand ingelogd" in page
    page = await (await fresh.client.post("/login/start", data={"csrf": csrf, "school": "mijnschool"})).text()
    url = re.search(r'class="button" href="([^"]+)"', page).group(1).replace("&amp;", "&")
    login_id = re.search(r'name="login_id" value="([^"]+)"', page).group(1)
    page = await (await fresh.client.post("/login/complete", data={
        "csrf": csrf, "login_id": login_id, "redirect": "hallo"})).text()
    assert "geen inlogcode" in page and login_id in page            # the form is still there for another try
    page = await (await fresh.client.post("/login/complete", data={
        "csrf": csrf, "login_id": login_id, "redirect": fresh.fake.browser(url)})).text()
    assert "Gelukt" in page and "Ingelogd als Sam de Vries" in page and login_id not in page
    page = await (await fresh.client.post("/pair/new", data={"csrf": csrf})).text()
    code = re.search(r'class="code">(\d{6})<', page).group(1)
    r = await fresh.client.post("/api/v1/pair", json={"code": code, "name": "<b>N8</b>"})
    fresh.phone = {"Authorization": "Bearer " + (await r.json())["device_token"]}
    page = await (await fresh.client.get("/")).text()
    assert code not in page and "&lt;b&gt;N8&lt;/b&gt;" in page
    device = fresh.store.devices()[0]["id"]
    page = await (await fresh.client.post("/devices/revoke", data={"csrf": csrf, "id": str(device)})).text()
    assert "ontkoppeld" in page
    await fresh.get("/session", 401)
    page = await (await fresh.client.post("/account/forget", data={"csrf": csrf})).text()
    assert "gewist" in page and fresh.store.account() is None
    page = await (await fresh.client.post("/lock", data={"csrf": csrf})).text()
    assert "Relaysleutel" in page


@pytest.mark.parametrize("path", ["/login/start", "/login/complete", "/account/forget", "/pair/new", "/devices/revoke",
                                  "/lock"])
async def test_forms_need_the_csrf_token(live, path):
    await _open(live)
    for data in ({}, {"csrf": "wrong"}):
        r = await live.client.post(path, data=data)
        assert r.status == 403 and (await r.json())["error"]["code"] == "bad_csrf"
    assert live.store.account() and live.store.devices()


async def test_page_headers(fresh):
    r = await fresh.client.post("/unlock", data={"key": KEY}, allow_redirects=False)
    cookie = r.headers["Set-Cookie"]
    assert r.status == 303 and "HttpOnly" in cookie and "SameSite=Strict" in cookie
    page = await fresh.client.get("/")
    assert "default-src 'none'" in page.headers["Content-Security-Policy"]
    assert page.headers["Referrer-Policy"] == "no-referrer" and page.headers["Cache-Control"] == "no-store"
    assert "<script" not in await page.text()


async def test_operator_routes_in_the_demo(demo):
    for path in ("/login/start", "/login/complete", "/account/forget"):
        assert (await demo.client.post(path, headers=OPERATOR)).status == 409
    assert (await demo.get("/session"))["demo"] is True


async def test_demo_news(demo, live):
    await demo.get("/schedule"), await demo.get("/grades"), await demo.get("/messages")
    for round_ in (1, 2):
        before = (await demo.get("/session"))["last_event_id"]
        assert (await (await demo.client.post("/demo/news", headers=OPERATOR)).json())["made"]
        kinds = {e["type"] for e in demo.events(before)}
        assert {"message.new", "grade.new", "schedule.changed"} <= kinds, round_
    listed = await demo.get("/messages")
    assert listed["items"][0]["subject"].startswith("Nieuws van") and listed["folders"][0]["unread"] == 5
    assert [g["value"] for g in (await demo.get("/grades"))["grades"][:2]] == ["8.4", "8.4"]
    page = await demo.client.post("/unlock", data={"key": KEY})
    assert "/demo/news" in await page.text()
    r = await live.client.post("/demo/news", headers=OPERATOR)
    assert r.status == 409 and (await r.json())["error"]["code"] == "not_demo"


def test_failures_forget_after_the_window():
    now = [0.0]
    f = Failures(per_source=2, window=10, total=3, clock=lambda: now[0])
    f.note("a"), f.note("a")
    with pytest.raises(Exception, match="too_many_tries"):
        f.check("a")
    f.check("b")
    f.note("b")
    with pytest.raises(Exception, match="too_many_tries"):
        f.check("c")
    now[0] = 11
    f.check("a")


def test_operator_sessions_end(monkeypatch):
    op = Operator("k" * 20)
    tokens = [op.unlock() for _ in range(25)]
    assert op.session(tokens[0]) is None and op.session(tokens[-1])
    op.lock(tokens[-1])
    assert op.session(tokens[-1]) is None and op.session(None) is None


@pytest.mark.parametrize("headers, secure", [({}, False), ({"X-Forwarded-Proto": "https"}, True), ({"X-Forwarded-Proto": "http"}, False)])
async def test_the_page_cookie_is_secure_behind_https(fresh, headers, secure):
    r = await fresh.client.post("/unlock", data={"key": KEY}, headers=headers, allow_redirects=False)
    assert ("Secure" in r.headers["Set-Cookie"]) is secure


async def test_a_refused_key_stays_a_page_when_errors_are_asked_in_the_body(fresh):
    r = await fresh.client.post("/unlock", data={"key": "wrong"}, headers={"X-Status-In-Body": "1"})
    assert r.status == 403 and r.content_type == "text/html"


async def test_demo_news_moves_one_lesson_not_every_week(demo):
    before = (await demo.get("/schedule?from=2026-12-22&to=2026-12-28"))["days"]
    this_week = (await demo.get("/schedule"))["days"]
    await demo.client.post("/demo/news", headers=OPERATOR)
    assert (await demo.get("/schedule"))["days"] != this_week
    demo.store.cache_drop("")
    assert (await demo.get("/schedule?from=2026-12-22&to=2026-12-28"))["days"] == before
