"""Device pairing: phone shows a code, the owner approves it, the phone collects its key once."""

import time

from belle_relay import admin, pairing


async def pair(env, ip="10.0.0.5"):
    r = await env.http.post("/pair", headers={"X-Real-IP": ip})
    assert r.status_code == 200, r.text
    return r.json()


async def poll(env, token):
    return await env.http.post("/pair/poll", headers={"X-Pair-Token": token})


async def test_pair_approve_collect(env):
    p = await pair(env)
    code = p["code"]
    assert len(code) == 9 and code[4] == "-" and all(c in pairing.ALPHABET for c in code.replace("-", ""))
    assert p["expires_in"] == pairing.TTL and p["poll"] == pairing.POLL

    r = await poll(env, p["token"])
    assert r.status_code == 202 and r.json()["state"] == "waiting"

    name = pairing.approve(env.db, code.lower().replace("-", " "), "kim")  # typed any old way
    assert name == "kim"
    r = await poll(env, p["token"])
    assert r.status_code == 200
    key = r.json()["key"]
    assert r.json()["name"] == "kim"
    assert (await env.http.get("/me", headers={"X-Api-Key": key})).json()["name"] == "kim"
    # collected once: the token is spent
    assert (await poll(env, p["token"])).status_code == 404


async def test_token_is_needed_and_never_in_the_url(env):
    p = await pair(env)
    pairing.approve(env.db, p["code"])
    assert (await env.http.post("/pair/poll")).status_code == 404
    assert (await env.http.post("/pair/poll", headers={"X-Pair-Token": "x" * 43})).status_code == 404
    # the route takes no token from the URL
    assert (await env.http.post(f"/pair/poll?token={p['token']}")).status_code == 404
    assert (await poll(env, p["token"])).status_code == 200


async def test_unapproved_and_expired_codes(env):
    p = await pair(env)
    assert pairing.approve(env.db, "ZZZZ-ZZZZ") is None
    later = int(time.time()) + pairing.TTL + 1
    assert pairing.approve(env.db, p["code"], now=later) is None
    assert pairing.collect(env.db, p["token"], now=later) == ("gone", None)


async def test_existing_name_gets_a_fresh_key(env):
    old = env.user("ann")
    p = await pair(env)
    pairing.approve(env.db, p["code"], "ann")
    new_key = (await poll(env, p["token"])).json()["key"]
    assert (await env.http.get("/me", headers={"X-Api-Key": old.key})).status_code == 401
    assert (await env.http.get("/me", headers={"X-Api-Key": new_key})).status_code == 200


async def test_revoked_name_is_refused(env):
    u = env.user("gone")
    env.db.x("UPDATE users SET revoked=1 WHERE id=?", (u.id,))
    p = await pair(env)
    try:
        pairing.approve(env.db, p["code"], "gone")
    except ValueError:
        pass
    else:
        raise AssertionError("approving a revoked name should fail")


async def test_pairing_is_rate_limited(env):
    for _ in range(pairing.PER_IP_HOUR):
        await pair(env, "10.0.0.9")
    r = await env.http.post("/pair", headers={"X-Real-IP": "10.0.0.9"})
    assert r.status_code == 429 and r.json()["retry_after"] > 0
    await pair(env, "10.0.0.10")  # another phone is not held up


def test_admin_approve_and_pairs(env, tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("OPENWA_KEY", "k")
    monkeypatch.setenv("RELAY_DATA", str(env.settings.data_dir))
    p = pairing.start(env.db, "10.1.1.1")
    assert admin.main(["pairs"]) == 0
    assert "10.1.1.1" in capsys.readouterr().out
    assert admin.main(["approve", p["code"], "lee"]) == 0
    out = capsys.readouterr().out
    assert "lee" in out and p["token"] not in out
    assert pairing.collect(env.db, p["token"])[0] == "done"
    assert admin.main(["approve", "ABCD-EFGH"]) == 1
