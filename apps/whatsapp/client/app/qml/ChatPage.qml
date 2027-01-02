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
    // History cap (docs/PERFORMANCE.md): rows in memory per chat; older ones leave as the
    // window grows, they stay on the relay and come back with loadOlder()/load().
    property int maxMsgs: 100
    // The window's outbox holds what this chat still has to send; its state drives the banner.
    property int queued: app.outbox.items.length > 0 ? app.outbox.countFor(chatId) : 0
    property string slowDown: queued === 0 ? ""
                              : app.outbox.why === "cooldown" ? "Too many messages, pausing"
                              : app.outbox.why === "paused" ? "Sending paused by the server"
                              : app.outbox.why === "slow" ? "Slow down"
                              : app.outbox.why === "offline" ? "No connection"
                              : app.outbox.why === "unlinked" ? "Waiting for WhatsApp"
                              : app.outbox.retryIn > 0 ? "Queued" : ""
    property int retryIn: app.outbox.why !== "" ? app.outbox.retryIn : 0  // the relay said wait
    property string sendNote: ""   // one-shot composer feedback (e.g. message too long)
    property string menuId: ""
    property int menuIndex: menuId !== "" && msgs.count > 0 ? indexOf(menuId) : -1
    property variant menuNow: 0            // when the menu opened (s): variant, qreal is float32 on ARM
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
    property variant typingSentAt: 0       // ours: ms; variant, qreal is float32 on ARM
    property bool restoringDraft: false     // the composer is being filled by us, not typed in
    property string pendingVoice: ""        // a finished voice note waiting in the preview row (W7)
    property int pendingVoiceMs: 0
    // "+31611111111" for a one-to-one chat with a known number: Options -> Call and the green key dial it.
    property string callNumber: isGroup ? "" : Util.phoneOf(chatId)
    property Item composer: composerBar.field  // the text box, inside Composer.qml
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
    function openGroupInfo() {
        pageStack.push(Qt.resolvedUrl("GroupInfoPage.qml"), { chatId: chatId, chatName: chatName, initials: initials });
    }

    // Star or unstar (W6): kept by the relay for this phone only, so it is not a send.
    function toggleStar(i) {
        var mid = msgs.get(i).msgId;
        var want = !msgs.get(i).starred;  // ("on" is a reserved word in Qt 4.7's QML parser)
        msgs.setProperty(i, "starred", want);
        app.request("POST", "/messages/" + encodeURIComponent(mid) + "/star", { "on": want }, function (status) {
            if (status !== 200) {
                var j = page.indexOf(mid, "");
                if (j >= 0)
                    msgs.setProperty(j, "starred", !want);
                app.statusMessage(want ? "Couldn't star that message" : "Couldn't unstar that message");
            }
        });
    }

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
                 myReaction: mine, replyTo: m.replyTo || "", kind: m.kind || "", extra: extraOf(m),
                 mentionsMe: !!m.mentions_me, starred: !!m.starred, preview: m.preview && m.preview.title ? JSON.stringify(m.preview) : "" };
    }

    // The structured fields of a W5 message, as one string role (ListModel roles stay plain strings).
    function extraOf(m) {
        var keys = ["video", "file", "location", "contact", "poll", "ephemeral"], out = {}, any = false;
        for (var i = 0; i < keys.length; i++) {
            if (m[keys[i]] !== undefined) {
                out[keys[i]] = m[keys[i]];
                any = true;
            }
        }
        return any ? JSON.stringify(out) : "";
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
        var trimmed = Util.trimModel(msgs, maxMsgs, true);  // live growth drops the oldest
        if (trimmed > 0 && unreadMarker >= 0) {
            unreadMarker -= trimmed;
            if (unreadMarker < 0)
                unreadMarker = -1;  // the marker row itself left memory
        }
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
                addQueued();
                if (msgs.count > 0)
                    app.statusMessage(errorLabel.text);  // the list stays, so say it in a banner
                return;
            }
            msgs.clear();
            for (var i = 0; i < data.messages.length; i++)
                msgs.append(toRow(data.messages[i]));
            if (selected === "")
                addQueued();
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
            // The user is at the top reading history: cap by dropping the newest (off-screen)
            // rows instead of the ones being read.
            Util.trimModel(msgs, maxMsgs, false);
            if (unreadMarker >= msgs.count)
                unreadMarker = -1;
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
        if (text.length > 4096) {  // the relay's MAX_TEXT: refuse here, not with a 400 after the fact
            sendNote = "That message is too long. The limit is 4096 characters.";
            noteTimer.restart();
            return;
        }
        if (editId !== "") {
            saveEdit(editId, text);
            return;
        }
        var cid = Util.clientId();
        var now = Math.round(new Date().getTime() / 1000);
        upsert({ id: "local-" + cid, client_id: cid, me: true, type: "text", body: text, ts: now, ack: "pending",
                 quoted: replyId !== "" ? replyText : "", replyTo: replyId }, true);
        var replyTo = replyId, quotedText = replyText;
        closeContext();
        composer.text = "";
        Store.saveDraft(chatId, "");
        unreadMarker = -1;
        typingSentAt = 0;  // the message itself ends our "typing…" in WhatsApp
        pausedTimer.stop();
        app.outbox.add({ cid: cid, chat: chatId, text: text, replyTo: replyTo,
                         quoted: replyTo !== "" ? quotedText : "", ts: now });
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

    function retry(i) {
        var r = msgs.get(i);
        if (app.outbox.has(r.clientId))
            return;
        msgs.setProperty(i, "ack", "pending");
        if (r.localPath !== "" && (r.type === "audio" || r.type === "image"))
            app.outbox.add({ cid: r.clientId, chat: chatId, kind: r.type === "audio" ? "voice" : "photo",
                             path: r.localPath, text: r.body, ts: r.ts });
        else
            app.outbox.add({ cid: r.clientId, chat: chatId, text: r.body, replyTo: r.replyTo, quoted: r.quoted, ts: r.ts });
    }

    // Queued messages aren't on the relay yet: a fresh load shows them again as pending bubbles.
    function addQueued() {
        var q = app.outbox.forChat(chatId);
        for (var i = 0; i < q.length; i++) {
            if (indexOf("local-" + q[i].cid, q[i].cid) >= 0)
                continue;
            var media = q[i].kind === "voice" || q[i].kind === "photo";
            upsert({ id: "local-" + q[i].cid, client_id: q[i].cid, me: true,
                     type: media ? (q[i].kind === "voice" ? "audio" : "image") : "text",
                     body: q[i].text || "", ts: q[i].ts || Math.round(new Date().getTime() / 1000), ack: "pending",
                     quoted: q[i].quoted || "", replyTo: q[i].replyTo || "", localPath: media ? q[i].path : "" }, false);
        }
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
        var ms = recorder.duration;
        recorded(recorder.stop(), ms);
    }

    // A finished recording: straight out, or into the preview row when the user asked for one.
    function recorded(path, ms) {
        if (path === "")
            return;
        if (app.voicePreviewPref) {
            discardPreview();
            pendingVoice = path;
            pendingVoiceMs = ms;
            return;
        }
        sendMedia("voice", path, "");
    }

    function playPreview() {
        if (pendingVoice === "")
            return;
        if (!app.canPlayAudio) {
            app.statusMessage("This phone can't play voice notes (QtMultimediaKit missing)");
            return;
        }
        if (app.voiceId === "preview") {
            app.toggleVoice("preview");  // pause or resume
            if (app.voiceId === "preview")
                return;
        }
        app.playFile("preview", Util.fileUrl(pendingVoice));
    }

    function sendPreview() {
        if (pendingVoice === "")
            return;
        var path = pendingVoice;
        pendingVoice = "";
        if (app.voiceId === "preview")
            app.stopVoice();
        sendMedia("voice", path, "");
    }

    function discardPreview() {
        if (pendingVoice === "")
            return;
        if (app.voiceId === "preview")
            app.stopVoice();
        recorder.discard(pendingVoice);
        pendingVoice = "";
    }
    Component.onDestruction: discardPreview()

    function sendPicked(path, caption) {
        sendMedia("photo", path, caption);
    }

    function sendMedia(kind, path, caption) {
        var cid = Util.clientId();
        var now = Math.round(new Date().getTime() / 1000);
        upsert({ id: "local-" + cid, client_id: cid, me: true, type: kind === "voice" ? "audio" : "image",
                 body: caption, ts: now, ack: "pending", localPath: path }, true);
        unreadMarker = -1;
        app.outbox.add({ cid: cid, chat: chatId, kind: kind, path: path, text: caption, ts: now });
    }

    Connections {
        target: uploader
        onProgress: {
            var i = page.indexOf("local-" + clientId, clientId);
            if (i >= 0)
                msgs.setProperty(i, "progress", total > 0 ? sent / total : 0);
        }
    }

    Connections {
        target: app.outbox
        onFailed: {
            if (chat !== page.chatId)
                return;
            var i = page.indexOf("local-" + cid, cid);
            if (i >= 0)
                msgs.setProperty(i, "ack", "failed");
        }
    }

    Connections {
        target: recorder
        onFailed: app.statusMessage(reason)
        onLimitReached: {  // 5 minutes, the relay's cut too: what was recorded goes as it is
            if (page.status !== PageStatus.Active)
                return;
            app.statusMessage("Voice notes stop at 5 minutes");
            page.recorded(path, recorder.duration);
        }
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
            if (i >= 0 && Util.ackAdvances(msgs.get(i).ack, a.ack))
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
    ChatHeader {
        id: header
        anchors { left: parent.left; right: parent.right; top: parent.top }
    }

    Banner {
        id: slowBanner
        anchors.top: header.bottom
        visible: page.slowDown !== ""
        kind: "warn"
        text: page.slowDown + ", sending in " + Util.waitText(page.retryIn)
    }
    Banner {
        id: noteBanner
        anchors.top: header.bottom
        visible: page.sendNote !== ""
        kind: "warn"
        text: page.sendNote
    }
    Timer {
        id: noteTimer
        interval: 4000
        onTriggered: page.sendNote = ""
    }
    Banner {
        id: offlineBanner
        anchors.top: slowBanner.bottom
        visible: !app.online || app.accountState !== "ready"
        kind: "warn"
        text: !app.online ? "Reconnecting…" : "WhatsApp isn't connected right now"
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

    JumpButton {
        id: jumpButton
        z: 2
        anchors { right: parent.right; rightMargin: 12; bottom: contextBar.top; bottomMargin: 12 }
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
            onKindTapped: {
                if (kind === "video" || kind === "gif")
                    app.openMedia(model.msgId, "video", "");
                else if (kind === "file")
                    app.openMedia(model.msgId, "file", name);
                else if (kind === "location" || kind === "contact")
                    page.openLinks(Util.findLinks(model.body));  // the body carries the map link / numbers
            }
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

    ReplyBar {
        id: contextBar
        anchors { left: parent.left; right: parent.right; bottom: composerBar.top }
    }

    Composer {
        id: composerBar
        anchors { left: parent.left; right: parent.right; bottom: parent.bottom }
        recording: recorder.recording
        recordedMs: recorder.duration
        canRecord: app.accountState === "ready"
        onEdited: {
            if (page.editId === "")
                draftTimer.restart();
            page.composerEdited();
        }
        onAttachClicked: {
            var picker = pageStack.push(Qt.resolvedUrl("PhotoPickerPage.qml"), { chatId: page.chatId, chatName: page.chatName });
            picker.picked.connect(page.sendPicked);  // the picker is gone by the next time
        }
        onSendClicked: page.send()
        onStopClicked: page.sendRecording()
        onMicClicked: page.startRecording()
        onCancelClicked: { recorder.cancel(); page.stopTyping(); }
        previewing: page.pendingVoice !== ""
        previewMs: page.pendingVoiceMs
        previewPlaying: app.voiceId === "preview" && app.voicePlaying
        onPreviewPlayClicked: page.playPreview()
        onPreviewSendClicked: page.sendPreview()
        onPreviewDiscardClicked: page.discardPreview()
    }

    Timer {
        id: draftTimer
        interval: 700
        onTriggered: if (page.editId === "") Store.saveDraft(page.chatId, composer.text)
    }

    MessageMenu {
        id: messageMenu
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

    ReactionPicker {
        id: reactPicker
        anchors.fill: parent
        z: 5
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
                text: "Group info"
                visible: page.isGroup
                onClicked: page.openGroupInfo()
            }
            MenuItem {
                text: "Load older messages"
                visible: page.more
                onClicked: page.loadOlder()
            }
        }
    }
}
