import asyncio
import io
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from PIL import Image

from symrelay.api import make_app
from symrelay.config import Config
from symrelay.core import BackendError, Relay
from symrelay.demo import ME_ID, DemoBackend
from symrelay.discord_bridge import Bridge
from symrelay.media import MediaCache, allowed_url
from symrelay.ratelimit import TokenBucket
from symrelay.store import Store

KEY = "sekrit"
H = {"X-Relay-Key": KEY}
GENERAL = "930000000000000001"
EMPTY = "930000000000000012"


@pytest.fixture
async def env(aiohttp_client, tmp_path):
    cfg = Config(relay_key=KEY, send_burst=2, send_interval=60, media_cache=tmp_path / "m")
    backend = DemoBackend(autoplay=False, seed=1)
    relay = Relay(cfg, Store(":memory:"), backend)
    client = await aiohttp_client(make_app(relay, MediaCache(cfg.media_cache)))
    await backend.start(relay)
    return client, relay, backend


async def test_health_open_but_details_need_key(env):
    client, *_ = env
    r = await client.get("/health")
    body = await r.json()
    assert r.status == 200 and body["ok"] and body["auth_required"] and not body["authed"]
    assert "me" not in body
    body = await (await client.get("/health", headers=H)).json()
    assert body["authed"] and body["ready"] and body["me"]["id"] == str(ME_ID)


async def test_auth_header_or_query(env):
    client, *_ = env
    assert (await client.get("/guilds")).status == 401
    assert (await client.get("/guilds", headers={"X-Relay-Key": "nope"})).status == 401
    assert (await client.get("/guilds", headers=H)).status == 200
    assert (await client.get("/guilds?key=" + KEY)).status == 200


async def test_bootstrap_shape_and_string_ids(env):
    client, *_ = env
    body = await (await client.get("/bootstrap", headers=H)).json()
    assert body["epoch"] and isinstance(body["seq"], int)
    g = next(g for g in body["guilds"] if g["id"] != "0")  # "0" = DMs
    assert isinstance(g["id"], str) and g["channels"]
    ch = g["channels"][0]
    assert {"id", "name", "unread", "mentions", "has_unread"} <= ch.keys()
    assert "last_message_id" not in ch
    # First sight: everything already there counts as read.
    assert ch["unread"] == 0 and not ch["has_unread"]


async def test_messages_latest_before_after(env):
    client, *_ = env
    body = await (await client.get(f"/messages?channel={GENERAL}&limit=10", headers=H)).json()
    msgs = body["messages"]
    assert len(msgs) == 10 and body["more_before"]
    ids = [int(m["id"]) for m in msgs]
    assert ids == sorted(ids)
    m = msgs[0]
    assert {"id", "author", "text", "html", "ts", "mine", "highlight"} <= m.keys()

    older = (await (await client.get(f"/messages?channel={GENERAL}&before={ids[0]}&limit=5", headers=H)).json())["messages"]
    assert len(older) == 5 and int(older[-1]["id"]) < ids[0]

    newer = (await (await client.get(f"/messages?channel={GENERAL}&after={ids[-1]}", headers=H)).json())["messages"]
    assert newer == []


async def test_short_channel_has_no_older_history(env):
    client, _, backend = env
    cid, msgs = next((c, m) for c, m in backend._history.items() if 0 < len(m) < 50)
    body = await (await client.get(f"/messages?channel={cid}&limit=50", headers=H)).json()
    assert len(body["messages"]) == len(msgs)
    assert not body["more_before"], "a channel shorter than one page has nothing older"


async def test_empty_channel_and_unknown_channel(env):
    client, *_ = env
    body = await (await client.get(f"/messages?channel={EMPTY}", headers=H)).json()
    assert body["messages"] == []
    r = await client.get("/messages?channel=123", headers=H)
    assert r.status == 404 and (await r.json())["error"] == "unknown_channel"
    r = await client.get("/messages?channel=abc", headers=H)
    assert r.status == 400


async def test_send_publishes_event_and_dedupes_nonce(env):
    client, relay, _ = env
    seq0 = relay.hub.seq
    payload = {"channel": GENERAL, "content": "hello from the N8", "nonce": "n-1"}
    r1 = await client.post("/messages", json=payload, headers=H)
    assert r1.status == 200
    m1 = (await r1.json())["message"]
    assert m1["mine"] and m1["nonce"] == "n-1" and m1["text"] == "hello from the N8"

    # Same nonce again (phone retry after a WLAN drop): same message, no repost, no token spent.
    r2 = await client.post("/messages", json=payload, headers=H)
    assert (await r2.json())["message"]["id"] == m1["id"]

    ev = await (await client.get(f"/events?since={seq0}&epoch={relay.hub.epoch}&channel={GENERAL}&timeout=0", headers=H)).json()
    types = [e["type"] for e in ev["events"]]
    assert types.count("msg") == 1 and "unread" in types


async def test_send_rate_limit_returns_429(env):
    client, *_ = env
    for i in range(2):  # burst of 2 in the fixture
        r = await client.post("/messages", json={"channel": GENERAL, "content": f"m{i}"}, headers=H)
        assert r.status == 200
    r = await client.post("/messages", json={"channel": GENERAL, "content": "spam"}, headers=H)
    body = await r.json()
    assert r.status == 429 and body["error"] == "rate_limited" and body["retry_after"] > 0
    assert int(r.headers["Retry-After"]) >= 1


async def test_typing_shares_send_rate_limit(env):
    client, *_ = env
    # Unknown channel 404s before any token is spent.
    r = await client.post("/typing", json={"channel": "999999999999999999"}, headers=H)
    assert r.status == 404
    for _ in range(2):  # burst of 2 in the fixture
        r = await client.post("/typing", json={"channel": GENERAL}, headers=H)
        assert r.status == 200
    r = await client.post("/typing", json={"channel": GENERAL}, headers=H)
    body = await r.json()
    assert r.status == 429 and body["error"] == "rate_limited" and body["retry_after"] > 0
    # Typing pings draw from the send bucket, so a message right after is limited too.
    r = await client.post("/messages", json={"channel": GENERAL, "content": "hi"}, headers=H)
    assert r.status == 429


async def test_react_and_delete_share_send_rate_limit(env):
    client, *_ = env
    m = (await (await client.post("/messages", json={"channel": GENERAL, "content": "x"}, headers=H)).json())["message"]
    r = await client.post("/react", json={"channel": GENERAL, "message": m["id"], "emoji": "👍"}, headers=H)
    assert r.status == 200  # burst of 2 in the fixture is now spent
    r = await client.post("/delete", json={"channel": GENERAL, "message": m["id"]}, headers=H)
    assert r.status == 429 and (await r.json())["error"] == "rate_limited"
    r = await client.post("/react", json={"channel": GENERAL, "message": m["id"], "emoji": "👍", "on": False}, headers=H)
    assert r.status == 429


