"""The public relay (SYMMAGISTER_OPEN): an account per phone, no code to pair, and nothing readable on the disk."""

import asyncio
import re
import time

import pytest
from aiohttp.test_utils import TestClient, TestServer

from symmagister_relay import accounts as accounts_module
from symmagister_relay.__main__ import build
from symmagister_relay.config import Config
from symmagister_relay.web import ACCOUNTS

API = "/api/v1"


@pytest.fixture
def cfg(tmp_path, fake):
    return Config(host="127.0.0.1", data_dir=tmp_path / "data", open=True, public_url="symmagister.example.org",
                  fake_upstream=fake.base, max_accounts=4, register_per_day=3)


@pytest.fixture
async def start(cfg, clock):
    """Start the relay (again): a new process on the same disk."""
    clients = []

    async def go() -> TestClient:
        for client in clients:
            await client.close()
        app, _ = await build(cfg, clock)
        client = TestClient(TestServer(app))
        await client.start_server()
        client.session.headers["Origin"] = str(client.make_url("")).rstrip("/")      # as a browser does
        clients.append(client)
        return client

    yield go
    for client in clients:
        await client.close()


@pytest.fixture
async def relay(start):
    return await start()


async def register(client, source="198.51.100.1") -> dict:
    r = await client.post(API + "/register", json={"name": "Symmagister"}, headers={"X-Real-IP": source})
    assert r.status == 200, await r.text()
    return {"Authorization": "Bearer " + (await r.json())["device_token"]}


async def get(client, path, phone, status=200):
    r = await client.get(API + path, headers=phone)
    assert r.status == status, f"{r.status}: {await r.text()}"
    return await r.json() if status != 204 else {}


async def code_of(client, phone) -> str:
    r = await client.post(API + "/link", json={}, headers=phone)
    assert r.status == 200
    return (await r.json())["code"]


async def sign_in(client, fake, phone) -> str:
    """What somebody does on their computer. Returns the last page."""
    client.session.cookie_jar.clear()
    page = await (await client.post("/code", data={"code": await code_of(client, phone)})).text()
    csrf = re.search(r'name="csrf" value="([^"]+)"', page)[1]
    page = await (await client.post("/login/start", data={"csrf": csrf, "school": "", "username": ""})).text()
    login_id = re.search(r'name="login_id" value="([^"]+)"', page)[1]
    url = re.search(r'href="([^"]+/connect/authorize[^"]+)"', page)[1].replace("&amp;", "&")
    r = await client.post("/login/complete", data={"csrf": csrf, "login_id": login_id, "redirect": fake.browser(url)})
    return await r.text()


def account(phone) -> str:
    return phone["Authorization"].split()[1].partition(".")[0]


async def test_a_new_phone_needs_no_code(relay):
    assert (await get(relay, "/health", {}))["open"] is True
    phone = await register(relay)
    session = await get(relay, "/session", phone)
    assert session["open"] is True and session["account"] is None
    assert (await get(relay, "/grades", phone, 409))["error"]["code"] == "no_account"
    assert (await relay.post(API + "/pair", json={"code": "123456"})).status in (401, 404)
    for path in ("/pair/new", "/devices/revoke", "/account/forget", "/unlock", "/demo/news"):
        assert (await relay.post(path, headers={"X-Relay-Key": "x"})).status == 404


async def test_signing_in_on_a_computer_reaches_the_phone(relay, fake):
    phone = await register(relay)
    waiting = asyncio.create_task(get(relay, "/events?timeout=20", phone))
    await asyncio.sleep(0.05)
    assert "Gelukt" in await sign_in(relay, fake, phone)
    assert [e["type"] for e in (await waiting)["events"]] == ["account.changed"]
    assert (await get(relay, "/session", phone))["account"]["name"] == "Sam de Vries"
    assert len((await get(relay, "/schedule", phone))["days"]) == 7
    # the browser is done: the same session can't touch the account any more
    page = await (await relay.get("/")).text()
    assert "Inloggen voor je telefoon" in page and "Sam" not in page


async def test_phones_see_nothing_of_each_other(relay, fake):
    one, two = await register(relay), await register(relay)
    await sign_in(relay, fake, one)
    await get(relay, "/grades", one)
    assert (await get(relay, "/session", two))["account"] is None
    await get(relay, "/grades", two, 409)
    mixed = {"Authorization": f"Bearer {account(one)}.{two['Authorization'].partition('.')[2]}"}
    await get(relay, "/session", mixed, 401)


