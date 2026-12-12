"""One relay, many people (RELAY_KEY empty): nobody types a key, nobody sees anybody else."""

import asyncio
import os
import re
import time

import pytest

from slackrelay import slack_auth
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


async def paste(client, headers):
    """Token paste on the one-time page, as a computer would."""
    d = await (await client.post("/login/handoff", json={}, headers=headers)).json()
    code = d["login"]["handoff"]
    return code, await client.post("/auth/" + code, data={"kind": "token", "token": FAKE_TOKEN, "d": FAKE_D})


def number_on(page: str) -> str:
    return re.search(r'class="num">(\d{6})<', page).group(1)


async def sign_in(client, headers):
    """The whole way: the computer, then its number typed on the phone."""
    code, r = await paste(client, headers)
    if r.status == 200:
        number = number_on(await r.text())
        assert (await client.post("/login/confirm", json={"code": number}, headers=headers)).status == 200
    return code, r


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


async def test_sso_on_the_computer_also_needs_the_number(relay_for, fake):
    workspace(fake)
    fake.responses["auth.sso"] = {"url": "https://idp.example/saml?SAMLRequest=one"}
    fake.responses["auth.loginMagicSSO"] = {"token": FAKE_TOKEN, "user": "U0ME", "team": "T0TEAM"}
    fake.cookies["auth.loginMagicSSO"] = "d=" + FAKE_D
    client, _ = await relay_for(workspaces=["acme"])
    _, headers = await new_phone(client)
    await client.post("/login/team", json={"domain": "acme"}, headers=headers)
    code = (await (await client.post("/login/sso", json={}, headers=headers)).json())["login"]["handoff"]
    r = await client.post("/auth/" + code, data={"kind": "sso", "redirect": "ul-slack://magic-login-sso/ssotok"})
    number = number_on(await r.text())
    login = await (await client.get("/login", headers=headers)).json()
    assert not login["signed_in"] and login["login"]["step"] == "confirm"
    assert (await client.post("/login/confirm", json={"code": number}, headers=headers)).status == 200
    assert await signed_in(client, headers)


async def test_unsigned_phones_leave_nothing_on_disk(relay_for, tmp_path):
    client, users = await relay_for()
    await new_phone(client)
    await users.close()
    assert list((tmp_path / "users").iterdir()) == []


async def test_nothing_is_signed_in_until_the_phone_types_the_number(relay_for, fake, tmp_path):
    workspace(fake)
    client, _ = await relay_for()
    secret, headers = await new_phone(client)
    code, r = await paste(client, headers)
    number = number_on(await r.text())
    assert not await signed_in(client, headers)
    assert not (tmp_path / "users" / user_id(secret) / SESSION_FILE).exists()
    # Whoever made the link only has the phone and the address: neither gives the number away.
    assert number not in await (await client.get("/login", headers=headers)).text()
    assert (await client.get("/auth/" + code)).status == 404
    r = await client.post("/login/confirm", json={"code": number[:3] + " " + number[3:]}, headers=headers)
    assert r.status == 200 and await signed_in(client, headers)


async def test_three_wrong_numbers_throw_the_session_away(relay_for, fake):
    workspace(fake)
    client, _ = await relay_for()
    _, headers = await new_phone(client)
    number = number_on(await (await paste(client, headers))[1].text())
    wrong = "%06d" % ((int(number) + 1) % 10 ** 6)
    for expected in ("wrong_code", "wrong_code", "confirm_failed"):
        r = await client.post("/login/confirm", json={"code": wrong}, headers=headers)
        assert r.status == 400 and (await r.json())["error"] == expected
    r = await client.post("/login/confirm", json={"code": number}, headers=headers)
    assert r.status == 400 and not await signed_in(client, headers)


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


async def phone_from(client, address) -> tuple[int, dict]:
    r = await client.post("/session", headers={"X-Real-IP": address})
    return r.status, {"X-Relay-Key": (await r.json()).get("key", "")}


async def test_one_address_cannot_push_others_out(relay_for, monkeypatch):
    monkeypatch.setattr(users_mod, "PENDING_PER_SOURCE", 2)
    client, users = await relay_for()
    _, mine = await phone_from(client, "198.51.100.1")
    for _ in range(10):
        await phone_from(client, "203.0.113.9")
    assert len(users._tenants) == 3
    assert (await client.get("/login", headers=mine)).status == 200


async def test_a_sign_in_in_progress_is_never_dropped(relay_for, fake, monkeypatch):
    monkeypatch.setattr(users_mod, "PENDING_MAX", 2)
    workspace(fake)
    client, _ = await relay_for()
    _, one = await phone_from(client, "198.51.100.1")
    await client.post("/login/team", json={"domain": "acme"}, headers=one)
    _, two = await phone_from(client, "198.51.100.2")
    await phone_from(client, "198.51.100.3")              # takes the idle one's place
    assert (await client.get("/login", headers=one)).status == 200
    assert (await client.get("/login", headers=two)).status == 401


