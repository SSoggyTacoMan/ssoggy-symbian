"""One relay, several people: invites, per-phone sessions, sealed tokens, and nothing shared."""

import asyncio
import json
import os
import shutil
import stat
import time
from pathlib import Path

import pytest

from symrelay import users as usersmod
from symrelay.api import make_app
from symrelay.config import Config
from symrelay.core import BackendError, Relay
from symrelay.demo import DemoBackend
from symrelay.media import MediaCache
from symrelay.store import Store
from symrelay.users import Users, make_invite

# Token-shaped but obviously fake (and not in the form secret scanners look for).
TOKEN = ".".join(["x" * 24, "y" * 6, "z" * 38])
OTHER = ".".join(["p" * 24, "q" * 6, "r" * 38])
GENERAL = "930000000000000001"


@pytest.fixture
def cfg(tmp_path):
    return Config(users=2, users_dir=tmp_path / "users", send_burst=20)


class Rig:
    def __init__(self, cfg, aiohttp_client):
        self.cfg, self.make_client = cfg, aiohttp_client
        self.revoked = []

    async def boot(self):
        self.users = Users(self.cfg, lambda _token: DemoBackend(autoplay=False, seed=2))

        async def check(_token):
            return True

        async def revoke(token):
            self.revoked.append(token)
            return True

        async def identify(token):
            return token[:5]

        self.users.check_token, self.users.revoke, self.users.identify = check, revoke, identify
        self.client = await self.make_client(make_app(None, None, self.users))
        return self

    async def session(self, invite=None, ip="10.0.0.1"):
        r = await self.client.post("/login/session", json={"invite": invite or make_invite(self.cfg)},
                                   headers={"X-Real-IP": ip})
        return r.status, await r.json()

    async def phone(self, token=TOKEN):
        """A new phone, invited and signed in: its headers and media key."""
        status, body = await self.session()
        assert status == 200, body
        h = {"X-Relay-Key": body["session"]}
        r = await self.client.post("/login/token", json={"token": token}, headers=h)
        assert r.status == 200, await r.json()
        return h, body["media_key"]

    async def get(self, path, h):
        r = await self.client.get(path, headers=h)
        return r.status, await r.json()


@pytest.fixture
async def rig(cfg, aiohttp_client):
    r = await Rig(cfg, aiohttp_client).boot()
    yield r
    await r.users.close()


def everything_on_disk(root) -> bytes:
    return b"".join(p.read_bytes() for p in root.rglob("*") if p.is_file())


async def test_health_is_open_and_everything_else_needs_a_session(rig):
    status, body = await rig.get("/health", {})
    assert status == 200 and body["multi"] and body["auth_required"] and not body["authed"] and "me" not in body
    for path in ("/bootstrap", "/login", "/events", "/media?u=x", "/avatar?name=a"):
        assert (await rig.client.get(path)).status == 401, path
    assert (await rig.client.get("/bootstrap", headers={"X-Relay-Key": "a" * 43})).status == 401
    assert (await rig.client.post("/logout", json={"confirm": "yes"})).status == 401


async def test_invite_then_sign_in_keeps_no_readable_secret_on_disk(rig, cfg):
    h, key = await rig.phone()
    status, body = await rig.get("/bootstrap", h)
    assert status == 200 and body["signed_in"] and body["media_key"] == key
    assert TOKEN not in json.dumps(body)
    disk = everything_on_disk(cfg.users_dir)
    assert TOKEN.encode() not in disk and h["X-Relay-Key"].encode() not in disk and key.encode() not in disk
    assert stat.S_IMODE(cfg.users_dir.stat().st_mode) == 0o700
    for path in cfg.users_dir.rglob("*"):
        assert not stat.S_IMODE(path.stat().st_mode) & 0o077, path


async def test_a_code_signs_in_one_phone_once(rig, cfg):
    code = make_invite(cfg)
    _, first = await rig.session(code)
    _, second = await rig.session(code.lower().replace("-", " "))   # typed by hand
    old, new = {"X-Relay-Key": first["session"]}, {"X-Relay-Key": second["session"]}
    assert (await rig.get("/login", old))[0] == 401          # replaced by the newer attempt
    assert (await rig.client.post("/login/token", json={"token": TOKEN}, headers=new)).status == 200
    status, body = await rig.session(code)
    assert (status, body["error"]) == (400, "bad_invite")