@pytest.mark.parametrize("token", ["", "nope", "0123456789abcdef.guess", "../../etc/passwd.x", ".x", "a" * 16])
async def test_made_up_tokens_are_refused(relay, token):
    await get(relay, "/session", {"Authorization": f"Bearer {token}"}, 401)


async def test_the_disk_holds_nothing_readable(relay, start, fake, cfg):
    phone = await register(relay)
    await sign_in(relay, fake, phone)
    await get(relay, "/grades", phone)
    await get(relay, "/messages?q=museum", phone)
    token, access, refresh = phone["Authorization"].split()[1], fake.access, fake.refresh
    relay = await start()               # closing writes everything out
    files = [f for f in cfg.data_dir.rglob("*") if f.is_file()]
    assert [f.name for f in files] == [account(phone) + ".sym"]
    assert files[0].stat().st_mode & 0o777 == 0o600
    data = files[0].read_bytes()
    for secret in (token, token.partition(".")[2], access, refresh, "de Vries", "museum", "31001", "Wiskunde", "SQLite"):
        assert secret.encode() not in data, secret
    # and with the phone's token all of it is back, without asking Magister again
    fake.calls.clear()
    assert (await get(relay, "/session", phone))["account"]["name"] == "Sam de Vries"
    await get(relay, "/grades", phone)
    assert not fake.of("cijferoverzicht")
    wrong = {"Authorization": f"Bearer {account(phone)}.{'x' * 43}"}
    relay = await start()
    await get(relay, "/session", wrong, 401)
    assert account(phone) not in relay.app[ACCOUNTS].loaded


async def test_a_new_token_is_on_disk_before_a_crash(relay, start, fake, clock, cfg):
    phone = await register(relay)
    await sign_in(relay, fake, phone)
    clock.forward(hours=2)
    await get(relay, "/schedule", phone)
    path = cfg.data_dir / "accounts" / (account(phone) + ".sym")
    crashed = path.read_bytes()
    await start()
    path.write_bytes(crashed)           # as if closing had never happened
    relay = await start()
    clock.forward(hours=2)
    await get(relay, "/schedule", phone)
    assert (await get(relay, "/session", phone))["account"]["state"] == "ok"


async def test_an_idle_account_is_closed_and_its_key_forgotten(relay, fake):
    accounts = relay.app[ACCOUNTS]
    phone = await register(relay)
    await sign_in(relay, fake, phone)
    entry = accounts.loaded[account(phone)]
    accounts.tidy()
    assert account(phone) in accounts.loaded
    waiting = asyncio.create_task(get(relay, "/events?timeout=1", phone, 204))
    await asyncio.sleep(0.05)
    entry.touched = time.monotonic() - accounts_module.IDLE - 1
    accounts.tidy()
    assert account(phone) in accounts.loaded        # its phone is listening
    await waiting
    entry.touched = time.monotonic() - accounts_module.IDLE - 1
    accounts.tidy()
    assert account(phone) not in accounts.loaded
    answers = await asyncio.gather(*(get(relay, "/session", phone) for _ in range(5)))     # while it is still closing
    assert {a["account"]["name"] for a in answers} == {"Sam de Vries"}
    assert accounts.loaded[account(phone)] is not entry


async def test_uncoupling_removes_everything(relay, fake, cfg):
    phone = await register(relay)
    await sign_in(relay, fake, phone)
    waiting = asyncio.create_task(get(relay, "/events?timeout=20", phone, 401))
    await asyncio.sleep(0.05)
    assert (await relay.post(API + "/unpair", json={}, headers=phone)).status == 200
    await waiting
    await get(relay, "/session", phone, 401)
    await asyncio.sleep(0.05)
    assert not list((cfg.data_dir / "accounts").iterdir()) and not relay.app[ACCOUNTS].loaded


async def test_a_login_that_ends_after_uncoupling_leaves_nothing(relay, start, fake, cfg):
    phone = await register(relay)
    accounts = relay.app[ACCOUNTS]
    entry = accounts.borrow(account(phone))
    login = entry.auth.start_login("", "")
    assert (await relay.post(API + "/unpair", json={}, headers=phone)).status == 200
    await entry.auth.complete_login(login["login_id"], fake.browser(login["url"]))
    accounts.leave(entry)
    relay = await start()
    assert not list((cfg.data_dir / "accounts").iterdir())
    await get(relay, "/session", phone, 401)


