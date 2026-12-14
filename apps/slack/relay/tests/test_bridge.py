"""The Slack bridge against the fake Slack: every call shape slacklet uses, and how the
answers become protocol objects."""

import json
import time

import pytest

from slackrelay.core import QUOTE_TTL, BackendError
from slackrelay.ids import DM_GUILD
from slackrelay.ratelimit import TokenBucket


def names(rows):
    return [r["name"] for r in rows]


async def test_boot_calls_in_slacklet_shapes(bridged):
    fake, relay, bridge = bridged
    c = fake.last("client.userBoot")
    assert c.kind == "json" and c.params == {"platform": "android", "return_all_relevant_mpdms": True}
    c = fake.last("client.channels")
    assert c.kind == "form" and c.params == {"platform": "android", "return_all_relevant_mpdms": "true"}
    assert fake.last("users.channelSections.list").kind == "get"
    assert fake.last("client.dms").params == {"count": "200"}
    assert fake.last("client.counts").params == {"include_all_unreads": True}
    assert fake.last("emoji.list").kind == "get" and fake.last("dnd.info").kind == "get"
    assert fake.last("search.autocomplete.topEmojis").params == {"count": "24"}
    assert bridge.ready and bridge.me()["name"] == "Me"


async def test_conversations_decoded(bridged):
    _, relay, bridge = bridged
    team = bridge.channels("T0TEAM")
    # archived and not-a-member channels are left out
    assert sorted(names(team)) == ["dev", "general", "noise"]
    dev = bridge.channel_info("C0DEV")
    assert dev["kind"] == "private" and dev["private"] and dev["guild"] == "T0TEAM"
    assert bridge.channel_info("C0MUTED")["muted"]
    dms = bridge.channels(DM_GUILD)
    # closed DMs are left out; DM names come from users.info; group DMs from the mpdm name,
    # with known handles shown by display name and yourself left out (ville isn't looked up yet)
    assert names(dms) == ["Aino", "Aino, ville"]
    aino = dms[0]
    assert aino["kind"] == "dm" and aino["preview"] == "hey you" and aino["latest"] == "110.000000"
    assert {c.params["user"] for c in bridged[0].of("users.info")} >= {"U0AINO"}


async def test_sections(bridged):
    _, relay, bridge = bridged
    secs = bridge.sections()
    assert [s["title"] for s in secs] == ["Starred", "Work", "Channels", "Direct messages"]
    star, work, chans, dms = secs
    assert star["channels"] == ["C0DEV"] and work["channels"] == ["C0MUTED"]   # unknown ids dropped
    assert chans["channels"] == ["C0GENERAL"]                                  # the rest land in Channels
    assert set(dms["channels"]) == {"D0AINO", "C0GROUP"}
    assert bridge.channel_info("C0DEV")["category"] == "Starred"


async def test_unread_counts_merge(bridged):
    _, relay, bridge = bridged
    g = bridge.channel_info("C0GENERAL")
    assert g["unread"] >= 1 and g["mentions"] == 1 and g["last_read"] == "100.000000"
    boot = relay.bootstrap()
    team = next(x for x in boot["guilds"] if x["id"] == "T0TEAM")
    row = next(r for r in team["channels"] if r["id"] == "C0GENERAL")
    assert row["has_unread"] and row["mentions"] == 1
    assert boot["proto"] == 2 and boot["team"]["name"] == "Acme" and boot["top_emoji"][:2] == ["+1", "joy"]


async def test_history_shape_and_order(bridged):
    fake, relay, bridge = bridged
    fake.responses["conversations.history"] = {"messages": [
        {"ts": "105.000000", "user": "U0AINO", "text": "hi <@U0ME>"},
        {"ts": "104.000000", "user": "U0ME", "text": "first"},
    ], "has_more": False}
    msgs = await bridge.history("C0GENERAL", 30)
    assert fake.last("conversations.history").params == {"channel": "C0GENERAL", "limit": "30"}
    assert [m["id"] for m in msgs] == ["104.000000", "105.000000"]
    assert msgs[1]["highlight"] and msgs[1]["text"] == "hi @Me" and msgs[0]["mine"]
    await bridge.history("C0GENERAL", 30, before="104.000000")
    assert fake.last("conversations.history").params == {"channel": "C0GENERAL", "limit": "30",
                                                         "latest": "104.000000", "inclusive": "false"}
    await bridge.history("C0GENERAL", 30, after="104.000000")
    assert fake.last("conversations.history").params["oldest"] == "104.000000"


