"""Behavior checks for the new UI states, using the desktop harness's real QML."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pytest

from tools.uiharness.run import CREW, Harness, MILA, OLD, QTest, QUrl, Qt, m


@pytest.mark.parametrize("case", [
    "empty", "jump", "link", "welcome", "composer-actions", "reaction-preview",
    "message-tone-setting", "message-tone-eligibility", "native-links", "outbox", "expired-media",
    "link-gate", "reconnect", "server-rename",
    "archived-navigation", "archived-events", "archived-cache", "local-archive",
    "archived-navigation", "archived-events", "archived-cache",
    "archive-search-moves", "archive-search-stale", "archive-search-refresh",
])
def test_ui_case(case):
    # The harness also runs each scenario in a separate process: Qt and its
    # network loader are not reliably reusable across multiple QQuickViews.
    result = subprocess.run([sys.executable, "-m", "tools.uiharness.test_pr_ui", case],
                            cwd=Path(__file__).resolve().parents[2],
                            capture_output=True, text=True, timeout=40 if case in ("outbox", "link-gate") else 25)
    assert result.returncode == 0, result.stdout + result.stderr


def wait(ms):
    """Let the app run for this long, and the relay with it.

    Use this, not QTest.qWait: the relay is a thread of this process, and qWait keeps Python's lock while it
    waits, so a reply that takes milliseconds can take seconds. Sleeping releases the lock.
    """
    deadline = time.monotonic() + ms / 1000
    while True:
        time.sleep(0.005)
        QTest.qWait(5)
        if time.monotonic() >= deadline:
            return


def wait_until(ui, expr, timeout_ms=3000):
    """Poll a page expression until it is truthy, for state set by async loading.

    Fixed sleeps race image loads on busy CI runners; use a short fixed wait
    instead when checking that something does NOT happen.
    """
    deadline = time.monotonic() + timeout_ms / 1000
    while not ui.pjs(expr):
        assert time.monotonic() < deadline, f"timed out after {timeout_ms} ms waiting for: {expr}"
        wait(25)


def check_empty_chat_list_states(ui):
    # Locate the EmptyState by its public properties, without relying on child order.
    state = """(function find(item) {
        if (item.title !== undefined && item.hint !== undefined && item.icon !== undefined)
            return item;
        for (var i = 0; i < item.children.length; i++) {
            var found = find(item.children[i]);
            if (found) return found;
        }
        return null;
    })(page)"""
    # Let the chats arrive first, so clearing them is not undone by a late reply. The list notices on its
    # next frame, hence the wait for the empty state to show.
    wait_until(ui, "list.count > 0")
    ui.js("app.stopPolling()")
    ui.pjs("app.chats.clear(); filter = 'all'; app.accountState = 'ready'")
    wait_until(ui, f"({state}).visible")
    assert ui.pjs(f"({state}).title") == "No chats yet"
    assert ui.pjs(f"({state}).icon") == "chat"
    assert ui.pjs(f"({state}).visible") is True
    ui.pjs("filter = 'unread'")
    assert ui.pjs(f"({state}).title") == "All caught up"
    assert ui.pjs(f"({state}).icon") == "done"
    ui.pjs("filter = 'groups'")
    assert ui.pjs(f"({state}).title") == "No groups yet"
    ui.pjs("filter = 'all'; app.accountState = 'starting'")
    assert ui.pjs(f"({state}).title") == "Getting your chats..."
    assert ui.pjs(f"({state}).icon") == "wait"
    ui.pjs("query = 'zebra'; searchingServer = false")
    assert ui.pjs(f"({state}).title") == "Nothing found"
    assert ui.pjs(f"({state}).icon") == "search"
    assert 'zebra' in ui.pjs(f"({state}).hint")
    ui.pjs("searchingServer = true")
    assert ui.pjs(f"({state}).visible") is False


# Makes every message bubble report a height no short message can really have. A bubble that is briefly
# that tall while it is created can send the ListView into an endless relayout (seen as these tests timing
# out under load); the report comes on every run, loaded or not.
WATCH_BUBBLE_HEIGHT = ("MessageDelegate.qml|    width: ListView.view ? ListView.view.width : 360|"
                       "    onHeightChanged: if (height > 400) platform.mark('tall-bubble')\n"
                       "    width: ListView.view ? ListView.view.width : 360")


def check_jump_button(ui):
    ui.js("app.pageStack.push(Qt.resolvedUrl('ChatPage.qml'), "
          + "{chatId: " + json.dumps(MILA) + ", chatName: 'Mila', loaded: true})")
    # Let each mixed-height delegate settle before adding the next one.
    for i in range(12):
        row = {"id": f"seed{i}", "me": False, "type": "text", "ts": i + 1,
               "body": "Short" if i % 2 else "A long message with enough words to wrap over several lines on screen."}
        ui.pjs("msgs.append(toRow(" + json.dumps(row) + "))")
        wait(40)
    ui.pjs("scrollToEnd()")
    wait(300)
    assert ui.pjs("atBottom") is True
    assert ui.pjs("jumpButton.shown") is False
    assert ui.pjs("lastMessage !== null && lastMessage.isLast") is True
    ui.pjs("list.contentY = lastMessage.y + lastMessage.height - list.height - 61")
    wait(100)
    assert ui.pjs("atBottom") is False
    ui.pjs("list.contentY = lastMessage.y + lastMessage.height - list.height - 59")
    wait(100)
    assert ui.pjs("atBottom") is True
    ui.pjs("list.positionViewAtBeginning()")
    wait(200)
    assert ui.pjs("atBottom") is False
    assert ui.pjs("jumpButton.shown") is True
    ui.pjs("upsert({id:'new', me:false, type:'text', body:'hello', ts:100}, false)")
    assert ui.pjs("newBelow") == 1
    ui.pjs("upsert({id:'new', me:false, type:'text', body:'edited', ts:100}, false)")
    ui.pjs("upsert({id:'mine', me:true, type:'text', body:'mine', ts:101}, false)")
    assert ui.pjs("newBelow") == 1
    ui.pjs("newBelow = 99")
    assert ui.pjs("jumpButton.countText") == "99"
    ui.pjs("upsert({id:'another', me:false, type:'text', body:'hi', ts:102}, false)")
    assert ui.pjs("jumpButton.countText") == "99+"
    ui.pjs("newerMissing = true")
    assert ui.pjs("jumpButton.shown") is False
    ui.pjs("newerMissing = false")
    assert ui.pjs("jumpButton.shown") is True
    ui.pjs("jumpButton.click()")
    wait(300)
    assert ui.pjs("newBelow") == 0
    assert ui.pjs("atBottom") is True
    assert ui.pjs("jumpButton.shown") is False
    ui.pjs("msgs.clear()")
    assert ui.pjs("atBottom") is True
    assert ui.pjs("jumpButton.shown") is False
    assert "MARK tall-bubble" not in ui.log


def wait_for_mark(ui, name, timeout_ms=3000):
    """Wait for a QML callback to report in through platform.mark(name)."""
    deadline = time.monotonic() + timeout_ms / 1000
    while f"MARK {name}" not in ui.log:
        assert time.monotonic() < deadline, f"timed out after {timeout_ms} ms waiting for mark: {name}"
        wait(25)


def hold_link_state(ui):
    """Let the link page's own relay traffic settle and stop it, so states the test sets stay put.

    On activation LinkPage POSTs /link/start and applies the answer to
    app.accountState; its 3 s timer then keeps calling app.refreshMe(). On a
    slow runner either reply can land mid-check and overwrite the state the test
    forced. Wait until LinkPage has handled the /link/start answer (whatever
    state it carried), stop the timers and app polling, then make one last /me
    round trip and wait for that very call's callback so nothing is left in flight.
    """
    wait_until(ui, "typeof startReplies === 'number' && startReplies >= 1")
    ui.js("app.stopPolling()")
    stopped = ui.pjs("""(function () {
        var n = 0;
        for (var i = 0; i < data.length; i++)
            if (data[i].triggeredOnStart !== undefined && data[i].repeat) { data[i].running = false; n++; }
        return n;
    })()""")
    assert stopped == 2, f"expected LinkPage's two polling timers, stopped {stopped}"
    ui.js("app.refreshMe(function () { platform.mark('link-synced') })")
    wait_for_mark(ui, "link-synced")


def check_qr_loading_and_linked_states(ui):
    hold_link_state(ui)
    # Use local images to control loading without relying on network timing.
    first = ui.tmp / "first-qr.png"
    second = ui.tmp / "second-qr.png"
    first.write_bytes(ui.relay.fake.qr_png)
    second.write_bytes(ui.relay.fake.qr_png)
    ui.pjs("status = 0; app.accountState = 'starting'; qrCard.readySlot = -1")
    wait(350)
    assert ui.pjs("qrCard.shown") is False
    assert ui.pjs("qrCard.children[1].visible") is True
    ui.pjs("app.accountState = 'linking'; qrCard.firstSource = " + json.dumps(first.as_uri()))
    wait_until(ui, "qrCard.readySlot === 0")
    assert ui.pjs("qrCard.shown") is True
    assert ui.pjs("qrCard.children[1].visible") is False

    # A refresh targets the hidden slot and retains the last image if loading fails.
    ui.pjs("qrTick++")
    assert ui.pjs("qrCard.secondSource === qrCard.nextSource") is True
    ui.pjs("qrCard.secondSource = " + json.dumps((ui.tmp / "missing.png").as_uri()))
    wait(350)
    assert ui.pjs("qrCard.shown && qrCard.readySlot === 0") is True
    assert ui.pjs("qrCard.firstSource") == first.as_uri()
    ui.pjs("qrCard.secondSource = " + json.dumps(second.as_uri()))
    wait_until(ui, "qrCard.readySlot === 1")
    slot = 1
    source = second.as_uri()
    ui.pjs("finish()")
    assert ui.pjs("done") is True
    assert ui.pjs("qrCard.shown") is True
    assert ui.pjs("qrCard.firstSource" if slot == 0 else "qrCard.secondSource") == source
    assert ui.pjs("qrCard.children[1].visible") is False

    # If the link completes before an image arrives, the loading indicator still disappears.
    ui.pjs("done = false; app.accountState = 'starting'; qrCard.readySlot = -1")
    wait(350)
    ui.pjs("finish()")
    assert ui.pjs("done") is True
    assert ui.pjs("qrCard.children[1].visible") is False


def check_welcome_icon(ui):
    ui.js("app.pageStack.push(Qt.resolvedUrl('WelcomePage.qml'), {fromSettings: true})")
    wait(100)
    ui.pjs("advanced = false; signupMode = ''; busy = true; ok = false")
    wait(400)
    assert ui.pjs("autoJoining") is True
    assert ui.pjs("appIcon.scale") > 1
    ui.pjs("ok = true; result = 'Joined'")
    scale = ui.pjs("appIcon.scale")
    wait(250)
    assert ui.pjs("appIcon.scale") == scale


def check_composer_actions(ui):
    ui.js("app.pageStack.push(Qt.resolvedUrl('ChatPage.qml'), "
          + "{chatId: " + json.dumps(MILA) + ", chatName: 'Mila', loaded: true})")
    ui.pjs("""
        msgs.append(toRow({id: 'photo', me: false, type: 'image', body: 'At the park', ts: 1}));
        msgs.append(toRow({id: 'mine', me: true, type: 'text', body: 'Sent text', ts: 2}));
        composer.text = 'Unsent draft'
    """)
    ui.pjs("startReply(0)")
    assert ui.pjs("replyId") == "photo"
    assert ui.pjs("replyText") == "Photo: At the park"
    assert ui.pjs("composer.text") == "Unsent draft"

    ui.pjs("startEdit(1)")
    assert ui.pjs("replyId") == ""
    assert ui.pjs("editId") == "mine"
    assert ui.pjs("composer.text") == "Sent text"
    assert ui.pjs("Store.draft(chatId)") == "Unsent draft"
    ui.pjs("composer.text = 'Abandoned edit'")
    wait(800)
    assert ui.pjs("Store.draft(chatId)") == "Unsent draft"
    ui.pjs("startReply(0)")
    assert ui.pjs("editId") == ""
    assert ui.pjs("replyId") == "photo"
    assert ui.pjs("composer.text") == "Unsent draft"

    # Submitting unchanged text restores the draft without marking the message edited.
    ui.pjs("startEdit(1); send()")
    assert ui.pjs("editId === '' && replyId === ''") is True
    assert ui.pjs("composer.text") == "Unsent draft"
    assert ui.pjs("msgs.get(1).edited") is False

    # Over the relay's 4096-char cap: refused on the phone with a note, nothing queued.
    ui.pjs("editId = ''; composer.text = 'x'.repeat(4097)")
    queued_before = ui.js("app.outbox.items.length")
    ui.pjs("send()")
    assert ui.pjs("sendNote") != ""
    assert ui.js("app.outbox.items.length") == queued_before
    assert ui.pjs("composer.text.length") == 4097  # text kept, not silently truncated
    ui.pjs("composer.text = 'short enough'; send()")
    assert ui.js("app.outbox.items.length") == queued_before + 1


def check_reaction_preview(ui):
    ui.js("app.pageStack.push(Qt.resolvedUrl('ChatPage.qml'), "
          + "{chatId: " + json.dumps(MILA) + ", chatName: 'Mila', loaded: true})")
    before = [{"e": "❤️", "n": 2, "me": True}, {"e": "👍", "n": 1, "me": False}]
    js_before = json.dumps(before)
    updated = ui.pjs(f"""(function () {{
        var before = {js_before};
        var changed = Util.withMyReaction(before, '❤', '👍');
        return JSON.stringify({{before: before, changed: changed}});
    }})()""")
    assert json.loads(updated) == {
        "before": before,
        "changed": [{"e": "❤️", "n": 1, "me": False}, {"e": "👍", "n": 2, "me": True}],
    }
    assert ui.pjs("Util.withMyReaction([{e: '❤️', n: 1, me: true}], '❤', '').length") == 0
    assert ui.pjs("Emoji.image('❤️', 'http://relay')") == "../emoji/2764.png"
    assert ui.pjs("Emoji.image('👍🏽', 'http://relay')") == "http://relay/emoji/1f44d-1f3fd.png?s=40"

    # The relay has no such message, so the optimistic change will get a 404.
    ui.pjs("""
        msgs.append(toRow({id: 'picked', type: 'text', ts: 2, reactions: [{e: '👍', n: 1, me: true}]}));
        reactId = 'picked';
        msgs.insert(0, toRow({id: 'older', type: 'text', ts: 1}));
        reactPicker.pick('😂');
    """)
    assert ui.pjs("msgs.get(indexOf('older')).myReaction") == ""
    assert ui.pjs("msgs.get(indexOf('picked')).myReaction") == "😂"
    def wait_for_action_failure():
        for _ in range(40):
            wait(50)
            if ui.js("toast.text") == "Reaction not sent: Not found":
                return
        raise AssertionError("The relay failure did not reach the chat")

    wait_for_action_failure()
    assert ui.pjs("msgs.get(indexOf('picked')).myReaction") == "👍"
    assert json.loads(ui.pjs("msgs.get(indexOf('picked')).reactions")) == [{"e": "👍", "n": 1, "me": True}]

    # An authoritative event between the optimistic update and its failure owns the row now.
    ui.js("toast.text = ''")
    ui.pjs("""
        app.lastSendAt = 0;
        react('picked', '😂');
        app.messageEvent({id: 'picked', chat: chatId, type: 'text', ts: 2, reactions: [{e: '❤️', n: 2, me: true}]});
    """)
    wait_for_action_failure()
    assert ui.pjs("msgs.get(indexOf('picked')).myReaction") == "❤️"
    assert json.loads(ui.pjs("msgs.get(indexOf('picked')).reactions")) == [{"e": "❤️", "n": 2, "me": True}]


def check_link_gate(ui):
    """No chat screen without a linked WhatsApp, and no link screen once there is one."""
    def current():
        return ui.js("app.pageStack.currentPage.objectName")

    def wait_for_page(name):
        deadline = time.monotonic() + 6
        while current() != name:
            assert time.monotonic() < deadline, f"still on {current()}, wanted {name}"
            wait(25)

    assert current() == "chatListPage"
    assert ui.js("app.gated") is False

    # A server-side reconnect keeps the chats; only a real "not linked" takes them away.
    ui.js("app.accountState = 'connecting'")
    assert current() == "chatListPage"
    ui.js("app.stopPolling()")
    ui.js("app.pageStack.push(Qt.resolvedUrl('SettingsPage.qml'))")
    assert ui.pjs("signOutButton.visible") is True
    ui.js("app.numberTag = 'stale'")
    ui.js("app.addToInbox({id: 'q1', chat: 'gone', ts: 1, body: 'hi', type: 'text'})")
    assert ui.js("app.inbox.count") == 1
    ui.js("app.accountState = 'unlinked'")
    wait(100)
    assert ui.js("app.pageStack.depth") == 1
    assert current() == "linkPage"
    assert ui.js("app.numberTag") != "stale"  # the next link may be another number
    assert ui.js("app.inbox.count") == 0  # nothing left to quick-reply to or be reminded of

    # The server still has the session, so the link page leads straight back.
    wait_for_page("chatListPage")
    assert ui.js("app.gated") is False

    # A /chats answer asked before an unlink must not bring the old account's chats back.
    ui.js("app.loadChats(function () { platform.mark('stale-chats') }); app.forgetLinked(); app.chats.clear()")
    wait_for_mark(ui, "stale-chats")
    assert ui.js("app.chats.count") == 0

    ui.js("app.signOut()")
    wait_for_page("linkPage")
    assert ui.js("app.pageStack.depth") == 1
    assert ui.js("app.chats.count") == 0
    assert ui.js("app.everLinked()") is False
    ui.js("app.stopPolling()")
    ui.js("app.pageStack.push(Qt.resolvedUrl('SettingsPage.qml'))")
    assert ui.pjs("signOutButton.visible") is False


def check_reconnect(ui):
    """A server that answers again ends the banner at once, and a refresh replaces a waiting long-poll."""
    ui.js("Live.xhr.old = true; app.reconnect()")
    assert ui.js("app.polling && Live.xhr.old !== true") is True
    ui.js("app.stopPolling()")
    ui.js("app.pollFailures = 1; app.online = false")
    ui.js("app.refreshMe(function () { platform.mark('me') })")
    wait_for_mark(ui, "me")
    assert ui.js("app.online") is True
    assert ui.js("app.pollFailures") == 1  # only a long-poll that works resets it


def check_server_rename(ui):
    """A phone saved under the server's old name keeps its link, chats and unsent messages."""
    ui.js("app.stopPolling(); app.outbox.close()")
    old = "http://old.example:1"
    kept = {"seq:": "7", "chats:": "[]", "linked:#acct-old": "1", "outbox:#acct-old": '[{"cid":"c1"}]'}

    def key(name, base, tag):
        prefix, _, had_tag = name.partition("#")
        return prefix + base + (tag if had_tag else "")

    now = ui.js("config.relayUrl")
    for name, value in kept.items():
        ui.js(f"Store.set({json.dumps(key(name, old, '#acct-old'))}, {json.dumps(value)})")
    ui.config.moved_url, ui.config.moved_tag = old, "acct-old"
    ui.js("app.moveServer()")
    for name, value in kept.items():
        assert ui.js(f"Store.get({json.dumps(key(name, now, '#acct-set'))}, '')") == value, name
        assert ui.js(f"Store.get({json.dumps(key(name, old, '#acct-old'))}, '')") == "", name
    assert ui.config.moved_url == ""  # told the shell the move is finished

    # The old name typed in again later: its queue joins the one already under the new name. c1 is
    # under both, as after a move cut short between the copy and the delete.
    ui.js(f"Store.set({json.dumps(key('outbox:#acct-old', old, '#acct-old'))}, "
          f"{json.dumps(json.dumps([{'cid': 'c1'}, {'cid': 'c2'}]))})")
    ui.config.moved_url, ui.config.moved_tag = old, "acct-old"
    ui.js("app.moveServer()")
    queue = json.loads(ui.js(f"Store.get({json.dumps(key('outbox:#acct-old', now, '#acct-set'))}, '')"))
    assert [item["cid"] for item in queue] == ["c1", "c2"]