async def test_old_and_made_up_codes_are_refused_and_guessing_is_slowed(rig, cfg):
    code = make_invite(cfg)
    stale = next((cfg.users_dir / "invites").iterdir())
    os.utime(stale, (time.time() - 90000,) * 2)
    assert (await rig.session(code))[1]["error"] == "bad_invite"
    for _ in range(usersmod.GUESSES):
        await rig.session("AAAA-AAAA", ip="10.9.9.9")
    status, body = await rig.session(make_invite(cfg), ip="10.9.9.9")
    assert (status, body["error"]) == (429, "too_many")
    assert (await rig.session(make_invite(cfg), ip="10.0.0.2"))[0] == 200


async def test_the_relay_fills_up(rig):
    await rig.phone()
    await rig.phone(OTHER)
    status, body = await rig.session()
    assert (status, body["error"]) == (503, "relay_full")


async def test_two_people_share_nothing(rig):
    a, a_media = await rig.phone()
    b, b_media = await rig.phone(OTHER)
    assert a_media != b_media
    boot_b = (await rig.get("/bootstrap", b))[1]
    r = await rig.client.post("/messages", json={"channel": GENERAL, "content": "only mine"}, headers=a)
    assert r.status == 200
    _, page = await rig.get(f"/messages?channel={GENERAL}", b)
    assert "only mine" not in json.dumps(page)
    _, events = await rig.get(f"/events?since={boot_b['seq']}&epoch={boot_b['epoch']}&timeout=0&channel={GENERAL}", b)
    assert "only mine" not in json.dumps(events)
    tenants = list(rig.users._tenants.values())
    assert len({t.relay.store for t in tenants}) == 2 and len({t.media.root for t in tenants}) == 2


async def test_the_media_key_only_fetches_pictures(rig):
    h, key = await rig.phone()
    assert (await rig.client.get(f"/avatar?name=x&m={key}")).status == 200
    assert (await rig.client.get(f"/bootstrap?m={key}")).status == 401
    assert (await rig.client.post(f"/voice?m={key}", data=b"x")).status == 401
    assert (await rig.client.get("/avatar?name=x&m=nope")).status == 401
    # the session secret never works from the address
    assert (await rig.client.get("/avatar?name=x&key=" + h["X-Relay-Key"])).status == 401


async def test_after_a_restart_the_phones_secret_unlocks_the_account(rig, cfg, aiohttp_client):
    h, _ = await rig.phone()
    await rig.users.close()
    again = await Rig(cfg, aiohttp_client).boot()
    assert not again.users._tenants                          # nothing to decrypt it with yet
    status, body = await again.get("/bootstrap", h)
    assert status == 200 and body["signed_in"]
    assert (await again.get("/bootstrap", {"X-Relay-Key": "b" * 43}))[0] == 401
    await again.users.close()


async def test_sign_out_ends_the_account_on_every_phone(rig, cfg):
    first, _ = await rig.phone()
    second, _ = await rig.phone()                            # the same Discord account
    r = await rig.client.post("/logout", json={"confirm": "yes"}, headers=first)
    assert await r.json() == {"signed_in": False, "session_ended": True, "revoked": True}
    assert rig.revoked == [TOKEN, TOKEN]
    for h in (first, second):
        assert (await rig.get("/bootstrap", h))[0] == 401
    assert not list((cfg.users_dir / "accounts").iterdir())


async def test_sign_out_leaves_other_people_alone(rig):
    mine, _ = await rig.phone()
    theirs, _ = await rig.phone(OTHER)
    await rig.client.post("/logout", json={"confirm": "yes"}, headers=mine)
    assert (await rig.get("/bootstrap", theirs))[1]["signed_in"]