async def test_send_validation_and_backend_error(env):
    client, *_ = env
    r = await client.post("/messages", json={"channel": GENERAL, "content": "   "}, headers=H)
    assert r.status == 400 and (await r.json())["error"] == "empty_message"
    r = await client.post("/messages", json={"channel": GENERAL, "content": "x" * 2001}, headers=H)
    assert r.status == 400
    r = await client.post("/messages", data="not json", headers={**H, "Content-Type": "application/json"})
    assert r.status == 400
    r = await client.post("/messages", json={"channel": GENERAL, "content": "/fail", "nonce": "f"}, headers=H)
    assert r.status == 403 and (await r.json())["error"] == "forbidden"


async def test_form_encoded_send_for_old_stacks(env):
    client, *_ = env
    r = await client.post("/messages", data={"channel": GENERAL, "content": "from pys60"}, headers=H)
    assert r.status == 200 and (await r.json())["message"]["text"] == "from pys60"


async def test_longpoll_wakes_on_new_message(env):
    client, relay, backend = env
    seq, epoch = relay.hub.seq, relay.hub.epoch

    async def later():
        await asyncio.sleep(0.2)
        backend._post(int(GENERAL), backend._make(int(GENERAL), 910000000000000001, "ping <@%d>" % ME_ID))

    poster = asyncio.create_task(later())  # held: an unreferenced task can be garbage-collected mid-sleep
    r = await client.get(f"/events?since={seq}&epoch={epoch}&channel={GENERAL}&timeout=5", headers=H)
    ev = await r.json()
    msg = next(e for e in ev["events"] if e["type"] == "msg")
    assert msg["message"]["highlight"] is True
    assert "@you" in msg["message"]["text"]
    unread = next(e for e in ev["events"] if e["type"] == "unread")
    assert unread["unread"] == 1 and unread["mentions"] == 1 and unread["ping"]["author"] == "Aino"
    await poster


async def test_reply_to_my_message_highlights(env):
    client, relay, backend = env
    # my own send first, so the reply can be "to mine"
    r = await client.post("/messages", json={"channel": GENERAL, "content": "my question", "nonce": "n1"}, headers=H)
    mine_id = int((await r.json())["message"]["id"])
    seq, epoch = relay.hub.seq, relay.hub.epoch

    async def later():
        await asyncio.sleep(0.2)
        backend._post(int(GENERAL), backend._make(int(GENERAL), 910000000000000001, "the answer", reply_to=mine_id))

    poster = asyncio.create_task(later())  # held: an unreferenced task can be garbage-collected mid-sleep
    r = await client.get(f"/events?since={seq}&epoch={epoch}&channel={GENERAL}&timeout=5", headers=H)
    msg = next(e for e in (await r.json())["events"] if e["type"] == "msg" and e["message"]["text"] == "the answer")
    assert msg["message"]["highlight"] is True, "a reply to my phone-sent message must highlight"
    assert msg["message"]["reply"]["id"] == str(mine_id)
    await poster


async def test_events_filter_other_channel_bodies(env):
    client, relay, backend = env
    seq, epoch = relay.hub.seq, relay.hub.epoch
    other = 930000000000000002
    backend._post(other, backend._make(other, 910000000000000002, "elsewhere"))
    ev = await (await client.get(f"/events?since={seq}&epoch={epoch}&channel={GENERAL}&timeout=0", headers=H)).json()
    assert [e["type"] for e in ev["events"]] == ["unread"]


async def test_events_reset_on_epoch_mismatch_and_timeout(env):
    client, relay, _ = env
    ev = await (await client.get("/events?since=0&epoch=stale&timeout=0", headers=H)).json()
    assert ev["reset"] is True and ev["epoch"] == relay.hub.epoch
    ev = await (await client.get(f"/events?since={relay.hub.seq}&epoch={relay.hub.epoch}&timeout=0.2", headers=H)).json()
    assert ev["events"] == [] and "reset" not in ev


async def test_mark_read_clears_unread(env):
    client, relay, backend = env
    g = int(GENERAL)
    await client.get(f"/messages?channel={GENERAL}", headers=H)
    for _ in range(3):
        backend._post(g, backend._make(g, 910000000000000003, "unread one"))
    ch = next(c for c in (await (await client.get("/channels?guild=920000000000000001", headers=H)).json())["channels"] if c["id"] == GENERAL)
    assert ch["unread"] == 3 and ch["has_unread"]
    r = await client.post("/read", json={"channel": GENERAL}, headers=H)
    assert (await r.json())["unread"] == 0


async def test_at_name_becomes_real_mention(env):
    client, relay, _ = env
    await client.get(f"/messages?channel={GENERAL}", headers=H)
    r = await client.post("/messages", json={"channel": GENERAL, "content": "hi @aino and @nobody"}, headers=H)
    m = (await r.json())["message"]
    assert m["text"] == "hi @Aino and @nobody"
    assert "<b>@Aino</b>" in m["html"]


async def test_media_rejects_non_discord_urls(env):
    client, *_ = env
    for u in ["http://cdn.discordapp.com/x.png", "https://evil.com/x.png", "https://cdn.discordapp.com.evil.com/a",
              "file:///etc/passwd", "https://169.254.169.254/latest"]:
        r = await client.get("/media", params={"u": u}, headers=H)
        assert r.status == 400, u
    assert allowed_url("https://cdn.discordapp.com/avatars/1/a.png")
    assert allowed_url("https://images-ext-1.discordapp.net/external/x")


async def test_letter_avatar_is_small_jpeg(env):
    client, *_ = env
    r = await client.get("/avatar?name=Aino&s=40", headers=H)
    assert r.status == 200 and r.content_type == "image/jpeg"
    img = Image.open(io.BytesIO(await r.read()))
    assert img.size == (40, 40)


def test_token_bucket():
    t = [0.0]
    b = TokenBucket(2, 1.5, clock=lambda: t[0])
    assert b.take() == 0 and b.take() == 0
    assert b.take() == 1.5
    t[0] = 1.5
    assert b.take() == 0


async def _events(client, relay, seq):
    q = f"/events?since={seq}&epoch={relay.hub.epoch}&channel={GENERAL}&timeout=0"
    return (await (await client.get(q, headers=H)).json())["events"]


async def test_edit_own_message(env):
    client, relay, _ = env
    m = (await (await client.post("/messages", json={"channel": GENERAL, "content": "typo"}, headers=H)).json())["message"]
    seq = relay.hub.seq
    r = await client.post("/edit", json={"channel": GENERAL, "message": m["id"], "content": "fixed"}, headers=H)
    assert r.status == 200
    out = (await r.json())["message"]
    assert out["id"] == m["id"] and out["text"] == "fixed" and out["edited"]
    ev = await _events(client, relay, seq)
    assert [e["message"]["text"] for e in ev if e["type"] == "edit"] == ["fixed"]
    assert relay.store.get(int(m["id"]))["text"] == "fixed"


async def test_edit_and_delete_refuse_other_peoples_messages(env):
    client, relay, _ = env
    body = await (await client.get(f"/messages?channel={GENERAL}&limit=50", headers=H)).json()
    theirs = next(m for m in body["messages"] if not m["mine"])
    r = await client.post("/edit", json={"channel": GENERAL, "message": theirs["id"], "content": "x"}, headers=H)
    assert r.status == 403 and (await r.json())["error"] == "not_yours"
    r = await client.post("/delete", json={"channel": GENERAL, "message": theirs["id"]}, headers=H)
    assert r.status == 403
    r = await client.post("/delete", json={"channel": GENERAL, "message": "1"}, headers=H)
    assert r.status == 404
    r = await client.post("/edit", json={"channel": GENERAL, "content": "x"}, headers=H)
    assert r.status == 400


