import asyncio

"""Code links and QR codes: the phone's pairing screen opens the setup site
with its code filled in."""

import io
import re
import shutil
import subprocess
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest
from PIL import Image

from symspot_relay.app import create_public_app
from symspot_relay.config import Config

from .conftest import CLIENT_ID
from .test_public import SITE, cookie_of, new_account, post_code, site_post


@pytest.fixture
def config(tmp_path, qml_dir, spotify):
    base = spotify.base.rstrip("/")
    return Config(
        qml_dir=qml_dir, cache_dir=tmp_path / "cache", config_dir=tmp_path / "config", tls_port=0,
        librespot=None, accounts_base=base, api_base=base + "/v1", public_url=SITE,
    )


@pytest.fixture
async def site(aiohttp_client, services):
    return await aiohttp_client(create_public_app(services))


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


async def test_link_fills_in_only_the_new_account_box(site):
    """A link someone sends you must not be one click from pairing their
    phone to your account: it only fills "Get started", with a warning."""
    page = await (await site.get("/setup")).text()
    script = re.search(r"if \(linkCode\) \{(.*?)\n\}", page, re.DOTALL).group(1)
    assert 'getElementById("lockcode").value' in script
    assert "paircode" not in script
    assert 'getElementById("linkwarn").hidden = false' in script


# --- each person's own Spotify app, as in Spotifast -------------------------------------
async def test_sign_in_uses_the_accounts_own_app_and_asks_to_edit_playlists(client, site):
    cookie, _ = await new_account(client, site)
    resp = await site.get("/setup/signin", headers=cookie, allow_redirects=False)
    assert resp.headers["Location"] == "/setup"  # no app yet: nothing to sign in with
    await site_post(site, "/setup/client-id", cookie, {"client_id": CLIENT_ID})
    resp = await site.get("/setup/signin", headers=cookie, allow_redirects=False)
    query = parse_qs(urlparse(resp.headers["Location"]).query)
    assert query["client_id"] == [CLIENT_ID]
    assert query["redirect_uri"] == [SITE + "/login"]
    assert {"playlist-modify-private", "playlist-modify-public", "streaming"} <= set(query["scope"][0].split())


# --- the playback step, only when it's needed -----------------------------------------

async def test_playback_approval_is_hidden_before_the_first_poll(site):
    page = await (await site.get("/setup")).text()
    assert '<section id="s3" hidden>' in page


async def test_playback_setup_page_follows_polled_status(site):
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node.js is required to run the setup page script")
    page = await (await site.get("/setup")).text()
    result = await asyncio.to_thread(
        subprocess.run,
        [node, str(Path(__file__).with_name("setup_playback.test.cjs"))],
        input=page, capture_output=True, text=True, timeout=15, check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
