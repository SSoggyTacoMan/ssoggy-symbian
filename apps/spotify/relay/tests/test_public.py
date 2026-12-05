"""The public setup site (behind nginx): claim link, owner sessions, codes."""

import dataclasses

import pytest
from aiohttp import web

from symspot_relay.app import create_public_app
from symspot_relay.config import Config
from symspot_relay.owner import (
    CODE_ALPHABET,
    MAX_FAILURES,
    Owner,
    new_code,
    normalize_code,
    show_code,
)
from symspot_relay.setup import COOKIE
from symspot_relay.store import JsonStore

SITE = "https://symspot.example.com"


@pytest.fixture
def config(tmp_path, qml_dir, spotify):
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
    )


@pytest.fixture
async def site(aiohttp_client, services):
    return await aiohttp_client(create_public_app(services))


async def csrf_of(site) -> str:
    import re

    page = await (await site.get("/setup")).text()
    return re.search(r'const CSRF = "([^"]+)"', page).group(1)


@pytest.fixture
async def owner_cookie(site, services):
    token = services.owner.claim_token()
    resp = await site.get(f"/claim/{token}", allow_redirects=False)
    assert resp.status == 302 and resp.headers["Location"] == "/setup"
    morsel = resp.cookies[COOKIE]
    assert morsel["httponly"] and morsel["secure"] and morsel["samesite"] == "Lax"
    return {"Cookie": f"{COOKIE}={morsel.value}"}


async def post_code(site, code, headers=None, ip="198.51.100.7"):
    csrf = await csrf_of(site)
    return await site.post(
        "/setup/code",
        json={"code": code},
        headers={"X-Symspot-CSRF": csrf, "X-Real-IP": ip, **(headers or {})},
    )


# --- codes -------------------------------------------------------------------
def test_codes_are_typeable():
    code = new_code()
    assert len(code) == 8 and set(code) <= set(CODE_ALPHABET)
    assert not set("01IO") & set(CODE_ALPHABET)  # nothing to mix up
    assert show_code("KQ7M4HXT") == "KQ7M-4HXT"
    assert normalize_code(" kq7m-4hxt ") == "KQ7M4HXT"


# --- claim link ----------------------------------------------------------------
async def test_claim_link_works_once(site, services):
    token = services.owner.claim_token()
    assert services.owner.claim_token() == token  # stable across restarts
    claim_file = services.config.config_dir / "claim.txt"
    assert claim_file.stat().st_mode & 0o077 == 0
    assert (await site.get("/claim/wrong", allow_redirects=False)).status == 404
    assert (await site.get(f"/claim/{token}", allow_redirects=False)).status == 302
    assert (await site.get(f"/claim/{token}", allow_redirects=False)).status == 404
    assert services.owner.claim_token() is None and not claim_file.exists()


async def test_reset_owner_signs_everyone_out(site, services, owner_cookie):
    token = services.owner.reset()
    status = await (await site.get("/setup/status", headers=owner_cookie)).json()
    assert status["owner"] is False and status["claimed"] is False
    assert (await site.get(f"/claim/{token}", allow_redirects=False)).status == 302


# --- what a stranger sees --------------------------------------------------------
async def test_stranger_sees_only_the_code_box(site, token):
    page = await site.get("/setup")
    assert page.status == 200 and "const PUBLIC = true" in await page.text()
    status = await (await site.get("/setup/status")).json()
    assert status == {"owner": False, "public": True, "claimed": False}
    csrf = await csrf_of(site)
    for path in ("/setup/client-id", "/setup/signout", "/setup/playback", "/setup/playback/forget"):
        resp = await site.post(path, json={}, headers={"X-Symspot-CSRF": csrf})
        assert resp.status == 401, path
    assert (await site.get("/setup/signin", allow_redirects=False)).status == 401
    assert (await site.get("/login", params={"code": "x", "state": "y"})).status == 401


async def test_public_site_has_no_phone_api_and_local_has_no_code_box(site, client, token):
    resp = await site.get("/v1/state", params={"wait": "0"}, headers={"X-Symspot-Token": token})
    assert resp.status == 404
    assert (await site.post("/setup/pair/x/approve")).status in (404, 405)
    assert (await client.post("/setup/code", json={"code": "x"})).status in (404, 405)


async def test_owner_sees_everything_but_the_pending_list(site, client, owner_cookie):
    await client.post("/v1/pair", json={"name": "N8"})
    status = await (await site.get("/setup/status", headers=owner_cookie)).json()
    assert status["owner"] is True and status["public"] is True
    assert status["redirect_uri"] == SITE + "/login"
    assert status["pending"] == []  # phones pair by typing their code


