"""Easier setup on a public relay: the relay owner's shared Spotify app,
and code links with QR codes."""

import io
from urllib.parse import parse_qs, urlparse

import pytest
from PIL import Image

from symspot_relay.app import create_public_app
from symspot_relay.config import Config

from .conftest import CLIENT_ID
from .test_public import SITE, cookie_of, new_account, post_code, site_post, site_status

SHARED = "fedcba9876543210fedcba9876543210"


# --- the relay owner's shared Spotify app -------------------------------------------------
@pytest.fixture
def config(tmp_path, qml_dir, spotify):
    base = spotify.base.rstrip("/")
    return Config(
        qml_dir=qml_dir, cache_dir=tmp_path / "cache", config_dir=tmp_path / "config", tls_port=0,
        librespot=None, accounts_base=base, api_base=base + "/v1", public_url=SITE,
        shared_client_id=SHARED,
    )


@pytest.fixture
async def site(aiohttp_client, services):
    return await aiohttp_client(create_public_app(services))


async def test_new_account_needs_no_app_of_its_own(client, site):
    cookie, _ = await new_account(client, site)
    s = await site_status(site, cookie)
    assert s["shared_app"] is True and s["has_app"] is True and s["client_id"] == ""
    resp = await site.get("/setup/signin", headers=cookie, allow_redirects=False)
    query = parse_qs(urlparse(resp.headers["Location"]).query)
    assert query["client_id"] == [SHARED]
    assert query["redirect_uri"] == [SITE + "/login"]
    assert "playlist-modify-private" in query["scope"][0].split()


async def test_own_app_and_back_to_the_shared_one(client, site, services):
    cookie, _ = await new_account(client, site)
    await site_post(site, "/setup/client-id", cookie, {"client_id": CLIENT_ID})
    s = await site_status(site, cookie)
    assert s["shared_app"] is False and s["client_id"] == CLIENT_ID
    account = next(a for a in services.live.values() if a.auth.own_client_id == CLIENT_ID)
    account.auth.tokens.save({"refresh_token": "r"})
    assert (await (await site_post(site, "/setup/client-id/shared", cookie)).json())["ok"]
    s = await site_status(site, cookie)
    assert s["shared_app"] is True and s["client_id"] == "" and s["signed_in"] is False  # other app: sign in again


async def test_shared_accounts_that_never_signed_in_are_swept(client, site, services):
    await new_account(client, site, "abandoned", ip="198.51.100.2")
    _, token = await new_account(client, site, "kept", ip="198.51.100.1")
    kept = services.account(services.pairing.check(token))
    kept.auth.tokens.save({"refresh_token": "r"})
    await services.remove_unused(-1)
    assert [a["name"] for a in services.accounts.all().values()] == ["kept"]


# --- code links and QR codes ----------------------------------------------------------
async def test_pairing_gives_a_code_link_and_qr(client, site):
    req = await (await client.post("/v1/pair", json={"name": "N8"})).json()
    raw = req["code"].replace("-", "")
    assert req["code_link"] == f"{SITE}/c/{raw}"
    resp = await site.get(f"/c/{req['code']}", allow_redirects=False)
    assert resp.headers["Location"] == f"/setup?code={raw}"
    qr = await client.get(f"/v1/pair/{req['id']}/qr?s=150")
    assert qr.status == 200 and qr.content_type == "image/png"
    img = Image.open(io.BytesIO(await qr.read()))
    assert 100 <= img.width <= 200 and img.width == img.height
    # The link only fills the code in; pairing still takes the button.
    assert (await client.get(f"/v1/pair/{req['id']}")).status == 200
    assert (await (await client.get(f"/v1/pair/{req['id']}")).json())["state"] == "pending"
    resp = await post_code(site, req["code"])
    assert (await resp.json())["kind"] == "created" and cookie_of(resp)


async def test_qr_only_for_waiting_requests(client):
    assert (await client.get("/v1/pair/nope/qr")).status == 404
