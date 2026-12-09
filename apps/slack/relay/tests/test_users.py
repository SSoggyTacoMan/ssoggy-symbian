"""One relay, many people (RELAY_KEY empty): nobody types a key, nobody sees anybody else."""

import asyncio
import os
import time

import pytest

from slackrelay import users as users_mod
from slackrelay.api import make_app
from slackrelay.config import Config
from slackrelay.demo import DemoBackend
from slackrelay.users import SESSION_FILE, SealedSession, Users, user_id

from .fake_slack import FAKE_D, FAKE_TOKEN


def config(fake, tmp_path, **kw) -> Config:
    return Config(api_base=fake.base, ws_url=fake.ws, users_dir=tmp_path / "users", **kw)


def demo_users(cfg) -> Users:
    return Users(cfg, lambda creds, c, store: DemoBackend(autoplay=False, seed=2))


@pytest.fixture
def relay_for(aiohttp_client, fake, tmp_path):
    async def build(**kw):
        users = demo_users(config(fake, tmp_path, **kw))
        return await aiohttp_client(make_app(users=users)), users

    return build


def workspace(fake, domain="acme", team="T0TEAM", **more):
    fake.responses["auth.test"] = {"url": f"https://{domain}.slack.com/", "team_id": team, "team": domain,
                                   "user_id": "U0ME", **more}
    fake.responses["auth.findTeam"] = {"team_id": team, "team_name": domain}


async def new_phone(client) -> tuple[str, dict]:
    d = await (await client.post("/session")).json()
    return d["key"], {"X-Relay-Key": d["key"]}


async def sign_in(client, headers):
    """Token paste on the one-time page, as a computer would."""
    d = await (await client.post("/login/handoff", json={}, headers=headers)).json()
    code = d["login"]["handoff"]
    return code, await client.post("/auth/" + code, data={"kind": "token", "token": FAKE_TOKEN, "d": FAKE_D})


async def signed_in(client, headers) -> bool:
    return (await (await client.get("/login", headers=headers)).json())["signed_in"]


async def test_a_new_phone_gets_a_secret_without_typing_one(relay_for, fake):
    workspace(fake)
    client, _ = await relay_for()
    health = await (await client.get("/health")).json()
    assert health["mode"] == "users" and not health["authed"] and "me" not in health
    assert (await client.get("/bootstrap")).status == 401
    assert (await client.get("/bootstrap", headers={"X-Relay-Key": "x" * 43})).status == 401

    _, headers = await new_phone(client)
    health = await (await client.get("/health", headers=headers)).json()
    assert health["authed"] and not health["signed_in"] and health["media_key"]
    code, r = await sign_in(client, headers)
    assert r.status == 200 and len(code) == 8 and await signed_in(client, headers)
    boot = await (await client.get("/bootstrap", headers=headers)).json()
    assert boot["signed_in"] and boot["guilds"] and boot["media_key"] == health["media_key"]


async def test_sso_link_on_the_computer_page(relay_for, fake):
    workspace(fake)
    client, _ = await relay_for()
    _, headers = await new_phone(client)
    await client.post("/login/team", json={"domain": "acme"}, headers=headers)
    fake.responses["auth.sso"] = {"url": "https://idp.example/saml?SAMLRequest=one"}
    code = (await (await client.post("/login/sso", json={}, headers=headers)).json())["login"]["handoff"]
    assert (await client.get("/auth/" + code)).status == 200          # a computer has no phone secret
    r = await client.get(f"/auth/{code}/sso", allow_redirects=False)
    assert r.status == 302 and r.headers["Location"].endswith("one")
    assert (await client.get("/auth/WRONGONE/sso", allow_redirects=False)).status == 404


async def test_unsigned_phones_leave_nothing_on_disk(relay_for, tmp_path):
    client, users = await relay_for()
    await new_phone(client)
    await users.close()
    assert list((tmp_path / "users").iterdir()) == []


async def test_phones_do_not_share_an_account(relay_for, fake):
    workspace(fake)
    client, _ = await relay_for()
    _, one = await new_phone(client)
    _, two = await new_phone(client)
    await sign_in(client, one)
    assert await signed_in(client, one) and not await signed_in(client, two)
    await sign_in(client, two)
    await client.post("/logout", json={"confirm": "yes"}, headers=one)
    assert not await signed_in(client, one) and await signed_in(client, two)


async def test_disk_has_no_readable_token_and_survives_a_restart(relay_for, fake, tmp_path, aiohttp_client):
    workspace(fake)
    client, users = await relay_for()
    secret, headers = await new_phone(client)
    await sign_in(client, headers)
    path = tmp_path / "users" / user_id(secret) / SESSION_FILE
    raw = path.read_bytes()
    assert b"xox" not in raw and secret.encode() not in raw and secret not in str(path)
    assert oct(path.stat().st_mode & 0o777) == "0o600"
    assert SealedSession(path, secret).read()["token"] == FAKE_TOKEN
    assert SealedSession(path, "y" * 43).read() == {}

    await users.close()
    again = demo_users(config(fake, tmp_path))
    client = await aiohttp_client(make_app(users=again))
    assert await signed_in(client, headers)


