"""The phone-facing HTTP API over the demo backend (and a signed-out account)."""

import asyncio
import io
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from slackrelay.ratelimit import TokenBucket
from aiohttp import web
from PIL import Image

from slackrelay import slack_auth
from slackrelay.account import Account, LoggedOut
from slackrelay.api import RELAY, auth_page, make_app
from slackrelay.config import Config
from slackrelay.core import BackendError, Relay
from slackrelay.demo import ME, DemoBackend
from slackrelay.media import MediaCache, allowed_url
from slackrelay.slack_auth import SignIn
from slackrelay.slack_http import SlackHttp
from slackrelay.store import Store

from .fake_slack import FAKE_D, FAKE_TOKEN

KEY = "sekrit-sekrit-sekrit"
H = {"X-Relay-Key": KEY}
GEN = "C0GENERAL"


@pytest.fixture
async def env(aiohttp_client, tmp_path):
    cfg = Config(relay_key=KEY, send_burst=50, send_interval=60, media_cache=tmp_path / "m",
                 emoji_dir=tmp_path / "noemoji", demo=True)
    backend = DemoBackend(autoplay=False, seed=1)
    relay = Relay(cfg, Store(":memory:"), backend)
    client = await aiohttp_client(make_app(relay, MediaCache(cfg.media_cache, cfg.emoji_dir)))
    await backend.start(relay)
    return client, relay, backend


async def get(client, path):
    r = await client.get(path, headers=H)
    assert r.status == 200, await r.text()
    return await r.json()


async def post(client, path, body, status=200):
    r = await client.post(path, json=body, headers=H)
    assert r.status == status, await r.text()
    return await r.json()


async def test_health_open_but_details_need_key(env):
    client, *_ = env
    body = await (await client.get("/health")).json()
    assert body["ok"] and body["proto"] == 2 and body["auth_required"] and not body["authed"] and "me" not in body
    body = await get(client, "/health")
    assert body["authed"] and body["ready"] and body["me"]["id"] == ME


async def test_key_header_or_query_for_gets_only(env):
    client, *_ = env
    assert (await client.get("/guilds")).status == 401
    assert (await client.get("/guilds", headers={"X-Relay-Key": "nope"})).status == 401
    assert (await client.get("/guilds?key=" + KEY)).status == 200
    r = await client.post("/messages?key=" + KEY, json={"channel": GEN, "content": "x"})
    assert r.status == 401          # POSTs need the header


async def test_bootstrap(env):
    client, *_ = env
    body = await get(client, "/bootstrap")
    assert body["proto"] == 2 and body["team"]["id"] == "T0DEMO" and body["dm_guild"] == "0"
    assert [s["title"] for s in body["sections"]] == ["Starred", "Nokia things", "Channels", "Direct messages"]
    team = next(g for g in body["guilds"] if g["id"] == "T0DEMO")
    gen = next(c for c in team["channels"] if c["id"] == GEN)
    assert gen["has_unread"] and gen["unread"] > 0 and isinstance(gen["last_read"], str)
    assert body["dnd"] == {"active": False, "until": "", "snoozed": False} and body["top_emoji"]


async def test_messages_paging_and_strings(env):
    client, *_ = env
    body = await get(client, "/messages?channel=" + GEN + "&limit=10")
    msgs = body["messages"]
    assert len(msgs) == 10 and body["more_before"] and all(isinstance(m["id"], str) for m in msgs)
    older = await get(client, "/messages?channel=%s&before=%s&limit=10" % (GEN, msgs[0]["id"]))
    assert older["messages"][-1]["id"] < msgs[0]["id"]
    newer = await get(client, "/messages?channel=%s&after=%s" % (GEN, msgs[-3]["id"]))
    assert [m["id"] for m in newer["messages"]] == [m["id"] for m in msgs[-2:]]
    assert (await client.get("/messages?channel=nope", headers=H)).status == 400
    assert (await client.get("/messages?channel=C0NOPE", headers=H)).status == 404
    assert (await client.get("/messages?channel=" + GEN + "&before=1e9", headers=H)).status == 400


