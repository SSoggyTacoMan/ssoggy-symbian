"""Live updates: gateway events -> hub events, the WebSocket loop, polling (tier B) and
the automatic fallback. Polling must produce the same hub events as the WebSocket."""

import asyncio

from slackrelay.config import Config
from slackrelay.core import Relay
from slackrelay.slack_bridge import Bridge
from slackrelay.store import Store

from .conftest import make_config
from .fake_slack import FAKE_D, FAKE_TOKEN

GEN = "C0GENERAL"


async def drain(relay, since=0, channel=GEN):
    """What a phone that has `channel` open would receive after `since`."""
    res = await relay.hub.wait(since=since, epoch=relay.hub.epoch, channel=channel, timeout=0)
    return res["events"]


def types(evs):
    return [e["type"] for e in evs]


async def test_message_event_ingests_and_pings(bridged):
    fake, relay, bridge = bridged
    await relay.messages(GEN)     # the phone has the channel open
    seq = relay.hub.seq
    await bridge.handle_event({"type": "message", "channel": GEN, "user": "U0AINO", "ts": "1700000001.000100",
                               "text": "hi <@U0ME>"})
    evs = await drain(relay, seq)
    assert "msg" in types(evs)
    msg = next(e for e in evs if e["type"] == "msg")["message"]
    assert msg["text"] == "hi @Me" and msg["highlight"]
    unread = next(e for e in evs if e["type"] == "unread")
    assert unread["ping"]["kind"] == "mention" and unread["ping"]["author"] == "Aino"
    assert bridge.channel_info(GEN)["preview"] == "hi @Me"


async def test_edit_delete_reaction_typing_events(bridged):
    fake, relay, bridge = bridged
    await bridge.handle_event({"type": "message", "channel": GEN, "user": "U0AINO", "ts": "1700000002.000100", "text": "a"})
    seq = relay.hub.seq
    await bridge.handle_event({"type": "message", "subtype": "message_changed", "channel": GEN,
                               "message": {"ts": "1700000002.000100", "user": "U0AINO", "text": "b", "edited": {"ts": "1"}}})
    await bridge.handle_event({"type": "reaction_added", "user": "U0VILLE", "reaction": "joy",
                               "item": {"type": "message", "channel": GEN, "ts": "1700000002.000100"}})
    await bridge.handle_event({"type": "user_typing", "channel": GEN, "user": "U0AINO"})
    await bridge.handle_event({"type": "message", "subtype": "message_deleted", "channel": GEN,
                               "deleted_ts": "1700000002.000100"})
    evs = await drain(relay, seq)
    assert types(evs)[:2] == ["edit", "edit"]
    assert evs[0]["message"]["text"] == "b" and evs[0]["message"]["edited"]
    assert evs[1]["message"]["reactions"][0]["key"] == "joy"
    assert any(e["type"] == "typing" and e["user"] == "Aino" for e in evs)
    assert any(e["type"] == "del" and e["id"] == "1700000002.000100" for e in evs)


async def test_thread_reply_updates_root(bridged):
    fake, relay, bridge = bridged
    await bridge.handle_event({"type": "message", "channel": GEN, "user": "U0ME", "ts": "1700000003.000100", "text": "root"})
    seq = relay.hub.seq
    await bridge.handle_event({"type": "message", "channel": GEN, "user": "U0AINO", "ts": "1700000004.000100",
                               "thread_ts": "1700000003.000100", "text": "reply"})
    evs = await drain(relay, seq)
    assert "msg" not in types(evs)              # not sent to the channel
    th = [e for e in evs if e["type"] == "thread"]
    assert th and th[-1]["ts"] == "1700000003.000100"
    root = next(e for e in evs if e["type"] == "edit")["message"]
    assert root["thread"]["replies"] == 1


async def test_marked_presence_dnd_emoji(bridged):
    fake, relay, bridge = bridged
    seq = relay.hub.seq
    await bridge.handle_event({"type": "channel_marked", "channel": GEN, "ts": "105.000000",
                               "unread_count_display": 0, "mention_count_display": 0})
    await bridge.handle_event({"type": "presence_change", "users": ["U0AINO"], "presence": "away"})
    await bridge.handle_event({"type": "dnd_updated_user", "user": "U0ME",
                               "dnd_status": {"snooze_enabled": True, "snooze_endtime": 4102444800}})
    await bridge.handle_event({"type": "emoji_changed", "subtype": "add", "name": "newmoji",
                               "value": "https://emoji.slack-edge.com/T/newmoji/1.png"})
    evs = await drain(relay, seq)
    u = next(e for e in evs if e["type"] == "unread")
    assert u["channel"] == GEN and u["unread"] == 0 and u["mentions"] == 0
    assert any(e["type"] == "presence" and e.get("user") == "U0AINO" and e["presence"] == "away" for e in evs)
    assert any(e["type"] == "dnd" and e["active"] for e in evs)
    assert any(e["type"] == "emoji" and e["name"] == "newmoji" for e in evs)
    assert bridge.emoji_url("newmoji")


async def test_roster_event_refreshes_tree(bridged):
    fake, relay, bridge = bridged
    seq = relay.hub.seq
    fake.responses["client.channels"]["channels"]["channels"].append({"id": "C0NEW", "name": "new", "is_member": True})
    await bridge.handle_event({"type": "channel_joined", "channel": {"id": "C0NEW"}})
    for _ in range(50):
        if bridge.channel_info("C0NEW"):
            break
        await asyncio.sleep(0.02)
    assert bridge.channel_info("C0NEW")["name"] == "new"
    assert "tree" in types(await drain(relay, seq))