async def test_replies_shape(bridged):
    fake, relay, bridge = bridged
    fake.responses["conversations.replies"] = {"messages": [
        {"ts": "200.000000", "thread_ts": "200.000000", "user": "U0AINO", "text": "root", "reply_count": 1,
         "subscribed": True, "latest_reply": "201.000000"},
        {"ts": "201.000000", "thread_ts": "200.000000", "user": "U0ME", "text": "reply"},
    ], "has_more": True, "response_metadata": {"next_cursor": "abc"}}
    page = await bridge.replies("C0GENERAL", "200.000000", None)
    assert fake.last("conversations.replies").params == {"channel": "C0GENERAL", "ts": "200.000000", "limit": "50"}
    assert page["cursor"] == "abc" and page["messages"][1]["thread_ts"] == "200.000000"
    assert bridge.following("C0GENERAL", "200.000000")
    t = await relay.thread("C0GENERAL", "200.000000")
    assert t["root"]["thread"]["replies"] == 1 and t["following"] and t["more"]


async def test_send_and_nonce_echo(bridged):
    fake, relay, bridge = bridged
    fake.responses["chat.postMessage"] = lambda c: {"ts": "300.000000", "message": {
        "ts": "300.000000", "user": "U0ME", "text": c.params["text"]}}
    msg = await relay.send("C0GENERAL", "hello & <world>", "nonce-1")
    c = fake.last("chat.postMessage")
    assert c.params == {"channel": "C0GENERAL", "text": "hello &amp; &lt;world&gt;"}
    assert msg["nonce"] == "nonce-1" and msg["mine"] and msg["text"] == "hello & <world>"
    # the same nonce again (phone retry) does not post twice
    again = await relay.send("C0GENERAL", "hello & <world>", "nonce-1")
    assert again["id"] == msg["id"] and len(fake.of("chat.postMessage")) == 1


async def test_send_thread_reply_with_broadcast(bridged):
    fake, relay, bridge = bridged
    fake.responses["chat.postMessage"] = {"ts": "301.000000", "message": {"ts": "301.000000", "user": "U0ME",
                                                                          "text": "x", "thread_ts": "200.000000"}}
    msg = await relay.send("C0GENERAL", "x", None, thread_ts="200.000000", broadcast=True)
    assert fake.last("chat.postMessage").params == {"channel": "C0GENERAL", "text": "x", "thread_ts": "200.000000",
                                                    "reply_broadcast": "true"}
    assert msg["thread_ts"] == "200.000000" and msg["broadcast"]
    assert bridge.following("C0GENERAL", "200.000000")


async def test_edit_delete_react_ack(bridged):
    fake, relay, bridge = bridged
    fake.responses["chat.update"] = {"ts": "300.000000", "text": "new"}
    msg = await bridge.edit("C0GENERAL", "300.000000", "new")
    assert fake.last("chat.update").params == {"channel": "C0GENERAL", "ts": "300.000000", "text": "new"}
    assert msg["edited"] and msg["text"] == "new"
    await bridge.delete("C0GENERAL", "300.000000")
    assert fake.last("chat.delete").params == {"channel": "C0GENERAL", "ts": "300.000000"}
    await bridge.react("C0GENERAL", "300.000000", "joy", True)
    assert fake.last("reactions.add").params == {"channel": "C0GENERAL", "timestamp": "300.000000", "name": "joy"}
    await bridge.react("C0GENERAL", "300.000000", "joy", False)
    assert fake.last("reactions.remove").params["name"] == "joy"
    await bridge.ack("C0GENERAL", "300.000000")
    assert fake.last("conversations.mark").params == {"channel": "C0GENERAL", "ts": "300.000000"}
    assert bridge.channel_info("C0GENERAL")["unread"] == 0