def deliver_message(ui, message_id, **overrides):
    message = {"id": message_id, "chat": MILA, "type": "text", "body": message_id,
               "ts": 1, "new": True, "me": False}
    message.update(overrides)
    start = len(ui.log)
    ui.js("app.handleEvent(" + json.dumps({"kind": "msg", "data": message}) + ")")
    return [entry for entry in ui.log[start:]
            if entry == "TONE" or entry.startswith(("NOTIFY ", "VIBRATE "))]


def check_message_tone_setting(ui):
    def open_settings():
        ui.js("app.pageStack.push(Qt.resolvedUrl('SettingsPage.qml'))")
        assert ui.pjs("toneSwitch.visible") is True

    ui.js("app.upsertChat({id: " + json.dumps(MILA) + ", name: 'Mila'})")
    open_settings()
    assert ui.pjs("toneSwitch.checked") is True
    assert ui.js("config.tone") is True
    assert deliver_message(ui, "Default tone") == [
        "NOTIFY Mila: Default tone", "TONE", "VIBRATE 250",
    ]

    ui.pjs("toneSwitch.checked = false")
    assert ui.js("config.tone") is False
    ui.js("app.lastNotify = 0")
    assert deliver_message(ui, "Tone off") == ["NOTIFY Mila: Tone off", "VIBRATE 250"]
    ui.js("app.pageStack.pop()")
    open_settings()
    assert ui.pjs("toneSwitch.checked") is False

    ui.pjs("toneSwitch.checked = true")
    assert ui.js("config.tone") is True
    ui.js("config.vibrate = false; app.lastNotify = 0")
    assert deliver_message(ui, "Tone only") == ["NOTIFY Mila: Tone only", "TONE"]