async def test_send_echo_nonce_and_dedup(env):
    client, relay, backend = env
    a = await post(client, "/messages", {"channel": GEN, "content": "hello *there*", "nonce": "n-1"})
    b = await post(client, "/messages", {"channel": GEN, "content": "hello *there*", "nonce": "n-1"})
    assert a["message"]["id"] == b["message"]["id"] and a["message"]["nonce"] == "n-1"
    assert a["message"]["html"] == "hello <b>there</b>" and a["message"]["mine"]
    body = await post(client, "/messages", {"channel": GEN, "content": "/fail"}, 403)
    assert body["error"] == "slack_error"
    body = await post(client, "/messages", {"channel": GEN, "content": "   "}, 400)
    assert body["error"] == "empty_message"


async def test_send_rate_limit(env):
    from slackrelay.ratelimit import TokenBucket

    client, relay, _ = env
    relay.bucket = TokenBucket(2, 60)
    await post(client, "/messages", {"channel": GEN, "content": "a"})
    await post(client, "/messages", {"channel": GEN, "content": "b"})
    r = await client.post("/messages", json={"channel": GEN, "content": "c"}, headers=H)
    assert r.status == 429 and int(r.headers["Retry-After"]) >= 1 and (await r.json())["retry_after"] > 0


async def test_typing_shares_send_rate_limit(env):
    from slackrelay.ratelimit import TokenBucket

    client, relay, _ = env
    # Unknown channel 404s before any token is spent.
    r = await client.post("/typing", json={"channel": "C0NOPE"}, headers=H)
    assert r.status == 404
    relay.bucket = TokenBucket(2, 60)
    await post(client, "/typing", {"channel": GEN})
    await post(client, "/typing", {"channel": GEN})
    r = await client.post("/typing", json={"channel": GEN}, headers=H)
    assert r.status == 429 and (await r.json())["error"] == "rate_limited"
    # Typing pings draw from the send bucket, so a message right after is limited too.
    r = await client.post("/messages", json={"channel": GEN, "content": "hi"}, headers=H)
    assert r.status == 429


async def test_delete_and_mute_share_send_rate_limit(env):
    from slackrelay.ratelimit import TokenBucket

    client, relay, _ = env
    relay.bucket = TokenBucket(2, 60)
    sent = (await post(client, "/messages", {"channel": GEN, "content": "x"}))["message"]
    await post(client, "/react", {"channel": GEN, "message": sent["id"], "emoji": ":joy:"})  # burst of 2 now spent
    r = await client.post("/delete", json={"channel": GEN, "message": sent["id"]}, headers=H)
    assert r.status == 429 and (await r.json())["error"] == "rate_limited"
    r = await client.post("/mute", json={"channel": GEN, "on": True}, headers=H)
    assert r.status == 429


async def test_long_poll_wakes_on_send(env):
    client, relay, _ = env
    boot = await get(client, "/bootstrap")

    async def poll():
        return await get(client, "/events?since=%d&epoch=%s&channel=%s&timeout=10" % (boot["seq"], boot["epoch"], GEN))

    task = asyncio.create_task(poll())
    await asyncio.sleep(0.1)
    sent = await post(client, "/messages", {"channel": GEN, "content": "ping"})
    res = await asyncio.wait_for(task, 5)
    assert any(e["type"] == "msg" and e["message"]["id"] == sent["message"]["id"] for e in res["events"])
    stale = await get(client, "/events?since=0&epoch=old&timeout=0")
    assert stale["reset"]


async def test_thread_and_reply(env):
    client, relay, backend = env
    msgs = (await get(client, "/messages?channel=" + GEN))["messages"]
    root = next(m for m in msgs if m["thread"] and m["thread"]["following"])
    t = await get(client, "/thread?channel=%s&ts=%s" % (GEN, root["id"]))
    assert t["root"]["id"] == root["id"] and len(t["messages"]) == 3 and t["following"] and t["where"] == "#general"
    r = await post(client, "/messages", {"channel": GEN, "content": "me too", "thread_ts": root["id"], "broadcast": True})
    assert r["message"]["thread_ts"] == root["id"] and r["message"]["broadcast"]
    await post(client, "/threads/unfollow", {"channel": GEN, "thread_ts": root["id"]})
    assert not backend.following(GEN, root["id"])
    await post(client, "/threads/follow", {"channel": GEN, "thread_ts": root["id"]})
    inbox = await get(client, "/threads")
    assert inbox["items"] and inbox["items"][0]["root"]["id"] == root["id"]
    await post(client, "/threads/read", {"channel": GEN, "thread_ts": root["id"]})


