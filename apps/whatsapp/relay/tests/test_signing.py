"""Signed requests (plain-HTTP relays): the key never travels, replays and tampering are refused."""

import dataclasses
import hashlib
import hmac
import secrets
import time

import httpx
import pytest

from belle_relay import signing
from belle_relay.app import create_app

from .conftest import Env, wa_msg

ALICE = "31600000001@c.us"


async def signed(user, method, url, *, key=None, ts=None, nonce=None, tamper=None, **kw):
    """Send like the phone does (relay.cpp, Config::signRequest): no X-Api-Key, X-Belle-* instead."""
    http = user.env.http
    req = http.build_request(method, url, **kw)
    key = key or user.key
    ts = str(int(time.time()) if ts is None else ts)
    nonce = nonce or secrets.token_hex(16)
    target, body = req.url.raw_path, req.content
    sig = signing.sign(signing.sign_secret(key), method, target, ts, nonce, body)
    req.headers.update({"X-Belle-Id": signing.sign_id(key), "X-Belle-Time": ts, "X-Belle-Nonce": nonce, "X-Belle-Sig": sig})
    if tamper:
        req = tamper(req)
    return await http.send(req)


def test_ids_and_secrets_are_derived_not_the_key():
    key = "bc_" + "x" * 32
    assert key not in signing.sign_id(key) and len(signing.sign_id(key)) == 32
    assert signing.sign_secret(key) != key.encode() and len(signing.sign_secret(key)) == 32
    assert signing.sign_id(key) != signing.sign_id(key + "y")


def test_canonical_form_is_fixed():
    """relay.cpp builds the same bytes; this pins the format so neither side drifts alone."""
    c = signing.canonical("get", b"/messages?chat=a%40c.us", "1765000000", "n" * 16, b"")
    assert c == (b"GET\n/messages?chat=a%40c.us\n1765000000\n" + b"n" * 16 +
                 b"\ne3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855")


async def test_signed_request_works_without_the_key(env):
    a = env.user("ann")
    r = await signed(a, "GET", "/me")
    assert r.status_code == 200, r.text
    assert r.json()["name"] == "ann"


async def test_signed_send_with_body_and_query(env):
    a = env.user("ann")
    await a.link()
    await a.hook("message.received", wa_msg("IN1", ALICE, "hi", int(time.time()) - 5))
    r = await signed(a, "GET", "/messages", params={"chat": ALICE})
    assert r.status_code == 200 and r.json()["messages"]
    r = await signed(a, "POST", "/messages", json={"chat": ALICE, "text": "signed hello", "client_id": "s1"})
    assert r.status_code == 202, r.text
    assert env.fake.sent[-1]["text"] == "signed hello"
    # the send budget applies to signed requests like to any other
    r = await signed(a, "POST", "/messages", json={"chat": ALICE, "text": "again", "client_id": "s2"})
    assert r.status_code == 429


async def test_replay_is_refused(env):
    a = env.user("ann")
    nonce = "a" * 32
    ts = int(time.time())
    assert (await signed(a, "GET", "/me", nonce=nonce, ts=ts)).status_code == 200
    assert (await signed(a, "GET", "/me", nonce=nonce, ts=ts)).status_code == 401


@pytest.mark.parametrize("skew,ok", [(-299, True), (299, True), (-301, False), (301, False)])
async def test_clock_window(env, skew, ok):
    a = env.user("ann")
    r = await signed(a, "GET", "/me", ts=int(time.time()) + skew)
    assert (r.status_code == 200) is ok


def _swap_url(path):
    def go(req):
        return httpx.Request(req.method, req.url.copy_with(raw_path=path), headers=req.headers, content=req.content)
    return go


def _swap_body(req):
    return httpx.Request(req.method, req.url, headers={k: v for k, v in req.headers.items() if k != "content-length"},
                         content=req.content.replace(b"hello", b"HELLO"))


def _swap_method(req):
    return httpx.Request("DELETE", req.url, headers=req.headers, content=req.content)


@pytest.mark.parametrize("tamper", [_swap_url(b"/link/start"), _swap_url(b"/messages?chat=x"), _swap_body],
                         ids=["path", "query", "body"])
async def test_tampering_is_refused(env, tamper):
    a = env.user("ann")
    await a.link()
    r = await signed(a, "POST", "/messages", json={"chat": ALICE, "text": "hello", "client_id": "t1"}, tamper=tamper)
    assert r.status_code == 401
    assert not env.fake.sent


async def test_another_method_is_refused(env):
    """A signed GET of a message cannot be turned into a DELETE of it."""
    a = env.user("ann")
    await a.link()
    await a.hook("message.received", wa_msg("IN1", ALICE, "keep me", int(time.time()) - 5))
    r = await signed(a, "GET", "/messages/IN1", tamper=_swap_method)
    assert r.status_code == 401
    assert env.db.one("SELECT deleted FROM messages WHERE id='IN1'")["deleted"] == 0


