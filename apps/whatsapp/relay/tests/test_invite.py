"""One-time invite codes: the phone types 9 digits instead of the long key."""

import re
import time

from belle_relay import admin


async def redeem(env, code, ip="203.0.113.7"):
    return await env.http.post("/invite", json={"code": code}, headers={"X-Real-IP": ip})


async def test_invite_gives_a_working_key_once(env):
    code = env.db.invite("anna")
    assert len(code) == 9 and code.isdigit()
    r = await redeem(env, f"{code[:3]} {code[3:6]}-{code[6:]}")  # spaces and dashes as people type them
    assert r.status_code == 200
    key = r.json()["key"]
    assert r.json()["name"] == "anna" and key.startswith("bc_")
    me = await env.http.get("/me", headers={"X-Api-Key": key})
    assert me.status_code == 200 and me.json()["name"] == "anna"
    assert (await redeem(env, code)).status_code == 403  # used up


async def test_reinvite_rotates_the_key_and_keeps_the_user(env):
    u = env.user("bob")
    old = u.key
    r = await redeem(env, env.db.invite("bob"))
    assert r.status_code == 200
    assert (await env.http.get("/me", headers={"X-Api-Key": old})).status_code == 401
    assert (await env.http.get("/me", headers={"X-Api-Key": r.json()["key"]})).status_code == 200
    assert env.db.user_by_name("bob")["id"] == u.id


async def test_only_the_newest_invite_counts(env):
    first = env.db.invite("cas")
    second = env.db.invite("cas")
    assert (await redeem(env, first)).status_code == 403
    assert (await redeem(env, second)).status_code == 200


async def test_expired_and_revoked(env):
    code = env.db.invite("dee")
    env.db.x("UPDATE invites SET expires=?", (int(time.time()) - 1,))
    assert (await redeem(env, code)).status_code == 403
    u = env.user("eve")
    env.db.x("UPDATE users SET revoked=1 WHERE id=?", (u.id,))
    assert (await redeem(env, env.db.invite("eve"))).status_code == 403


async def test_guessing_is_capped_per_ip_and_globally(env):
    good = env.db.invite("fay")
    for _ in range(5):
        assert (await redeem(env, "000000000", ip="198.51.100.1")).status_code == 403
    r = await redeem(env, good, ip="198.51.100.1")
    assert r.status_code == 429  # even the right code: this IP is cooling off
    assert (await redeem(env, good, ip="198.51.100.2")).status_code == 200  # others are not
    for i in range(25):
        await redeem(env, "000000000", ip=f"10.0.0.{i}")
    assert (await redeem(env, env.db.invite("gus"), ip="192.0.2.9")).status_code == 429  # 30 wrong/hour in total


async def test_junk_bodies(env):
    assert (await env.http.post("/invite", content=b"nope")).status_code == 400
    assert (await env.http.post("/invite", json=["x"])).status_code == 403
    assert (await env.http.post("/invite", json={"code": "12"})).status_code == 403


def test_admin_invite_prints_a_grouped_code(env, capsys, monkeypatch):
    monkeypatch.setattr(admin.config, "load", lambda: env.settings)
    assert admin.main(["invite", "hana"]) == 0
    out = capsys.readouterr().out
    assert "valid 7 days" in out
    assert re.search(r"^  \d{3} \d{3} \d{3}$", out, re.M)


async def test_invite_body_is_capped_before_reading(env):
    # Declared size over the 4 KiB public cap: 413 without reading the body.
    r = await env.http.post("/invite", content=b'{"code": "123456789"}',
                            headers={"Content-Length": "999999999", "X-Real-IP": "203.0.113.7"})
    assert r.status_code == 413
    # A small body still works.
    code = env.db.invite("cap")
    assert (await redeem(env, code)).status_code == 200


async def test_authed_body_is_capped_too(env):
    # X-Api-Key requests used to skip the body cap; a declared 9 MB body is now 413.
    u = env.user("big")
    r = await env.http.post("/messages", content=b'{"chat": "x", "text": "hi", "client_id": "c"}',
                            headers={**u.h, "Content-Length": str(9 * 1024 * 1024)})
    assert r.status_code == 413


async def test_enrollment_refuses_plain_http(env):
    # The API key must never cross a plain-HTTP hop in a response body, HMAC or not.
    plain = {"X-Forwarded-Proto": "http"}
    code = env.db.invite("tls")
    r = await env.http.post("/invite", json={"code": code}, headers=plain)
    assert r.status_code == 403 and r.json()["enroll"] == "tls"
    assert "key" not in r.json()
    # The code was not burned by the refused attempt: over TLS it still works.
    assert (await redeem(env, code)).status_code == 200
    # Pairing's key delivery is guarded the same way.
    p = (await env.http.post("/pair", headers={"X-Real-IP": "203.0.113.8"})).json()
    r = await env.http.post("/pair/poll", headers={"X-Pair-Token": p["token"], **plain})
    assert r.status_code == 403 and r.json()["enroll"] == "tls"
