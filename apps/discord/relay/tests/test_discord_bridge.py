from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import discord
import pytest

from symrelay.core import BackendError
from symrelay.discord_bridge import Bridge


@pytest.fixture
def bridge(monkeypatch):
    monkeypatch.setattr(Bridge, "_wire", lambda self: None)
    bridge = Bridge("unused-test-token")
    bridge.relay = Mock(is_highlight=Mock(return_value=False), replies_to_mine=Mock(return_value=False))
    return bridge


@pytest.mark.parametrize("reference_type", [0, 1], ids=["reply", "forward"])
def test_render_uses_snapshot_only_for_forward(bridge, reference_type):
    state = bridge.client._connection
    channel = SimpleNamespace(id=930000000000000001, guild=None)
    original = {
        "id": "910000000000000001",
        "type": 0,
        "content": "original",
        "author": {"id": "900000000000000001", "username": "tester", "avatar": None, "discriminator": "0"},
        "timestamp": "2026-12-03T12:00:00+00:00",
        "edited_timestamp": None,
        "mentions": [],
        "mention_roles": [],
    }
    message = state.create_message(channel=channel, data={
        **original,
        "id": "910000000000000002",
        "type": 19 if reference_type == 0 else 0,
        "content": "outer content",
        "message_reference": {"type": reference_type, "message_id": original["id"], "channel_id": str(channel.id)},
        "referenced_message": original,
        "message_snapshots": [{"message": {
            "type": 0,
            "content": "snapshot **text**",
            "timestamp": original["timestamp"],
            "edited_timestamp": None,
            "attachments": [{
                "id": "920000000000000001",
                "filename": "loop.gif",
                "content_type": "image/gif",
                "url": "https://cdn.discordapp.com/attachments/1/2/loop.gif",
                "proxy_url": "https://media.discordapp.net/attachments/1/2/loop.gif",
                "size": 128,
                "width": 32,
                "height": 24,
            }],
            "embeds": [{"type": "rich", "title": "Snapshot card", "description": "Details"}],
        }}],
    })
    state.user = message.author

    result = bridge.render(message)

    if reference_type == 1:
        assert result["mine"]
        assert result["text"] == "snapshot **text**"
        assert result["html"] == '<font color="#949ba4"><i>Forwarded</i></font><br>snapshot <b>text</b>'
        assert [a["name"] for a in result["attachments"]] == ["loop.gif"]
        assert [e["title"] for e in result["embeds"]] == ["Snapshot card"]
        assert result["gif"]["src"].startswith("/gif?")
        assert result["reply"] is None
        assert "raw" not in result
    else:
        assert result["text"] == result["html"] == result["raw"] == "outer content"
        assert result["reply"]["id"] == original["id"]
        assert result["attachments"] == result["embeds"] == []
        assert result["gif"] is None


async def test_forward_bridge_sends_a_forward_reference_with_the_nonce(bridge, monkeypatch):
    result, ref = object(), object()
    partial = SimpleNamespace(to_reference=Mock(return_value=ref))
    source = SimpleNamespace(get_partial_message=Mock(return_value=partial))
    destination = SimpleNamespace(send=AsyncMock(return_value=result))
    monkeypatch.setattr(bridge, "_channel", {1: source, 2: destination}.__getitem__)
    render = Mock(return_value={"id": "4", "channel": "2"})
    monkeypatch.setattr(bridge, "render", render)

    assert await bridge.forward(1, 3, 2, "n1") == {"id": "4", "channel": "2"}
    source.get_partial_message.assert_called_once_with(3)
    partial.to_reference.assert_called_once_with(fail_if_not_exists=True, type=discord.MessageReferenceType.forward)
    destination.send.assert_awaited_once_with(reference=ref, nonce="n1")
    render.assert_called_once_with(result)