def check_message_tone_eligibility(ui):
    chat = json.dumps(MILA)
    ui.js(f"app.upsertChat({{id: {chat}, name: 'Mila', muted: true}})")
    assert deliver_message(ui, "Muted chat") == []

    ui.js(f"app.setChatField({chat}, 'muted', false); app.openChat = {chat}")
    assert deliver_message(ui, "Open chat") == []

    ui.js("app.openChat = ''")
    assert deliver_message(ui, "Outgoing", me=True) == []
    assert deliver_message(ui, "Message update", new=False) == []

    # Suppressed events must not consume the next popup and its tone.
    assert deliver_message(ui, "First incoming", type="image") == [
        "NOTIFY Mila: Photo: First incoming", "TONE", "VIBRATE 250",  # a caption shows, like a text's body
    ]
    assert deliver_message(ui, "Same burst") == []

    # Move past the burst window without waiting on wall-clock time.
    ui.js("app.lastNotify -= 3000")
    assert deliver_message(ui, "After burst") == [
        "NOTIFY Mila: After burst", "TONE", "VIBRATE 250",
    ]


def check_archived_navigation(ui):
    old = json.dumps(OLD)
    wait_until(ui, f"app.archived.count === 1 && app.archived.get(0).chatId === {old}")
    assert ui.pjs("list.footerItem.visible") is True
    assert ui.pjs(f"app.indexIn(list.model, {old})") == -1

    # Make the archived fixture eligible for both chips. It should still only
    # show up when searching or when the archive page is open.
    ui.js(f"app.setChatField({old}, 'group', true)")
    for chip in ("unread", "groups"):
        ui.pjs(f"filter = '{chip}'")
        assert ui.pjs("list.footerItem.visible") is False
        assert ui.pjs(f"app.indexIn(list.model, {old})") == -1
    ui.pjs("filter = 'all'; query = 'FLATMATES'")
    assert ui.pjs("list.footerItem.visible") is False
    wait_until(ui, f"list.count === 1 && view.get(0).chatId === {old}")

    ui.pjs("query = ''; list.footerItem.clicked()")
    assert ui.js("app.pageStack.currentPage.objectName") == "archivedPage"
    wait_until(ui, "list.itemAtIndex(0) !== null")
    ui.pjs("list.itemAtIndex(0).clicked()")
    assert ui.pjs("chatId") == OLD
    assert ui.pjs("chatName") == "Old flatmates"
    ui.js("app.pageStack.pop()")
    assert ui.js("app.openChat") == ""

    # Losing the last archived chat while this page is open reveals its empty state.
    ui.js("app.stopPolling()")  # a poll would bring the fixture chat straight back
    ui.js(f"app.removeChat({old})")
    assert ui.pjs("list.count") == 0
    wait_until(ui, """(function visibleEmptyState(item) {
        if (item.title === 'No archived chats') return item.visible;
        for (var i = 0; i < item.children.length; i++) {
            if (visibleEmptyState(item.children[i])) return true;
        }
        return false;
    })(page)""")
    ui.js("app.pageStack.pop()")
    assert ui.pjs("list.footerItem.visible") is False
    assert ui.pjs("list.footerItem.height") == 0


