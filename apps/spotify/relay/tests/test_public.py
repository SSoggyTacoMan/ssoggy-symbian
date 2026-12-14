"""The public setup site (behind nginx): accounts made with a phone's code."""

import re

import pytest
from aiohttp import web

from symspot_relay import accounts as accounts_mod
from symspot_relay.accounts import (
    CODE_ALPHABET,
    MAX_FAILURES,
    MAX_NEW_PER_DAY,
    Accounts,
    new_code,
    normalize_code,
    show_code,
)
from symspot_relay.app import create_public_app
from symspot_relay.config import Config
from symspot_relay.setup import COOKIE
from symspot_relay.store import JsonStore

from .conftest import CLIENT_ID

SITE = "https://symspot.example.com"


@pytest.fixture
def max_accounts():
    return 10


@pytest.fixture
def config(tmp_path, qml_dir, spotify, max_accounts):
    # Overrides conftest's: the same relay, with a public site.
    base = spotify.base.rstrip("/")
    return Config(
        qml_dir=qml_dir,
        cache_dir=tmp_path / "cache",
        config_dir=tmp_path / "config",
        tls_port=0,
        librespot=None,
        accounts_base=base,
        api_base=base + "/v1",
        public_url=SITE,
        max_accounts=max_accounts,
    )


@pytest.fixture
async def site(aiohttp_client, services):
    return await aiohttp_client(create_public_app(services))


async def csrf_of(site) -> str:
    page = await (await site.get("/setup")).text()
    return re.search(r'const CSRF = "([^"]+)"', page).group(1)


async def post_code(site, code, cookie=None, ip="198.51.100.7"):
    csrf = await csrf_of(site)
    return await site.post(
        "/setup/code",
        json={"code": code},
        headers={"X-Symspot-CSRF": csrf, "X-Real-IP": ip, **(cookie or {})},
    )


def cookie_of(resp) -> dict:
    morsel = resp.cookies[COOKIE]
    assert morsel["httponly"] and morsel["secure"] and morsel["samesite"] == "Lax"
    return {"Cookie": f"{COOKIE}={morsel.value}"}


async def new_account(client, site, name="N8", ip="198.51.100.7"):
    """A phone asks to pair; its code typed on the site makes an account.
    Returns (browser cookie, phone token)."""
    req = await (await client.post("/v1/pair", json={"name": name})).json()
    resp = await post_code(site, req["code"], ip=ip)
    assert await resp.json() == {"ok": True, "kind": "created", "name": name}
    status = await (await client.get(f"/v1/pair/{req['id']}")).json()
    assert status["state"] == "approved"
    return cookie_of(resp), status["token"]


async def site_status(site, cookie=None):
    return await (await site.get("/setup/status", headers=cookie or {})).json()


async def site_post(site, path, cookie, body=None):
    csrf = await csrf_of(site)
    return await site.post(path, json=body or {}, headers={"X-Symspot-CSRF": csrf, **cookie})


# --- codes -------------------------------------------------------------------
def test_codes_are_typeable():
    code = new_code()
    assert len(code) == 8 and set(code) <= set(CODE_ALPHABET)
    assert not set("01IO") & set(CODE_ALPHABET)  # nothing to mix up
    assert show_code("KQ7M4HXT") == "KQ7M-4HXT"
    assert normalize_code(" kq7m-4hxt ") == "KQ7M4HXT"


# --- what a stranger sees --------------------------------------------------------
async def test_public_site_refuses_oversized_bodies(site):
    """The public site has no client_max_size of its own — a >64 KiB POST must be 413."""
    csrf = await csrf_of(site)
    r = await site.post(
        "/setup/code",
        data=b'{"code":"' + b"A" * (128 * 1024) + b'"}',
        headers={"Content-Type": "application/json", "X-Symspot-CSRF": csrf, "X-Real-IP": "198.51.100.7"},
    )
    assert r.status == 413
    r = await post_code(site, new_code())   # a normal-sized body is read (400: unknown code, not 413)
    assert r.status == 400


async def test_stranger_sees_only_the_code_box(site):
    page = await site.get("/setup")
    assert page.status == 200 and "const PUBLIC = true" in await page.text()
    status = await site_status(site)
    assert status["owner"] is False and status["full"] is False
    csrf = await csrf_of(site)
    for path in ("/setup/client-id", "/setup/signout", "/setup/playback",
                 "/setup/playback/forget", "/setup/account/delete"):
        resp = await site.post(path, json={}, headers={"X-Symspot-CSRF": csrf})
        assert resp.status == 401, path
    assert (await site.get("/setup/signin", allow_redirects=False)).status == 401
    assert (await site.get("/login", params={"code": "x", "state": "y"})).status == 401