async def test_a_dead_token_is_dropped_and_the_phone_may_sign_in_again(rig, cfg):
    h, _ = await rig.phone()
    tenant = next(iter(rig.users._tenants.values()))
    tenant.relay.account.bridge_failed("Discord rejected the token", tenant.relay.backend)
    for _ in range(50):
        if not tenant.relay.account.signed_in:
            break
        await asyncio.sleep(0.01)
    assert not list(cfg.users_dir.rglob("session.bin"))
    assert not (await rig.get("/bootstrap", h))[1]["signed_in"]
    assert (await rig.client.post("/login/token", json={"token": TOKEN}, headers=h)).status == 200


async def test_accounts_nobody_uses_are_forgotten(rig, cfg):
    h, _ = await rig.phone()
    record = next(cfg.users_dir.glob("accounts/*/user.json"))
    old = time.time() - cfg.idle_days * 86400 - 60
    os.utime(record, (old, old))
    await rig.users.sweep()
    assert (await rig.get("/bootstrap", h))[0] == 200        # the loaded phone was here just now
    next(iter(rig.users._tenants.values())).seen = old
    os.utime(record, (old, old))
    await rig.users.sweep()
    assert not record.parent.exists()
    assert (await rig.get("/bootstrap", h))[0] == 401


async def test_abandoned_sign_ins_leave_nothing(rig, cfg):
    await rig.session()
    next(iter(rig.users._tenants.values())).seen -= usersmod.PENDING_TTL + 1
    await rig.users.sweep()
    assert not rig.users._tenants and not list((cfg.users_dir / "accounts").iterdir())


async def test_the_audit_log_names_users_and_events_only(rig, cfg):
    code = make_invite(cfg)
    _, body = await rig.session(code)
    h = {"X-Relay-Key": body["session"]}
    await rig.client.post("/login/token", json={"token": TOKEN}, headers=h)
    await rig.client.post("/logout", json={"confirm": "yes"}, headers=h)
    text = (cfg.users_dir / "audit.log").read_text()
    assert [line.split(" ", 2)[2] for line in text.splitlines()] == ["invite used", "sign-in", "sign-out"]
    assert TOKEN not in text and code not in text and body["session"] not in text


async def test_a_single_user_relay_has_no_invites(aiohttp_client, tmp_path):
    single = Config(relay_key="k" * 20, media_cache=tmp_path / "m")
    relay = Relay(single, Store(":memory:"), DemoBackend(autoplay=False))
    client = await aiohttp_client(make_app(relay, MediaCache(single.media_cache)))
    r = await client.post("/login/session", json={"invite": "AAAA-AAAA"}, headers={"X-Relay-Key": "k" * 20})
    assert r.status == 404 and "multi" not in await (await client.get("/health")).json()


async def test_a_slow_discord_at_sign_out_does_not_stall_other_people(rig):
    mine, _ = await rig.phone()
    theirs, _ = await rig.phone(OTHER)
    asked, answer = asyncio.Event(), asyncio.Event()

    async def slow(_token):
        asked.set()
        await answer.wait()
        return True

    rig.users.revoke = slow
    leaving = asyncio.ensure_future(rig.client.post("/logout", json={"confirm": "yes"}, headers=mine))
    await asked.wait()
    status, _ = await asyncio.wait_for(rig.get("/bootstrap", theirs), 2)
    assert status == 200
    assert (await rig.get("/bootstrap", mine))[0] == 401     # already gone here, whatever Discord says
    answer.set()
    assert (await (await leaving).json())["revoked"]


async def test_a_discord_that_never_answers_at_sign_out_is_given_up_on(rig, monkeypatch):
    h, _ = await rig.phone()

    async def never(_token):
        await asyncio.Event().wait()

    rig.users.revoke = never
    monkeypatch.setattr(usersmod, "REVOKE_WAIT", 0.05)
    r = await asyncio.wait_for(rig.client.post("/logout", json={"confirm": "yes"}, headers=h), 3)
    assert await r.json() == {"signed_in": False, "session_ended": True, "revoked": False}


async def test_a_token_nobody_can_identify_is_not_stored_and_keeps_the_invite(rig, cfg):
    _, body = await rig.session()
    h = {"X-Relay-Key": body["session"]}

    async def down(_token):
        raise BackendError(502, "discord_unreachable", "The relay can't reach Discord right now.")

    rig.users.identify, good = down, rig.users.identify
    r = await rig.client.post("/login/token", json={"token": TOKEN}, headers=h)
    assert r.status == 502 and not list(cfg.users_dir.rglob("session.bin"))
    assert list((cfg.users_dir / "invites").iterdir())
    rig.users.identify = good
    assert (await rig.client.post("/login/token", json={"token": TOKEN}, headers=h)).status == 200