async def test_error_mapping(bridged):
    fake, relay, bridge = bridged
    fake.responses["chat.delete"] = {"ok": False, "error": "message_not_found"}
    await bridge.delete("C0GENERAL", "1.000000")        # already gone counts as done
    fake.responses["chat.update"] = {"ok": False, "error": "cant_update_message"}
    with pytest.raises(BackendError) as e:
        await bridge.edit("C0GENERAL", "1.000000", "x")
    assert e.value.status == 403
    fake.responses["reactions.add"] = {"ok": False, "error": "already_reacted"}
    await bridge.react("C0GENERAL", "1.000000", "joy", True)   # idempotent
    fake.responses["conversations.history"] = {"ok": False, "error": "channel_not_found"}
    with pytest.raises(BackendError) as e:
        await bridge.history("C0GENERAL", 10)
    assert e.value.status == 404


async def test_auth_error_signs_out(bridged):
    fake, relay, bridge = bridged
    ended = []
    bridge.on_fatal = ended.append
    fake.responses["conversations.history"] = {"ok": False, "error": "invalid_auth"}
    with pytest.raises(BackendError) as e:
        await bridge.history("C0GENERAL", 10)
    assert e.value.code == "signed_out" and ended == ["invalid_auth"] and not bridge.ready


async def test_photo_upload_three_steps(bridged):
    fake, relay, bridge = bridged
    upload_url = str(fake.server.make_url("/upload/F0PIC"))
    fake.responses["files.getUploadURLExternal"] = {"upload_url": upload_url, "file_id": "F0PIC"}
    fake.responses["files.completeUploadExternal"] = {"files": [{"id": "F0PIC", "name": "photo.jpg", "shares": {
        "public": {"C0GENERAL": [{"ts": "400.000000"}]}}}]}
    msg = await bridge.send_photo("C0GENERAL", "look", "n9", "200.000000", b"\xff\xd8jpeg", "photo.jpg")
    assert fake.last("files.getUploadURLExternal").params == {"filename": "photo.jpg", "length": "6"}
    assert fake.uploads == [b"\xff\xd8jpeg"]
    done = fake.last("files.completeUploadExternal").params
    assert json.loads(done["files"]) == [{"id": "F0PIC", "title": "photo.jpg"}]
    assert done["channel_id"] == "C0GENERAL" and done["thread_ts"] == "200.000000" and done["initial_comment"] == "look"
    assert msg["id"] == "400.000000" and msg["nonce"] == "n9"


async def test_threads_inbox(bridged):
    fake, relay, bridge = bridged
    fake.responses["subscriptions.thread.getView"] = {"threads": [
        {"root_msg": {"channel": "C0GENERAL", "ts": "200.000000", "thread_ts": "200.000000", "user": "U0AINO",
                      "text": "root", "reply_count": 2, "latest_reply": "202.000000"},
         "latest_replies": [{"ts": "201.000000", "user": "U0ME", "text": "a", "thread_ts": "200.000000"},
                            {"ts": "202.000000", "user": "U0AINO", "text": "b", "thread_ts": "200.000000"}],
         "unread_replies": [{"ts": "202.000000"}]},
        {"root_msg": {"channel": "C0UNKNOWN", "ts": "1.000000"}},
    ], "has_more": True}
    page = await relay.threads(None)
    p = fake.last("subscriptions.thread.getView").params
    assert p == {"limit": "25", "fetch_threads_state": "true", "priority_mode": "all"}
    assert len(page["items"]) == 1
    it = page["items"][0]
    assert it["unread"] == 1 and it["root"]["text"] == "root" and [r["text"] for r in it["replies"]] == ["a", "b"]
    assert page["more"] and page["next"] == "1.000000"      # last row's boundary, as slacklet
    await relay.threads("1.000000")
    assert fake.last("subscriptions.thread.getView").params["current_ts"] == "1.000000"
    await relay.thread_read("C0GENERAL", "200.000000", "202.000000")
    assert fake.last("subscriptions.thread.mark").params == {"channel": "C0GENERAL", "thread_ts": "200.000000",
                                                             "ts": "202.000000", "read": "true"}
    await relay.thread_follow("C0GENERAL", "200.000000", False)
    assert fake.last("subscriptions.thread.remove").params == {"channel": "C0GENERAL", "thread_ts": "200.000000"}
    await relay.thread_follow("C0GENERAL", "200.000000", True)
    assert fake.last("subscriptions.thread.add").params == {"channel": "C0GENERAL", "thread_ts": "200.000000"}


