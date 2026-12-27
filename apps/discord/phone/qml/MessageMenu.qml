// What a message offers: the long-press menu with its reaction bar, the dialogs behind it
// (reactions, server emoji, forward, delete) and the quick replies. Split out of ChatPage.
import QtQuick 1.1
import com.nokia.symbian 1.1
import "js/theme.js" as T
import "js/util.js" as U
import "js/emojibar.js" as EB
import "js/emojipics.js" as EP

Item {
    id: actions
    property variant chat    // the ChatPage
    property alias menu: msgMenu

    ContextMenu {
        id: msgMenu
        property string author: ""
        property string authorId: ""
        property string body: ""
        property string mid: ""
        property string nonce: ""
        property string sendState: ""
        property string when: ""
        property string link: ""
        property bool systemMsg: false
        property bool mine: false
        property string raw: ""
        property string reactions: ""
        property string cid: ""
        property bool canThread: false
        MenuLayout {
            // One-tap reactions, like Discord's Wear OS app: your five most used (rankEmoji).
            // A plain MenuItem so the menu lays it out; the cells take the taps themselves.
            MenuItem {
                id: reactBar
                text: ""
                visible: msgMenu.sendState === "" && barModel.count > 0
                Row {
                    anchors.centerIn: parent
                    Repeater {
                        model: barModel
                        Item {
                            width: Math.floor(reactBar.width / 5)
                            height: reactBar.height
                            // Black like the pictures' baked-in background; a blurple ring: you reacted with it.
                            Rectangle {
                                anchors.centerIn: parent
                                width: 52; height: 44; radius: 10
                                color: cellArea.pressed ? T.bgPressed : T.bgChat
                                border.width: picked ? 2 : 0
                                border.color: T.accent
                            }
                            Image {
                                anchors.centerIn: parent
                                width: EP.SIZE; height: EP.SIZE
                                sourceSize.width: EP.SIZE; sourceSize.height: EP.SIZE
                                source: src
                                asynchronous: true
                                smooth: false
                            }
                            MouseArea {
                                id: cellArea
                                anchors.fill: parent
                                onClicked: actions.reactFromBar(key, picked)
                            }
                        }
                    }
                }
            }
            MenuItem { text: msgMenu.when; onClicked: {} }
            MenuItem {
                text: "Reply"
                visible: msgMenu.sendState === "" && !msgMenu.systemMsg
                onClicked: chat.startReply(msgMenu.mid, msgMenu.author, msgMenu.body)
            }
            MenuItem {
                text: "Quick reply…"
                visible: msgMenu.sendState === "" && !msgMenu.systemMsg && !msgMenu.mine
                onClicked: actions.openQuick(msgMenu.mid)
            }
            MenuItem {
                text: "More reactions…"
                visible: msgMenu.sendState === ""
                onClicked: actions.openReactions()
            }
            MenuItem {
                text: "Start thread\u2026"
                visible: msgMenu.canThread
                onClicked: chat.app.openNewThread(chat.client.currentChannel, msgMenu.mid, "", msgMenu.body)
            }
            MenuItem {
                text: "Forward\u2026"
                visible: msgMenu.sendState === "" && !msgMenu.systemMsg
                onClicked: actions.openForward()
            }
            MenuItem {
                text: "Edit"
                visible: msgMenu.mine && msgMenu.sendState === "" && !msgMenu.systemMsg && msgMenu.raw !== ""
                onClicked: chat.startEdit(msgMenu.mid, msgMenu.raw)
            }
            MenuItem {
                text: "Delete"
                visible: msgMenu.mine && msgMenu.sendState === "" && !msgMenu.systemMsg
                onClicked: {
                    deleteDialog.cid = chat.client.currentChannel;
                    deleteDialog.mid = msgMenu.mid;
                    deleteDialog.open();
                }
            }
            MenuItem { text: "Copy text"; visible: msgMenu.body !== ""; onClicked: chat.app.copy(msgMenu.body) }
            MenuItem {
                text: "Open link"
                visible: msgMenu.link !== ""
                onClicked: {
                    if (!Qt.openUrlExternally(msgMenu.link))
                        chat.app.toast("Couldn't open the link.");
                }
            }
            MenuItem {
                text: "Mention " + msgMenu.author
                visible: msgMenu.sendState === "" && !msgMenu.systemMsg
                onClicked: chat.mention(msgMenu.author, msgMenu.authorId)
            }
            MenuItem {
                text: "Retry sending"
                visible: msgMenu.sendState === "failed" || msgMenu.sendState === "queued"
                onClicked: chat.client.retry(msgMenu.nonce)
            }
            MenuItem {
                text: "Discard"
                visible: msgMenu.sendState === "failed" || msgMenu.sendState === "queued"
                onClicked: chat.client.discard(msgMenu.nonce)
            }
        }
    }

    function open(i) {
        var m = chat.client.messageModel.get(i);
        msgMenu.author = m.author;
        msgMenu.authorId = m.authorId;
        msgMenu.body = m.body;
        msgMenu.mid = m.mid;
        msgMenu.nonce = m.nonce;
        msgMenu.sendState = m.sendState;
        msgMenu.systemMsg = m.isSystem;
        msgMenu.mine = m.mine;
        msgMenu.raw = m.raw;
        msgMenu.reactions = m.reactions;
        msgMenu.canThread = m.sendState === "" && !m.isSystem && chat.client.canStartThread();
        msgMenu.cid = chat.client.currentChannel;
        fillReactBar(m.sendState === "" ? m.reactions : null);
        msgMenu.when = m.sendState === "" ? "Sent " + U.fullTime(m.ts) : "Not sent yet";
        var url = /https?:\/\/[^\s<>"']+/.exec(m.body);
        msgMenu.link = url ? cleanLink(url[0]) : "";
        chat.app.tap();
        msgMenu.open();
    }

    // ---- reactions: what the message has (yours can be removed), then a quick set.
    // Labels are :shortcodes: like everywhere else (Symbian fonts have no emoji).
    property variant quickReactions: [
        ["\uD83D\uDC4D", ":thumbs_up:"], ["\u2764\uFE0F", ":red_heart:"],
        ["\uD83D\uDE02", ":face_with_tears_of_joy:"], ["\uD83D\uDE2E", ":face_with_open_mouth:"],
        ["\uD83D\uDE22", ":crying_face:"], ["\uD83D\uDE4F", ":folded_hands:"],
        ["\uD83D\uDD25", ":fire:"], ["\uD83C\uDF89", ":party_popper:"]
    ]

    // ---- the reaction bar (top of the long-press menu)
    ListModel { id: barModel }    // key, src, picked (you reacted with it)

    // DECISION POINT for the owner: which five emoji the bar offers.
    // uses: {key: {n: times you reacted with it, t: last time (ms), g: server id for a
    // server's own emoji}}; defaults: the fallback keys, in order; guild: where you are.
    // Default: your most used first (ties: most recent), then the defaults. A server's own
    // emoji only shows in its server (elsewhere Discord wants Nitro).
    function rankEmoji(uses, defaults, guild, max) {
        var used = [];
        for (var k in uses) {
            var u = uses[k];
            if (!u || (u.g && u.g !== guild)) continue;
            used.push({ key: k, n: u.n | 0, t: u.t || 0 });
        }
        used.sort(function (a, b) { return b.n - a.n || b.t - a.t; });
        var out = [], seen = {};
        for (var i = 0; i < used.length && out.length < max; i++) {
            out.push(used[i].key);
            seen[EB.twemojiName(used[i].key)] = true;    // ❤ and ❤️ are one emoji
        }
        for (var j = 0; j < defaults.length && out.length < max; j++) {
            if (seen[EB.twemojiName(defaults[j])]) continue;
            out.push(defaults[j]);
        }
        return out;
    }

    function emojiSource(key) {
        var p = EB.picture(key, EP.BUNDLED, EP.BASE, EP.SIZE);
        return p.local ? p.local : chat.client.mediaUrl(p.media);
    }

    function fillReactBar(reactionsJson) {
        barModel.clear();
        if (reactionsJson === null) return;
        var defaults = [];
        for (var i = 0; i < quickReactions.length; i++) defaults.push(quickReactions[i][0]);
        var keys = rankEmoji(chat.client.emojiUses(), defaults, chat.client.currentGuild, 5);
        var have = EB.mine(reactionsJson);
        for (var j = 0; j < keys.length; j++)
            barModel.append({ key: keys[j], src: emojiSource(keys[j]), picked: !!have[EB.reactionId(keys[j])] });
    }

    function reactFromBar(key, picked) {
        msgMenu.close();
        if (msgMenu.cid !== chat.client.currentChannel) return;   // swiped away meanwhile
        chat.client.react(msgMenu.cid, msgMenu.mid, key, !picked);
        chat.app.tap();
    }

    function openReactions() {
        reactModel.clear();
        var have = {}, rs = [];
        try { rs = msgMenu.reactions !== "" ? JSON.parse(msgMenu.reactions) : []; } catch (e) { rs = []; }
        for (var i = 0; i < rs.length; i++) {
            var r = rs[i];
            have[r.key] = true;
            var label = String(r.label).replace(/</g, "\u2039");   // never markup in a menu row
            reactModel.append({ name: (r.me ? "Remove " : "") + label + " (" + (r.n | 0) + ")", key: String(r.key), "on": !!r.me });
        }
        for (var j = 0; j < quickReactions.length; j++) {
            var q = quickReactions[j];
            if (!have[q[0]]) reactModel.append({ name: q[1], key: q[0], "on": false });
        }
        // DMs have no server emoji of their own.
        if (chat.client.currentGuild !== chat.client.dmGuild)
            reactModel.append({ name: "Server emoji\u2026", key: "", "on": false });
        reactDialog.cid = chat.client.currentChannel;
        reactDialog.mid = msgMenu.mid;
        reactDialog.selectedIndex = -1;
        reactDialog.open();
    }

    ListModel { id: reactModel }

    NameDialog {
        id: reactDialog
        property string cid: ""
        property string mid: ""
        titleText: "React"
        model: reactModel
        onAccepted: {
            if (selectedIndex < 0 || selectedIndex >= reactModel.count) return;
            var r = reactModel.get(selectedIndex);
            if (r.key === "") { actions.openServerEmojis(cid, mid); return; }
            chat.client.react(cid, mid, r.key, !r.on);
            chat.app.tap();
        }
    }

    // The server's custom emoji, shown by name: the dialog rows are plain text.
    // Animated ones only work with Nitro, so they're marked.
    function openServerEmojis(cid, mid) {
        chat.app.tap();
        chat.client.loadEmojis(cid, function (list) {
            if (chat.client.currentChannel !== cid) return;   // swiped away meanwhile
            if (list === null) { chat.app.toast("Couldn't load this server's emoji."); return; }
            if (list.length === 0) { chat.app.toast("This server has no emoji of its own."); return; }
            serverEmojiModel.clear();
            for (var i = 0; i < list.length; i++) {
                var e = list[i];
                serverEmojiModel.append({ name: e.label + (e.animated ? " (animated)" : ""), key: e.key });
            }
            serverEmojiDialog.cid = cid;
            serverEmojiDialog.mid = mid;
            serverEmojiDialog.selectedIndex = -1;
            serverEmojiDialog.open();
        });
    }

    ListModel { id: serverEmojiModel }

    NameDialog {
        id: serverEmojiDialog
        property string cid: ""
        property string mid: ""
        titleText: "Server emoji"
        model: serverEmojiModel
        onAccepted: {
            if (selectedIndex < 0 || selectedIndex >= serverEmojiModel.count) return;
            chat.client.react(cid, mid, serverEmojiModel.get(selectedIndex).key, true);
            chat.app.tap();
        }
    }

    // ---- forward: pick a DM or a channel of this server; Discord shows it as forwarded.
    ListModel { id: forwardModel }

    function openForward() {
        var cid = chat.client.currentChannel;
        var list = chat.client.forwardTargets(cid);
        if (list.length === 0) { chat.app.toast("Nowhere to forward to yet."); return; }
        forwardModel.clear();
        for (var i = 0; i < list.length; i++)
            forwardModel.append({ name: String(list[i].name).replace(/</g, "\u2039"), cid: list[i].cid });
        forwardDialog.cid = cid;
        forwardDialog.mid = msgMenu.mid;
        forwardDialog.selectedIndex = -1;
        forwardDialog.open();
    }

    NameDialog {
        id: forwardDialog
        property string cid: ""
        property string mid: ""
        titleText: "Forward to"
        model: forwardModel
        onAccepted: {
            if (selectedIndex < 0 || selectedIndex >= forwardModel.count) return;
            var to = forwardModel.get(selectedIndex);
            var name = to.name;
            chat.app.tap();
            chat.client.forward(cid, mid, to.cid, function (ok) {
                if (ok) chat.app.toast("Forwarded to " + name + ".");
            });
        }
    }

    // ---- quick replies (Discord's Wear OS app): one tap sends a canned answer, as a
    // reply to the long-pressed message or on its own. :shortcodes: become emoji.
    ListModel {
        id: quickModel
        ListElement { name: "OK" }
        ListElement { name: "Yes" }
        ListElement { name: "No" }
        ListElement { name: "Thanks!" }
        ListElement { name: "Haha :face_with_tears_of_joy:" }
        ListElement { name: "Sounds good :thumbs_up:" }
        ListElement { name: "On my way" }
        ListElement { name: "Can't talk right now" }
        ListElement { name: "Talk later?" }
        ListElement { name: "brb" }
    }

    function openQuick(mid) {
        if (chat.editMid !== "") chat.endEdit();
        quickDialog.cid = chat.client.currentChannel;
        quickDialog.mid = mid;
        quickDialog.titleText = mid !== "" ? "Quick reply" : "Quick message";
        quickDialog.selectedIndex = -1;
        quickDialog.open();
    }

    SelectionDialog {
        id: quickDialog
        property string cid: ""
        property string mid: ""
        model: quickModel
        onAccepted: {
            if (selectedIndex < 0 || selectedIndex >= quickModel.count) return;
            // send() posts to the open channel: never to another one swiped to meanwhile.
            if (cid !== chat.client.currentChannel) return;
            if (chat.client.send(quickModel.get(selectedIndex).name, mid)) {
                chat.app.tap();
                chat.jumpToEnd();
            }
        }
    }

    QueryDialog {
        id: deleteDialog
        property string cid: ""
        property string mid: ""
        titleText: "Delete message?"
        message: "It's deleted for everyone in the channel. This can't be undone."
        acceptButtonText: "Delete"
        rejectButtonText: "Cancel"
        onAccepted: {
            if (chat.editMid === mid) chat.endEdit();
            chat.client.deleteMessage(cid, mid);
        }
    }

    function cleanLink(url) {
        var depth = 0, end = 0;
        for (var i = 0; i < url.length; i++) {
            var ch = url.charAt(i);
            if (ch === "(") depth++;
            else if (ch === ")") {
                if (depth === 0) continue;
                depth--;
            } else if (/[.,;:!?]/.test(ch)) continue;
            end = i + 1;
        }
        return url.substring(0, end);
    }
}