async def test_sign_out_deletes_the_folder_but_keeps_the_phone(relay_for, fake, tmp_path):
    workspace(fake)
    client, _ = await relay_for()
    secret, headers = await new_phone(client)
    await sign_in(client, headers)
    assert (await client.get("/avatar?name=a&s=40", headers=headers)).status == 200
    folder = tmp_path / "users" / user_id(secret)
    await client.post("/logout", json={"confirm": "yes"}, headers=headers)
    assert not folder.exists()
    assert not await signed_in(client, headers)        # same secret, ready to sign in again


async def test_picture_key_opens_pictures_only(relay_for, fake):
    workspace(fake)
    client, _ = await relay_for()
    secret, headers = await new_phone(client)
    await sign_in(client, headers)
    media = (await (await client.get("/health", headers=headers)).json())["media_key"]
    assert (await client.get("/avatar?name=a&s=40&key=" + media)).status == 200
    assert (await client.get("/avatar?name=a&s=40&key=" + secret)).status == 401   # never the secret in a URL
    assert (await client.get("/bootstrap?key=" + media)).status == 401
    assert (await client.post("/logout?key=" + media, json={"confirm": "yes"})).status == 401


@pytest.mark.parametrize("allowed", [["acme"], ["t0team"], ["e0grid"]])
async def test_allowed_workspace_signs_in(relay_for, fake, allowed):
    workspace(fake, enterprise_id="E0GRID")
    client, _ = await relay_for(workspaces=allowed)
    _, headers = await new_phone(client)
    assert (await sign_in(client, headers))[1].status == 200


async def test_other_workspaces_are_refused(relay_for, fake, tmp_path):
    workspace(fake, domain="evil", team="T0EVIL")
    client, _ = await relay_for(workspaces=["hackclub"])
    secret, headers = await new_phone(client)
    # Refused as soon as the workspace is typed, so no sign-in email goes out.
    r = await client.post("/login/team", json={"domain": "evil"}, headers=headers)
    assert r.status == 400 and (await r.json())["error"] == "workspace_not_allowed"
    # A pasted token skips that step: Slack's answer about the session is what counts.
    _, r = await sign_in(client, headers)
    assert r.status == 400 and "hackclub" in await r.text()
    assert not await signed_in(client, headers)
    assert not (tmp_path / "users" / user_id(secret) / SESSION_FILE).exists()


async def test_narrowing_the_workspaces_stops_saved_sessions(relay_for, fake, tmp_path, aiohttp_client):
    workspace(fake)
    client, users = await relay_for()
    _, headers = await new_phone(client)
    await sign_in(client, headers)
    await users.close()
    again = demo_users(config(fake, tmp_path, workspaces=["hackclub"]))
    client = await aiohttp_client(make_app(users=again))
    assert not await signed_in(client, headers)


async def test_computer_page_warns_about_links_from_others(relay_for, fake):
    workspace(fake)
    client, _ = await relay_for()
    _, headers = await new_phone(client)
    code = (await (await client.post("/login/handoff", json={}, headers=headers)).json())["login"]["handoff"]
    assert "own phone" in await (await client.get("/auth/" + code)).text()


async def test_full_relay_refuses_one_more(relay_for, fake):
    workspace(fake)
    client, _ = await relay_for(max_users=1)
    _, one = await new_phone(client)
    _, two = await new_phone(client)
    await sign_in(client, one)
    _, r = await sign_in(client, two)
    assert r.status == 400 and "full" in await r.text() and not await signed_in(client, two)


async def test_unused_secrets_are_capped(relay_for, monkeypatch):
    monkeypatch.setattr(users_mod, "PENDING_MAX", 3)
    client, users = await relay_for()
    phones = [await new_phone(client) for _ in range(5)]
    assert len(users._tenants) == 3
    assert (await client.get("/login", headers=phones[0][1])).status == 401
    assert (await client.get("/login", headers=phones[-1][1])).status == 200


async def test_idle_sessions_are_deleted(fake, tmp_path):
    cfg = config(fake, tmp_path)
    folder = cfg.users_dir / ("a" * 32)
    folder.mkdir(parents=True)
    (folder / SESSION_FILE).write_bytes(b"x")
    old = time.time() - users_mod.IDLE_TTL - 60
    os.utime(folder / SESSION_FILE, (old, old))
    demo_users(cfg)
    await asyncio.sleep(0)
    assert not folder.exists()


async def test_public_url_for_the_computer_page(relay_for, fake):
    workspace(fake)
    client, _ = await relay_for(public_url="https://relay.example")
    _, headers = await new_phone(client)
    login = (await (await client.post("/login/handoff", json={}, headers=headers)).json())["login"]
    assert login["page_url"] == "https://relay.example/auth/" + login["handoff"]