def check_archived_events(ui):
    old = json.dumps(OLD)
    wait_until(ui, f"app.chatById({old}) !== null && app.chatById({json.dumps(MILA)}) !== null")
    ui.js("app.stopPolling()")

    def event(kind, **data):
        ui.js(f"app.handleEvent({json.dumps({'kind': kind, 'data': data})})")

    event("typing", chat=OLD, state="typing", who="")
    assert ui.js(f"app.chatById({old}).typing") == "typing"
    # Age the deadline so the real expiry timer can clear it on its next tick.
    ui.js(f"app.setChatField({old}, 'typingUntil', 1)")
    wait_until(ui, f"app.chatById({old}).typing === '' && app.typingActive === 0")

    assert deliver_message(ui, "Archived incoming", chat=OLD, archived=True) == []
    # ...but an @mention in an archived chat still interrupts
    ui.js("app.lastNotify = 0")
    assert deliver_message(ui, "Archived mention", chat=OLD, archived=True, mentions_me=True) == [
        "NOTIFY Old flatmates: Archived mention", "TONE", "VIBRATE 250",
    ]
    ui.js("app.lastNotify = 0")  # the mention's popup arms the 3 s burst throttle
    assert deliver_message(ui, "Active incoming") == [
        "NOTIFY Mila Jansen: Active incoming", "TONE", "VIBRATE 250",
    ]
    event("chat", id=OLD, name="Old flatmates", archived=True, ts=2, snippet="Archived incoming", unread=4)
    assert ui.js(f"app.indexIn(app.chats, {old})") == -1
    assert ui.js(f"app.chatById({old}).snippet") == "Archived incoming"
    assert ui.js(f"app.chatById({old}).unread") == 4

    event("chat", id=OLD, name="Old flatmates", archived=False, ts=2, unread=4)
    assert ui.js("app.archived.count") == 0
    assert ui.js(f"app.indexIn(app.chats, {old})") >= 0
    ui.js("app.lastNotify = 0")
    assert deliver_message(ui, "After unarchiving", chat=OLD) == [
        "NOTIFY Old flatmates: After unarchiving", "TONE", "VIBRATE 250",
    ]


