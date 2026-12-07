import QtQuick 1.1
import com.nokia.symbian 1.1
import "js/Util.js" as Util
import "js/Store.js" as Store
import "js/Emoji.js" as Emoji

Page {
    id: page
    orientationLock: PageOrientation.LockPortrait

    property string chatId: ""
    property string chatName: ""
    property string initials: "#"
    property bool isGroup: false
    property bool muted: false
    property int unreadAtOpen: 0
    property string selectedMessageId: ""
    property bool newerMissing: false      // opened at a search hit: newer messages not loaded yet
    property int newBelow: 0               // messages that came in while scrolled up
    // contentHeight is estimated with mixed bubble heights; use the final delegate's actual bottom.
    property Item lastMessage: null
    property bool atBottom: list.atYEnd || msgs.count === 0
                            || (lastMessage !== null && lastMessage.isLast
                                && Math.abs(lastMessage.y + lastMessage.height - (list.contentY + list.height)) <= 60)
    onAtBottomChanged: if (atBottom) newBelow = 0
    property int loadGen: 0                // bumped by load(): answers for a replaced window are dropped

    property bool loaded: false
    property bool loadingOlder: false
    property bool more: false
    property int unreadMarker: -1
    property string slowDown: ""
    property int retryIn: 0
    property string menuId: ""
    property int menuIndex: menuId !== "" && msgs.count > 0 ? indexOf(menuId) : -1
    property real menuNow: 0               // when the menu opened: edit/unsend have time limits
    property string reactId: ""            // the reaction picker is open for this message
    property int reactIndex: reactId !== "" && msgs.count > 0 ? indexOf(reactId) : -1
    property int actionSerial: 0
    property real reactY: -1               // top of that message on the page: the picker sits just above it
    // replying to, or editing, one message: a bar above the message box says which
    property string replyId: ""
    property string replyWho: ""
    property string replyText: ""
    property string editId: ""
    property string draftBeforeEdit: ""
    property string typingText: ""         // theirs: "typing", "Bob is typing", "recording audio"
    property real typingSentAt: 0          // ours: when we last told WhatsApp we're typing
    property bool restoringDraft: false     // the composer is being filled by us, not typed in
    // "+31611111111" for a one-to-one chat with a known number: Options -> Call and the green key dial it.
    property string callNumber: isGroup ? "" : Util.phoneOf(chatId)
    property bool composerEnterEnabled: status === PageStatus.Active && composer.visible
                                        && composer.activeFocus && app.enterSendsPref && !restoringDraft

    Connections {
        target: platform
        onComposerEnter: if (page.composerEnterEnabled) page.send()
        onCallKey: if (page.status === PageStatus.Active) app.call(page.callNumber)
    }

    ListModel { id: msgs }

    tools: ToolBarLayout {
        ToolButton {
            iconSource: "toolbar-back"
            onClicked: pageStack.pop()
        }
        ToolButton {
            iconSource: "toolbar-menu"
            onClicked: chatOptions.open()
        }
    }

    // ------------------------------------------------------------ model helpers
    function toRow(m) {
        var mine = "";
        var reactions = m.reactions || [];
        for (var i = 0; i < reactions.length; i++)
            if (reactions[i].me)
                mine = reactions[i].e;
        return { msgId: m.id, clientId: m.client_id || "", me: !!m.me, type: m.type, body: m.body || "",
                 ts: m.ts, ack: m.ack || "", author: m.author || "", quoted: m.quoted || "",
                 day: Util.dayKey(m.ts), localPath: m.localPath || "", progress: 0, fresh: false,
                 actionOwner: 0, edited: !!m.edited, reactions: reactions.length > 0 ? JSON.stringify(reactions) : "",
                 myReaction: mine, replyTo: m.replyTo || "" };
    }

    function indexOf(msgId, clientId) {
        for (var i = msgs.count - 1; i >= 0; i--) {
            var r = msgs.get(i);
            if (r.msgId === msgId || (clientId && r.clientId === clientId))
                return i;
        }
        return -1;
    }

    function nearBottom() {
        return list.contentHeight - list.contentY - list.height < 120;
    }

    function upsert(m, scroll) {
        var row = toRow(m);
        var i = indexOf(row.msgId, row.clientId);
        if (i >= 0) {
            var old = msgs.get(i);
            if (row.ack === "" || (old.ack === "read" && row.ack !== "failed"))
                row.ack = old.ack;
            if (row.localPath === "")
                row.localPath = old.localPath;  // our own photo stays on screen without a reload flash
            var pinned = atBottom;
            msgs.set(i, row);
            if (pinned)
                scrollToEnd();  // a reaction or "deleted" can make the newest bubble taller
            return;
        }
        var stick = nearBottom();
        row.fresh = true;  // slides in (the first page and older pages appear without animation)
        // keep chronological order (events can arrive slightly out of order)
        var pos = msgs.count;
        while (pos > 0 && msgs.get(pos - 1).ts > row.ts)
            pos--;
        msgs.insert(pos, row);
        if (scroll || stick)
            scrollToEnd();
        else if (!row.me)
            newBelow++;  // shows on the jump-to-latest button
    }

    // Positioning straight after a model change runs while the new bubbles are still sizing themselves,
    // and can leave the list relayouting in a loop. Let them settle for a moment, then position.
    property int keepIndex: -1
    function scrollToEnd() {
        keepIndex = -1;
        scrollTimer.restart();
    }
    Timer {
        id: scrollTimer
        interval: 30
        onTriggered: {
            if (page.keepIndex >= 0)
                list.positionViewAtIndex(page.keepIndex, ListView.Beginning);
            else
                list.positionViewAtEnd();
            page.keepIndex = -1;
        }
    }

    // ------------------------------------------------------------ loading
    function load() {
        var path = "/messages?chat=" + encodeURIComponent(chatId) + "&limit=30";
        var selected = selectedMessageId;
        if (selected !== "")
            path += "&around=" + encodeURIComponent(selected);
        var gen = ++loadGen;
        loadingOlder = false;  // any older page still on its way belongs to the window being replaced
        app.request("GET", path, null, function (status, data) {
            if (gen !== page.loadGen)
                return;
            if (status === 404 && selected !== "") {
                selectedMessageId = "";  // the hit went away since the search
                load();
                return;
            }
            loaded = true;
            if (status !== 200 || !data) {
                errorLabel.text = Util.friendlyError(status, data);
                if (msgs.count > 0)
                    app.statusMessage(errorLabel.text);  // the list stays, so say it in a banner
                return;
            }
            msgs.clear();
            for (var i = 0; i < data.messages.length; i++)
                msgs.append(toRow(data.messages[i]));
            more = data.more;
            newerMissing = selected !== "" && !!data.newer_more;
            if (selected === "")
                unreadAtOpen = 0;
            if (selected !== "") {
                keepIndex = indexOf(selected);
                scrollTimer.restart();
            } else {
                if (unreadAtOpen > 0 && unreadAtOpen < msgs.count)
                    unreadMarker = msgs.count - unreadAtOpen;
                scrollToEnd();
            }
        });
    }

    // Leave the search hit for the newest page, as if the chat had been opened normally.
    function showLatest() {
        selectedMessageId = "";  // newerMissing stays (button and all) until the newest page is in
        load();
    }

    function loadOlder() {
        if (loadingOlder || !more || msgs.count === 0)
            return;
        loadingOlder = true;
        var gen = loadGen;
        var first = msgs.get(0).msgId;
        app.request("GET", "/messages?chat=" + encodeURIComponent(chatId) + "&limit=30&before=" + encodeURIComponent(first), null,
                    function (status, data) {
            if (gen !== page.loadGen)
                return;  // the window was replaced meanwhile: these rows don't belong above it
            loadingOlder = false;
            if (status !== 200 || !data)
                return;
            var add = data.messages;
            for (var i = add.length - 1; i >= 0; i--)
                msgs.insert(0, toRow(add[i]));
            if (unreadMarker >= 0)
                unreadMarker += add.length;
            more = data.more && add.length > 0;
            if (add.length > 0) {
                keepIndex = add.length;
                scrollTimer.restart();
            }
        });
    }

    // ------------------------------------------------------------ sending
    function send() {
        var text = composer.text;
        if (text.replace(/\s+/g, "") === "")
            return;
        if (editId !== "") {
            saveEdit(editId, text);
            return;
        }
        var cid = Util.clientId();
        var now = Math.round(new Date().getTime() / 1000);
        upsert({ id: "local-" + cid, client_id: cid, me: true, type: "text", body: text, ts: now, ack: "pending",
                 quoted: replyId !== "" ? replyText : "", replyTo: replyId }, true);
        var replyTo = replyId;
        closeContext();
        composer.text = "";
        Store.saveDraft(chatId, "");
        unreadMarker = -1;
        typingSentAt = 0;  // the message itself ends our "typing..." in WhatsApp
        pausedTimer.stop();
        submit({ cid: cid, text: text, replyTo: replyTo });
    }

    // ------------------------------------------------------------ reply, edit, react, forward, unsend
    function startReply(i) {
        var r = msgs.get(i);
        if (editId !== "")
            closeContext();
        replyId = r.msgId;
        replyWho = r.me ? "You" : (r.author !== "" ? r.author : chatName);
        replyText = Util.messagePreview(r.type, r.body);
        composer.forceActiveFocus();
    }

    function startEdit(i) {
        var r = msgs.get(i);
        replyId = "";
        if (editId === "") {
            draftTimer.stop();
            draftBeforeEdit = composer.text;
            Store.saveDraft(chatId, draftBeforeEdit);
        }
        editId = r.msgId;
        replyWho = "Edit message";
        replyText = r.body;
        restoringDraft = true;  // filling the box ourselves is not typing
        composer.text = r.body;
        restoringDraft = false;
        composer.forceActiveFocus();
    }

    function closeContext() {
        if (editId !== "") {
            editId = "";
            restoringDraft = true;
            composer.text = draftBeforeEdit;
            restoringDraft = false;
        }
        replyId = "";
    }

    function saveEdit(mid, text) {
        var i = indexOf(mid, "");
        if (i < 0 || text === msgs.get(i).body) {
            closeContext();
            return;
        }
        if (!app.beginAction("Not edited", retryIn * 1000))
            return;
        closeContext();
        var before = msgs.get(i).body;
        var wasEdited = msgs.get(i).edited;
        var owner = ++actionSerial;
        msgs.setProperty(i, "actionOwner", owner);
        msgs.setProperty(i, "body", text);  // shows at once; put back if WhatsApp says no
        msgs.setProperty(i, "edited", true);
        app.request("POST", "/messages/" + encodeURIComponent(mid) + "/edit", { text: text }, function (status, data) {
            var j = page.indexOf(mid, "");
            var owns = j >= 0 && msgs.get(j).actionOwner === owner;
            if (status === 200 && data) {
                if (owns)
                    page.upsert(data, false);
            } else {
                if (owns) {
                    msgs.setProperty(j, "actionOwner", 0);
                    msgs.setProperty(j, "body", before);
                    msgs.setProperty(j, "edited", wasEdited);
                }
                app.statusMessage(app.actionError("Not edited", status, data));
            }
        });
    }

    function react(mid, emoji) {
        var i = indexOf(mid);
        if (i < 0 || !app.beginAction("Reaction not sent", retryIn * 1000))
            return;
        var r = msgs.get(i);
        var beforeMine = r.myReaction;
        if (beforeMine !== "" && Emoji.same(beforeMine, emoji))
            emoji = "";  // the same one again takes it away, as in WhatsApp
        var before = r.reactions;
        var list = Util.withMyReaction(before !== "" ? JSON.parse(before) : [], beforeMine, emoji);
        var owner = ++actionSerial;
        msgs.setProperty(i, "actionOwner", owner);
        msgs.setProperty(i, "reactions", list.length > 0 ? JSON.stringify(list) : "");
        msgs.setProperty(i, "myReaction", emoji);
        app.request("POST", "/messages/" + encodeURIComponent(mid) + "/react", { emoji: emoji }, function (status, data) {
            var j = page.indexOf(mid);
            var owns = j >= 0 && msgs.get(j).actionOwner === owner;
            if (status === 200 && data) {
                if (owns)
                    page.upsert(data, false);
                return;
            }
            if (owns) {
                msgs.setProperty(j, "actionOwner", 0);
                msgs.setProperty(j, "reactions", before);
                msgs.setProperty(j, "myReaction", beforeMine);
            }
            app.statusMessage(app.actionError("Reaction not sent", status, data));
        });
    }

    function deleteForEveryone(mid) {
        if (!mid || !app.beginAction("Not deleted", retryIn * 1000))
            return;
        app.request("DELETE", "/messages/" + encodeURIComponent(mid) + "?everyone=true", null, function (status, data) {
            if (status === 200 && data)
                page.upsert(data, false);
            else
                app.statusMessage(app.actionError("Not deleted", status, data));
        });
    }

    function forward(i) {
        var r = msgs.get(i);
        pageStack.push(Qt.resolvedUrl("ForwardPage.qml"), { msgId: r.msgId, preview: Util.messagePreview(r.type, r.body), sourceChat: page });
    }

    // One path for everything that goes out. While the relay has said "wait", new messages join the
    // queue instead of being refused again: every refusal is a strike, and three strikes pause sending
    // for 15 minutes.
    function submit(item) {
        var wait = app.sendWaitMs();
        if (countdown.running || retryQueue.length > 0) {
            retryQueue = retryQueue.concat([item]);  // variant arrays are copies: reassign
        } else if (wait > 0) {
            retryQueue = retryQueue.concat([item]);
            startCountdown(Math.ceil(wait / 1000), "");
        } else {
            dispatch(item);
        }
    }

    function dispatch(item) {
        app.lastSendAt = new Date().getTime();
        if (item.kind)
            upload(item.kind, item.path, item.cid, item.text);
        else
            post(item.cid, item.text, item.replyTo || "");
    }

    function post(cid, text, replyTo) {
        var body = { chat: chatId, text: text, client_id: cid };
        if (replyTo !== "")
            body.reply_to = replyTo;
        app.request("POST", "/messages", body, function (status, data) {
            var i = indexOf("local-" + cid, cid);
            if ((status === 202 || status === 200) && data) {
                slowDown = "";
                upsert(data, false);
            } else if (status === 429 && data) {
                // the relay decides when; wait it out and resend the same message (same client_id), first in line
                retryQueue = [{ cid: cid, text: text, replyTo: replyTo }].concat(retryQueue);  // variant arrays are copies: reassign
                startCountdown(data.retry_after || 5, data.reason === "cooldown" ? "cooldown" : "slow");
            } else if (status === 0) {
                retryQueue = [{ cid: cid, text: text, replyTo: replyTo }].concat(retryQueue);
                startCountdown(5, "offline");
            } else if (i >= 0) {
                msgs.setProperty(i, "ack", "failed");
                app.statusMessage(Util.friendlyError(status, data));
            }
        });
    }

    property variant retryQueue: []
    // why: "cooldown" (relay paused this key), "slow" (relay refused), "offline", "" (our own pacing)
    function startCountdown(seconds, why) {
        if (why !== "")
            app.blockSends(seconds);
        retryIn = Math.max(retryIn, Math.ceil(seconds));
        var text = why === "cooldown" ? "Too many messages, pausing"
                 : why === "slow" ? "Slow down"
                 : why === "offline" ? "No connection" : "Queued";
        if (slowDown === "" || why !== "")
            slowDown = text;
        countdown.start();
    }

    Timer {
        id: countdown
        interval: 1000
        repeat: true
        onTriggered: {
            page.retryIn--;
            if (page.retryIn <= 0) {
                var wait = app.sendWaitMs();
                if (page.retryQueue.length > 0 && wait > 0) {
                    page.retryIn = Math.ceil(wait / 1000);
                    return;
                }
                stop();
                page.slowDown = "";
                var q = page.retryQueue;
                page.retryQueue = [];
                if (q.length > 0) {
                    page.dispatch(q[0]);  // one at a time; the rest wait for the next slot
                    for (var i = 1; i < q.length; i++)
                        page.retryQueue = page.retryQueue.concat([q[i]]);
                    if (q.length > 1)
                        page.startCountdown(app.sendSpacingMs / 1000, "");
                }
            }
        }
    }

    function retry(i) {
        var r = msgs.get(i);
        msgs.setProperty(i, "ack", "pending");
        if (r.localPath !== "" && (r.type === "audio" || r.type === "image"))
            submit({ cid: r.clientId, kind: r.type === "audio" ? "voice" : "photo", path: r.localPath, text: r.body });
        else
            submit({ cid: r.clientId, text: r.body, replyTo: r.replyTo });
    }

    // ------------------------------------------------------------ voice notes and photos
    function startRecording() {
        app.stopVoice();
        if (!recorder.start())
            return;
        Store.saveDraft(chatId, composer.text);
        app.sendTyping(chatId, "recording");
        typingSentAt = new Date().getTime();
        pausedTimer.stop();
    }

    // ------------------------------------------------------------ our typing indicator
    function composerEdited() {
        if (restoringDraft || composer.text === "")
            return;  // restoring a draft or clearing after send is not typing
        var now = new Date().getTime();
        if (now - typingSentAt > 4000) {
            app.sendTyping(chatId, "typing");
            typingSentAt = now;
        }
        pausedTimer.restart();
    }

    function stopTyping() {
        pausedTimer.stop();
        if (typingSentAt > 0) {
            app.sendTyping(chatId, "paused");
            typingSentAt = 0;
        }
    }

    Timer {  // stopped typing for a few seconds without sending: clear the indicator
        id: pausedTimer
        interval: 5000
        onTriggered: page.stopTyping()
    }

    function sendRecording() {
        var path = recorder.stop();
        if (path !== "")
            sendMedia("voice", path, "");
    }

    function sendPicked(path, caption) {
        sendMedia("photo", path, caption);
    }

    function sendMedia(kind, path, caption) {
        var cid = Util.clientId();
        var now = Math.round(new Date().getTime() / 1000);
        upsert({ id: "local-" + cid, client_id: cid, me: true, type: kind === "voice" ? "audio" : "image",
                 body: caption, ts: now, ack: "pending", localPath: path }, true);
        unreadMarker = -1;
        submit({ cid: cid, kind: kind, path: path, text: caption });
    }

    function upload(kind, path, cid, caption) {
        var why = uploader.send(kind, path, chatId, cid, caption);
        if (why !== "") {
            var i = indexOf("local-" + cid, cid);
            if (i >= 0)
                msgs.setProperty(i, "ack", "failed");
            app.statusMessage(why);
        }
    }

    Connections {
        target: uploader
        onProgress: {
            var i = page.indexOf("local-" + clientId, clientId);
            if (i >= 0)
                msgs.setProperty(i, "progress", total > 0 ? sent / total : 0);
        }
        onFinished: {
            var i = page.indexOf("local-" + clientId, clientId);
            if (i < 0)
                return;  // not this chat's
            var data = null;
            try { data = JSON.parse(body); } catch (e) { data = null; }
            if ((status === 202 || status === 200) && data) {
                page.slowDown = "";
                data.localPath = msgs.get(i).localPath;
                page.upsert(data, false);
                return;
            }
            if (status === 429 && data) {
                // same as text: wait it out, then send the same upload again (same client_id)
                var r = msgs.get(i);
                page.retryQueue = [{ cid: clientId, kind: r.type === "audio" ? "voice" : "photo",
                                     path: r.localPath, text: r.body }].concat(page.retryQueue);
                page.startCountdown(data.retry_after || 5, data.reason === "cooldown" ? "cooldown" : "slow");
                return;
            }
            msgs.setProperty(i, "ack", "failed");
            app.statusMessage(status === 0 ? "No connection. Tap the message to try again."
                                           : Util.friendlyError(status, data));
        }
    }

    Connections {
        target: recorder
        onFailed: app.statusMessage(reason)
    }

    // ------------------------------------------------------------ live events
    Connections {
        target: app
        onMessageEvent: {
            if (m.chat !== page.chatId)
                return;
            page.upsert(m, false);
            if (!m.me)
                page.typingText = "";
            if (!m.me && platform.active && page.status === PageStatus.Active)
                readTimer.restart();
        }
        onAckEvent: {
            if (a.chat !== page.chatId)
                return;
            var i = page.indexOf(a.id, "");
            if (i >= 0)
                msgs.setProperty(i, "ack", a.ack);
        }
        onTypingEvent: {
            if (t.chat !== page.chatId)
                return;
            page.typingText = app.typingText(t, page.isGroup);
            if (page.typingText !== "")
                typingTimeout.restart();
        }
        onDeleteEvent: {
            if (d.chat !== page.chatId)
                return;
            var i = page.indexOf(d.id, "");
            if (i >= 0)
                msgs.remove(i);
        }
    }

    Timer {  // WhatsApp doesn't always say "paused": stop showing it after a while
        id: typingTimeout
        interval: 6000
        onTriggered: page.typingText = ""
    }

    Timer {
        id: readTimer
        interval: 800
        onTriggered: app.markRead(page.chatId)
    }

    onStatusChanged: {
        if (status === PageStatus.Activating) {
            app.openChat = chatId;
            if (!loaded) {
                restoringDraft = true;
                composer.text = Store.draft(chatId);
                restoringDraft = false;
                load();
            }
            app.markRead(chatId);
        } else if (status === PageStatus.Deactivating) {
            app.stopVoice();
            if (recorder.recording)
                recorder.cancel();
            stopTyping();
            closeContext();  // an edit in progress isn't a draft: the draft from before it comes back
            Store.saveDraft(chatId, composer.text);
        }
    }

    // ------------------------------------------------------------ UI
    Rectangle {
        id: header
        anchors { left: parent.left; right: parent.right; top: parent.top }
        height: 56
        color: Qt.rgba(1, 1, 1, 0.06)

        Avatar {
            id: avatar
            anchors { left: parent.left; leftMargin: platformStyle.paddingLarge; verticalCenter: parent.verticalCenter }
            chatId: page.chatId
            initials: page.initials
            size: 38
        }
        Column {  // name, and under it "typing..." with bouncing dots while they type
            anchors {
                left: avatar.right; leftMargin: platformStyle.paddingMedium
                right: parent.right; rightMargin: platformStyle.paddingLarge
                verticalCenter: parent.verticalCenter
            }
            Text {
                width: parent.width
                text: page.chatName
                elide: Text.ElideRight
                color: platformStyle.colorNormalLight
                font.family: platformStyle.fontFamilyRegular
                font.pixelSize: platformStyle.fontSizeLarge
                font.bold: true
            }
            Item {
                width: parent.width
                height: page.typingText !== "" ? typingLabel.paintedHeight : 0
                clip: true
                Behavior on height { NumberAnimation { duration: 150; easing.type: Easing.OutQuad } }
                Row {
                    spacing: 5
                    opacity: page.typingText !== "" ? 1 : 0
                    Behavior on opacity { NumberAnimation { duration: 150 } }
                    Text {
                        id: typingLabel
                        text: page.typingText
                        color: app.green
                        font.family: platformStyle.fontFamilyRegular
                        font.pixelSize: platformStyle.fontSizeSmall
                    }
                    TypingDots {
                        anchors.verticalCenter: parent.verticalCenter
                        anchors.verticalCenterOffset: 2
                        visible: page.typingText !== ""
                    }
                }
            }
        }
        Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Qt.rgba(1, 1, 1, 0.12) }
    }

    Banner {
        id: slowBanner
        anchors.top: header.bottom
        visible: page.slowDown !== ""
        kind: "warn"
        text: page.slowDown + " - sending in " + page.retryIn + " s"
    }
    Banner {
        id: offlineBanner
        anchors.top: slowBanner.bottom
        visible: !app.online || app.accountState !== "ready"
        kind: "warn"
        text: !app.online ? "Reconnecting..." : "WhatsApp isn't connected right now"
    }

    Rectangle {  // opened at a search hit: the newest messages are a tap away
        id: latestBar
        z: 2
        anchors { horizontalCenter: parent.horizontalCenter; bottom: contextBar.top; bottomMargin: 10 }
        visible: page.newerMissing
        width: latestText.paintedWidth + 36
        height: 40
        radius: 20
        smooth: true
        color: app.green
        Text {
            id: latestText
            anchors.centerIn: parent
            text: "Show latest messages"
            color: "white"
            font.family: platformStyle.fontFamilyRegular
            font.pixelSize: platformStyle.fontSizeSmall
            font.bold: true
        }
        MouseArea { anchors.fill: parent; anchors.margins: -6; onClicked: page.showLatest() }
    }

    Item {  // scrolled up: a round button back to the newest message, with how many came in meanwhile
        id: jumpButton
        z: 2
        width: 46
        height: 46
        anchors { right: parent.right; rightMargin: 12; bottom: contextBar.top; bottomMargin: 12 }
        property bool shown: !page.atBottom && !page.newerMissing && msgs.count > 0
        opacity: shown ? 1 : 0
        visible: opacity > 0
        scale: shown ? 1 : 0.6
        Behavior on opacity { NumberAnimation { duration: 150 } }
        Behavior on scale { NumberAnimation { duration: 180; easing.type: Easing.OutBack } }

        Rectangle {
            anchors.fill: parent
            radius: 23
            smooth: true
            color: "#2A2F32"
            border.color: Qt.rgba(1, 1, 1, 0.15)
            scale: jumpMouse.pressed ? 0.9 : 1
            Item {  // a down chevron from two bars
                anchors.centerIn: parent
                anchors.verticalCenterOffset: 2
                width: 20
                height: 12
                Rectangle { x: 0; y: 2; width: 13; height: 3; radius: 1; smooth: true; color: "white"; rotation: 40 }
                Rectangle { x: 8; y: 2; width: 13; height: 3; radius: 1; smooth: true; color: "white"; rotation: -40 }
            }
        }
        Rectangle {  // new-message count
            visible: page.newBelow > 0
            anchors { right: parent.right; top: parent.top; rightMargin: -4; topMargin: -4 }
            height: 20
            width: Math.max(20, newCount.paintedWidth + 10)
            radius: 10
            smooth: true
            color: app.green
            Text {
                id: newCount
                anchors.centerIn: parent
                text: page.newBelow > 99 ? "99+" : page.newBelow
                color: "white"
                font.family: platformStyle.fontFamilyRegular
                font.pixelSize: 12
                font.bold: true
            }
        }
        MouseArea {
            id: jumpMouse
            anchors.fill: parent
            anchors.margins: -8
            onClicked: { page.newBelow = 0; page.scrollToEnd(); }
        }
    }

    ListView {
        id: list
        anchors { left: parent.left; right: parent.right; top: offlineBanner.bottom; bottom: contextBar.top }
        clip: true
        flickableDirection: Flickable.VerticalFlick  // sideways drags belong to the bubbles (swipe to reply)
        model: msgs
        cacheBuffer: 600
        spacing: 0
        section.property: "day"
        section.delegate: Item {
            width: list.width
            height: 34
            Rectangle {
                anchors.centerIn: parent
                width: dayText.paintedWidth + 20
                height: 24
                radius: 12
                smooth: true
                color: Qt.rgba(0, 0, 0, 0.35)
                Text {
                    id: dayText
                    anchors.centerIn: parent
                    text: Util.dayLabel(section)
                    color: "white"
                    font.family: platformStyle.fontFamilyRegular
                    font.pixelSize: platformStyle.fontSizeSmall
                }
            }
        }
        header: Item {
            width: list.width
            height: page.more || page.loadingOlder ? 44 : 8
            BusyIndicator {
                anchors.centerIn: parent
                width: 28
                height: 28
                running: page.loadingOlder
                visible: running
            }
        }
        delegate: MessageDelegate {
            id: message
            property bool isLast: index === msgs.count - 1
            onIsLastChanged: if (isLast) page.lastMessage = message
            Component.onCompleted: if (isLast) page.lastMessage = message

            isGroup: page.isGroup
            showUnreadBar: index === page.unreadMarker
            unreadCount: page.unreadAtOpen
            onLongPressed: {
                page.reactY = mapToItem(page, 0, 0).y + (showUnreadBar ? 30 : 0);
                page.menuId = model.msgId;
                page.menuNow = new Date().getTime() / 1000;
                messageMenu.open();
            }
            onReply: page.startReply(index)
            onReactionsTapped: {
                page.reactY = mapToItem(page, 0, 0).y + (showUnreadBar ? 30 : 0);
                page.reactId = model.msgId;
            }
            onOpenImage: pageStack.push(Qt.resolvedUrl("ImageViewerPage.qml"), { msgId: msgId, localPath: model.localPath })
            onRetry: page.retry(index)
            onLinksTapped: page.openLinks(links)
        }
        onContentYChanged: if (page.loaded && atYBeginning && moving) page.loadOlder()
        onMovementEnded: if (atYBeginning) page.loadOlder()
    }

    ScrollDecorator { flickableItem: list }

    BusyIndicator {
        anchors.centerIn: list
        running: !page.loaded
        visible: running
    }
    Label {
        id: errorLabel
        anchors.centerIn: list
        visible: text !== "" && msgs.count === 0
        color: platformStyle.colorNormalMid
    }

    Rectangle {  // "Replying to Mila" / "Edit message", with what it's about and a close button
        id: contextBar
        property bool shown: page.replyId !== "" || page.editId !== ""
        property bool stick: false  // at the newest message when it opened: stay there as it grows
        onShownChanged: {
            stick = page.atBottom;
            if (stick)
                stickTimer.restart();
        }
        Timer { id: stickTimer; interval: 170; onTriggered: page.scrollToEnd() }
        anchors { left: parent.left; right: parent.right; bottom: composerBar.top }
        height: shown ? 58 : 0
        clip: true
        color: Qt.rgba(0, 0, 0, 0.25)
        Behavior on height { NumberAnimation { duration: 150; easing.type: Easing.OutQuad } }

        Rectangle {
            anchors { fill: parent; leftMargin: 8; rightMargin: 8; topMargin: 6; bottomMargin: 0 }
            radius: 8
            smooth: true
            color: Qt.rgba(1, 1, 1, 0.08)
            Rectangle { width: 4; height: parent.height; radius: 2; color: app.green }
            Column {
                anchors {
                    left: parent.left; leftMargin: 14; right: contextClose.left
                    verticalCenter: parent.verticalCenter
                }
                spacing: 2
                Text {
                    width: parent.width
                    text: page.editId !== "" ? "Edit message" : "Replying to " + page.replyWho
                    elide: Text.ElideRight
                    color: app.green
                    font.family: platformStyle.fontFamilyRegular
                    font.pixelSize: platformStyle.fontSizeSmall
                    font.bold: true
                }
                Text {
                    width: parent.width
                    text: page.replyText
                    elide: Text.ElideRight
                    textFormat: Text.PlainText
                    color: platformStyle.colorNormalMid
                    font.family: platformStyle.fontFamilyRegular
                    font.pixelSize: platformStyle.fontSizeSmall
                }
            }
            Item {
                id: contextClose
                anchors { right: parent.right; top: parent.top; bottom: parent.bottom }
                width: 44
                Image { anchors.centerIn: parent; source: "../images/close.png" }
                MouseArea { anchors.fill: parent; onClicked: page.closeContext() }
            }
        }
    }

    Rectangle {
        id: composerBar
        anchors { left: parent.left; right: parent.right; bottom: parent.bottom }
        height: Math.max(60, composer.height + 2 * platformStyle.paddingMedium)
        color: Qt.rgba(0, 0, 0, 0.25)

        Item {  // attach a photo
            id: attachButton
            anchors { left: parent.left; verticalCenter: parent.verticalCenter }
            width: 46
            height: 48
            visible: !recorder.recording
            Image { anchors.centerIn: parent; source: "../images/attach.png" }
            MouseArea {
                anchors.fill: parent
                onClicked: {
                    var picker = pageStack.push(Qt.resolvedUrl("PhotoPickerPage.qml"), { chatId: page.chatId, chatName: page.chatName });
                    picker.picked.connect(page.sendPicked);  // the picker is gone by the next time
                }
            }
        }

        TextArea {
            id: composer
            anchors {
                left: attachButton.right
                right: sendButton.left; rightMargin: platformStyle.paddingMedium
                verticalCenter: parent.verticalCenter
            }
            height: Math.min(Math.max(implicitHeight, 46), 130)
            placeholderText: "Message"
            visible: !recorder.recording
            onTextChanged: {
                if (page.editId === "")
                    draftTimer.restart();
                page.composerEdited();
            }
        }

        Item {  // recording: cancel, red dot, running time
            id: recordingRow
            anchors { left: parent.left; right: sendButton.left; top: parent.top; bottom: parent.bottom }
            visible: recorder.recording

            Item {
                id: cancelRec
                anchors { left: parent.left; verticalCenter: parent.verticalCenter }
                width: 52
                height: 48
                Image { anchors.centerIn: parent; source: "../images/close.png" }
                MouseArea { anchors.fill: parent; onClicked: { recorder.cancel(); page.stopTyping(); } }
            }
            Rectangle {
                id: recDot
                anchors { left: cancelRec.right; leftMargin: platformStyle.paddingMedium; verticalCenter: parent.verticalCenter }
                width: 12
                height: 12
                radius: 6
                smooth: true
                color: "#E54848"
                SequentialAnimation on opacity {
                    running: recorder.recording
                    loops: Animation.Infinite
                    NumberAnimation { to: 0.2; duration: 600 }
                    NumberAnimation { to: 1; duration: 600 }
                }
            }
            Text {
                anchors { left: recDot.right; leftMargin: platformStyle.paddingMedium; verticalCenter: parent.verticalCenter }
                text: Util.duration(recorder.duration) + "   Recording"
                color: platformStyle.colorNormalLight
                font.family: platformStyle.fontFamilyRegular
                font.pixelSize: platformStyle.fontSizeMedium
            }
        }

        Rectangle {
            id: sendButton
            property bool hasText: composer.text.replace(/\s+/g, "") !== ""
            // Empty box: the button records a voice note. While recording: it stops and sends.
            property string mode: recorder.recording ? "stop" : (hasText ? "send" : "mic")
            anchors { right: parent.right; rightMargin: platformStyle.paddingMedium; verticalCenter: parent.verticalCenter }
            width: 48
            height: 48
            radius: 24
            smooth: true
            color: recorder.recording ? "#E54848" : app.green
            Behavior on color { ColorAnimation { duration: 150 } }
            scale: sendMouse.pressed ? 0.88 : 1
            Behavior on scale { NumberAnimation { duration: 90; easing.type: Easing.OutQuad } }
            Image {  // mic and send cross-fade and turn as the box fills or empties
                anchors.centerIn: parent
                source: "../images/mic.png"
                opacity: sendButton.mode === "mic" ? 1 : 0
                rotation: sendButton.mode === "mic" ? 0 : -90
                Behavior on opacity { NumberAnimation { duration: 150 } }
                Behavior on rotation { NumberAnimation { duration: 180 } }
            }
            Image {
                anchors.centerIn: parent
                anchors.horizontalCenterOffset: 2
                source: "../images/send.png"
                opacity: sendButton.mode === "mic" ? 0 : 1
                rotation: sendButton.mode === "mic" ? 90 : 0
                Behavior on opacity { NumberAnimation { duration: 150 } }
                Behavior on rotation { NumberAnimation { duration: 180 } }
            }
            MouseArea {
                id: sendMouse
                anchors.fill: parent
                anchors.margins: -6
                enabled: app.accountState === "ready" || sendButton.mode === "send"
                onClicked: {
                    if (sendButton.mode === "send")
                        page.send();
                    else if (sendButton.mode === "stop")
                        page.sendRecording();
                    else
                        page.startRecording();
                }
            }
        }
    }

    Timer {
        id: draftTimer
        interval: 700
        onTriggered: if (page.editId === "") Store.saveDraft(page.chatId, composer.text)
    }

    ContextMenu {
        id: messageMenu
        // what the menu is about; "sent" = it has a WhatsApp id (not still on its way out)
        property variant r: page.menuIndex >= 0 && page.menuIndex < msgs.count ? msgs.get(page.menuIndex) : null
        property bool sent: r !== null && r.msgId.indexOf("local-") !== 0 && r.msgId.indexOf("fwd-") !== 0
        property bool live: sent && r.type !== "other"   // not deleted, not an unsupported kind
        MenuLayout {
            MenuItem {
                text: "Reply"
                visible: messageMenu.live
                onClicked: page.startReply(page.menuIndex)
            }
            MenuItem {
                text: "React"
                visible: messageMenu.live
                onClicked: page.reactId = page.menuId
            }
            MenuItem {
                text: "Forward"
                visible: messageMenu.live
                onClicked: page.forward(page.menuIndex)
            }
            MenuItem {
                text: "Edit"
                visible: messageMenu.sent && messageMenu.r.me && messageMenu.r.type === "text"
                         && page.menuNow - messageMenu.r.ts < 15 * 60
                onClicked: page.startEdit(page.menuIndex)
            }
            MenuItem {
                text: "Copy text"
                visible: page.menuIndex >= 0 && page.menuIndex < msgs.count && msgs.get(page.menuIndex).body !== ""
                onClicked: platform.copy(msgs.get(page.menuIndex).body)
            }
            MenuItem {
                text: "Retry sending"
                visible: page.menuIndex >= 0 && page.menuIndex < msgs.count && msgs.get(page.menuIndex).ack === "failed"
                onClicked: page.retry(page.menuIndex)
            }
            MenuItem {
                text: "Delete for everyone"
                visible: messageMenu.live && messageMenu.r.me && page.menuNow - messageMenu.r.ts < 2 * 86400
                onClicked: {
                    unsendDialog.targetId = page.menuId;
                    unsendDialog.open();
                }
            }
            MenuItem {
                text: "Delete for me"
                onClicked: {
                    var r = msgs.get(page.menuIndex);
                    if (r.msgId.indexOf("local-") !== 0)
                        app.request("DELETE", "/messages/" + encodeURIComponent(r.msgId), null, null);
                    msgs.remove(page.menuIndex);
                }
            }
        }
    }

    QueryDialog {
        id: unsendDialog
        property string targetId: ""
        titleText: "Delete for everyone?"
        message: "It disappears for everyone in this chat. This can't be undone."
        acceptButtonText: "Delete"
        rejectButtonText: "Cancel"
        onAccepted: page.deleteForEveryone(unsendDialog.targetId)
    }

    Item {  // the reaction picker: WhatsApp's six and "+" for all the others; tap outside to close
        id: reactPicker
        anchors.fill: parent
        z: 5
        property bool shown: page.reactIndex >= 0 && page.reactIndex < msgs.count
        property string current: shown ? msgs.get(page.reactIndex).myReaction : ""
        property bool full: false  // the grid of every emoji the app carries
        onShownChanged: if (!shown) full = false
        opacity: shown ? 1 : 0
        visible: opacity > 0
        Behavior on opacity { NumberAnimation { duration: 140 } }

        function pick(e) {
            var mid = page.reactId;
            page.reactId = "";
            page.reactY = -1;
            page.react(mid, e);
        }

        Rectangle { anchors.fill: parent; color: Qt.rgba(0, 0, 0, 0.45) }
        MouseArea { anchors.fill: parent; onClicked: { page.reactId = ""; page.reactY = -1; } }

        Rectangle {
            id: quickBar
            visible: !reactPicker.full
            anchors.horizontalCenter: parent.horizontalCenter
            // above the message when we know where it is, else just above the message box
            y: page.reactY >= 0 ? Math.max(header.height + 8, Math.min(page.reactY - height - 6, contextBar.y - height - 8))
                                : contextBar.y - height - 16
            width: quickRow.width + 16
            height: 58
            radius: 29
            smooth: true
            color: "#233138"
            scale: reactPicker.shown ? 1 : 0.7
            Behavior on scale { NumberAnimation { duration: 200; easing.type: Easing.OutBack } }
            MouseArea { anchors.fill: parent }  // a tap between the emoji doesn't close it
            Row {
                id: quickRow
                anchors.centerIn: parent
                spacing: 2
                Repeater {
                    model: Emoji.BUNDLED.slice(0, Emoji.QUICK)
                    EmojiButton {
                        emoji: modelData[0]
                        source: "../emoji/" + modelData[1] + ".png"
                        selected: reactPicker.current !== "" && Emoji.same(reactPicker.current, modelData[0])
                        onPicked: reactPicker.pick(emoji)
                    }
                }
                Item {  // more
                    width: 42
                    height: 42
                    Rectangle {
                        anchors.centerIn: parent
                        width: 32
                        height: 32
                        radius: 16
                        smooth: true
                        color: Qt.rgba(1, 1, 1, moreMouse.pressed ? 0.3 : 0.16)
                        Text {
                            anchors.centerIn: parent
                            anchors.verticalCenterOffset: -1
                            text: "+"
                            color: "white"
                            font.family: platformStyle.fontFamilyRegular
                            font.pixelSize: 24
                        }
                    }
                    MouseArea { id: moreMouse; anchors.fill: parent; onClicked: reactPicker.full = true }
                }
            }
        }

        Rectangle {  // every emoji, in a grid that slides up from the bottom
            id: fullPanel
            anchors { left: parent.left; right: parent.right }
            height: Math.min(330, parent.height - header.height - 20)
            y: reactPicker.full ? parent.height - height : parent.height
            Behavior on y { NumberAnimation { duration: 200; easing.type: Easing.OutQuad } }
            color: "#1F2C34"
            MouseArea { anchors.fill: parent }
            Text {
                id: fullTitle
                anchors { left: parent.left; leftMargin: platformStyle.paddingLarge; top: parent.top; topMargin: 10 }
                text: "React with"
                color: platformStyle.colorNormalMid
                font.family: platformStyle.fontFamilyRegular
                font.pixelSize: platformStyle.fontSizeSmall
            }
            GridView {
                id: grid
                anchors { left: parent.left; right: parent.right; top: fullTitle.bottom; topMargin: 6; bottom: parent.bottom }
                anchors.leftMargin: (parent.width - Math.floor(parent.width / 50) * 50) / 2
                clip: true
                cellWidth: 50
                cellHeight: 50
                model: reactPicker.full ? Emoji.BUNDLED : []
                delegate: EmojiButton {
                    width: 50
                    height: 50
                    emoji: modelData[0]
                    source: "../emoji/" + modelData[1] + ".png"
                    selected: reactPicker.current !== "" && Emoji.same(reactPicker.current, modelData[0])
                    onPicked: reactPicker.pick(emoji)
                }
            }
            ScrollDecorator { flickableItem: grid }
        }
    }

    // A tapped bubble opens its one link straight away, or asks which of several.
    function openLinks(links) {
        if (links.length === 1) {
            app.openLink(links[0].target);
        } else if (links.length > 1) {
            linkMenu.links = links;
            linkMenu.open();
        }
    }

    ContextMenu {
        id: linkMenu
        property variant links: []
        MenuLayout {
            Repeater {
                model: linkMenu.links
                MenuItem {
                    text: (modelData.target.indexOf("tel:") === 0 ? "Call " : "Open ") + modelData.shown
                    onClicked: app.openLink(modelData.target)
                }
            }
        }
    }

    ContextMenu {
        id: chatOptions
        MenuLayout {
            MenuItem {
                text: "Call " + page.callNumber
                visible: page.callNumber !== ""
                onClicked: app.call(page.callNumber)
            }
            MenuItem {
                text: page.muted ? "Unmute notifications" : "Mute notifications"
                onClicked: {
                    page.muted = !page.muted;
                    app.setChatField(page.chatId, "muted", page.muted);
                    app.request("POST", "/chats/" + encodeURIComponent(page.chatId) + "/mute", { muted: page.muted }, null);
                }
            }
            MenuItem {
                text: "Load older messages"
                visible: page.more
                onClicked: page.loadOlder()
            }
        }
    }
}