async def test_edit_delete_react_read(env):
    client, relay, backend = env
    sent = (await post(client, "/messages", {"channel": GEN, "content": "typo"}))["message"]
    e = await post(client, "/edit", {"channel": GEN, "message": sent["id"], "content": "fixed"})
    assert e["message"]["text"] == "fixed" and e["message"]["edited"]
    other = next(m for m in (await get(client, "/messages?channel=" + GEN))["messages"] if not m["mine"])
    assert (await post(client, "/edit", {"channel": GEN, "message": other["id"], "content": "x"}, 403))["error"]
    await post(client, "/react", {"channel": GEN, "message": sent["id"], "emoji": ":joy:"})
    assert (await post(client, "/react", {"channel": GEN, "message": sent["id"], "emoji": "bad name"}, 400))
    await post(client, "/delete", {"channel": GEN, "message": sent["id"]})
    st = await post(client, "/read", {"channel": GEN})
    assert st["unread"] == 0 and not st["has_unread"]
    st = await post(client, "/unread-from", {"channel": GEN, "ts": other["id"]})
    assert st["has_unread"]


async def test_activity_search_dnd_status(env):
    client, relay, _ = env
    act = await get(client, "/activity")
    assert act["items"] and {"key", "type", "feed_ts", "title", "where", "kind"} <= act["items"][0].keys()
    views = await get(client, "/activity/views")
    assert [v["id"] for v in views["views"]][:2] == ["all", "mentions"]
    ment = await get(client, "/mentions")
    assert all(i["kind"] == "mention" for i in ment["items"])
    it = act["items"][0]
    await post(client, "/activity/read", {"entries": [{"key": it["key"], "type": it["type"], "feed_ts": it["feed_ts"]}]})
    assert (await post(client, "/activity/read", {"entries": [{"key": "x"}]}, 400))["error"] == "bad_param"
    s = await get(client, "/search?q=n8")
    assert s["module"] == "messages" and s["items"] and all(i["where"] for i in s["items"])
    relay.search_bucket = TokenBucket(1, 2.0)  # refill: search is 1 per 2 s
    s = await get(client, "/search?q=ai&module=people")
    assert s["items"][0]["name"] == "Aino" and s["items"][0]["dm"] == "D0AINO"
    assert (await client.get("/search?q=x&module=bogus", headers=H)).status == 400
    d = await post(client, "/dnd", {"minutes": 30})
    assert d["active"] and int(d["until"]) > 0
    assert not (await post(client, "/dnd", {"minutes": "off"}))["active"]
    assert (await post(client, "/status", {"status": "away"}))["status"] == "away"
    assert (await post(client, "/status", {"status": "invisible"}, 400))


async def test_search_is_rate_limited_one_per_2s(env):
    client, *_ = env
    assert (await client.get("/search?q=first", headers=H)).status == 200  # burst 1
    r = await client.get("/search?q=second", headers=H)
    assert r.status == 429 and (await r.json())["error"] == "rate_limited"
    assert int(r.headers["Retry-After"]) >= 1


async def test_mute_close_pins_permalink(env):
    client, relay, backend = env
    await post(client, "/mute", {"channel": GEN, "on": True})
    assert backend.channel_info(GEN)["muted"]
    assert (await post(client, "/close", {"channel": GEN}, 400))["error"] == "not_a_dm"
    await post(client, "/close", {"channel": "D0VILLE"})
    assert backend.channel_info("D0VILLE") is None
    assert len((await get(client, "/pins?channel=" + GEN))["messages"]) == 2
    msgs = (await get(client, "/messages?channel=" + GEN + "&limit=100"))["messages"]
    with_link = next(m for m in msgs if m["permalinks"])
    assert with_link["quote"]["where"] == "#symbian-dev"
    q = await get(client, "/permalink?url=" + with_link["permalinks"][0])
    assert q["quote"]["channel"] == "C0SYMBDEV"


async def test_upload_photo(env):
    client, relay, backend = env
    buf = io.BytesIO()
    Image.new("RGB", (40, 30), "red").save(buf, "JPEG")
    from aiohttp import FormData

    form = FormData()
    form.add_field("channel", GEN)
    form.add_field("content", "look")
    form.add_field("nonce", "up-1")
    form.add_field("file", buf.getvalue(), filename="p.jpg", content_type="image/jpeg")
    r = await client.post("/upload", data=form, headers=H)
    assert r.status == 200, await r.text()
    msg = (await r.json())["message"]
    assert msg["nonce"] == "up-1" and msg["attachments"] and backend.last_photo