async def test_codes_work_once_for_a_while_and_cannot_be_guessed(relay, monkeypatch):
    phone = await register(relay)
    code = await code_of(relay, phone)
    assert re.fullmatch(r"[B-Z]{4}-[B-Z]{4}", code) and await code_of(relay, phone) == code
    assert "Je logt in voor de telefoon" in await (await relay.post("/code", data={"code": f" {code.lower()} "})).text()
    relay.session.cookie_jar.clear()
    assert (await relay.post("/code", data={"code": code})).status == 403
    late = await code_of(relay, phone)
    accounts = relay.app[ACCOUNTS]
    accounts._links = {c: (a, time.monotonic() - 1) for c, (a, _) in accounts._links.items()}
    assert (await relay.post("/code", data={"code": late})).status == 403
    for _ in range(8):
        await relay.post("/code", data={"code": "BBBBBBBB"})
    assert (await relay.post("/code", data={"code": await code_of(relay, phone)})).status == 429


async def test_forms_of_other_sites_are_refused(relay, fake):
    phone = await register(relay)
    code = await code_of(relay, phone)
    for headers in ({"Sec-Fetch-Site": "cross-site"}, {"Sec-Fetch-Site": "same-site"}, {"Origin": "https://evil.example"},
                    {"Origin": "null"}, {"Origin": ""}):
        assert (await relay.post("/code", data={"code": code}, headers=headers)).status == 403, headers
    await relay.post("/code", data={"code": await code_of(relay, phone)})
    page = await (await relay.post("/login/start", data={"csrf": "wrong"})).text()
    assert "verouderd" in page and "connect/authorize" not in page
    r = await relay.get("/")
    assert "<script" not in await r.text() and "default-src 'none'" in r.headers["Content-Security-Policy"]


async def test_new_phones_are_limited(relay):
    for _ in range(3):
        await register(relay)
    r = await relay.post(API + "/register", json={}, headers={"X-Real-IP": "198.51.100.1"})
    assert r.status == 429 and (await r.json())["error"]["code"] == "too_many_accounts"
    await register(relay, "198.51.100.2")
    r = await relay.post(API + "/register", json={}, headers={"X-Real-IP": "198.51.100.3"})
    assert r.status == 403 and (await r.json())["error"]["code"] == "relay_full"


async def test_unused_accounts_go(relay, start, fake, clock, cfg):
    used, unused = await register(relay), await register(relay)
    await sign_in(relay, fake, used)
    relay = await start()
    clock.forward(days=2)
    assert relay.app[ACCOUNTS].expire() == 1
    await get(relay, "/session", unused, 401)
    await get(relay, "/session", used)
    relay = await start()
    clock.forward(days=cfg.idle_days - 1)
    assert relay.app[ACCOUNTS].expire() == 0
    clock.forward(days=2)
    assert relay.app[ACCOUNTS].expire() == 1


def test_what_an_open_relay_needs():
    good = {"open": True, "public_url": "x.example", "host": "127.0.0.1"}
    assert Config(**good).problem() is None
    for change in ({"public_url": ""}, {"host": "0.0.0.0"}, {"demo": True}):
        assert Config(**{**good, **change}).problem()


async def test_the_log_names_nobody(relay, fake, caplog):
    caplog.set_level("DEBUG")
    phone = await register(relay)
    code = await code_of(relay, phone)
    await sign_in(relay, fake, phone)
    await get(relay, "/grades", phone)
    await relay.post(API + "/unpair", json={}, headers=phone)
    text = caplog.text
    for secret in (account(phone), code, "Sam", "Vries", "198.51.100", fake.refresh):
        assert secret not in text, secret