@pytest.mark.parametrize(("exception", "upstream_status", "status", "code"), [
    (discord.NotFound, 404, 404, "unknown_message"),
    (discord.Forbidden, 403, 403, "forbidden"),
    (discord.HTTPException, 503, 502, "discord_error"),
])
async def test_forward_bridge_maps_discord_errors(bridge, monkeypatch, exception, upstream_status, status, code):
    response = SimpleNamespace(status=upstream_status, reason="Discord error")
    partial = SimpleNamespace(to_reference=Mock(return_value=object()))
    source = SimpleNamespace(get_partial_message=Mock(return_value=partial))
    destination = SimpleNamespace(send=AsyncMock(side_effect=exception(response, "failure")))
    monkeypatch.setattr(bridge, "_channel", {1: source, 2: destination}.__getitem__)

    with pytest.raises(BackendError) as err:
        await bridge.forward(1, 3, 2, None)

    assert (err.value.status, err.value.code) == (status, code)


async def test_emojis_bridge_reads_guild_cache(bridge, monkeypatch):
    guild = SimpleNamespace(emojis=[
        SimpleNamespace(name="wave", id=123, animated=True, available=True),
        SimpleNamespace(name="retired", id=456, animated=False, available=False),
    ])
    get_guild = Mock(side_effect={1: guild}.get)
    monkeypatch.setattr(bridge.client, "get_guild", get_guild)

    assert await bridge.emojis(1) == [
        {"name": "wave", "id": 123, "animated": True, "available": True},
        {"name": "retired", "id": 456, "animated": False, "available": False},
    ]
    assert await bridge.emojis(2) == []


async def test_new_thread_and_post_use_discords_own_calls(bridge, monkeypatch):
    start = AsyncMock(return_value={"id": "5", "name": "t"})
    monkeypatch.setattr(bridge.client.http, "start_thread_with_message", start)
    monkeypatch.setattr(bridge, "_channel", Mock(return_value=SimpleNamespace(id=1)))
    assert await bridge.create_thread(1, 2, "t") == {"id": "5", "name": "t"}
    assert start.await_args.args == (1, 2)
    assert start.await_args.kwargs == {"name": "t", "auto_archive_duration": 1440, "location": "Message"}

    tag = SimpleNamespace(id=7)
    forum = Mock(spec=discord.ForumChannel, id=3, available_tags=[tag, SimpleNamespace(id=8)],
                 guild=SimpleNamespace(id=4))
    forum.create_thread = AsyncMock(return_value=SimpleNamespace(
        thread=SimpleNamespace(id=9, name="post", applied_tags=[tag]), message=SimpleNamespace(id=9)))
    monkeypatch.setattr(bridge, "_channel", Mock(return_value=forum))
    raw = await bridge.create_post(3, "post", "hi", "7")
    assert raw["id"] == "9" and raw["parent_id"] == 3 and raw["applied_tags"] == ["7"]
    sent = forum.create_thread.await_args.kwargs
    assert sent["applied_tags"] == [tag] and not sent["allowed_mentions"].everyone
    # What the answer lists is what the new thread has, whatever was asked for.
    forum.create_thread.return_value.thread.applied_tags = []
    assert (await bridge.create_post(3, "post", "hi", "7"))["applied_tags"] == []
    forum.create_thread.side_effect = discord.Forbidden(SimpleNamespace(status=403, reason="no"), "no")
    with pytest.raises(BackendError) as refused:
        await bridge.create_post(3, "post", "hi", None)
    assert refused.value.status == 403

    forum.create_thread.reset_mock(side_effect=True)
    with pytest.raises(BackendError) as refused:
        await bridge.create_post(3, "post", "hi", "99")
    assert refused.value.code == "unknown_tag" and not forum.create_thread.await_count
    # A refusal says nothing was made; a server error or a lost connection does not.
    for error, code in ((discord.HTTPException(SimpleNamespace(status=400, reason="no"), "bad"), "discord_error"),
                        (discord.HTTPException(SimpleNamespace(status=503, reason="no"), "down"), "unconfirmed"),
                        (ConnectionResetError(), "unconfirmed"), (TimeoutError(), "unconfirmed")):
        forum.create_thread.side_effect = start.side_effect = error
        monkeypatch.setattr(bridge, "_channel", Mock(return_value=forum))
        for call in (bridge.create_post(3, "post", "hi", None), bridge.create_thread(1, 2, "t")):
            with pytest.raises(BackendError) as failed:
                await call
            assert failed.value.code == code