async def test_delete_own_message(env):
    client, relay, backend = env
    m = (await (await client.post("/messages", json={"channel": GENERAL, "content": "oops"}, headers=H)).json())["message"]
    seq = relay.hub.seq
    r = await client.post("/delete", json={"channel": GENERAL, "message": m["id"]}, headers=H)
    assert r.status == 200
    assert [e["id"] for e in await _events(client, relay, seq) if e["type"] == "del"] == [m["id"]]
    assert relay.store.get(int(m["id"])) is None
    assert all(x["id"] != m["id"] for x in backend._history[int(GENERAL)])


async def test_reactions_add_remove_and_others(env):
    client, relay, _ = env
    body = await (await client.get(f"/messages?channel={GENERAL}&limit=5", headers=H)).json()
    mid = body["messages"][-1]["id"]
    seq = relay.hub.seq
    r = await client.post("/react", json={"channel": GENERAL, "message": mid, "emoji": "👍"}, headers=H)
    assert r.status == 200
    ev = [e for e in await _events(client, relay, seq) if e["type"] == "edit"]
    assert ev[-1]["message"]["reactions"] == [{"key": "👍", "label": ":thumbs_up:", "n": 1, "me": True}]
    assert not ev[-1]["message"]["edited"], "a reaction is not an edit"

    # Someone else adds the same emoji, then a custom one; our echo is not counted twice.
    from symrelay.render import reaction
    relay.ingest_reaction(int(GENERAL), int(mid), reaction("👍", None, 1, False), 1, False)
    relay.ingest_reaction(int(GENERAL), int(mid), reaction("👍", None, 1, False), 1, True)
    relay.ingest_reaction(int(GENERAL), int(mid), reaction("pepe", 42, 1, False), 1, False)
    rx = relay.store.get(int(mid))["reactions"]
    assert [(x["key"], x["n"], x["me"]) for x in rx] == [("👍", 2, True), ("pepe:42", 1, False)]

    r = await client.post("/react", json={"channel": GENERAL, "message": mid, "emoji": "👍", "on": False}, headers=H)
    assert r.status == 200
    rx = relay.store.get(int(mid))["reactions"]
    assert [(x["key"], x["n"], x["me"]) for x in rx] == [("👍", 1, False), ("pepe:42", 1, False)]

    relay.ingest_reaction_clear(int(GENERAL), int(mid), "pepe:42")
    assert [x["key"] for x in relay.store.get(int(mid))["reactions"]] == ["👍"]
    relay.ingest_reaction_clear(int(GENERAL), int(mid))
    assert relay.store.get(int(mid))["reactions"] == []


async def test_form_reaction_removal_is_persisted_in_demo_history(env):
    client, relay, backend = env
    page = await (await client.get(f"/messages?channel={GENERAL}", headers=H)).json()
    mid, newer = (msg["id"] for msg in page["messages"][:2])
    fields = {"channel": GENERAL, "message": mid, "emoji": "👍"}

    assert (await client.post("/react", data=fields, headers=H)).status == 200
    older = await backend.history(int(GENERAL), 1, before=int(newer))
    assert older[0]["id"] == mid
    assert older[0]["reactions"] == [{"key": "👍", "label": ":thumbs_up:", "n": 1, "me": True}]

    assert (await client.post("/react", data={**fields, "on": "false"}, headers=H)).status == 200
    assert relay.store.get(int(mid))["reactions"] == []
    older = await backend.history(int(GENERAL), 1, before=int(newer))
    assert older[0]["reactions"] == []


async def test_react_validates_the_emoji(env):
    client, *_ = env
    body = await (await client.get(f"/messages?channel={GENERAL}&limit=5", headers=H)).json()
    mid = body["messages"][-1]["id"]
    for bad in ["", "../../users/@me", "a/b", "x" * 40, "name:notanid"]:
        r = await client.post("/react", json={"channel": GENERAL, "message": mid, "emoji": bad}, headers=H)
        assert r.status == 400, bad
    r = await client.post("/react", json={"channel": GENERAL, "message": "1", "emoji": "👍"}, headers=H)
    assert r.status == 404


async def test_own_messages_carry_editable_raw_and_shortcodes_become_emoji(env):
    client, relay, backend = env
    sent = []
    real_send = backend.send

    async def spy(channel_id, content, nonce, reply_to):
        sent.append(content)
        return await real_send(channel_id, content, nonce, reply_to)

    backend.send = spy
    r = await client.post("/messages", json={"channel": GENERAL, "content": ":thumbs_up: at 12:30:45 :nope:"}, headers=H)
    m = (await r.json())["message"]
    assert sent == ["👍 at 12:30:45 :nope:"]
    assert m["raw"] == ":thumbs_up: at 12:30:45 :nope:"
    body = await (await client.get(f"/messages?channel={GENERAL}&limit=50", headers=H)).json()
    assert all("raw" not in x for x in body["messages"] if not x["mine"])


async def test_set_status(env):
    client, relay, backend = env
    seq = relay.hub.seq
    r = await client.post("/status", json={"status": "dnd"}, headers=H)
    assert r.status == 200 and (await r.json())["status"] == "dnd"
    assert backend.me()["status"] == "dnd"
    body = await (await client.get("/bootstrap", headers=H)).json()
    assert body["me"]["status"] == "dnd"
    ev = await _events(client, relay, seq)
    assert [e["status"] for e in ev if e["type"] == "presence"] == ["dnd"]
    r = await client.post("/status", json={"status": "away"}, headers=H)
    assert r.status == 400 and (await r.json())["error"] == "bad_status"


async def test_mentions_inbox_newest_first_with_where(env):
    client, relay, backend = env
    gen, dm = int(GENERAL), 940000000000000001
    uid = next(iter(backend._history[gen][0:1]))["author"]["id"]
    a = backend._make(gen, int(uid), "hey <@" + str(ME_ID) + "> look")
    backend._post(gen, a)
    b = backend._make(dm, 910000000000000001, "psst")
    backend._post(dm, b)
    body = await (await client.get("/mentions?limit=2", headers=H)).json()
    ids = [m["id"] for m in body["messages"]]
    assert ids == [b["id"], a["id"]] and body["more"]
    assert body["messages"][0]["where"] == "@Aino"
    assert body["messages"][1]["where"] == "#general · Nokia Nostalgia"
    older = await (await client.get("/mentions?before=" + a["id"], headers=H)).json()
    assert all(int(m["id"]) < int(a["id"]) for m in older["messages"])
    assert body["next"] == a["id"]