def check_archived_cache(ui):
    wait_until(ui, "app.archived.count === 1")
    ui.js("""app.stopPolling(); app.chats.clear(); app.archived.clear();
        for (var i = 0; i < 61; i++)
            app.upsertChat({id: 'active-' + i, name: 'Active', ts: i});
        for (var j = 0; j < 41; j++)
            app.upsertChat({id: 'archived-' + j, name: 'Archived', ts: j, archived: true});
        app.saveChats()""")
    # Read the restored models in the same turn as start(), before the
    # network refresh can replace them with the relay's fixtures.
    restored = ui.js("""app.start(); (function () {
        function ids(model) {
            var result = [];
            for (var i = 0; i < model.count; i++) result.push(model.get(i).chatId);
            return result;
        }
        return JSON.stringify([ids(app.chats), ids(app.archived)]);
    })()""")
    assert json.loads(restored) == [
        [f"active-{i}" for i in range(60, 0, -1)],
        [f"archived-{i}" for i in range(40, 0, -1)],
    ]


def check_local_archive(ui):
    mila = json.dumps(MILA)
    wait_until(ui, f"app.chatById({mila}) !== null && app.archived.count === 1")
    ui.js("app.stopPolling()")
    before = ui.pjs("app.chats.count")
    assert ui.pjs(f"app.indexIn(app.chats, {mila})") >= 0
    assert ui.pjs("list.footerItem.visible") is True  # the WhatsApp-archived fixture is already there

    # Archive on this phone: the row leaves the main list, lands in the phone-only model,
    # and the preference is persisted under one JSON key.
    ui.js(f"app.setLocalArchived({mila}, true)")
    assert ui.pjs(f"app.indexIn(app.chats, {mila})") == -1
    assert ui.pjs(f"app.indexIn(app.localArchived, {mila})") == 0
    assert ui.pjs("app.chats.count") == before - 1
    assert ui.js("app.isLocalArchived(%s)" % mila) is True
    assert json.loads(ui.js("JSON.stringify(Store.archivedIds())")) == [MILA]
    assert ui.pjs("list.footerItem.visible") is True
    footer_text = ui.pjs("""(function find(item) {
        if (item.objectName === 'archivedRowText') return item.text;
        for (var i = 0; i < item.children.length; i++) {
            var r = find(item.children[i]);
            if (r !== undefined) return r;
        }
        return undefined;
    })(list.footerItem)""")
    assert footer_text == "Archived (2)", footer_text

    # Searching still reaches a phone-only archived chat; the chips do not.
    ui.pjs("query = 'mila'")
    wait_until(ui, f"view.count === 1 && view.get(0).chatId === {mila}")
    for chip in ("unread", "groups"):
        ui.pjs(f"filter = '{chip}'; query = ''")
        assert ui.pjs(f"app.indexIn(view, {mila})") == -1
    ui.pjs("filter = 'all'")

    # The archived page lists it alongside the WhatsApp-archived one, flagged as phone-only.
    ui.pjs("query = ''; list.footerItem.clicked()")
    assert ui.js("app.pageStack.currentPage.objectName") == "archivedPage"
    wait_until(ui, f"list.count === 2 && list.model.get(1).chatId === {mila} && list.model.get(1).localArch === true")
    assert ui.pjs("list.model.get(0).localArch") is False

    # Phone-only archived chats stay silent too — except an @mention, which interrupts.
    ui.js("app.lastNotify = 0")
    assert deliver_message(ui, "Local archived ping") == []
    ui.js("app.lastNotify = 0")
    assert deliver_message(ui, "Local archived mention", mentions_me=True) == [
        "NOTIFY Mila Jansen: Local archived mention", "TONE", "VIBRATE 250",
    ]

    # Unarchive from the page: back in the main list, combined model refilled, footer back to 1.
    ui.js(f"app.setLocalArchived({mila}, false)")
    assert ui.pjs(f"app.indexIn(app.chats, {mila})") >= 0
    assert ui.pjs("app.localArchived.count") == 0
    assert ui.js("JSON.stringify(Store.archivedIds())") == "[]"
    wait_until(ui, "list.count === 1 && list.model.get(0).localArch === false")
    ui.js("app.pageStack.pop()")
    wait_until(ui, """(function find(item) {
        if (item.objectName === 'archivedRowText') return item.text === 'Archived (1)';
        for (var i = 0; i < item.children.length; i++)
            if (find(item.children[i])) return true;
        return false;
    })(list.footerItem)""")

    # A server refresh must not resurrect it into the main list: loadChats re-sorts by the pref.
    ui.js(f"app.setLocalArchived({mila}, true)")
    ui.js("app.loadChats(null)")
    wait_until(ui, f"app.indexIn(app.localArchived, {mila}) === 0 && app.indexIn(app.chats, {mila}) === -1")