def test_it_will_not_start_beside_an_old_token_or_with_a_folder_deploys_would_delete(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    def cfg(**more):
        return Config(users=2, **{"host": "127.0.0.1", "users_dir": Path("users"), **more})

    ok = cfg(token_file=Path("account.token"))
    assert usersmod.unfit(ok) == ""
    assert usersmod.unfit(cfg(users_dir=tmp_path.parent / "elsewhere")) == ""
    for inside in ("tenants", "."):
        assert "RELAY_USERS_DIR" in usersmod.unfit(cfg(users_dir=Path(inside)))
    assert "TLS" in usersmod.unfit(cfg(host="0.0.0.0"))
    assert usersmod.unfit(cfg(host="0.0.0.0", plain_http=True)) == ""
    assert "sign-out" in usersmod.unfit(cfg(discord_token=TOKEN))
    Path("account.token").write_text(TOKEN)
    assert "sign-out" in usersmod.unfit(ok)


async def test_a_picture_finishing_after_its_user_is_gone_writes_nothing(tmp_path):
    media = MediaCache(tmp_path / "media")
    started, finish = asyncio.Event(), asyncio.Event()

    async def produce():
        started.set()
        await finish.wait()
        return b"jpeg"

    job = asyncio.ensure_future(media._cached("key", produce))
    await started.wait()
    await media.close()
    shutil.rmtree(tmp_path / "media")
    finish.set()
    assert await job == b"jpeg" and not (tmp_path / "media").exists()


async def test_a_signed_in_phone_cannot_change_accounts(rig):
    h, _ = await rig.phone()
    r = await rig.client.post("/login/token", json={"token": OTHER}, headers=h)
    assert (r.status, (await r.json())["error"]) == (409, "already_signed_in")


async def test_a_token_that_cannot_be_written_spends_nothing(rig, cfg, monkeypatch):
    _, body = await rig.session()
    h = {"X-Relay-Key": body["session"]}

    def full(_self, _token):
        raise OSError("disk full")

    with monkeypatch.context() as m:
        m.setattr(usersmod.SealedToken, "write", full)
        assert (await rig.client.post("/login/token", json={"token": TOKEN}, headers=h)).status == 500
    assert list((cfg.users_dir / "invites").iterdir())
    record = json.loads(next(cfg.users_dir.glob("accounts/*/user.json")).read_text())
    assert not record["owner"]
    assert (await rig.client.post("/login/token", json={"token": TOKEN}, headers=h)).status == 200


async def test_a_signed_out_session_is_dead_even_if_its_folder_cannot_be_removed(rig, cfg, monkeypatch):
    h, _ = await rig.phone()
    monkeypatch.setattr(usersmod.shutil, "rmtree", lambda *a, **k: None)
    assert (await rig.client.post("/logout", json={"confirm": "yes"}, headers=h)).status == 200
    assert not list(cfg.users_dir.rglob("session.bin")) and not list(cfg.users_dir.rglob("user.json"))
    status, body = await rig.get("/bootstrap", h)
    assert (status, body["error"]) == (401, "unknown_session")


async def test_a_connection_that_fails_to_start_leaves_nothing_behind(rig, cfg, monkeypatch):
    _, body = await rig.session()
    h = {"X-Relay-Key": body["session"]}

    async def broken(_self, _relay):
        raise RuntimeError("no gateway")

    with monkeypatch.context() as m:
        m.setattr(DemoBackend, "start", broken)
        assert (await rig.client.post("/login/token", json={"token": TOKEN}, headers=h)).status == 500
    assert not list(cfg.users_dir.rglob("session.bin")) and list((cfg.users_dir / "invites").iterdir())
    assert not (await rig.get("/bootstrap", h))[1]["signed_in"]
    assert (await rig.client.post("/login/token", json={"token": TOKEN}, headers=h)).status == 200