async def test_mentions_next_skips_past_hidden_channels(env):
    client, _, backend = env
    shown = backend._make(int(GENERAL), 910000000000000001, "<@" + str(ME_ID) + "> hi")
    hidden_id = int(shown["id"]) + 1
    hidden = SimpleNamespace(id=hidden_id, channel=SimpleNamespace(id=123))
    visible = SimpleNamespace(id=int(shown["id"]), channel=SimpleNamespace(id=int(GENERAL)))

    async def recent_mentions(limit, before):
        for item in [m for m in (hidden, visible) if m.id < getattr(before, "id", hidden_id + 1)][:limit]:
            yield item

    bridge = SimpleNamespace(
        client=SimpleNamespace(recent_mentions=recent_mentions,
                               get_channel=lambda cid: cid if cid == int(GENERAL) else None),
        _readable=lambda _: True, render=lambda _: shown,
    )

    async def mentions(before, limit):
        return await Bridge.mentions(bridge, before, limit)

    backend.mentions = mentions
    body = await (await client.get("/mentions?limit=1", headers=H)).json()
    assert body == {"messages": [], "more": True, "next": str(hidden_id)}
    older = await (await client.get(f"/mentions?limit=2&before={hidden_id}", headers=H)).json()
    assert [m["id"] for m in older["messages"]] == [shown["id"]]
    assert not older["more"] and older["next"] == shown["id"]


async def test_pins(env):
    client, relay, backend = env
    body = await (await client.get(f"/pins?channel={GENERAL}", headers=H)).json()
    assert body["channel"] == GENERAL
    assert [m["id"] for m in body["messages"]] == list(reversed(backend._pinned[int(GENERAL)]))
    r = await client.get("/pins?channel=123", headers=H)
    assert r.status == 404
    r = await client.get("/pins", headers=H)
    assert r.status == 400


async def test_forward(env):
    client, relay, backend = env
    src = await backend.send_photo(int(GENERAL), "original caption", None, None, b"demo photo", "photo.jpg")
    body = {"channel": GENERAL, "message": src["id"], "to": EMPTY, "nonce": "fwd-1"}
    r = await client.post("/forward", json=body, headers=H)
    assert r.status == 200
    msg = (await r.json())["message"]
    assert msg["channel"] == EMPTY and msg["mine"] and "raw" not in msg
    assert msg["text"] == src["text"]
    assert msg["attachments"] == src["attachments"]
    assert msg["html"].startswith('<font color="#949ba4"><i>Forwarded</i></font>')
    # The same nonce again is the same forward, not a second one.
    again = await (await client.post("/forward", json=body, headers=H)).json()
    assert again["message"]["id"] == msg["id"]
    assert sum(1 for m in backend._history[int(EMPTY)] if m["id"] == msg["id"]) == 1
    # Forwarding a forward passes the original on under one label, not two.
    again2 = await (await client.post("/forward", json={"channel": EMPTY, "message": msg["id"], "to": GENERAL,
                                                       "nonce": "fwd-4"}, headers=H)).json()
    assert again2["message"]["html"] == msg["html"]
    relay.bucket.tokens = relay.bucket.capacity  # the checks below are about refusals, not the limit
    bad = dict(body, to="123", nonce="fwd-2")
    assert (await client.post("/forward", json=bad, headers=H)).status == 404
    gone = dict(body, message="1", nonce="fwd-3")
    assert (await client.post("/forward", json=gone, headers=H)).status == 404
    assert (await client.post("/forward", json={"channel": GENERAL}, headers=H)).status == 400


async def test_forward_and_send_share_rate_limit(env):
    client, _, backend = env
    src = backend._history[int(GENERAL)][-1]
    body = {"channel": GENERAL, "message": src["id"], "to": EMPTY, "nonce": "shared-limit"}

    first = await client.post("/forward", json=body, headers=H)
    assert first.status == 200
    forwarded = (await first.json())["message"]

    sent = await client.post("/messages", json={"channel": GENERAL, "content": "ordinary send"}, headers=H)
    assert sent.status == 200
    retry = await client.post("/forward", json=body, headers=H)
    assert retry.status == 200
    assert (await retry.json())["message"] == forwarded

    limited = await client.post("/forward", json=dict(body, nonce="new-forward"), headers=H)
    assert limited.status == 429
    error = await limited.json()
    assert error["error"] == "rate_limited" and error["retry_after"] > 0
    assert [m["id"] for m in backend._history[int(EMPTY)]] == [forwarded["id"]]


async def test_emojis(env):
    client, relay, backend = env
    body = await (await client.get(f"/emojis?channel={GENERAL}", headers=H)).json()
    assert body == {"channel": GENERAL, "emojis": [
        {"key": "n8:950000000000000002", "label": ":n8:", "animated": False},
        {"key": "nokia_tune:950000000000000001", "label": ":nokia_tune:", "animated": False},
        {"key": "spinning_snake:950000000000000003", "label": ":spinning_snake:", "animated": True},
    ]}
    dm = await (await client.get("/emojis?channel=940000000000000001", headers=H)).json()
    assert dm["emojis"] == []
    assert (await client.get("/emojis?channel=123", headers=H)).status == 404
    assert (await client.get("/emojis", headers=H)).status == 400


def _jpeg(size=(64, 48), exif: bytes | None = None) -> bytes:
    buf = io.BytesIO()
    img = Image.new("RGB", size, (200, 30, 30))
    if exif is not None:
        img.save(buf, "JPEG", exif=exif)
    else:
        img.save(buf, "JPEG")
    return buf.getvalue()


def _form(fields: dict, data: bytes | None, filename="photo.jpg"):
    import aiohttp
    form = aiohttp.MultipartWriter("form-data")
    for k, v in fields.items():
        form.append(v).set_content_disposition("form-data", name=k)
    if data is not None:
        part = form.append(data, {"Content-Type": "image/jpeg"})
        part.set_content_disposition("form-data", name="file", filename=filename)
    return form


async def test_upload_photo_posts_and_strips_exif(env):
    client, relay, backend = env
    ex = Image.Exif()
    ex[0x010F] = "Nokia"          # Make
    ex[0x8825] = {2: (60.0, 10.0, 0.0)}  # GPS info (latitude)
    data = _jpeg(exif=ex.tobytes())
    r = await client.post("/upload", data=_form({"channel": GENERAL, "content": "look :fire:", "nonce": "n1"}, data),
                          headers=H)
    assert r.status == 200, await r.text()
    msg = (await r.json())["message"]
    assert msg["mine"] and msg["text"] == "look :fire:" and msg["attachments"][0]["name"] == "photo.jpg"
    sent = backend.last_photo
    with Image.open(io.BytesIO(sent)) as im:
        assert im.format == "JPEG" and not im.info.get("exif")
    # the same nonce again: the same message, nothing posted twice
    before = len(backend._history[int(GENERAL)])
    r = await client.post("/upload", data=_form({"channel": GENERAL, "nonce": "n1"}, data), headers=H)
    assert (await r.json())["message"]["id"] == msg["id"]
    assert len(backend._history[int(GENERAL)]) == before


async def test_upload_clean_jpeg_passes_through(env):
    client, relay, backend = env
    data = _jpeg()
    r = await client.post("/upload", data=_form({"channel": GENERAL}, data), headers=H)
    assert r.status == 200
    assert backend.last_photo == data