async def test_full_of_sign_ins_refuses_a_new_phone(relay_for, fake, monkeypatch):
    monkeypatch.setattr(users_mod, "PENDING_MAX", 1)
    workspace(fake)
    client, _ = await relay_for()
    _, one = await phone_from(client, "198.51.100.1")
    await client.post("/login/team", json={"domain": "acme"}, headers=one)
    status, _ = await phone_from(client, "198.51.100.2")
    assert status == 503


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


async def test_the_code_can_be_typed_instead_of_the_link(relay_for, fake):
    workspace(fake)
    client, _ = await relay_for()
    _, headers = await new_phone(client)
    code = (await (await client.post("/login/handoff", json={}, headers=headers)).json())["login"]["handoff"]
    for path in ("/", "/auth"):                                       # a computer has no phone secret
        r = await client.get(path)
        assert r.status == 200 and 'name="code"' in await r.text()
    typed = code[:4].lower() + " -" + code[4:]
    r = await client.get("/auth", params={"code": typed}, allow_redirects=False)
    assert r.status == 302 and r.headers["Location"] == "auth/" + code
    r = await client.get("/auth", params={"code": "WRONGONE"}, allow_redirects=False)
    assert r.status == 404 and 'name="code"' in await r.text()
    r = await client.get("/auth/WRONGONE")                            # a stale link offers the box too
    assert r.status == 404 and 'action="../auth"' in await r.text()


async def test_signing_out_cancels_a_sign_in_that_is_still_running(relay_for, fake):
    workspace(fake)
    client, users = await relay_for()
    secret, headers = await new_phone(client)
    code, r = await paste(client, headers)
    account = users._tenants[user_id(secret)].relay.account
    vet = account.vet

    async def sign_out_meanwhile(creds):
        creds = await vet(creds)
        await account.sign_out(revoke=False)
        return creds

    account.vet = sign_out_meanwhile
    r = await client.post("/login/confirm", json={"code": number_on(await r.text())}, headers=headers)
    assert r.status == 400 and not await signed_in(client, headers)
    assert not account.session.path.exists()


async def test_an_unconfirmed_session_is_forgotten_at_its_deadline(relay_for, fake, monkeypatch):
    monkeypatch.setattr(slack_auth, "CONFIRM_TTL", 0.05)
    workspace(fake)
    client, users = await relay_for()
    secret, headers = await new_phone(client)
    await paste(client, headers)
    state = users._tenants[user_id(secret)].relay.account.login.state
    assert state.held is not None
    await asyncio.sleep(0.2)
    assert state.held is None and state.step != "confirm"


async def test_a_phone_that_keeps_asking_keeps_its_session_fresh(relay_for, fake):
    workspace(fake)
    client, users = await relay_for()
    secret, headers = await new_phone(client)
    await sign_in(client, headers)
    path = users._tenants[user_id(secret)].session.path
    old = time.time() - users_mod.TOUCH_EVERY - 60
    os.utime(path, (old, old))
    await signed_in(client, headers)                  # seen a moment ago, file an hour old
    assert path.stat().st_mtime > old + 60


async def test_a_loaded_session_nobody_uses_is_deleted(relay_for, fake):
    workspace(fake)
    client, users = await relay_for()
    secret, headers = await new_phone(client)
    await sign_in(client, headers)
    users._tenants[user_id(secret)].seen = time.time() - users_mod.IDLE_TTL - 60
    users.expire_idle()
    assert not (users.root / user_id(secret)).exists() and user_id(secret) not in users._tenants


async def test_one_address_cannot_drop_its_own_sign_in(relay_for, fake, monkeypatch):
    monkeypatch.setattr(users_mod, "PENDING_PER_SOURCE", 1)
    workspace(fake)
    client, _ = await relay_for()
    _, one = await phone_from(client, "198.51.100.1")
    await client.post("/login/team", json={"domain": "acme"}, headers=one)
    status, _ = await phone_from(client, "198.51.100.1")
    assert status == 503 and (await client.get("/login", headers=one)).status == 200


async def test_sign_in_emails_are_limited(relay_for, fake):
    workspace(fake)
    client, _ = await relay_for()
    _, headers = await new_phone(client)
    await client.post("/login/team", json={"domain": "acme"}, headers=headers)
    codes = [(await client.post("/login/email", json={"email": "me@acme.org"}, headers=headers)).status
             for _ in range(4)]
    assert codes == [200, 200, 200, 429]


