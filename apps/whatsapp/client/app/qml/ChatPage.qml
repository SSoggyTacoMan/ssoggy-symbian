import QtQuick 1.1
import com.nokia.symbian 1.1
import "js/Util.js" as Util
import "js/Store.js" as Store

Page {
    id: page
    orientationLock: PageOrientation.LockPortrait

    property string chatId: ""
    property string chatName: ""
    property string initials: "#"
    property bool isGroup: false
    property bool muted: false
    property int unreadAtOpen: 0

    property bool loaded: false
    property bool loadingOlder: false
    property bool more: false
    property int unreadMarker: -1
    property string slowDown: ""
    property int retryIn: 0
    property int menuIndex: -1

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
        return { msgId: m.id, clientId: m.client_id || "", me: !!m.me, type: m.type, body: m.body || "",
                 ts: m.ts, ack: m.ack || "", author: m.author || "", quoted: m.quoted || "",
                 day: Util.dayKey(m.ts) };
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
            msgs.set(i, row);
            return;
        }
        var stick = nearBottom();
        // keep chronological order (events can arrive slightly out of order)
        var pos = msgs.count;
        while (pos > 0 && msgs.get(pos - 1).ts > row.ts)
            pos--;
        msgs.insert(pos, row);
        if (scroll || stick)
            scrollToEnd();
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
        app.request("GET", "/messages?chat=" + encodeURIComponent(chatId) + "&limit=30", null, function (status, data) {
            loaded = true;
            if (status !== 200 || !data) {
                errorLabel.text = Util.friendlyError(status, data);
                return;
            }
            msgs.clear();
            for (var i = 0; i < data.messages.length; i++)
                msgs.append(toRow(data.messages[i]));
            more = data.more;
            if (unreadAtOpen > 0 && unreadAtOpen < msgs.count)
                unreadMarker = msgs.count - unreadAtOpen;
            scrollToEnd();
        });
    }

    function loadOlder() {
        if (loadingOlder || !more || msgs.count === 0)
            return;
        loadingOlder = true;
        var first = msgs.get(0).msgId;
        app.request("GET", "/messages?chat=" + encodeURIComponent(chatId) + "&limit=30&before=" + encodeURIComponent(first), null,
                    function (status, data) {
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
        var cid = Util.clientId();
        var now = Math.round(new Date().getTime() / 1000);
        upsert({ id: "local-" + cid, client_id: cid, me: true, type: "text", body: text, ts: now, ack: "pending" }, true);
        composer.text = "";
        Store.saveDraft(chatId, "");
        unreadMarker = -1;
        post(cid, text);
    }

    function post(cid, text) {
        app.request("POST", "/messages", { chat: chatId, text: text, client_id: cid }, function (status, data) {
            var i = indexOf("local-" + cid, cid);
            if ((status === 202 || status === 200) && data) {
                slowDown = "";
                upsert(data, false);
            } else if (status === 429 && data) {
                // the relay decides when; wait it out and resend the same message (same client_id)
                retryQueue = retryQueue.concat([{ cid: cid, text: text }]);  // variant arrays are copies: reassign
                startCountdown(data.retry_after || 5, data.reason === "cooldown");
            } else if (status === 0) {
                retryQueue = retryQueue.concat([{ cid: cid, text: text }]);  // variant arrays are copies: reassign
                startCountdown(5, false);
            } else if (i >= 0) {
                msgs.setProperty(i, "ack", "failed");
                app.statusMessage(Util.friendlyError(status, data));
            }
        });
    }

    property variant retryQueue: []
    function startCountdown(seconds, cooldown) {
        retryIn = Math.max(retryIn, seconds);
        slowDown = cooldown ? "Too many messages, pausing" : "Slow down";
        countdown.start();
    }

    Timer {
        id: countdown
        interval: 1000
        repeat: true
        onTriggered: {
            page.retryIn--;
            if (page.retryIn <= 0) {
                stop();
                page.slowDown = "";
                var q = page.retryQueue;
                page.retryQueue = [];
                if (q.length > 0) {
                    page.post(q[0].cid, q[0].text);  // one at a time; the rest wait for the next slot
                    for (var i = 1; i < q.length; i++)
                        page.retryQueue = page.retryQueue.concat([q[i]]);
                    if (q.length > 1)
                        page.startCountdown(4, false);
                }
            }
        }
    }

    function retry(i) {
        var r = msgs.get(i);
        msgs.setProperty(i, "ack", "pending");
        post(r.clientId, r.body);
    }

    // ------------------------------------------------------------ live events
    Connections {
        target: app
        onMessageEvent: {
            if (m.chat !== page.chatId)
                return;
            page.upsert(m, false);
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
        onDeleteEvent: {
            if (d.chat !== page.chatId)
                return;
            var i = page.indexOf(d.id, "");
            if (i >= 0)
                msgs.remove(i);
        }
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
                composer.text = Store.draft(chatId);
                load();
            }
            app.markRead(chatId);
        } else if (status === PageStatus.Deactivating) {
            app.stopVoice();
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
        Text {
            anchors {
                left: avatar.right; leftMargin: platformStyle.paddingMedium
                right: parent.right; rightMargin: platformStyle.paddingLarge
                verticalCenter: parent.verticalCenter
            }
            text: page.chatName
            elide: Text.ElideRight
            color: platformStyle.colorNormalLight
            font.family: platformStyle.fontFamilyRegular
            font.pixelSize: platformStyle.fontSizeLarge
            font.bold: true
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

    ListView {
        id: list
        anchors { left: parent.left; right: parent.right; top: offlineBanner.bottom; bottom: composerBar.top }
        clip: true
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
            isGroup: page.isGroup
            showUnreadBar: index === page.unreadMarker
            unreadCount: page.unreadAtOpen
            onLongPressed: {
                page.menuIndex = index;
                messageMenu.open();
            }
            onOpenImage: pageStack.push(Qt.resolvedUrl("ImageViewerPage.qml"), { msgId: msgId })
            onRetry: page.retry(index)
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

    Rectangle {
        id: composerBar
        anchors { left: parent.left; right: parent.right; bottom: parent.bottom }
        height: Math.max(60, composer.height + 2 * platformStyle.paddingMedium)
        color: Qt.rgba(0, 0, 0, 0.25)

        TextArea {
            id: composer
            anchors {
                left: parent.left; leftMargin: platformStyle.paddingMedium
                right: sendButton.left; rightMargin: platformStyle.paddingMedium
                verticalCenter: parent.verticalCenter
            }
            height: Math.min(Math.max(implicitHeight, 46), 130)
            placeholderText: "Message"
            onTextChanged: draftTimer.restart()
        }

        Rectangle {
            id: sendButton
            property bool ready: composer.text.replace(/\s+/g, "") !== ""
            anchors { right: parent.right; rightMargin: platformStyle.paddingMedium; verticalCenter: parent.verticalCenter }
            width: 48
            height: 48
            radius: 24
            smooth: true
            color: app.green
            opacity: ready ? 1 : 0.45
            Image { anchors.centerIn: parent; anchors.horizontalCenterOffset: 2; source: "../images/send.png" }
            MouseArea {
                anchors.fill: parent
                anchors.margins: -6
                enabled: sendButton.ready
                onClicked: page.send()
            }
        }
    }

    Timer {
        id: draftTimer
        interval: 700
        onTriggered: Store.saveDraft(page.chatId, composer.text)
    }

    ContextMenu {
        id: messageMenu
        MenuLayout {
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

    ContextMenu {
        id: chatOptions
        MenuLayout {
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