async def test_public_relay_has_no_local_account(client, site, services):
    assert services.accounts.all() == {}
    # The relay computer's own page points to the site instead.
    page = await client.get("/setup")
    assert page.status == 200 and SITE in await page.text()
    resp = await client.post("/setup/client-id", json={"client_id": CLIENT_ID})
    assert resp.status == 403
    # And the two sites keep their own routes.
    assert (await site.get("/v1/health")).status == 404
    assert (await client.post("/setup/code", json={"code": "x"})).status in (404, 405)


# --- making an account --------------------------------------------------------------
async def test_phone_code_makes_an_account(client, site, services):
    cookie, token = await new_account(client, site, "Nokia N8")
    status = await site_status(site, cookie)
    assert status["owner"] is True and status["public"] is True
    assert status["redirect_uri"] == SITE + "/login"
    assert [p["name"] for p in status["phones"]] == ["Nokia N8"]
    assert status["pending"] == []  # phones pair by typing their code
    state = await (await client.get("/v1/state", params={"wait": "0"},
                                    headers={"X-Symspot-Token": token})).json()
    assert state["setup"]["link"] == SITE and state["setup"]["client_id"] is False


async def test_accounts_are_separate(client, site, services):
    cookie_a, token_a = await new_account(client, site, "A", ip="198.51.100.1")
    cookie_b, token_b = await new_account(client, site, "B", ip="198.51.100.2")
    await site_post(site, "/setup/client-id", cookie_a, {"client_id": CLIENT_ID})
    assert (await site_status(site, cookie_a))["client_id"] == CLIENT_ID
    assert (await site_status(site, cookie_b))["client_id"] == ""
    # Each phone gets its own account's state.
    state_b = await (await client.get("/v1/state", params={"wait": "0"},
                                      headers={"X-Symspot-Token": token_b})).json()
    assert state_b["setup"]["client_id"] is False
    # B can't unpair A's phone.
    key_a = (await site_status(site, cookie_a))["phones"][0]["key"]
    resp = await site_post(site, f"/setup/phones/{key_a}/revoke", cookie_b)
    assert (await resp.json())["ok"] is False
    assert (await client.get("/v1/state", params={"wait": "0"},
                             headers={"X-Symspot-Token": token_a})).status == 200
    # Their files live apart.
    a_id, b_id = sorted(a for a in services.accounts.all())
    assert services.live[a_id].config.config_dir != services.live[b_id].config.config_dir


async def test_more_phones_join_the_signed_in_account(client, site, services):
    cookie, _ = await new_account(client, site)
    req = await (await client.post("/v1/pair", json={"name": "E7"}, headers={})).json()
    resp = await post_code(site, req["code"].lower().replace("-", " "), cookie, ip="198.51.100.9")
    assert await resp.json() == {"ok": True, "kind": "paired", "name": "E7"}
    assert len(services.accounts.all()) == 1
    assert len((await site_status(site, cookie))["phones"]) == 2


@pytest.mark.parametrize("max_accounts", [2])
async def test_the_relay_has_a_cap(client, site, max_accounts):
    for i in range(2):
        await new_account(client, site, f"P{i}", ip=f"198.51.100.{i + 1}")
    assert (await site_status(site))["full"] is True
    req = await (await client.post("/v1/pair", json={"name": "late"})).json()
    resp = await post_code(site, req["code"], ip="198.51.100.50")
    assert resp.status == 403 and "full" in (await resp.json())["error"]


async def test_new_accounts_per_address_are_limited(client, site):
    for i in range(MAX_NEW_PER_DAY):
        await new_account(client, site, f"P{i}")
    req = await (await client.post("/v1/pair", json={"name": "more"})).json()
    resp = await post_code(site, req["code"])
    assert resp.status == 403


# --- leaving ----------------------------------------------------------------------------
async def test_delete_account_removes_everything(client, site, services):
    cookie, token = await new_account(client, site)
    account_id = next(iter(services.accounts.all()))
    folder = services.live[account_id].config.config_dir
    await site_post(site, "/setup/client-id", cookie, {"client_id": CLIENT_ID})
    assert folder.is_dir()
    resp = await site_post(site, "/setup/account/delete", cookie)
    assert (await resp.json())["ok"] is True
    assert services.accounts.all() == {} and account_id not in services.live
    assert not folder.exists()
    assert (await site_status(site, cookie))["owner"] is False
    resp = await client.get("/v1/state", params={"wait": "0"}, headers={"X-Symspot-Token": token})
    assert resp.status == 401


async def test_logout(client, site):
    cookie, _ = await new_account(client, site)
    csrf = await csrf_of(site)
    await site.post("/setup/logout", headers={"X-Symspot-CSRF": csrf, **cookie})
    assert (await site_status(site, cookie))["owner"] is False


async def test_abandoned_accounts_are_swept(client, site, services, monkeypatch):
    cookie, _ = await new_account(client, site, "kept", ip="198.51.100.1")
    await site_post(site, "/setup/client-id", cookie, {"client_id": CLIENT_ID})
    await new_account(client, site, "abandoned", ip="198.51.100.2")
    assert len(services.accounts.all()) == 2
    await services.remove_unused(3600)  # both are brand new
    assert len(services.accounts.all()) == 2
    await services.remove_unused(-1)
    assert [a["name"] for a in services.accounts.all().values()] == ["kept"]