async def test_websocket_loop_delivers_and_types(fake):
    cfg = make_config(fake, live="ws")
    store = Store(":memory:")
    bridge = Bridge({"token": FAKE_TOKEN, "d": FAKE_D}, cfg, store)
    relay = Relay(cfg, store, bridge)
    await bridge.start(relay)
    try:
        for _ in range(100):
            if fake.ws_connects and bridge._ws is not None:
                break
            await asyncio.sleep(0.02)
        assert fake.ws_headers[0]["query"]["token"] == FAKE_TOKEN
        assert fake.ws_headers[0]["Cookie"] == "d=" + FAKE_D
        seq = relay.hub.seq
        await fake.ws_events.put({"type": "message", "channel": GEN, "user": "U0AINO", "ts": "1700000009.000100",
                                  "text": "over the socket"})
        for _ in range(100):
            evs = await drain(relay, seq)
            if "msg" in types(evs):
                break
            await asyncio.sleep(0.02)
        assert any(e["type"] == "msg" and e["message"]["text"] == "over the socket" for e in evs)
        await bridge.typing(GEN)
        for _ in range(50):
            if fake.ws_sent:
                break
            await asyncio.sleep(0.02)
        assert fake.ws_sent[0]["type"] == "typing" and fake.ws_sent[0]["channel"] == GEN
    finally:
        if fake.ws_events:
            await fake.ws_events.put(None)
        await bridge.stop()


async def test_websocket_failures_fall_back_to_polling(fake, monkeypatch):
    import slackrelay.slack_bridge as sb

    monkeypatch.setattr(sb, "backoff", lambda *a, **k: 0.01)
    fake.ws_fail = 5
    cfg = make_config(fake, live="auto")
    store = Store(":memory:")
    bridge = Bridge({"token": FAKE_TOKEN, "d": FAKE_D}, cfg, store)
    relay = Relay(cfg, store, bridge)
    await bridge.start(relay)
    try:
        for _ in range(200):
            if bridge.live_mode == "poll":
                break
            await asyncio.sleep(0.02)
        assert bridge.live_mode == "poll" and fake.ws_connects == 3
    finally:
        await bridge.stop()


async def test_polling_equals_websocket(bridged):
    """Tier B sees new messages, edits, reactions and deletes in an open channel and
    publishes the same event types the gateway path does."""
    fake, relay, bridge = bridged
    base = [{"ts": "1700000010.000100", "user": "U0AINO", "text": "one"},
            {"ts": "1700000011.000100", "user": "U0AINO", "text": "two"}]
    fake.responses["conversations.history"] = {"messages": list(reversed(base))}
    await relay.messages(GEN)
    seq = relay.hub.seq
    fake.responses["conversations.history"] = {"messages": [
        {"ts": "1700000012.000100", "user": "U0VILLE", "text": "three <@U0ME>"},
        {"ts": "1700000010.000100", "user": "U0AINO", "text": "one!", "edited": {"ts": "1"},
         "reactions": [{"name": "joy", "users": ["U0VILLE"], "count": 1}]},
    ]}
    await bridge.poll_channel(GEN)
    evs = await drain(relay, seq)
    kinds = types(evs)
    assert "msg" in kinds and "edit" in kinds and "del" in kinds
    new = next(e for e in evs if e["type"] == "msg")["message"]
    assert new["text"] == "three @Me" and new["highlight"]
    assert next(e for e in evs if e["type"] == "del")["id"] == "1700000011.000100"
    ping = [e for e in evs if e["type"] == "unread" and e.get("ping")]
    assert ping and ping[0]["ping"]["kind"] == "mention"


async def test_counts_poll_publishes_unread(bridged):
    fake, relay, bridge = bridged
    seq = relay.hub.seq
    fake.responses["client.counts"] = {"channels": [{"id": GEN, "has_unreads": True, "mention_count": 4,
                                                     "last_read": "100.000000", "latest": "120.000000"}],
                                       "ims": [], "mpims": []}
    await bridge._counts_tick()
    u = [e for e in await drain(relay, seq) if e["type"] == "unread" and e["channel"] == GEN]
    assert u and u[-1]["mentions"] == 4 and u[-1]["has_unread"]


def test_config_live_values(monkeypatch):
    monkeypatch.setenv("SLACK_LIVE", "bogus")
    assert Config.from_env(None).live == "auto"


async def test_logs_never_carry_the_session(fake, caplog, monkeypatch):
    """Even before redaction, nothing the relay logs contains the token or cookie: run a
    session with failures, reconnects and an auth error at DEBUG and scan every record."""
    import logging

    import slackrelay.slack_bridge as sb

    monkeypatch.setattr(sb, "backoff", lambda *a, **k: 0.01)
    caplog.set_level(logging.DEBUG)
    fake.ws_fail = 5
    cfg = make_config(fake, live="auto")
    store = Store(":memory:")
    bridge = Bridge({"token": FAKE_TOKEN, "d": FAKE_D}, cfg, store)
    relay = Relay(cfg, store, bridge)
    await bridge.start(relay)
    try:
        for _ in range(200):
            if bridge.live_mode == "poll":
                break
            await asyncio.sleep(0.02)
        fake.responses["conversations.history"] = {"ok": False, "error": "invalid_auth"}
        try:
            await bridge.history(GEN, 5)
        except Exception:
            pass
    finally:
        await bridge.stop()
    # aiohttp.access is the fake Slack server's own log (it sees ?token= like slack.com would);
    # the relay runs its API with access_log=None.
    raw = "\n".join(r.getMessage() + " " + str(r.exc_info or "") for r in caplog.records
                    if r.name != "aiohttp.access")
    assert raw and FAKE_TOKEN not in raw and FAKE_D not in raw