async def test_logout(site, services, owner_cookie):
    csrf = await csrf_of(site)
    await site.post("/setup/logout", headers={"X-Symspot-CSRF": csrf, **owner_cookie})
    status = await (await site.get("/setup/status", headers=owner_cookie)).json()
    assert status["owner"] is False


# --- pairing by code -------------------------------------------------------------
async def test_phone_pairs_by_typing_its_code(site, client, owner_cookie):
    req = await (await client.post("/v1/pair", json={"name": "N8"})).json()
    assert req["link"] == SITE and len(req["code"]) == 9 and req["code"][4] == "-"
    resp = await post_code(site, req["code"].lower().replace("-", " "), owner_cookie)
    assert await resp.json() == {"ok": True, "kind": "paired", "name": "N8"}
    status = await (await client.get(f"/v1/pair/{req['id']}")).json()
    assert status["state"] == "approved" and status["token"]


async def test_pairing_code_needs_the_owner(site, client, services):
    req = await (await client.post("/v1/pair", json={"name": "N8"})).json()
    resp = await post_code(site, req["code"])
    assert resp.status == 401
    status = await (await client.get(f"/v1/pair/{req['id']}")).json()
    assert status["state"] == "pending"


# --- signing a browser in from a paired phone ---------------------------------------
async def test_paired_phone_signs_a_browser_in(site, client, auth_headers):
    got = await (await client.post("/v1/browser-code", headers=auth_headers)).json()
    assert got["link"] == SITE
    resp = await post_code(site, got["code"])
    assert await resp.json() == {"ok": True, "kind": "signed_in"}
    cookie = {"Cookie": f"{COOKIE}={resp.cookies[COOKIE].value}"}
    status = await (await site.get("/setup/status", headers=cookie)).json()
    assert status["owner"] is True
    assert (await post_code(site, got["code"])).status == 400  # works once


async def test_browser_code_needs_a_paired_phone(client):
    assert (await client.post("/v1/browser-code")).status == 401


# --- guessing ------------------------------------------------------------------------
async def test_wrong_codes_are_rate_limited_per_address(site, client, auth_headers):
    for _ in range(MAX_FAILURES):
        assert (await post_code(site, "AAAA-AAAA")).status == 400
    got = await (await client.post("/v1/browser-code", headers=auth_headers)).json()
    assert (await post_code(site, got["code"])).status == 429  # even a right one
    assert (await post_code(site, got["code"], ip="203.0.113.9")).status == 200


async def test_x_real_ip_is_ignored_from_non_loopback():
    from symspot_relay.setup import client_address

    class Req:
        def __init__(self, remote):
            self.remote = remote
            self.headers = {"X-Real-IP": "1.2.3.4"}

    assert client_address(Req("127.0.0.1")) == "1.2.3.4"
    assert client_address(Req("198.51.100.1")) == "198.51.100.1"


def test_sessions_expire(tmp_path, monkeypatch):
    owner = Owner(JsonStore(tmp_path / "owner.json"), tmp_path / "claim.txt")
    token = owner.new_session()
    assert owner.check_session(token)
    assert not owner.check_session(token + "x") and not owner.check_session(None)
    import symspot_relay.owner as mod

    real = mod.time.time
    monkeypatch.setattr(mod.time, "time", lambda: real() + 181 * 86400)
    assert not owner.check_session(token)


# --- player sign-in, pasted back -------------------------------------------------------
async def test_playback_callback_only_forwards_librespots_address(
    site, services, owner_cookie, aiohttp_server
):
    seen = []

    async def librespot_login(request):
        seen.append(dict(request.query))
        return web.Response(text="ok")

    app = web.Application()
    app.router.add_get("/login", librespot_login)
    fake = await aiohttp_server(app)
    services.config = dataclasses.replace(services.config, librespot_oauth_port=fake.port)
    csrf = await csrf_of(site)
    headers = {"X-Symspot-CSRF": csrf, **owner_cookie}

    for bad in (
        "https://evil.example/login?code=x",
        f"http://127.0.0.1:{fake.port}/other?code=x",
        f"http://127.0.0.1:{fake.port + 1}/login?code=x",
        f"http://127.0.0.1:{fake.port}/login?state=x",
        "not a url",
    ):
        resp = await site.post("/setup/playback/callback", json={"url": bad}, headers=headers)
        assert resp.status == 400, bad
    assert seen == []

    good = f"http://127.0.0.1:{fake.port}/login?code=abc&state=s1"
    resp = await site.post("/setup/playback/callback", json={"url": good}, headers=headers)
    assert (await resp.json())["ok"] is True
    assert seen == [{"code": "abc", "state": "s1"}]