# Hold only the requests involved in these cases. Tests deliver the replies in
# a chosen order while the actual QML search and chat models run unchanged.
REQUEST_LINE = "    function request(method, path, body, cb, base) {"
HOLD_ARCHIVE_REQUESTS = (
    f"main.qml|{REQUEST_LINE}|"
    "    property var heldArchiveRequests: null\n"
    f"{REQUEST_LINE}\n"
    """        if (heldArchiveRequests !== null && ["/chats", "/search"].indexOf(path.split("?")[0]) >= 0) {
            var pending = {path: path, reply: cb, abort: function () {}};
            heldArchiveRequests.push(pending);
            return pending;
        }
"""
)


def hold_archive_requests(ui):
    wait_until(ui, "app.chats.count > 0")
    ui.js("app.stopPolling(); app.heldArchiveRequests = []")


def archive_reply(ui, index, status=200, **data):
    ui.js(f"app.heldArchiveRequests[{index}].reply({status}, {json.dumps(data)})")


def archive_hit(chat, **fields):
    return {"id": chat + "-hit", "chat": chat, "chat_name": chat, "type": "text",
            "body": "pizza tonight", "ts": 20, "unread": 2, **fields}


def visible_archive_hits(ui):
    return json.loads(ui.pjs("""(function () {
        var ids = [];
        for (var i = 0; i < view.count; i++)
            if (view.get(i).section === 'Messages') ids.push(view.get(i).msgId);
        return JSON.stringify(ids);
    })()"""))


def check_archive_search_moves(ui):
    hold_archive_requests(ui)
    ui.js("""app.chats.clear(); app.archived.clear();
        app.upsertChat({id:'moving', name:'Moving', group:true, ts:20, unread:3, muted:true,
                        snippet:'Photo', snippet_me:true, snippet_type:'image'});
        app.upsertChat({id:'returning', name:'Returning', ts:10, unread:2, archived:true});
        app.upsertChat({id:'newer', name:'Newer', ts:30, archived:true});
        app.upsertChat({id:'older', name:'Older', ts:5, archived:true});
        app.setChatField('moving', 'typing', 'typing'); app.setChatField('moving', 'typingUntil', 123);
        app.saveChats()
    """)
    ui.pjs("filter = 'unread'; query = 'pizza'")
    wait_until(ui, "app.heldArchiveRequests.length === 1")
    archive_reply(ui, 0, messages=[
        archive_hit("moving", archived=True), archive_hit("returning", archived=False),
        archive_hit("older"), archive_hit("unlisted", archived=True),
    ])
    assert ui.js("app.chats.count === 1 && app.chats.get(0).chatId === 'returning'") is True
    assert ui.js("app.archived.count === 3 && app.archived.get(0).chatId === 'newer' && "
                 "app.archived.get(1).chatId === 'moving' && app.archived.get(2).chatId === 'older'") is True
    assert ui.js("""(function (chat) {
        return chat.name === 'Moving' && chat.group && chat.unread === 3 && chat.muted &&
               chat.snippet === 'Photo' && chat.snippetMe && chat.snippetType === 'image' &&
               chat.typing === 'typing' && chat.typingUntil === 123;
    })(app.chatById('moving'))""") is True
    assert visible_archive_hits(ui) == ["returning-hit"]
    assert ui.js("""(function () {
        var cached = Store.getJson('chats:' + config.relayUrl, []);
        return cached.some(function (c) { return c.id === 'moving' && c.archived; }) &&
               cached.some(function (c) { return c.id === 'returning' && !c.archived; });
    })()""") is True


def check_archive_search_stale(ui):
    hold_archive_requests(ui)
    chat = {"id": "racing", "name": "Racing", "ts": 20, "unread": 2}
    ui.js(f"app.upsertChat({json.dumps(chat)})")
    ui.pjs("filter = 'unread'; query = 'pizza'")
    wait_until(ui, "app.heldArchiveRequests.length === 1")
    ui.js(f"app.handleEvent({json.dumps({'kind': 'chat', 'data': dict(chat, archived=True)})})")
    archive_reply(ui, 0, messages=[archive_hit("racing", archived=False)])
    assert ui.js("app.modelOf('racing') === app.archived") is True
    assert visible_archive_hits(ui) == []
    ui.pjs("filter = 'all'")
    assert visible_archive_hits(ui) == ["racing-hit"]


def check_archive_search_refresh(ui):
    hold_archive_requests(ui)
    ui.pjs("filter = 'unread'; query = 'pizza'")
    wait_until(ui, "app.heldArchiveRequests.length === 1")
    archive_reply(ui, 0, messages=[archive_hit("unlisted", archived=False)])
    assert visible_archive_hits(ui) == ["unlisted-hit"]

    ui.js("app.loadChats()")
    archive_reply(ui, 1, status=503)
    assert ui.js("app.heldArchiveRequests.length") == 2

    ui.js("app.loadChats()")
    archive_reply(ui, 2, chats=[], archived=[])
    assert ui.js("app.heldArchiveRequests.length") == 4
    assert ui.js("app.heldArchiveRequests[3].path") == "/search?q=pizza"
    archive_reply(ui, 3, messages=[archive_hit("unlisted", archived=True)])
    assert ui.js("app.modelOf('unlisted') === null") is True
    assert visible_archive_hits(ui) == []

    ui.pjs("query = 'p'")
    ui.js("app.loadChats()")
    archive_reply(ui, 4, chats=[], archived=[])
    assert ui.js("app.heldArchiveRequests.length") == 5