async def test_wrong_key_unknown_id_and_partial_headers(env):
    a = env.user("ann")
    assert (await signed(a, "GET", "/me", key="bc_not-the-key-at-all")).status_code == 401

    def drop_nonce(req):
        del req.headers["X-Belle-Nonce"]
        return req
    assert (await signed(a, "GET", "/me", tamper=drop_nonce)).status_code == 401

    def bad_sig(req):
        req.headers["X-Belle-Sig"] = "0" * 64
        return req
    assert (await signed(a, "GET", "/me", tamper=bad_sig)).status_code == 401
    # a revoked key cannot sign either
    env.db.x("UPDATE users SET revoked=1 WHERE id=?", (a.id,))
    assert (await signed(a, "GET", "/me")).status_code == 401


async def test_keys_from_before_signing_learn_their_secret_on_first_use(env):
    a = env.user("ann")
    env.db.x("UPDATE users SET sign_id=NULL, sign_key='' WHERE id=?", (a.id,))
    assert (await signed(a, "GET", "/me")).status_code == 401  # the relay has never seen this key
    assert (await a.get("/me")).status_code == 200              # one request with the key (over TLS)
    assert (await signed(a, "GET", "/me")).status_code == 200


async def test_new_key_from_invite_signs_and_old_one_stops(env):
    a = env.user("ann")
    code = env.db.invite("ann")
    r = await env.http.post("/invite", json={"code": code})
    new_key = r.json()["key"]
    assert (await signed(a, "GET", "/me", key=new_key)).status_code == 200
    assert (await signed(a, "GET", "/me")).status_code == 401


async def test_signed_only_mode_refuses_the_key_on_plain_http(tmp_path):
    env = Env(tmp_path)
    await env.http.aclose()
    env.settings = dataclasses.replace(env.settings, http_auth="signed", tls=False)
    env.app = create_app(env.settings, wa=env.wa, db=env.db)
    env.http = httpx.AsyncClient(transport=httpx.ASGITransport(app=env.app), base_url="http://relay")
    try:
        a = env.user("ann")
        r = await a.get("/me")
        assert r.status_code == 401 and r.json()["error"] == "signed requests only"
        assert (await signed(a, "GET", "/me")).status_code == 200
    finally:
        await env.http.aclose()
        await env.wa.close()


async def test_health_says_the_level_and_the_time(env):
    body = (await env.http.get("/health")).json()
    assert body["proto"] >= 2
    assert abs(body["time"] - time.time()) < 5


async def test_signature_never_reaches_the_log(env, caplog):
    a = env.user("ann")
    sig_seen = {}

    def bad(req):
        req.headers["X-Belle-Sig"] = "f" * 64
        sig_seen["sig"] = req.headers["X-Belle-Sig"]
        return req
    with caplog.at_level("INFO"):
        await signed(a, "GET", "/me", tamper=bad)
    assert "f" * 64 not in caplog.text and a.key not in caplog.text


async def test_signed_photo_upload_reads_the_body_once_checked(env):
    """The signature check reads the body to hash it; the upload route must still get every byte."""
    from .test_media_send import jpeg
    a = env.user("ann")
    await a.link()
    r = await signed(a, "POST", "/messages/photo", params={"chat": ALICE, "client_id": "p1"}, content=jpeg((400, 300)))
    assert r.status_code == 202, r.text
    assert env.fake.sent[-1]["path"] == "send-image"


def test_nonce_window_is_skew_and_the_set_is_capped():
    """A nonce is replayable only while the replay's ts is within SKEW of the original,
    so the seen-set needs to keep only SKEW seconds of entries - and never more than MAX_SEEN."""
    from belle_relay import signing
    n = signing.Nonces()
    now = 1_700_000_000.0
    assert n.use(1, "n" * 16, now) is True
    assert n.use(1, "n" * 16, now + 1) is False            # replay inside the window refused
    assert n.use(1, "n" * 16, now + signing.SKEW + 1) is True   # outside it, the nonce is free again
    # flood: the set stays bounded even without time passing
    big = signing.Nonces()
    for i in range(signing.MAX_SEEN + 5000):
        big.use(1, "flood%032d" % i, now)
    assert len(big.seen) < signing.MAX_SEEN
    # ...and the most recent nonces are still remembered (replay protection holds)
    assert big.use(1, "flood%032d" % (signing.MAX_SEEN + 4999), now) is False


def test_time_must_be_ascii_digits():
    """'١٧٠٠٠٠٠٠٠٠' passes str.isdigit() and int(); the check takes ASCII digits only."""
    from belle_relay import signing
    key = "bc_unit-test-key"
    row = {"id": 1, "sign_key": signing.sign_secret(key).hex()}
    now = 1_700_000_000
    for ts in ("١٧٠٠٠٠٠٠٠٠", "+1700000000", " 1700000000"):
        nonce = "n" * 16
        sig = signing.sign(signing.sign_secret(key), "GET", b"/me", ts, nonce, b"")
        h = {"x-belle-id": signing.sign_id(key), "x-belle-time": ts, "x-belle-nonce": nonce, "x-belle-sig": sig}
        with pytest.raises(signing.Refused, match="time"):
            signing.check(h, "GET", b"/me", b"", lambda sid: row, signing.Nonces(), now=now)