async def test_emoji_and_avatars_are_images(env):
    client, *_ = env
    for path in ("/emoji?name=smile&s=20", "/emoji?name=partyparrot&s=20", "/avatar?name=Aino&id=U0AINO&s=40"):
        r = await client.get(path + "&key=" + KEY)
        assert r.status == 200 and r.content_type.startswith("image/")
        Image.open(io.BytesIO(await r.read())).verify()
    assert (await client.get("/emoji?name=../etc&key=" + KEY)).status == 400
    assert (await get(client, "/emoji/top"))["emoji"][0] == "+1"
    # shipit is an alias (of squirrel): the picker never shows those, so the relay leaves them out.
    assert [e["name"] for e in (await get(client, "/emoji/list"))["emoji"]] == ["nokia", "partyparrot"]
    assert [e["name"] for e in (await get(client, "/emoji/list?limit=1"))["emoji"]] == ["nokia"]


async def test_media_proxy_allows_slack_hosts_only(env):
    client, *_ = env
    assert allowed_url("https://files.slack.com/files-tmb/T/a.jpg")
    assert allowed_url("https://avatars.slack-edge.com/x.png")
    assert not allowed_url("http://files.slack.com/a.jpg") and not allowed_url("https://evil.example/a.png")
    assert not allowed_url("https://files.slack.com.evil.example/a.png")
    r = await client.get("/media?u=https://evil.example/a.png&key=" + KEY)
    assert r.status == 400


# ---------------------------------------------------------------------- sign-in over HTTP
@pytest.fixture
async def signed_out(aiohttp_client, fake, tmp_path):
    cfg = Config(relay_key=KEY, token_file=tmp_path / "session.json", api_base=fake.base, media_cache=tmp_path / "m")
    relay = Relay(cfg, Store(":memory:"), LoggedOut())
    started = []

    def make(creds):
        started.append(creds)
        return DemoBackend(autoplay=False, seed=2)

    relay.account = Account(relay, cfg.token_file, make, fake.base)
    client = await aiohttp_client(make_app(relay, MediaCache(cfg.media_cache)))
    return client, relay, fake, started


async def test_signed_out_relay(signed_out):
    client, relay, fake, started = signed_out
    boot = await get(client, "/bootstrap")
    assert not boot["signed_in"] and boot["guilds"] == []
    r = await client.get("/messages?channel=" + GEN, headers=H)
    assert r.status == 404
    st = await get(client, "/login")
    assert st["signed_in"] is False and st["login"]["step"] == "idle"


async def test_email_sign_in_over_http(signed_out):
    client, relay, fake, started = signed_out
    fake.responses["auth.findTeam"] = {"team_id": "T0TEAM", "team_name": "Acme"}
    st = await post(client, "/login/team", {"domain": "acme"})
    assert st["login"]["step"] == "team"
    st = await post(client, "/login/email", {"email": "me@acme.org"})
    assert st["login"]["step"] == "email_sent"
    fake.responses["auth.loginMagic"] = {"token": FAKE_TOKEN, "user": "U0ME", "team": "T0TEAM"}
    fake.cookies["auth.loginMagic"] = "d=" + FAKE_D
    r = await client.post("/login/code", json={"link": "https://acme.slack.com/x?magic_token=tok-1"}, headers=H)
    text = await r.text()
    assert r.status == 200 and FAKE_TOKEN not in text and FAKE_D not in text
    assert started[0]["token"] == FAKE_TOKEN and relay.account.signed_in
    assert (await post(client, "/login/team", {"domain": "acme"}, 409))["error"] == "already_signed_in"
    assert (await post(client, "/logout", {}, 400))["error"] == "confirm_required"
    st = await post(client, "/logout", {"confirm": "yes"})
    assert not st["signed_in"]


async def test_bad_team_is_a_400_with_message(signed_out):
    client, relay, fake, _ = signed_out
    fake.responses["auth.findTeam"] = {"ok": False, "error": "team_not_found"}
    body = await post(client, "/login/team", {"domain": "nope"}, 400)
    assert body["error"] == "team_not_found" and "detail" in body