def check_native_links_and_calls(ui):
    def opened(action):
        start = len(ui.log)
        action()
        wait(50)
        return [e for e in ui.log[start:] if e.startswith("OPEN")]

    def green_key():
        QTest.keyClick(ui.view, Qt.Key.Key_Yes)  # Qt 4.7.4 on Symbian: EKeyYes -> Key_Yes

    def dial_key():
        QTest.keyClick(ui.view, Qt.Key.Key_Call)  # EKeyDial -> Key_Call

    # On the chat list the green key is the phone's: nothing claims it.
    assert ui.js("platform.callKeyEnabled") is False
    assert opened(green_key) == []

    ui.js("app.pageStack.push(Qt.resolvedUrl('ChatPage.qml'), "
          + "{chatId: " + json.dumps(MILA) + ", chatName: 'Mila', loaded: true})")
    wait(400)
    assert ui.pjs("callNumber") == "+31611111111"
    assert ui.js("platform.callKeyEnabled") is True
    assert opened(green_key) == ["OPEN tel:+31611111111"]
    assert opened(dial_key) == ["OPEN tel:+31611111111"]
    assert opened(lambda: ui.pjs("app.call(callNumber)")) == ["OPEN tel:+31611111111"]

    body = "Menu at www.example.com/menu, or call +31 20 123 4567"
    for row in ({"id": "lnk", "me": False, "type": "text", "ts": 4, "body": body},
                {"id": "url", "me": False, "type": "text", "ts": 5, "body": "www.example.com/menu"},
                {"id": "plain", "me": False, "type": "text", "ts": 6, "body": "See you at 8"}):
        ui.pjs("msgs.append(toRow(" + json.dumps(row) + "))")
    wait(200)
    ui.pjs("list.positionViewAtEnd()")
    wait(200)
    assert ui.pjs("lastMessage.richBody") == ""  # nothing to tap: stays plain text

    # A point on a bubble's text, in window coordinates: for "url" every character is the link.
    def on_text(msg_id, body):
        ui.pjs("list.positionViewAtIndex(indexOf(" + json.dumps(msg_id) + "), ListView.Center)")
        wait(200)
        xy = ui.pjs("""(function () {
            function find(item, ok) {
                if (ok(item)) return item;
                for (var i = 0; i < item.children.length; i++) { var f = find(item.children[i], ok); if (f) return f; }
                return null;
            }
            var row = find(list.contentItem, function (it) {
                return it.richBody !== undefined && it.richBody.replace(/<[^>]*>/g, "") === %s; });
            var text = find(row, function (it) { return it !== row && it.text === row.richBody; });
            var p = text.mapToItem(app, 12, text.height / 2);
            return p.x + "," + p.y;
        })()""" % json.dumps(body))
        return [float(v) for v in xy.split(",")]

    def tap(x, y, hold_ms=0, dx=0):
        ui.mouse("press", x, y)
        wait(hold_ms or 30)
        for k in range(1, 9 if dx else 1):
            ui.mouse("move", x + dx * k / 8, y)
            wait(30)
        ui.mouse("release", x + dx, y)
        wait(250)

    x, y = on_text("url", "www.example.com/menu")
    # Links are coloured, not anchors: the bubble keeps every press.
    assert "<a" not in ui.pjs("Util.linkify('www.example.com/menu', 'red')")

    # A tap on a bubble with one link opens it.
    assert opened(lambda: tap(x, y)) == ["OPEN http://www.example.com/menu"]
    # Holding the link opens the message menu, not the link.
    assert opened(lambda: tap(x, y, hold_ms=1000)) == []
    assert ui.pjs("messageMenu.visible") is True
    ui.pjs("messageMenu.close()")
    # Swiping from the link starts a reply, and opens nothing.
    assert opened(lambda: tap(x, y, dx=110)) == []
    assert ui.pjs("replyId") == "url"
    ui.pjs("closeContext()")

    # Several links: the tap asks which.
    x, y = on_text("lnk", body)
    assert opened(lambda: tap(x, y)) == []
    assert ui.pjs("linkMenu.visible") is True
    assert [ui.pjs(f"linkMenu.links[{i}].target") for i in range(2)] == [
        "http://www.example.com/menu", "tel:+31201234567"]
    assert opened(lambda: ui.pjs("linkMenu.close(); app.openLink(linkMenu.links[1].target)")) == [
        "OPEN tel:+31201234567"]

    # A refused link says so instead of failing silently.
    ui.js("toast.text = ''")
    assert opened(lambda: ui.js("app.openLink('file:///c:/data/x')")) == ["OPEN-REFUSED file:///c:/data/x"]
    assert ui.js("toast.text") == "Couldn't open file:///c:/data/x"

    # Groups have no number to call, and give the green key back to the phone.
    ui.js("app.pageStack.pop()")
    ui.js("app.pageStack.push(Qt.resolvedUrl('ChatPage.qml'), "
          + "{chatId: " + json.dumps(CREW) + ", chatName: 'Crew', isGroup: true, loaded: true})")
    wait(400)
    assert ui.pjs("callNumber") == ""
    assert ui.js("platform.callKeyEnabled") is False
    assert opened(green_key) == []


