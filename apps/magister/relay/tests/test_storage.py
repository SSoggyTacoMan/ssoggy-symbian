"""Configuration, the database file and tokens at rest."""

import os
import stat

import pytest

from symmagister_relay.config import TTL, Config
from symmagister_relay.store import KEEP_EVENTS, Store, Vault, VaultError

from .conftest import OPERATOR, SECRET, Clock


# ---------------------------------------------------------------- settings
@pytest.fixture
def env(monkeypatch):
    for name in list(os.environ):
        if name.startswith(("SYMMAGISTER_", "MAGISTER_")):
            monkeypatch.delenv(name)
    return monkeypatch


def test_defaults(env):
    cfg = Config.from_env()
    assert (cfg.host, cfg.port, cfg.client_id, cfg.poll_seconds) == ("0.0.0.0", 8787, "M6LOAPP", 600)
    assert cfg.accounts_url == "https://accounts.magister.net" and cfg.discovery_url == "https://magister.net"
    assert cfg.ttl == TTL


def test_environment(env, tmp_path):
    env.setenv("SYMMAGISTER_PORT", "9000")
    env.setenv("SYMMAGISTER_CACHE_TTL", "5")
    env.setenv("SYMMAGISTER_FAKE_UPSTREAM", "http://127.0.0.1:8799/")
    env.setenv("SYMMAGISTER_HOST", "")          # empty means unset
    file = tmp_path / ".env"
    file.write_text("# comment\nSYMMAGISTER_PORT=1\nSYMMAGISTER_RELAY_KEY='abcdefghijklmnopq'\nnonsense\n")
    env.setattr(os, "environ", dict(os.environ))        # the .env file writes to it
    cfg = Config.from_env(file)
    assert cfg.port == 9000 and cfg.host == "0.0.0.0" and cfg.relay_key == "abcdefghijklmnopq"
    assert set(cfg.ttl.values()) == {5} and cfg.accounts_url == cfg.discovery_url == "http://127.0.0.1:8799"


def test_a_wrong_number_is_explained(env):
    env.setenv("SYMMAGISTER_PORT", "poort")
    with pytest.raises(SystemExit, match="SYMMAGISTER_PORT"):
        Config.from_env()


@pytest.mark.parametrize("kw, starts", [
    ({}, False), ({"secret_key": SECRET}, True), ({"allow_plaintext": True}, True), ({"host": "127.0.0.1"}, True),
    ({"host": "::1"}, True), ({"host": "localhost"}, True), ({"host": "192.168.1.5"}, False), ({"demo": True}, True),
    ({"secret_key": "short"}, False), ({"secret_key": SECRET, "relay_key": "short"}, False)])
def test_plaintext_tokens_only_on_purpose(kw, starts):
    assert (Config(**kw).problem() is None) is starts


# ---------------------------------------------------------------- tokens at rest
def test_vault():
    vault = Vault("k" * 24, b"salt")
    sealed = vault.seal("geheim")
    assert sealed.startswith("enc:") and "geheim" not in sealed and vault.open(sealed) == "geheim"
    for other in (Vault("x" * 24, b"salt"), Vault("k" * 24, b"tlas"), Vault("", b"salt")):
        with pytest.raises(VaultError):
            other.open(sealed)
    assert Vault("", b"").open(Vault("", b"").seal("a:b")) == "a:b"


def _account(store, **kw):
    store.save_account(**{"tenant": "a.magister.net", "api_base": "https://a.magister.net/api/", "person_id": 1,
                          "person_name": "Sam", "children": [], "permissions": {}, "access_token": "ACCESS-VALUE",
                          "refresh_token": "REFRESH-VALUE", "expires_at": 5, **kw})


def test_the_file_is_private_and_holds_no_token(tmp_path):
    path = tmp_path / "data" / "symmagister.db"
    store = Store(path, SECRET)
    _account(store)
    assert stat.S_IMODE(path.parent.stat().st_mode) == 0o700
    for file in path.parent.iterdir():          # the database, its -wal and its -shm
        assert stat.S_IMODE(file.stat().st_mode) == 0o600, file
        assert b"ACCESS-VALUE" not in file.read_bytes() and b"REFRESH-VALUE" not in file.read_bytes()
    assert store.tokens() == ("ACCESS-VALUE", "REFRESH-VALUE", 5)
    assert "access_token" not in store.account() and "refresh_token" not in store.account()
    store.close()
    again = Store(path, SECRET)
    assert again.tokens()[1] == "REFRESH-VALUE"
    again.close()


def test_a_loose_file_is_tightened(tmp_path):
    path = tmp_path / "x.db"
    path.touch(0o644)
    Store(path).close()
    assert stat.S_IMODE(path.stat().st_mode) == 0o600


def test_forgetting_wipes_the_tokens_from_disk(tmp_path):
    path = tmp_path / "x.db"
    store = Store(path)                         # plain text, so the bytes can be looked for
    _account(store)
    store.cache_put("grades:1:2", {"x": "CIJFER-VALUE"})
    store.forget_account()
    store.close()
    data = b"".join(f.read_bytes() for f in tmp_path.iterdir())
    assert not any(v in data for v in (b"ACCESS-VALUE", b"REFRESH-VALUE", b"CIJFER-VALUE"))


async def test_a_changed_secret_key_asks_for_a_new_login(live):
    live.store.vault = Vault("another-secret-key-entirely", b"salt")
    assert (await live.get("/grades", 409))["error"]["code"] == "needs_login"
    assert (await live.get("/session"))["account"]["state"] == "needs_login"
    assert live.fake.token_calls == []
    await live.sign_in()
    await live.get("/grades")


# ---------------------------------------------------------------- housekeeping
def test_sweep():
    clock = Clock()
    store = Store(":memory:", clock=clock)
    store.cache_put("old", {})
    for n in range(KEEP_EVENTS + 5):
        store.add_event("x", {"n": n})
    clock.forward(days=31)
    store.cache_put("new", {})
    store.sweep()
    assert store.cache_keys("") == ["new"]
    assert store.event_bounds() == (6, KEEP_EVENTS + 5)


def test_event_ids_go_on_after_a_wipe():
    store = Store(":memory:")
    assert store.event_bounds() == (1, 0)
    store.add_event("x", {})
    store.forget_account()
    assert store.event_bounds() == (2, 1) and store.add_event("x", {}) == 2


def test_cache_prefixes_are_literal():
    store = Store(":memory:")
    for key in ("messages:1:1", "messages:12:1", "messages:%:1"):
        store.cache_put(key, {})
    assert store.cache_keys("messages:1:") == ["messages:1:1"] and store.cache_keys("messages:%") == ["messages:%:1"]


async def test_phone_presence_is_written_once_a_minute(live, clock):
    before = live.store.devices()[0]["last_seen_at"]
    clock.forward(seconds=30)
    await live.get("/session")
    assert live.store.devices()[0]["last_seen_at"] == before
    clock.forward(seconds=30)
    await live.get("/session")
    assert live.store.devices()[0]["last_seen_at"] == before + 60


async def test_operator_json_calls(live):
    r = await live.client.post("/account/forget", headers=OPERATOR)
    assert (await r.json())["forgotten"] is True and live.store.account() is None