async def test_upload_refusals(env):
    client, relay, backend = env
    r = await client.post("/upload", data=_form({"channel": GENERAL}, b"not a picture"), headers=H)
    assert r.status == 400 and (await r.json())["error"] == "bad_photo"
    r = await client.post("/upload", data=_form({"channel": GENERAL}, None), headers=H)
    assert r.status == 400 and (await r.json())["error"] == "missing_param"
    r = await client.post("/upload", data=_form({"channel": GENERAL}, b"\xff" * (1024 * 1024 + 10)), headers=H)
    assert r.status == 413
    r = await client.post("/upload", data=_form({"channel": "123"}, _jpeg()), headers=H)
    assert r.status == 404
    r = await client.post("/upload", json={"channel": GENERAL}, headers=H)
    assert r.status == 400 and (await r.json())["error"] == "bad_upload"
    r = await client.post("/upload", data=_form({"channel": GENERAL, "evil": "x"}, _jpeg()), headers=H)
    assert r.status == 400
    r = await client.post("/upload", data=_form({"channel": GENERAL}, _jpeg()))
    assert r.status == 401
    gif = io.BytesIO()
    Image.new("RGB", (4, 4)).save(gif, "GIF")
    r = await client.post("/upload", data=_form({"channel": GENERAL}, gif.getvalue()), headers=H)
    assert r.status == 400 and (await r.json())["error"] == "bad_photo"


async def test_upload_admission_skips_processing_retries_and_rate_limits(env, monkeypatch):
    from symrelay import core

    _, relay, _ = env
    seen = []
    monkeypatch.setattr(core, "clean_photo", lambda data: seen.append(data) or data)
    cid = int(GENERAL)
    first = await relay.send_photo(cid, "", "same", None, b"first")
    retry = await relay.send_photo(cid, "", "same", None, b"retry")
    assert retry == first
    await relay.send_photo(cid, "", "next", None, b"second")
    with pytest.raises(core.RateLimited):
        await relay.send_photo(cid, "", "limited", None, b"third")
    assert seen == [b"first", b"second"]


async def test_upload_cannot_dispatch_after_session_reset(env, monkeypatch):
    from symrelay import core

    _, relay, backend = env
    cid = int(GENERAL)
    original = len(backend._history[cid])

    async def reset_during_preparation(fn, data):
        relay.reset_session()
        return data

    monkeypatch.setattr(core.asyncio, "to_thread", reset_during_preparation)
    with pytest.raises(BackendError, match="sign-in changed"):
        await relay.send_photo(cid, "", "old", None, b"photo")
    assert len(backend._history[cid]) == original


async def test_upload_removes_xmp_and_demo_caption_edit_preserves_attachment(env):
    _, relay, backend = env
    xmp = b"http://ns.adobe.com/xap/1.0/\0<x:xmpmeta>private</x:xmpmeta>"
    jpeg = _jpeg()
    photo = jpeg[:2] + b"\xff\xe1" + (len(xmp) + 2).to_bytes(2, "big") + xmp + jpeg[2:]
    cid = int(GENERAL)
    sent = await relay.send_photo(cid, "caption", None, None, photo)
    assert xmp not in backend.last_photo
    mid = int(sent["id"])
    edited = await relay.edit(cid, mid, "new caption")
    assert edited["attachments"] == sent["attachments"]
    assert relay.store.get(mid) == edited
    assert backend._find(cid, mid) == edited


async def test_gif_proxy_only_known_hosts(env):
    client, *_ = env
    for u in ("https://example.com/a.gif", "http://media.tenor.com/x/a.gif", "https://media.tenor.com/x/a.mp4"):
        r = await client.get("/gif", params={"u": u}, headers=H)
        assert r.status == 400, u
    # Tenor stills are fine for /media (GIF picker previews), other hosts are not.
    from symrelay.media import allowed_media_url
    assert allowed_media_url("https://media.tenor.com/abcAAAAe/x.png")
    assert not allowed_media_url("https://tenor.com.evil.net/x.png")


def test_media_allows_only_the_pinned_twemoji_pictures():
    from symrelay.media import allowed_media_url
    base = "https://cdn.jsdelivr.net/gh/jdecked/twemoji@17.0.3/assets/72x72/"
    assert allowed_media_url(base + "1f44d.png")
    assert allowed_media_url(base + "1f468-200d-1f4bb.png")       # a ZWJ sequence
    for u in (base + "1f44d.png\n",                                  # `$` would let this in
              base + "1f44d.png?x=1",
              base + "../../x.png",
              base + "1F44D.png",
              "http://cdn.jsdelivr.net/gh/jdecked/twemoji@17.0.3/assets/72x72/1f44d.png",
              "https://cdn.jsdelivr.net/gh/jdecked/twemoji@17.0.2/assets/72x72/1f44d.png",
              "https://cdn.jsdelivr.net/gh/someone/else@1/assets/72x72/1f44d.png",
              "https://cdn.jsdelivr.net.evil.net/gh/jdecked/twemoji@17.0.3/assets/72x72/1f44d.png"):
        assert not allowed_media_url(u), u


async def test_media_serves_pinned_twemoji_at_the_reaction_bar_size(env, monkeypatch):
    client, *_ = env
    base = "https://cdn.jsdelivr.net/gh/jdecked/twemoji@17.0.3/assets/"
    emoji_url = base + "72x72/1f991.png"
    jpeg = _jpeg()
    requests = []

    async def fake_image(self, url, size, circle):
        requests.append((url, size, circle))
        return jpeg

    monkeypatch.setattr(MediaCache, "image", fake_image)
    response = await client.get("/media", params={"u": emoji_url, "s": "32"}, headers=H)
    assert response.status == 200
    assert response.content_type == "image/jpeg"
    assert await response.read() == jpeg

    # jsDelivr also serves these assets, but the reaction bar only needs 72x72 PNGs.
    for other_asset in ("svg/1f991.svg", "72x72/1f991.webp"):
        response = await client.get("/media", params={"u": base + other_asset, "s": "32"}, headers=H)
        assert response.status == 400

    assert requests == [(emoji_url, 32, False)]


async def test_gif_search_for_the_picker(env):
    client, *_ = env
    body = await (await client.get("/gifs", params={"q": "  happy   cat "}, headers=H)).json()
    assert body["query"] == "happy cat" and len(body["gifs"]) == 3
    g = body["gifs"][0]
    assert g["url"].startswith("https://tenor.com/view/")
    assert g["preview"].startswith("/media?s=112&u=") and g["src"].startswith("/gif?s=200&u=")
    assert "AAAAM" in g["src"]   # the small rendition, not the full GIF