def check_outbox(ui):
    """A sent message belongs to the window's outbox (not the chat page), saved on the phone: a relay
    that says "wait" or restarting the app never drops it."""
    open_mila = ("app.pageStack.push(Qt.resolvedUrl('ChatPage.qml'), "
                 + "{chatId: " + json.dumps(MILA) + ", chatName: 'Mila'})")
    ui.js(open_mila)
    wait_until(ui, "loaded")
    # The relay said wait: the message is queued, not refused again and not failed.
    ui.js("app.blockSends(60)")
    ui.pjs("composer.text = 'outbox survives leaving'; send()")
    assert ui.js("app.outbox.items.length") == 1
    assert ui.pjs("msgs.get(msgs.count - 1).ack") == "pending"
    wait_until(ui, "slowDown === 'Queued' && app.outbox.retryIn > 50")
    # Starting the app again keeps it: the queue is saved on the phone. (A second page load stalls
    # this desktop harness's network, so the reload is of the queue, not of the page.)
    ui.js("app.outbox.open(app.outbox.storeKey)")
    assert ui.js("app.outbox.items.length") == 1
    assert json.loads(ui.pjs("JSON.stringify(app.outbox.forChat(chatId))"))[0]["text"] == "outbox survives leaving"
    ui.js("app.sendBlockedUntil = 0; app.lastSendAt = 0; app.outbox.schedule(0)")
    wait_until(ui, "app.outbox.items.length === 0", 8000)
    assert ui.js("app.outbox.why") == ""
    wait_until(ui, "(function () { for (var i = 0; i < msgs.count; i++) { var r = msgs.get(i);"
               " if (r.body === 'outbox survives leaving') return r.msgId.indexOf('local-') !== 0; }"
               " return false; })()", 4000)
    # A message the relay can never take (unknown chat) fails visibly instead of looping.
    ui.js("app.sendBlockedUntil = 0; app.lastSendAt = 0")
    ui.js("app.outbox.add({cid: 'c-nowhere-1', chat: 'nobody@c.us', text: 'x', ts: 1})")
    wait_until(ui, "app.outbox.items.length === 0", 8000)
    assert ui.js("toast.text").startswith("Not sent:")
    ui.js("app.stopPolling(); app.outbox.close()")  # nothing left on the relay at shutdown
    wait(300)


def check_expired_media(ui):
    """A picture the relay swept and the gateway no longer has says so; other failures stay as before."""
    expired = "Expired: open it on your main phone"
    old = int(time.time()) - 40 * 86400
    now = int(time.time())
    # Nothing in the fake gateway has bytes for these: old ones answer 410, the recent one 404.
    for mid, ts, kind in (("old-photo", old, "image"), ("old-sticker", old, "sticker"), ("new-photo", now, "image")):
        ui.relay.hook("message.received", m(mid, MILA, "", ts, False, kind, media={"mimetype": "image/jpeg"}))
    # Every ExpiredNote under an item, as "msgId=reason".
    notes = """(function find(item, out) {
        if (item.reason !== undefined && item.failed !== undefined && item.failed)
            out.push(item.msgId + "=" + item.reason + "=" + item.visible);
        for (var i = 0; i < item.children.length; i++) find(item.children[i], out);
        return out;
    })(page, []).sort().join("|")"""
    ui.js("app.pageStack.push(Qt.resolvedUrl('ChatPage.qml'), "
          + "{chatId: " + json.dumps(MILA) + ", chatName: 'Mila', loaded: true})")
    for mid, ts, kind in (("old-photo", old, "image"), ("old-sticker", old, "sticker"), ("new-photo", now, "image")):
        ui.pjs("msgs.append(toRow(" + json.dumps({"id": mid, "me": False, "type": "other" if kind == "sticker" else kind,
                                                  "body": "[Sticker]" if kind == "sticker" else "", "ts": ts}) + "))")
    ui.pjs("msgs.setProperty(indexOf('old-sticker'), 'type', 'sticker')")
    want = f"new-photo==false|old-photo={expired}=true|old-sticker={expired}=true"
    wait_until(ui, f"({notes}) === {json.dumps(want)}", 8000)
    wait(300)
    assert ui.pjs(notes) == want
    ui.shot("chat")
    ui.js("app.pageStack.push(Qt.resolvedUrl('ImageViewerPage.qml'), {msgId: 'old-photo'})")
    wait_until(ui, f"({notes}) === {json.dumps(f'old-photo={expired}=true')}", 8000)
    ui.shot("viewer")
    ui.js("app.pageStack.pop(); app.pageStack.push(Qt.resolvedUrl('ImageViewerPage.qml'), {msgId: 'new-photo'})")
    wait_until(ui, f"({notes}) === 'new-photo==false'", 8000)
    wait(300)
    assert ui.pjs(notes) == "new-photo==false"


if __name__ == "__main__":
    cases = {"empty": ("main", check_empty_chat_list_states),
             "jump": ("main", check_jump_button),
             "link": ("link", check_qr_loading_and_linked_states),
             "welcome": ("main", check_welcome_icon),
             "composer-actions": ("main", check_composer_actions),
             "reaction-preview": ("main", check_reaction_preview),
             "message-tone-setting": ("main", check_message_tone_setting),
             "message-tone-eligibility": ("main", check_message_tone_eligibility),
             "archived-navigation": ("main", check_archived_navigation),
             "archived-events": ("main", check_archived_events),
             "archived-cache": ("main", check_archived_cache),
             "local-archive": ("main", check_local_archive),
             "archive-search-moves": ("main", check_archive_search_moves),
             "archive-search-stale": ("main", check_archive_search_stale),
             "archive-search-refresh": ("main", check_archive_search_refresh),
             "native-links": ("main", check_native_links_and_calls),
             "outbox": ("main", check_outbox),
             "link-gate": ("main", check_link_gate),
             "reconnect": ("main", check_reconnect),
             "server-rename": ("main", check_server_rename),
             "expired-media": ("main", check_expired_media)}
    scenario, check = cases[sys.argv[1]]
    os.environ["HARNESS_LIVE"] = "1"
    if sys.argv[1] == "jump":
        os.environ["HARNESS_PATCH"] = ";;".join(filter(None, [os.environ.get("HARNESS_PATCH"), WATCH_BUBBLE_HEIGHT]))
    elif sys.argv[1].startswith("archive-search-"):
        os.environ["HARNESS_PATCH"] = ";;".join(filter(None, [os.environ.get("HARNESS_PATCH"), HOLD_ARCHIVE_REQUESTS]))
    with tempfile.TemporaryDirectory(prefix="belle-ui-test-") as out:
        ui = Harness(Path(out), scenario)
        try:
            wait(1800)
            check(ui)
            assert not [entry for entry in ui.log if entry.startswith("HARNESS-ERROR")], ui.log
        finally:
            ui.view.setSource(QUrl())
            ui.relay.server.config.timeout_graceful_shutdown = 1
            ui.relay.server.should_exit = True
            ui.relay.thread.join(timeout=5)
            os.close(ui._saved_err)
            shutil.rmtree(ui.tmp, ignore_errors=True)
            assert not ui.relay.thread.is_alive()
    # The relay's worker threads can still be busy with a picture the view no longer wants, and a
    # normal interpreter exit waits for them (sometimes for good). The check is done: leave now.
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(0)