async def test_wrong_handoff_codes_are_capped_per_ip(signed_out):
    client, relay, fake, started = signed_out
    st = await post(client, "/login/handoff", {})
    code = st["login"]["handoff"]
    for i in range(5):                       # 5 wrong codes per IP per 10 min are answered 404
        assert (await client.get("/auth/WRONG%d" % i)).status == 404
    assert (await client.get("/auth/WRONGX")).status == 429   # capped now
    assert (await client.get("/?code=WRONGX")).status == 429  # the code box too
    # Behind our own proxy the bucket key is X-Real-IP, not 127.0.0.1: another
    # address still has its own budget.
    assert (await client.get("/auth/WRONGZ", headers={"X-Real-IP": "203.0.113.9"})).status == 404
    text = await (await client.get("/auth/WRONGY")).text()
    assert "Too many wrong codes" in text
    # a real code is still accepted once the window is clear (fails count only on misses)
    from slackrelay import api
    api._code_fails.clear()
    assert (await client.get("/auth/" + code)).status == 200


async def test_handoff_page_token_paste(signed_out):
    client, relay, fake, started = signed_out
    st = await post(client, "/login/handoff", {})
    code = st["login"]["handoff"]
    assert len(code) == 6
    assert (await client.get("/auth/WRONG1")).status == 404
    page = await client.get("/auth/" + code)               # no relay key: the code is the key
    html = await page.text()
    assert page.status == 200 and "xoxc-" in html and "Content-Security-Policy" in page.headers
    assert f'href="{code}/sso"' not in html
    fake.responses["auth.test"] = {"user_id": "U0ME", "team_id": "T0TEAM", "url": "https://acme.slack.com/"}
    r = await client.post("/auth/" + code, data={"kind": "token", "token": FAKE_TOKEN, "d": FAKE_D})
    assert r.status == 200 and "Signed in" in await r.text()
    assert started and relay.account.signed_in
    assert (await client.get("/auth/" + code)).status == 404   # one use only


async def test_handoff_sso_link_asks_slack_on_every_click(signed_out):
    client, _, fake, _ = signed_out
    fake.responses["auth.findTeam"] = {"team_id": "T0TEAM", "team_name": "Acme"}
    await post(client, "/login/team", {"domain": "acme"})
    fake.responses["auth.sso"] = {"url": "https://idp.example/saml?SAMLRequest=one"}
    code = (await post(client, "/login/sso", {}))["login"]["handoff"]
    html = await (await client.get("/auth/" + code)).text()
    assert f'href="{code}/sso"' in html and "SAMLRequest" not in html
    for n in ("two", "three"):
        fake.responses["auth.sso"] = {"url": f"https://idp.example/saml?SAMLRequest={n}"}
        r = await client.get(f"/auth/{code}/sso", allow_redirects=False)
        assert r.status == 302
        assert r.headers["Location"] == f"https://idp.example/saml?SAMLRequest={n}"
        assert r.headers["Cache-Control"] == "no-store"
        assert r.headers["Referrer-Policy"] == "no-referrer"
    assert (await client.get("/auth/" + code)).status == 200   # a click doesn't use up the page
    assert (await client.get("/auth/WRONG1/sso", allow_redirects=False)).status == 404
    assert len(fake.of("auth.sso")) == 3
    # A refusal answers with a link back, not a copy of the page whose form would post to .../sso.
    fake.responses["auth.sso"] = {"ok": False, "error": "ratelimited"}
    r = await client.get(f"/auth/{code}/sso", allow_redirects=False)
    text = await r.text()
    assert r.status == 502 and f'href="../{code}"' in text and "<form" not in text


async def test_handoff_sso_failure_renders_retry_page_without_redirecting_to_stale_url(signed_out):
    client, relay, fake, started = signed_out
    stale = "https://idp.example/saml?SAMLRequest=initial"
    fresh = "https://idp.example/saml?SAMLRequest=fresh"
    fake.responses["auth.findTeam"] = {"team_id": "T0TEAM", "team_name": "Acme", "sso": True}
    fake.responses["auth.sso"] = [{"url": stale}, {}, {"url": fresh}]
    await post(client, "/login/team", {"domain": "acme"})
    code = (await post(client, "/login/sso", {}))["login"]["handoff"]
    path = f"/auth/{code}/sso"

    r = await client.get(path, allow_redirects=False)
    assert r.status == 502
    assert "Location" not in r.headers
    body = await r.text()
    assert "Slack did not return an SSO address." in body
    assert stale not in body
    assert f'href="../{code}"' in body and "<form" not in body

    r = await client.get(path, allow_redirects=False)
    assert r.status == 302 and r.headers["Location"] == fresh
    assert not started and not relay.account.signed_in