async def test_chunked_body_over_the_cap_is_refused(env, monkeypatch):
    """No Content-Length (chunked): the cap still holds on the bytes that actually arrive."""
    from belle_relay import app as app_module
    monkeypatch.setattr(app_module, "MAX_SIGNED_BODY", 1000)
    a = env.user("ann")
    await a.link()

    async def chunks():
        for _ in range(5):
            yield b"x" * 400

    from belle_relay import signing
    ts, nonce = str(int(time.time())), "c" * 16
    req = env.http.build_request("POST", "/messages/photo", params={"chat": ALICE, "client_id": "p9"}, content=chunks())
    target = req.url.raw_path
    h = {"X-Belle-Id": signing.sign_id(a.key), "X-Belle-Time": ts, "X-Belle-Nonce": nonce,
         "X-Belle-Sig": signing.sign(signing.sign_secret(a.key), "POST", target, ts, nonce, b"x" * 2000)}
    req.headers.update(h)
    assert "content-length" not in req.headers
    r = await env.http.send(req)
    assert r.status_code == 413
    assert not env.fake.sent


@pytest.mark.parametrize("length", ["abc", "-1", "99999999999"])
async def test_bad_content_length_is_413_not_500(env, length):
    from belle_relay import signing
    a = env.user("ann")
    ts, nonce = str(int(time.time())), "d" * 16
    h = {"X-Belle-Id": signing.sign_id(a.key), "X-Belle-Time": ts, "X-Belle-Nonce": nonce,
         "X-Belle-Sig": "0" * 64, "Content-Length": length}
    req = env.http.build_request("POST", "/messages", content=b"{}")
    req.headers.update(h)
    r = await env.http.send(req)
    assert r.status_code in (400, 413), r.text


async def test_unknown_id_is_refused_before_the_body_is_read(env, monkeypatch):
    from belle_relay import app as app_module
    read = []
    real = app_module.signing.verify
    monkeypatch.setattr(app_module.signing, "verify", lambda *a, **k: read.append(1) or real(*a, **k))
    h = {"X-Belle-Id": "f" * 32, "X-Belle-Time": str(int(time.time())), "X-Belle-Nonce": "e" * 16, "X-Belle-Sig": "0" * 64}
    r = await env.http.post("/messages", content=b"x" * 5000, headers=h)
    assert r.status_code == 401 and not read


async def test_health_time_is_signed_for_a_known_phone(env):
    from belle_relay import signing
    a = env.user("ann")
    nonce = "f" * 20
    r = (await env.http.get("/health", params={"n": nonce}, headers={"X-Belle-Id": signing.sign_id(a.key)})).json()
    want = hmac.new(signing.sign_secret(a.key), b"symchat-time\n%d\n%s" % (r["time"], nonce.encode()), hashlib.sha256)
    assert r["time_sig"] == want.hexdigest()
    # no id, an unknown id or a bad nonce: no proof (the phone then keeps its old offset)
    assert "time_sig" not in (await env.http.get("/health")).json()
    assert "time_sig" not in (await env.http.get("/health", params={"n": nonce}, headers={"X-Belle-Id": "0" * 32})).json()
    assert "time_sig" not in (await env.http.get("/health", params={"n": "short"},
                                                 headers={"X-Belle-Id": signing.sign_id(a.key)})).json()


def test_db_file_is_created_0600(tmp_path):
    import os
    import stat

    from belle_relay.db import DB

    p = tmp_path / "belle.db"
    DB(p)
    mode = stat.S_IMODE(os.stat(p).st_mode)
    assert mode == 0o600, oct(mode)


def test_data_dir_is_created_0700(tmp_path):
    """The data dir also holds decrypted media, not just the 0600 DB file."""
    import os
    import stat

    from belle_relay.db import DB

    p = tmp_path / "data" / "belle.db"
    DB(p)
    mode = stat.S_IMODE(os.stat(tmp_path / "data").st_mode)
    assert mode == 0o700, oct(mode)


def test_recording_dir_is_created_0700(tmp_path):
    import os
    import stat

    from belle_relay.record import Recording

    Recording(tmp_path / "rec")
    mode = stat.S_IMODE(os.stat(tmp_path / "rec").st_mode)
    assert mode == 0o700, oct(mode)


def test_bad_numeric_env_var_is_a_clear_error(monkeypatch):
    import pytest

    from belle_relay import config

    monkeypatch.setenv("OPENWA_KEY", "k" * 40)
    monkeypatch.setenv("RELAY_MAX_USERS", "many")
    with pytest.raises(SystemExit, match="RELAY_MAX_USERS must be a whole number"):
        config.load()