@pytest.mark.skipif(not __import__("shutil").which("ffmpeg"), reason="ffmpeg missing")
async def test_voice_recording_becomes_a_voice_message(env, tmp_path):
    import subprocess

    from aiohttp import FormData

    client, relay, backend = env
    rec = tmp_path / "rec.m4a"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=f=300:d=1.5", "-c:a", "aac", str(rec)],
                   check=True)

    def form(nonce):
        f = FormData()
        f.add_field("channel", GENERAL)
        f.add_field("nonce", nonce)
        f.add_field("file", rec.read_bytes(), filename="voice.m4a", content_type="audio/mp4")
        return f

    r = await client.post("/voice", data=form("v1"), headers=H)
    body = await r.json()
    assert r.status == 200, body
    ogg, secs, wave = backend.last_voice
    assert ogg[:4] == b"OggS" and 1.3 < secs < 1.7 and len(wave) > 10
    assert body["message"]["voice"]["secs"] == 2 and body["message"]["text"] == ""
    # Same nonce again: no second voice message.
    backend.last_voice = None
    r = await client.post("/voice", data=form("v1"), headers=H)
    assert r.status == 200 and backend.last_voice is None
    # Not audio at all.
    bad = FormData()
    bad.add_field("channel", GENERAL)
    bad.add_field("file", b"not audio", filename="x.m4a")
    r = await client.post("/voice", data=bad, headers=H)
    assert r.status == 400 and (await r.json())["error"] == "bad_audio"


async def test_voice_playback_only_from_discord(env):
    client, *_ = env
    r = await client.get("/voice", params={"u": "https://example.com/a.ogg"}, headers=H)
    assert r.status == 400


def test_voice_mapping():
    import base64

    from symrelay.render import message_voice

    v = message_voice([{"filename": "voice-message.ogg", "content_type": "audio/ogg", "duration_secs": 2.5,
                        "url": "https://cdn.discordapp.com/x/voice-message.ogg",
                        "waveform": base64.b64encode(bytes([0, 255] * 20)).decode()}])
    assert v["opus"] and v["secs"] == 3 and len(v["wave"]) == 40 and set(v["wave"]) == {"1", "9"}
    assert v["src"] == "/voice?u=https%3A%2F%2Fcdn.discordapp.com%2Fx%2Fvoice-message.ogg"
    m4a = message_voice([{"filename": "v.m4a", "content_type": "audio/mp4", "url": "https://cdn.discordapp.com/v.m4a"}])
    assert m4a["opus"] is False and m4a["wave"] == ""
    assert message_voice([{"filename": "a.png", "content_type": "image/png", "url": "https://cdn.discordapp.com/a"}]) is None


async def test_mark_unread_from_rewinds_marker_and_acks_discord(env):
    client, relay, backend = env
    g = int(GENERAL)
    await client.get(f"/messages?channel={GENERAL}", headers=H)
    for _ in range(4):
        backend._post(g, backend._make(g, 910000000000000003, "unread one"))
    r = await client.post("/read", json={"channel": GENERAL}, headers=H)
    assert (await r.json())["unread"] == 0
    newest = max(int(m["id"]) for m in backend._history[g])
    r = await client.post("/unread-from", json={"channel": GENERAL, "message_id": newest}, headers=H)
    body = await r.json()
    assert r.status == 200 and body["channel"] == GENERAL
    assert body["unread"] == 1 and body["has_unread"] is True
    # the marker moved to the message before `newest`, and Discord got the same ack
    assert relay.store.last_read(g) == newest - 1
    assert backend.last_unread_ack == (g, newest - 1)
    # without a message_id it marks from the newest known message
    r = await client.post("/unread-from", json={"channel": GENERAL}, headers=H)
    assert r.status == 200
    r = await client.post("/unread-from", json={"channel": 424242}, headers=H)
    assert r.status == 404


async def test_threads_listing_and_forum_posts(env):
    client, relay, backend = env
    relay.read_bucket.interval = 0.001  # this test exercises content, not the limiter
    # guild-wide: active threads only, with unread merged in
    r = await client.get("/threads?guild=920000000000000001", headers=H)
    body = await r.json()
    assert r.status == 200 and body["guild"] == "920000000000000001"
    assert {t["kind"] for t in body["threads"]} == {"thread"}
    t0 = body["threads"][0]
    assert t0["parent"] == "930000000000000001" and t0["replies"] > 0
    assert "unread" in t0 and "has_unread" in t0
    # per-channel: active vs archived
    r = await client.get("/threads?channel=930000000000000001", headers=H)
    assert [t["name"] for t in (await r.json())["threads"]] == ["N8 firmware leak discussion"]
    r = await client.get("/threads?channel=930000000000000001&archived=1", headers=H)
    # archived view lists the archived thread (like Discord's /threads/archived/public)
    assert [t["name"] for t in (await r.json())["threads"]] == ["old Belle vs Anna"]
    # forum posts with tags, filter, paging fields
    r = await client.get("/forum?channel=930000000000000015", headers=H)
    body = await r.json()
    assert r.status == 200 and len(body["posts"]) == 3
    assert all(p["kind"] == "forum_post" for p in body["posts"])
    names = {t["id"]: t["name"] for t in body["tags"]}
    assert names["960000000000000001"] == "announcement"
    assert body["posts"][0]["tags"][0]["name"] in ("announcement", "bug", "showcase")
    assert body["more"] is False and body["next"] is None
    r = await client.get("/forum?channel=930000000000000015&tag=960000000000000002", headers=H)
    posts = (await r.json())["posts"]
    assert len(posts) == 1 and posts[0]["name"] == "Anna update bricked my N8"
    assert (await client.get("/forum?channel=930000000000000001", headers=H)).status == 404
    # thread messages: same shape as /messages
    tid = 935000000000000001
    r = await client.get(f"/thread/messages?channel={tid}", headers=H)
    body = await r.json()
    assert body["channel"] == str(tid) and len(body["messages"]) == 12
    # unread works on a thread channel: new message -> unread, read -> clear
    backend._post(tid, backend._make(tid, 910000000000000003, "thread ping"))
    r = await client.get(f"/thread/messages?channel={tid}", headers=H)
    r = await client.get("/threads?channel=930000000000000001", headers=H)
    row = next(t for t in (await r.json())["threads"] if t["id"] == str(tid))
    assert row["unread"] == 1 and row["has_unread"] is True
    r = await client.post("/read", json={"channel": tid}, headers=H)
    assert (await r.json())["unread"] == 0


async def test_threads_and_forum_are_rate_limited(env):
    client, *_ = env
    assert (await client.get("/threads?guild=920000000000000001", headers=H)).status == 200
    assert (await client.get("/threads?guild=920000000000000001", headers=H)).status == 200
    r = await client.get("/threads?guild=920000000000000001", headers=H)
    assert r.status == 429 and (await r.json())["error"] == "rate_limited"
    r = await client.get("/forum?channel=930000000000000015", headers=H)
    assert r.status == 429