async def test_handoff_sso_expires_at_deadline_even_after_successful_click(signed_out, monkeypatch):
    client, _, fake, _ = signed_out
    clock = SimpleNamespace(now=1000)
    monkeypatch.setattr(slack_auth, "time", SimpleNamespace(time=lambda: clock.now))
    fake.responses["auth.findTeam"] = {"team_id": "T0TEAM", "team_name": "Acme", "sso": True}
    fake.responses["auth.sso"] = {"url": "https://idp.example/saml"}
    await post(client, "/login/team", {"domain": "acme"})
    login = (await post(client, "/login/sso", {}))["login"]
    path = f'/auth/{login["handoff"]}/sso'
    clock.now = login["handoff_expires"] - 1
    assert (await client.get(path, allow_redirects=False)).status == 302

    clock.now += 1
    r = await client.get(path, allow_redirects=False)
    assert r.status == 404 and "Location" not in r.headers
    assert len(fake.of("auth.sso")) == 2


async def test_handoff_page_bad_paste_stays(signed_out):
    client, relay, fake, started = signed_out
    code = (await post(client, "/login/handoff", {}))["login"]["handoff"]
    r = await client.post("/auth/" + code, data={"kind": "token", "token": "nope", "d": "nope"})
    assert r.status == 400 and "xoxc-" in await r.text() and not started


async def test_handoff_code_takes_one_sign_in_at_a_time(signed_out, monkeypatch):
    client, _, fake, started = signed_out
    code = (await post(client, "/login/handoff", {}))["login"]["handoff"]
    path = "/auth/" + code
    fake.responses["auth.test"] = {"user_id": "U0ME", "team_id": "T0TEAM", "url": "https://acme.slack.com/"}
    form = {"kind": "token", "token": FAKE_TOKEN, "d": FAKE_D}
    probe_complete, allow_sign_in = asyncio.Event(), asyncio.Event()
    call = SlackHttp.call

    async def pause_after_probe(http, method, *args, **kwargs):
        result = await call(http, method, *args, **kwargs)
        if method == "auth.test" and not probe_complete.is_set():
            probe_complete.set()
            await allow_sign_in.wait()
        return result

    monkeypatch.setattr(SlackHttp, "call", pause_after_probe)
    first = asyncio.ensure_future(client.post(path, data=form))
    try:
        await asyncio.wait_for(probe_complete.wait(), 5)
        page = await asyncio.wait_for(client.get(path), 5)
        assert page.status == 200   # viewing the page is still allowed during a POST
        duplicate = await asyncio.wait_for(client.post(path, data=form), 5)
        assert duplicate.status == 409 and "already running" in await duplicate.text()
        assert len(fake.of("auth.test")) == 1 and not started
    finally:
        allow_sign_in.set()
        result = await asyncio.wait_for(first, 5)
    assert result.status == 200 and "Signed in" in await result.text()
    replay = await client.post(path, data=form)
    assert replay.status == 404
    assert len(fake.of("auth.test")) == 1 and len(started) == 1


@pytest.mark.parametrize(("form", "probes"), [
    pytest.param({}, 0, id="missing-kind"),
    pytest.param({"kind": "token", "token": "nope", "d": "nope"}, 0, id="bad-paste"),
    pytest.param({"kind": "token", "token": FAKE_TOKEN, "d": FAKE_D}, 1, id="slack-refusal"),
])
async def test_handoff_code_can_be_retried_after_a_rejected_submission(signed_out, form, probes):
    client, relay, fake, started = signed_out
    code = (await post(client, "/login/handoff", {}))["login"]["handoff"]
    fake.responses["auth.test"] = {"ok": False, "error": "invalid_auth"}
    r = await client.post("/auth/" + code, data=form)
    assert r.status == 400 and not relay.account.signed_in and not started
    assert len(fake.of("auth.test")) == probes
    fake.responses["auth.test"] = {"user_id": "U0ME", "team_id": "T0TEAM", "url": "https://acme.slack.com/"}
    r = await client.post("/auth/" + code, data={"kind": "token", "token": FAKE_TOKEN, "d": FAKE_D})
    assert r.status == 200 and relay.account.signed_in and len(started) == 1