async def test_made_up_phones_do_not_keep_the_relay_full(relay, fake, clock):
    accounts = relay.app[ACCOUNTS]
    used = await register(relay, "198.51.100.9")
    await sign_in(relay, fake, used)
    for n in range(3):
        await register(relay, f"198.51.100.{n}")
    r = await relay.post(API + "/register", json={}, headers={"X-Real-IP": "198.51.100.20"})
    assert r.status == 403          # they are all new
    for entry in accounts.loaded.values():
        entry.touched = time.monotonic() - accounts_module.IDLE - 1
    accounts.tidy()
    await asyncio.wait(set(accounts._closing.values()))
    clock.forward(hours=2)
    await register(relay, "198.51.100.20")
    await get(relay, "/session", used)


async def test_a_double_click_signs_in_once(relay, fake):
    phone = await register(relay)
    await relay.post("/code", data={"code": await code_of(relay, phone)})
    page = await (await relay.post("/login/start", data={"csrf": re.search(r'name="csrf" value="([^"]+)"', await (await relay.get("/")).text())[1]})).text()
    csrf = re.search(r'name="csrf" value="([^"]+)"', page)[1]
    login_id = re.search(r'name="login_id" value="([^"]+)"', page)[1]
    url = re.search(r'href="([^"]+/connect/authorize[^"]+)"', page)[1].replace("&amp;", "&")
    form = {"csrf": csrf, "login_id": login_id, "redirect": fake.browser(url)}
    held = asyncio.Event()
    entry = relay.app[ACCOUNTS].loaded[account(phone)]
    discover = entry.auth._discover

    async def slow(token):
        await held.wait()
        return await discover(token)

    entry.auth._discover = slow
    first = asyncio.create_task(relay.post("/login/complete", data=form))
    await asyncio.sleep(0.1)
    first.cancel()                      # what a browser does with the first click
    second = asyncio.create_task(relay.post("/login/complete", data=form))
    await asyncio.sleep(0.1)
    held.set()
    assert "Gelukt" in await (await second).text()
    assert len(fake.token_calls) == 1
    assert (await get(relay, "/session", phone))["account"]["name"] == "Sam de Vries"


async def test_a_login_goes_on_when_the_browser_is_closed(relay, fake):
    phone = await register(relay)
    entry = relay.app[ACCOUNTS].loaded[account(phone)]
    login = entry.auth.start_login("", "")
    click = asyncio.create_task(entry.auth.complete_login(login["login_id"], fake.browser(login["url"])))
    await asyncio.sleep(0)
    click.cancel()
    events = await get(relay, "/events?timeout=5&since=0", phone)
    assert [e["type"] for e in events["events"]] == ["account.changed"]
    assert (await get(relay, "/session", phone))["account"]["name"] == "Sam de Vries"


async def test_a_full_disk_does_not_break_closing(relay, cfg, monkeypatch, caplog):
    phone = await register(relay)
    accounts = relay.app[ACCOUNTS]
    entry = accounts.loaded[account(phone)]
    monkeypatch.setattr(accounts_module.os, "replace", lambda *_: (_ for _ in ()).throw(OSError(28, "No space left")))
    await accounts._close(entry)
    monkeypatch.undo()
    assert "couldn't be saved" in caplog.text
    await get(relay, "/session", phone)         # what was saved before is still there


async def test_a_lowered_limit_lets_nobody_in(relay, cfg, clock):
    for n in range(3):
        await register(relay, f"198.51.100.{n}")
    cfg.max_accounts = 2
    for entry in relay.app[ACCOUNTS].loaded.values():
        entry.touched = time.monotonic() - accounts_module.IDLE - 1
    relay.app[ACCOUNTS].tidy()
    await asyncio.wait(set(relay.app[ACCOUNTS]._closing.values()))
    clock.forward(hours=2)
    r = await relay.post(API + "/register", json={}, headers={"X-Real-IP": "198.51.100.20"})
    assert r.status == 403 and len(list(relay.app[ACCOUNTS].folder.glob("*.sym"))) == 3


async def test_a_finished_login_is_no_pass_for_later(relay, fake):
    phone = await register(relay)
    entry = relay.app[ACCOUNTS].loaded[account(phone)]
    login = entry.auth.start_login("", "")
    paste = fake.browser(login["url"])
    await entry.auth.complete_login(login["login_id"], paste)
    await entry.auth.complete_login(login["login_id"], paste)          # the second click, a moment late
    entry.store.set_state("needs_login", "invalid_grant")
    with pytest.raises(accounts_module.RelayError) as e:
        await entry.auth.complete_login(login["login_id"], paste)
    assert e.value.code == "login_expired"