async def test_attachment_download_streams_with_name_and_limits(env):
    client, relay, backend = env
    relay.read_bucket.interval = 0.001
    await client.get(f"/messages?channel={GENERAL}", headers=H)
    pdf = next(m for m in backend._history[int(GENERAL)] if m.get("attachments"))
    r = await client.get(f"/attachment?channel={GENERAL}&msg={pdf['id']}&idx=0", headers=H)
    assert r.status == 200
    assert r.headers["Content-Type"] == "application/pdf"
    assert "changelog.pdf" in r.headers["X-File-Name"]
    assert b"%PDF-1.4" in await r.read()
    # unknown message / attachment index
    assert (await client.get(f"/attachment?channel={GENERAL}&msg=424242&idx=0", headers=H)).status == 404
    assert (await client.get(f"/attachment?channel={GENERAL}&msg={pdf['id']}&idx=9", headers=H)).status == 404
    # declared size over the 25 MiB cap -> 413; off-CDN url -> 400
    big = backend._make(int(GENERAL), 910000000000000003, "big", ts=None, extra={"attachments": [
        {"name": "huge.zip", "size": 30 * 1024 * 1024, "image": False, "w": None, "h": None, "thumb": None,
         "url": "https://cdn.discordapp.com/attachments/9/9/huge.zip"}]})
    backend._post(int(GENERAL), big)
    assert (await client.get(f"/attachment?channel={GENERAL}&msg={big['id']}&idx=0", headers=H)).status == 413
    evil = backend._make(int(GENERAL), 910000000000000003, "evil", ts=None, extra={"attachments": [
        {"name": "x.txt", "size": 10, "image": False, "w": None, "h": None, "thumb": None,
         "url": "https://evil.example/x.txt"}]})
    backend._post(int(GENERAL), evil)
    assert (await client.get(f"/attachment?channel={GENERAL}&msg={evil['id']}&idx=0", headers=H)).status == 400
    # rate limited like the other listing calls
    relay.read_bucket.interval = 2.0
    relay.read_bucket.tokens = 2
    assert (await client.get(f"/attachment?channel={GENERAL}&msg={pdf['id']}&idx=0", headers=H)).status == 200
    assert (await client.get(f"/attachment?channel={GENERAL}&msg={pdf['id']}&idx=0", headers=H)).status == 200
    assert (await client.get(f"/attachment?channel={GENERAL}&msg={pdf['id']}&idx=0", headers=H)).status == 429


async def test_search_profile_and_dm_open(env):
    client, relay, backend = env
    relay.search_bucket.interval = 0.001
    await client.get(f"/messages?channel={GENERAL}", headers=H)  # seed history
    # search: substring over the demo history, channel scope
    r = await client.get(f"/search?q=nokia&channel={GENERAL}", headers=H)
    assert r.status == 200
    d = await r.json()
    assert d["q"] == "nokia" and d["channel"] == GENERAL
    assert d["total"] >= 1 and len(d["messages"]) == d["total"]
    assert all("nokia" in m["text"].lower() for m in d["messages"])
    assert d["next"] is None
    # cursor paging
    r = await client.get(f"/search?q=nokia&channel={GENERAL}&cursor=1", headers=H)
    d2 = await r.json()
    assert len(d2["messages"]) == max(0, d["total"] - 1)
    # guild scope + author filter
    r = await client.get("/search?q=nokia&guild=920000000000000001", headers=H)
    assert (await r.json())["guild"] == "920000000000000001"
    r = await client.get(f"/search?q=nokia&channel={GENERAL}&author=910000000000000001", headers=H)
    d3 = await r.json()
    assert all(m["author"]["id"] == "910000000000000001" for m in d3["messages"])
    # validation
    assert (await client.get(f"/search?q=&channel={GENERAL}", headers=H)).status == 400
    assert (await client.get("/search?q=x", headers=H)).status == 400
    assert (await client.get("/search?q=x&channel=424242", headers=H)).status == 404
    assert (await client.get(f"/search?q=x&channel={GENERAL}&has=bad;rm", headers=H)).status == 400
    # search bucket: burst 1, then 429
    relay.search_bucket.interval = 2.0
    relay.search_bucket.tokens = 1
    assert (await client.get(f"/search?q=nokia&channel={GENERAL}", headers=H)).status == 200
    r = await client.get(f"/search?q=nokia&channel={GENERAL}", headers=H)
    assert r.status == 429 and (await r.json())["error"] == "rate_limited"
    # profile
    relay.read_bucket.interval = 0.001
    r = await client.get("/user?id=910000000000000001&guild=920000000000000001", headers=H)
    assert r.status == 200
    p = await r.json()
    assert p["id"] == "910000000000000001" and p["name"] == "Aino"
    assert p["guild"] == "920000000000000001"
    assert isinstance(p["roles"], list) and isinstance(p["mutual"], list) and len(p["mutual"]) >= 1
    assert p["avatar"].startswith("/avatar")  # demo: letter avatar
    assert (await client.get("/user?id=999999999999999999", headers=H)).status == 404
    assert (await client.get("/user", headers=H)).status == 400
    # dm/open: existing demo DM with Aino
    relay.bucket.interval = 0.001
    r = await client.post("/dm/open", json={"user": 910000000000000001}, headers=H)
    assert r.status == 200
    ch = (await r.json())["channel"]
    assert ch["id"] == "940000000000000001" and ch["kind"] == "dm" and ch["name"] == "Aino"
    assert "unread" in ch and "last_message_id" not in ch
    # unknown user, missing param, send-bucket limit
    assert (await client.post("/dm/open", json={"user": 999999999999999999}, headers=H)).status == 404
    assert (await client.post("/dm/open", json={}, headers=H)).status == 400
    relay.bucket.interval = 2.0
    relay.bucket.tokens = 1
    assert (await client.post("/dm/open", json={"user": 910000000000000002}, headers=H)).status == 200
    r = await client.post("/dm/open", json={"user": 910000000000000002}, headers=H)
    assert r.status == 429


async def test_synced_mutes_read_and_write(env):
    client, relay, backend = env
    relay.read_bucket.interval = 0.001
    # read: demo has guild 920000000000000002 and channel 930000000000000003 muted
    r = await client.get("/settings/mutes", headers=H)
    assert r.status == 200
    d = await r.json()
    assert d["guilds"]["920000000000000002"]["muted"] is True
    assert d["channels"]["930000000000000003"]["muted"] is True
    assert "920000000000000001" not in d["guilds"]
    # write a guild mute
    relay.bucket.interval = 0.001
    r = await client.post("/settings/mute", json={"id": 920000000000000001, "kind": "guild", "on": True}, headers=H)
    assert r.status == 200 and (await r.json()) == {"kind": "guild", "id": "920000000000000001", "muted": True}
    r = await client.get("/settings/mutes", headers=H)
    assert (await r.json())["guilds"]["920000000000000001"]["muted"] is True
    # unmute it again
    r = await client.post("/settings/mute", json={"id": 920000000000000001, "kind": "guild", "on": False}, headers=H)
    assert (await r.json())["muted"] is False
    r = await client.get("/settings/mutes", headers=H)
    assert "920000000000000001" not in (await r.json())["guilds"]
    # channel override (guild comes from the channel)
    r = await client.post("/settings/mute",
                          json={"id": 930000000000000001, "kind": "channel", "guild": 920000000000000001, "on": True},
                          headers=H)
    assert r.status == 200 and (await r.json())["kind"] == "channel"
    r = await client.get("/settings/mutes", headers=H)
    assert (await r.json())["channels"]["930000000000000001"]["muted"] is True
    # validation + send-bucket limit
    assert (await client.post("/settings/mute", json={"id": 920000000000000001, "kind": "weird", "on": True}, headers=H)).status == 400
    assert (await client.post("/settings/mute", json={"kind": "guild", "on": True}, headers=H)).status == 400
    assert (await client.post("/settings/mute", json={"id": 424242, "kind": "channel", "guild": 920000000000000001, "on": True}, headers=H)).status == 404
    relay.bucket.interval = 2.0
    relay.bucket.tokens = 1
    assert (await client.post("/settings/mute", json={"id": 920000000000000001, "kind": "guild", "on": True}, headers=H)).status == 200
    r = await client.post("/settings/mute", json={"id": 920000000000000001, "kind": "guild", "on": True}, headers=H)
    assert r.status == 429 and (await r.json())["error"] == "rate_limited"