@pytest.fixture
def handoff_request():
    login = SignIn("https://slack.example/api/", AsyncMock())
    code = login.new_handoff()
    account = SimpleNamespace(login=login, signed_in=False)
    request = SimpleNamespace(method="POST", match_info={"code": code},
                              app={RELAY: SimpleNamespace(account=account)}, post=AsyncMock())
    return login, code, request


@pytest.mark.parametrize("error", [web.HTTPBadRequest, asyncio.CancelledError])
async def test_handoff_claim_is_not_held_while_reading_form(handoff_request, error):
    login, code, request = handoff_request

    async def fail_during_read():
        assert login.claim_handoff(code)   # the body is read before the claim, so a slow upload holds nothing
        login.release_handoff()
        raise error()

    request.post.side_effect = fail_during_read
    with pytest.raises(error):
        await auth_page(request)
    assert login.claim_handoff(code)       # and a failed read leaves the code usable


async def test_handoff_claim_is_released_when_sso_backend_fails(handoff_request, monkeypatch):
    login, code, request = handoff_request
    redirect = "ul-slack://magic-login-sso/example"
    request.post.return_value = {"kind": "sso", "redirect": redirect}
    finish = AsyncMock(side_effect=BackendError(503, "unavailable", "Try again later."))
    monkeypatch.setattr(login, "sso_finish", finish)
    result = await auth_page(request)
    finish.assert_awaited_once_with(redirect)
    assert result.status == 400 and "Try again later." in result.text
    assert login.claim_handoff(code)


async def test_mentions_typed_on_the_phone(env):
    client, relay, backend = env
    relay.store.put({"channel": GEN, "id": "1700000000.000100", "author": {"id": "U0LONG", "name": "Aino Virtanen"},
                     "text": "hi"})
    relay.store.put({"channel": GEN, "id": "1700000000.000200", "author": {"id": "U0AINO", "name": "Aino"},
                     "text": "hi"})
    out = relay._expand_mentions(GEN, "@aino virtanen and @Aino: see #general, not #42 or #nope")
    assert out == "<@U0LONG> and <@U0AINO>: see <#C0GENERAL>, not #42 or #nope"
    assert relay._expand_mentions(GEN, "@here") != "@here"


async def test_key_mode_does_not_issue_per_phone_secrets(env):
    client, *_ = env
    health = await get(client, "/health")
    assert health["mode"] == "key" and "media_key" not in health

    for headers in ({}, H):
        r = await client.post("/session", headers=headers)
        assert r.status == 404 and (await r.json())["error"] == "not_found"


async def test_events_longpoll_cap_answers_429(env, monkeypatch):
    import slackrelay.hub as hubmod
    monkeypatch.setattr(hubmod, "MAX_WAITERS", 1)
    client, relay, *_ = env
    url = "/events?since=%d&epoch=%s&timeout=30" % (relay.hub.seq, relay.hub.epoch)
    parked = asyncio.create_task(client.get(url, headers=H))
    await asyncio.sleep(0.2)               # the first long-poll is parked in hub.wait
    r = await client.get(url, headers=H)
    assert r.status == 429 and (await r.json())["error"] == "busy"
    parked.cancel()
    try:
        await parked
    except asyncio.CancelledError:
        pass


async def test_every_response_carries_nosniff(env):
    client, *_ = env
    r = await client.get("/health")
    assert r.status == 200 and r.headers["X-Content-Type-Options"] == "nosniff"
    r = await client.get("/bootstrap", headers=H)
    assert r.status == 200 and r.headers["X-Content-Type-Options"] == "nosniff"
    r = await client.get("/bootstrap")                   # 401 answered by the middleware itself
    assert r.status == 401 and r.headers["X-Content-Type-Options"] == "nosniff"
    r = await client.get("/no-such-route", headers=H)     # 404 raised as HTTPException inside
    assert r.status == 404 and r.headers["X-Content-Type-Options"] == "nosniff"