async def test_an_enterprise_on_the_list_lets_its_workspaces_try(relay_for, fake):
    workspace(fake, enterprise_id="E0GRID")
    fake.responses["auth.findTeam"] = {"team_id": "T0TEAM", "team_name": "acme"}
    client, _ = await relay_for(workspaces=["e0grid"])
    _, headers = await new_phone(client)
    assert (await client.post("/login/team", json={"domain": "acme"}, headers=headers)).status == 200


@pytest.mark.parametrize("change", ["different_secret", "different_directory", "damaged_file"])
def test_sealed_session_refuses_mismatched_or_damaged_data(tmp_path, change):
    secret = "a" * 43
    path = tmp_path / user_id(secret) / SESSION_FILE
    session = SealedSession(path, secret)
    creds = {"token": FAKE_TOKEN, "d": FAKE_D, "team_id": "T0TEAM", "user_id": "U0ME",
             "domain": "acme", "enterprise_id": "E0GRID"}
    session.write({**creds, "extra": "discard"})
    assert session.read() == creds

    if change == "different_secret":
        secret = "b" * 43
    elif change == "different_directory":
        other = tmp_path / "other"
        other.mkdir()
        path = path.rename(other / SESSION_FILE)
    else:
        path.write_bytes(path.read_bytes()[:-1])

    assert SealedSession(path, secret).read() == {}


@pytest.mark.parametrize("allowed", [True, False])
async def test_phone_email_sign_in_checks_authenticated_workspace(relay_for, fake, allowed):
    workspace(fake)
    if not allowed:
        fake.responses["auth.test"] = {"url": "https://other.slack.com/", "team_id": "T0OTHER"}
    fake.responses["auth.loginMagic"] = {"token": FAKE_TOKEN, "user": "U0ME", "team": "T0TEAM"}
    fake.cookies["auth.loginMagic"] = "d=" + FAKE_D
    client, users = await relay_for(workspaces=["acme"])
    secret, headers = await new_phone(client)
    assert (await client.post("/login/team", json={"domain": "acme"}, headers=headers)).status == 200
    assert (await client.post("/login/email", json={"email": "me@acme.example"}, headers=headers)).status == 200

    r = await client.post("/login/code", json={"link": "test-magic-token"}, headers=headers)

    session = users.root / user_id(secret) / SESSION_FILE
    if allowed:
        assert r.status == 200
        status = await r.json()
        assert status["signed_in"] and status["login"]["step"] == "done"
        assert session.is_file()
    else:
        assert r.status == 400 and (await r.json())["error"] == "workspace_not_allowed"
        assert not await signed_in(client, headers)
        assert not session.exists()


async def test_confirmation_rechecks_capacity_before_saving(relay_for, fake):
    workspace(fake)
    client, users = await relay_for(max_users=1)
    first_secret, first = await new_phone(client)
    second_secret, second = await new_phone(client)
    _, first_page = await paste(client, first)
    _, second_page = await paste(client, second)
    assert first_page.status == second_page.status == 200
    first_code = number_on(await first_page.text())
    second_code = number_on(await second_page.text())

    r = await client.post("/login/confirm", json={"code": first_code}, headers=first)
    assert r.status == 200
    r = await client.post("/login/confirm", json={"code": second_code}, headers=second)

    assert r.status == 400 and (await r.json())["error"] == "relay_full"
    assert await signed_in(client, first) and not await signed_in(client, second)
    assert (users.root / user_id(first_secret) / SESSION_FILE).is_file()
    assert not (users.root / user_id(second_secret) / SESSION_FILE).exists()


async def test_confirmation_rechecks_slack_workspace_before_saving(relay_for, fake):
    workspace(fake, enterprise_id="E0GRID")
    client, users = await relay_for(workspaces=["e0grid"])
    secret, headers = await new_phone(client)
    _, page = await paste(client, headers)
    assert page.status == 200
    code = number_on(await page.text())
    workspace(fake, enterprise_id="E0OTHER")

    r = await client.post("/login/confirm", json={"code": code}, headers=headers)

    assert r.status == 400 and (await r.json())["error"] == "workspace_not_allowed"
    assert not await signed_in(client, headers)
    assert not (users.root / user_id(secret) / SESSION_FILE).exists()


async def test_resetting_a_sign_in_drops_the_credentials_it_held(relay_for, fake):
    workspace(fake)
    client, users = await relay_for()
    secret, headers = await new_phone(client)
    await paste(client, headers)
    login = users._tenants[user_id(secret)].relay.account.login
    old = login.state
    assert old.held is not None
    login.reset()
    assert old.held is None        # the expiry timer keeps `old` alive: nothing sensitive may stay on it