async def test_health_hygiene_fields(env):
    client, relay, backend = env
    r = await client.get("/health", headers=H)
    assert r.status == 200
    d = await r.json()
    assert d["ok"] is True
    for k in ("proto", "uptime", "ffmpeg", "gateway_connected", "last_event_age", "seq", "epoch"):
        assert k in d, k
    assert d["proto"] >= 2
    assert d["gateway_connected"] is False   # demo backend has no gateway
    assert d["last_event_age"] >= 0


async def test_events_longpoll_cap_answers_429(env, monkeypatch):
    import symrelay.hub as hubmod
    monkeypatch.setattr(hubmod, "MAX_WAITERS", 1)
    client, relay, *_ = env
    url = "/events?since=%d&epoch=%s&timeout=30" % (relay.hub.seq, relay.hub.epoch)
    parked = asyncio.create_task(client.get(url, headers=H))
    await asyncio.sleep(0.2)               # the first long-poll is parked in hub.wait
    r = await client.get(url, headers=H)
    assert r.status == 429 and (await r.json())["error"] == "busy"
    parked.cancel()
    with pytest.raises(asyncio.CancelledError):
        await parked


async def test_every_response_carries_nosniff(env):
    client, *_ = env
    r = await client.get("/health")
    assert r.status == 200 and r.headers["X-Content-Type-Options"] == "nosniff"
    r = await client.get("/guilds", headers=H)
    assert r.status == 200 and r.headers["X-Content-Type-Options"] == "nosniff"
    r = await client.get("/guilds")                   # 401 answered by the middleware itself
    assert r.status == 401 and r.headers["X-Content-Type-Options"] == "nosniff"
    r = await client.get("/no-such-route", headers=H)  # 404 raised as HTTPException inside
    assert r.status == 404 and r.headers["X-Content-Type-Options"] == "nosniff"


FORUM = "930000000000000015"


async def test_new_forum_post_and_thread_on_a_message(env):
    client, relay, backend = env
    r = await client.post("/thread/new", headers=H, json={
        "channel": FORUM, "name": "  A   new post ", "content": "hello", "tag": "960000000000000002", "nonce": "n1"})
    assert r.status == 200
    row = (await r.json())["thread"]
    assert row["kind"] == "forum_post" and row["name"] == "A new post" and row["parent"] == FORUM
    assert [t["id"] for t in row["tags"]] == ["960000000000000002"]
    page = await (await client.get(f"/messages?channel={row['id']}", headers=H)).json()
    assert [m["text"] for m in page["messages"]] == ["hello"]
    # A resent request answers with the same post instead of making a second one.
    again = await client.post("/thread/new", headers=H, json={
        "channel": FORUM, "name": "A new post", "content": "hello", "nonce": "n1"})
    assert (await again.json())["thread"]["id"] == row["id"]
    mid = (await (await client.get(f"/messages?channel={GENERAL}", headers=H)).json())["messages"][-1]["id"]
    r = await client.post("/thread/new", headers=H, json={"channel": GENERAL, "message": mid, "name": "Side talk"})
    assert r.status == 200
    row = (await r.json())["thread"]
    assert row["kind"] == "thread" and row["parent"] == GENERAL
    # The send budget (burst 2 here) covers new posts and threads.
    r = await client.post("/thread/new", headers=H, json={"channel": GENERAL, "message": mid, "name": "More"})
    assert r.status == 429


@pytest.mark.parametrize(("body", "status", "error"), [
    ({"channel": FORUM, "content": "x"}, 400, "missing_param"),
    ({"channel": FORUM, "name": "x", "content": "  "}, 400, "empty_message"),
    ({"channel": FORUM, "name": "x", "content": "y" * 2001}, 400, "too_long"),
    ({"channel": GENERAL, "name": "x"}, 400, "missing_param"),
    ({"channel": GENERAL, "name": "x", "message": "1"}, 404, "unknown_message"),
    ({"channel": "1", "name": "x", "content": "y"}, 404, "unknown_channel"),
])
async def test_new_thread_refusals(env, body, status, error):
    client, _, _ = env
    r = await client.post("/thread/new", headers=H, json=body)
    assert (r.status, (await r.json())["error"]) == (status, error)


async def test_mark_unread_holds_against_the_read_state_discord_still_reports(env, monkeypatch):
    client, relay, backend = env
    newest = int((await (await client.get(f"/messages?channel={GENERAL}", headers=H)).json())["messages"][-1]["id"])
    info = backend.channel_info
    # The library's cached read state keeps saying "read to the end" until Discord's echo arrives.
    monkeypatch.setattr(backend, "channel_info", lambda cid: {**info(cid), "acked_id": newest})
    for _ in range(2):
        r = await client.post("/unread-from", headers=H, json={"channel": GENERAL})
        assert (await r.json())["has_unread"] is True
        r = await client.post("/read", headers=H, json={"channel": GENERAL})
        assert (await r.json())["has_unread"] is False


@pytest.mark.parametrize(("code", "tries"), [("unconfirmed", 1), ("discord_error", 2)])
async def test_an_unanswered_post_is_not_made_twice(env, monkeypatch, code, tries):
    client, _, backend = env
    create = AsyncMock(side_effect=BackendError(502, code, "why"))
    monkeypatch.setattr(backend, "create_post", create)
    body = {"channel": FORUM, "name": "x", "content": "y", "nonce": "n1"}
    for _ in range(2):
        r = await client.post("/thread/new", headers=H, json=body)
        assert (r.status, (await r.json())["error"]) == (502, code)
    assert create.await_count == tries


async def test_a_tag_that_is_gone_posts_nothing(env):
    client, *_ = env
    r = await client.post("/thread/new", headers=H,
                          json={"channel": FORUM, "name": "x", "content": "y", "tag": "1"})
    assert (r.status, (await r.json())["error"]) == (400, "unknown_tag")


async def test_a_send_and_a_new_thread_never_share_a_nonce_record(env):
    client, relay, _ = env
    relay.bucket = TokenBucket(burst=9, interval=60)
    sent = await client.post("/messages", headers=H, json={"channel": GENERAL, "content": "hi", "nonce": "same"})
    assert "message" in await sent.json()
    made = await client.post("/thread/new", headers=H,
                             json={"channel": FORUM, "name": "x", "content": "y", "nonce": "same"})
    assert (await made.json())["thread"]["name"] == "x"
    sent = await client.post("/messages", headers=H, json={"channel": GENERAL, "content": "yo", "nonce": "thread same"})
    assert (await sent.json())["message"]["text"] == "yo"


async def test_a_new_session_forgets_the_old_accounts_rewind(env):
    client, relay, _ = env
    await client.post("/unread-from", headers=H, json={"channel": GENERAL})
    assert relay._rewound
    relay.reset_session()
    assert not relay._rewound