async def test_activity_feed(bridged):
    fake, relay, bridge = bridged
    fake.responses["activity.feed"] = {"items": [
        {"key": "k1", "feed_ts": "500.000000", "is_unread": True,
         "item": {"type": "at_user", "message": {"ts": "105.000000", "channel": "C0GENERAL", "user": "U0AINO",
                                                 "text": "hi <@U0ME>"}}},
        {"key": "k2", "feed_ts": "499.000000", "is_unread": False,
         "item": {"type": "thread_v2", "bundle_info": {"payload": {"thread_entry": {
             "channel_id": "C0GENERAL", "thread_ts": "200.000000", "latest_ts": "202.000000", "unread_msg_count": 3}}}}},
        {"key": "k3", "feed_ts": "498.000000",
         "item": {"type": "message_reaction", "reaction": {"user": "U0VILLE", "name": "joy"},
                  "message": {"ts": "104.000000", "channel": "C0GENERAL", "user": "U0ME", "text": "first"}}},
        {"key": "k4", "feed_ts": "497.000000", "item": {"type": "at_user", "message": {"ts": "1.0", "channel": "C0SECRET"}}},
    ], "response_metadata": {"next_cursor": "next1"}}
    fake.responses["activity.badgeCounts"] = {"has_any_unreads": True,
                                             "activity_unread_count_by_entry_type": {"at_user": 1}}
    page = await relay.activity(None, None)
    p = fake.last("activity.feed").params
    assert p["mode"] == "chrono_v1" and p["is_activity_inbox"] == "true" and p["unread_only"] == "false"
    assert json.loads(p["types"])[0] == "at_user" and "thread_v2" in json.loads(p["types"])
    assert [i["key"] for i in page["items"]] == ["k1", "k2", "k3"]     # unknown conversation dropped
    k1, k2, k3 = page["items"]
    assert k1["kind"] == "mention" and k1["title"] == "Aino mentioned you" and k1["unread"] and k1["where"] == "#general"
    assert k2["kind"] == "thread" and k2["thread_ts"] == "200.000000" and k2["count"] == 3
    assert k3["kind"] == "reaction" and k3["reaction"] == "joy" and k3["author"]["name"] == "Ville"
    assert page["next"] == "next1" and page["badges"]["by_type"] == {"at_user": 1}
    await relay.activity_mark([{"key": "k1", "type": "at_user", "feed_ts": "500.000000"}], True)
    c = fake.last("activity.markRead")
    assert c.kind == "json" and c.params == {"entries": [{"key": "k1", "type": "at_user", "feed_ts": "500.000000"}]}
    await relay.activity_mark([{"key": "k1", "type": "at_user", "feed_ts": "500.000000"}], False)
    assert fake.last("activity.markUnread").kind == "json"


async def test_search_modules(bridged):
    fake, relay, bridge = bridged
    fake.responses["search.modules"] = {"module": "messages", "items": [
        {"channel": {"id": "C0GENERAL", "name": "general"}, "messages": [
            {"ts": "105.000000", "user": "U0AINO", "text": "the *N8* rocks"}]},
        {"channel": {"id": "C0ELSE", "name": "else"}, "ts": "9.000000", "user": "U0AINO", "text": "elsewhere"},
    ], "pagination": {"next_cursor": "c2"}}
    page = await relay.search("n8", "messages", "timestamp", None)
    c = fake.last("search.modules")
    assert c.kind == "json" and c.params["module"] == "messages" and c.params["query"] == "n8"
    assert c.params["count"] == 20 and c.params["sort"] == "timestamp"
    assert page["items"][0]["text"] == "the N8 rocks" and page["items"][0]["where"] == "#general"
    assert page["items"][1]["openable"] is False and page["next"] == "c2"
    relay.search_bucket = TokenBucket(1, 2.0)  # refill: search is 1 per 2 s
    fake.responses["search.modules"] = {"mixed_results": [{"module_type": "people", "results": [
        {"id": "U0AINO", "profile": {"display_name": "Aino", "title": "Designer"}}]}]}
    page = await relay.search("ai", "people", "score", None)
    assert page["items"][0] == {"kind": "person", "user": "U0AINO", "name": "Aino", "dm": "D0AINO",
                                "avatar": page["items"][0]["avatar"], "text": "Designer"}
    with pytest.raises(BackendError):
        await relay.search("", "messages", "score", None)