# --- signing a browser in from a paired phone ---------------------------------------
async def test_paired_phone_signs_a_browser_in(client, site):
    cookie, token = await new_account(client, site)
    await site_post(site, "/setup/client-id", cookie, {"client_id": CLIENT_ID})
    got = await (await client.post("/v1/browser-code", headers={"X-Symspot-Token": token})).json()
    assert got["link"] == SITE
    resp = await post_code(site, got["code"], ip="203.0.113.5")
    assert await resp.json() == {"ok": True, "kind": "signed_in"}
    status = await site_status(site, cookie_of(resp))
    assert status["owner"] is True and status["client_id"] == CLIENT_ID  # the same account
    assert (await post_code(site, got["code"], ip="203.0.113.5")).status == 400  # works once


async def test_browser_code_needs_a_paired_phone(client):
    assert (await client.post("/v1/browser-code")).status == 401


# --- guessing ------------------------------------------------------------------------
async def test_wrong_codes_are_rate_limited_per_address(client, site):
    for _ in range(MAX_FAILURES):
        assert (await post_code(site, "AAAA-AAAA")).status == 400
    req = await (await client.post("/v1/pair", json={"name": "N8"})).json()
    assert (await post_code(site, req["code"])).status == 429  # even a right one
    assert (await post_code(site, req["code"], ip="203.0.113.9")).status == 200


async def test_x_real_ip_is_ignored_from_non_loopback():
    from symspot_relay.setup import client_address

    class Req:
        def __init__(self, remote):
            self.remote = remote
            self.headers = {"X-Real-IP": "1.2.3.4"}

    assert client_address(Req("127.0.0.1")) == "1.2.3.4"
    assert client_address(Req("198.51.100.1")) == "198.51.100.1"


def test_sessions_expire(tmp_path, monkeypatch):
    accounts = Accounts(JsonStore(tmp_path / "accounts.json"))
    account_id = accounts.create("x")
    token = accounts.new_session(account_id)
    assert accounts.session_account(token) == account_id
    assert accounts.session_account(token + "x") is None and accounts.session_account(None) is None
    real = accounts_mod.time.time
    monkeypatch.setattr(accounts_mod.time, "time", lambda: real() + 181 * 86400)
    assert accounts.session_account(token) is None


# --- librespot, per account ------------------------------------------------------------
async def test_player_events_reach_their_own_account(client, site, services):
    await new_account(client, site, "A", ip="198.51.100.1")
    await new_account(client, site, "B", ip="198.51.100.2")
    a, b = services.live.values()
    resp = await client.post(
        "/internal/event", json={"PLAYER_EVENT": "session_connected"},
        headers={"X-Hook-Key": b.librespot.hook_key})
    assert resp.status == 204
    assert b.librespot.status == "ready" and a.librespot.status != "ready"


async def test_one_player_sign_in_at_a_time(client, site, services):
    cookie_a, _ = await new_account(client, site, "A", ip="198.51.100.1")
    cookie_b, _ = await new_account(client, site, "B", ip="198.51.100.2")
    a_id = services.accounts.session_account(cookie_a["Cookie"].split("=", 1)[1])
    services.live[a_id].librespot.status = "logging_in"
    resp = await site_post(site, "/setup/playback", cookie_b)
    assert resp.status == 409
    assert (await site_status(site, cookie_b))["playback"]["busy"] is True


async def test_playback_callback_only_forwards_librespots_address(
    client, site, services, aiohttp_server
):
    import dataclasses

    seen = []

    async def librespot_login(request):
        seen.append(dict(request.query))
        return web.Response(text="ok")

    app = web.Application()
    app.router.add_get("/login", librespot_login)
    fake = await aiohttp_server(app)
    cookie, _ = await new_account(client, site)
    account = next(iter(services.live.values()))
    account.config = dataclasses.replace(account.config, librespot_oauth_port=fake.port)
    good = f"http://127.0.0.1:{fake.port}/login?code=abc&state=s1"

    # Not waiting for a sign-in: nothing is forwarded.
    resp = await site_post(site, "/setup/playback/callback", cookie, {"url": good})
    assert resp.status == 409

    account.librespot.status = "logging_in"
    for bad in (
        "https://evil.example/login?code=x",
        f"http://127.0.0.1:{fake.port}/other?code=x",
        f"http://127.0.0.1:{fake.port + 1}/login?code=x",
        f"http://127.0.0.1:{fake.port}/login?state=x",
        "not a url",
    ):
        resp = await site_post(site, "/setup/playback/callback", cookie, {"url": bad})
        assert resp.status == 400, bad
    assert seen == []

    resp = await site_post(site, "/setup/playback/callback", cookie, {"url": good})
    assert (await resp.json())["ok"] is True
    assert seen == [{"code": "abc", "state": "s1"}]