async def test_dnd(bridged):
    fake, relay, bridge = bridged
    fake.responses["dnd.info"] = {"snooze_enabled": True, "snooze_endtime": 4102444800}
    st = await relay.set_dnd(30)
    assert fake.last("dnd.setSnooze").params == {"num_minutes": "30"}
    assert st["active"] and st["until"] == "4102444800"
    fake.responses["dnd.info"] = {"snooze_enabled": False}
    st = await relay.set_dnd(None)
    assert fake.of("dnd.endSnooze") and not st["active"]


async def test_emoji(bridged):
    _, relay, bridge = bridged
    assert bridge.emoji_url("partyparrot").startswith("https://emoji.slack-edge.com/")
    assert bridge.emoji_url("shipit") == bridge.emoji_url("partyparrot")      # alias followed
    assert bridge.emoji_url("smile") is None
    names = [e["name"] for e in await bridge.emoji_list()]
    assert names == ["partyparrot", "shipit"]


async def test_close_dm_and_mute(bridged):
    fake, relay, bridge = bridged
    await relay.close_dm("D0AINO")
    assert fake.last("conversations.close").params == {"channel": "D0AINO"}
    assert bridge.channel_info("D0AINO") is None
    with pytest.raises(BackendError):
        await relay.close_dm("C0GENERAL")
    await relay.set_muted("C0GENERAL", True)
    assert fake.last("users.prefs.set").params == {"name": "muted_channels", "value": "C0GENERAL,C0MUTED"}
    assert bridge.channel_info("C0GENERAL")["muted"]


async def test_permalink_lookup(bridged):
    fake, relay, bridge = bridged
    fake.responses["conversations.history"] = {"messages": [{"ts": "1700000000.000100", "user": "U0AINO", "text": "quoted"}]}
    q = await relay.resolve_permalink("https://acme.slack.com/archives/C0GENERAL/p1700000000000100")
    assert fake.last("conversations.history").params == {"channel": "C0GENERAL", "latest": "1700000000.000100",
                                                         "inclusive": "true", "limit": "1"}
    assert q["text"] == "quoted" and q["where"] == "#general"


async def test_permalink_cache_prunes_expired_entries(bridged):
    """_quotes must stay bounded: storing a new quote drops entries past their TTL."""
    fake, relay, bridge = bridged
    fake.responses["conversations.history"] = {"messages": [{"ts": "1700000000.000100", "user": "U0AINO", "text": "quoted"}]}
    now = time.monotonic()
    for i in range(50):
        relay._quotes["https://acme.slack.com/archives/C0GENERAL/p17%07d" % i] = (now - QUOTE_TTL - 1, None)
    relay._quotes["https://acme.slack.com/archives/C0GENERAL/p1700000000000100"] = (now, {"text": "fresh"})
    await relay.resolve_permalink("https://acme.slack.com/archives/C0GENERAL/p1700000000000200")
    assert len(relay._quotes) == 2   # the fresh one plus the just-resolved one
    assert "https://acme.slack.com/archives/C0GENERAL/p1700000000000100" in relay._quotes


async def test_poll_renders_only_what_changed(bridged, monkeypatch):
    """A polled page is compared against what was rendered last time: unchanged messages are not
    rendered again, a new reaction or edit renders just that message."""
    fake, relay, bridge = bridged
    page = [{"ts": "105.000000", "user": "U0AINO", "text": "one"},
            {"ts": "104.000000", "user": "U0AINO", "text": "zero"}]
    fake.responses["conversations.history"] = {"messages": page}
    await relay.messages("C0GENERAL", None, None, 50)          # fills the cache, as opening the channel does
    built: list[str] = []
    real = bridge.build

    def counting(cid, raw):
        built.append(raw["ts"])
        return real(cid, raw)

    monkeypatch.setattr(bridge, "build", counting)
    await bridge.poll_channel("C0GENERAL")
    assert sorted(built) == ["104.000000", "105.000000"]       # the first poll has no signatures yet
    built.clear()
    await bridge.poll_channel("C0GENERAL")
    await bridge.poll_channel("C0GENERAL")
    assert built == []
    events = []
    relay.hub.publish = lambda t, **kw: events.append((t, kw))
    fake.responses["conversations.history"] = {"messages": [
        {**page[0], "reactions": [{"name": "+1", "count": 1, "users": ["U0AINO"]}]}, page[1]]}
    await bridge.poll_channel("C0GENERAL")
    assert built == ["105.000000"]
    assert any(t == "edit" and kw["message"]["reactions"] for t, kw in events)
