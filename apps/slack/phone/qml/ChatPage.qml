// A conversation: header (channel, topic or typing), the virtualized message list, the
// composer. Swipe sideways to hop channels. Long-press a message for Slack's action sheet
// (quick reactions on top); tap "N replies" to open the thread.
import QtQuick 1.1
import com.nokia.symbian 1.1
import "js/theme.js" as T
import "js/util.js" as U

Page {
    id: page
    property variant client
    property variant app
    objectName: "chat"
    orientationLock: PageOrientation.LockPortrait

    property string photo: ""           // a picture to send with the next message (its path)
    property string editMid: ""         // your message being edited in the composer
    property string draftBeforeEdit: "" // the draft the edit pushed aside
    property bool editBusy: false
    property int editSession: 0
    property int newBelow: 0
    property bool atBottom: true
    property string channelId: ""       // this page's draft key, kept across hops
    property int draftConnection: -1    // client.connectionId the composer belongs to
    property bool settingText: false    // programmatic composer updates: no typing ping
    property int focusIndex: -1         // a message being shown (from search/activity), else -1
    property bool appActive: Qt.application.active
    onAppActiveChanged: if (!appActive) page.saveDraft()

    property alias composer: composerBar.field
    property alias list: list
    property alias msgMenu: msgMenu
    property alias picker: picker

    // Split-screen virtual keyboard (Belle): keep the composer above it.
    property int kbHeight: (typeof inputContext !== "undefined" && inputContext.visible) ? inputContext.height : 0

    property bool isDm: client && (client.currentKind === "dm" || client.currentKind === "group")
    property string title: client ? client.currentChannelName : ""
    property string where: client ? (isDm ? client.currentChannelName : "#" + client.currentChannelName) : ""
    // What waits elsewhere, on the Back button (as Slack's app does): mentions in other
    // conversations as a count, else a dot for an unread DM. This one doesn't count.
    property int elsewhereMentions: client ? Math.max(0, client.homeMentions + client.dmMentions
                                                      - client.unreadOf(client.currentChannel).mentions) : 0
    property bool elsewhereDm: client ? client.dmUnread - (isDm && client.unreadOf(client.currentChannel).has_unread ? 1 : 0) > 0 : false

    tools: ToolBarLayout {
        ToolButton {
            platformInverted: T.isLight
            iconSource: "toolbar-back"
            onClicked: { page.saveDraft(); pageStack.pop(); }
            Badge {
                x: parent.width / 2 + 6
                y: page.elsewhereMentions > 0 ? 4 : 9
                mentions: page.elsewhereMentions
                unread: page.elsewhereMentions === 0 && page.elsewhereDm
            }
        }
        ToolButton { platformInverted: T.isLight; iconSource: "toolbar-search"; onClicked: { page.saveDraft(); page.app.openSearch(); } }
        ToolButton { platformInverted: T.isLight; iconSource: "toolbar-menu"; onClicked: menu.open() }
    }

    Menu {
        platformInverted: T.isLight
        id: menu
        content: MenuLayout {
            MenuItem { platformInverted: T.isLight; text: page.isDm ? "Conversation details" : "Channel details"; onClicked: { page.saveDraft(); page.app.openInfo(); } }
            MenuItem { platformInverted: T.isLight; text: "Threads"; onClicked: { page.saveDraft(); page.app.openThreads(); } }
            MenuItem { platformInverted: T.isLight; text: "Jump to latest"; onClicked: page.jumpToEnd() }
            MenuItem { platformInverted: T.isLight; text: "Mark as read"; onClicked: page.client.markRead() }
            MenuItem { platformInverted: T.isLight; text: "Reload"; onClicked: page.client.openChannel(page.client.currentChannel, true) }
            MenuItem { platformInverted: T.isLight; text: "Reconnect"; onClicked: page.client.start() }
        }
    }

    // ---- Quick reply: a thread reply without leaving the channel ------------------------
    Sheet {
        lite: client ? client.liteMode : false
        id: quick
        property string rootTs: ""
        property string author: ""
        property string snippet: ""
        property bool busy: false
        property string error: ""
        lift: page.kbHeight
        title: "Reply to " + author
        onClosed: if (!busy) quickBar.text = ""
        Text {
            x: T.pad + 4; width: parent.width - 2 * T.pad - 8
            textFormat: Text.PlainText
            text: quick.snippet
            maximumLineCount: 2
            wrapMode: Text.Wrap
            elide: Text.ElideRight
            color: T.text2
            font.pixelSize: T.fontTiny
        }
        Text {
            visible: quick.error !== ""
            x: T.pad + 4; width: parent.width - 2 * T.pad - 8
            height: visible ? paintedHeight + 6 : 0
            textFormat: Text.PlainText
            text: "Not sent: " + quick.error
            wrapMode: Text.Wrap
            color: T.red
            font.pixelSize: T.fontTiny
        }
        Item { width: 1; height: 6 }
        Composer {
            id: quickBar
            client: page.client
            width: parent.width
            color: T.container
            canAttach: false
            busy: quick.busy
            placeholder: "Reply in thread"
            onSend: page.sendQuickReply()
        }
    }
    function openQuickReply() {
        var m = client.messageModel.get(msgMenu.index);
        quick.rootTs = m.threadTs !== "" ? m.threadTs : m.mid;
        quick.author = m.author;
        quick.snippet = m.raw !== "" ? m.raw : U.snippet(m.body);
        quick.error = "";
        quick.open();
        quickBar.field.forceActiveFocus();
        quickBar.field.openSoftwareInputPanel();
    }
    function sendQuickReply() {
        quick.busy = true;
        quick.error = "";
        var sent = client.quickReply(client.currentChannel, quick.rootTs, quickBar.text, function (ok, why) {
            quick.busy = false;
            if (!ok) { quick.error = why; return; }
            quickBar.text = "";
            quick.close();
            app.toast("Replied in thread");
        });
        if (!sent) quick.busy = false;
    }

    // ---- long-press: quick reactions, then actions -------------------------------------
    Sheet {
        lite: client ? client.liteMode : false
        id: msgMenu
        property int index: -1
        property string author: ""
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
        property string threadTs: ""
        property string ts: ""

        Item {
            width: parent.width
            height: 28
            Text {
                x: T.pad + 4
                width: parent.width - 2 * T.pad - 8
                textFormat: Text.PlainText
                text: msgMenu.author + "  ·  " + msgMenu.when
                elide: Text.ElideRight
                color: T.text2
                font.pixelSize: T.fontTiny - 1
            }
        }
        Row {
            visible: msgMenu.sendState === ""
            x: T.pad - 2
            height: visible ? 60 : 0
            spacing: 4
            Repeater {
                model: page.client ? page.client.topEmoji.slice(0, 5) : []
                delegate: Rectangle {
                    width: 52; height: 52; radius: 26
                    smooth: true
                    color: quickMouse.pressed ? T.pressed : T.elevated
                    Image { anchors.centerIn: parent; width: 28; height: 28; sourceSize.width: 28; sourceSize.height: 28
                            source: page.client ? page.client.emojiUrl(modelData, 28) : ""; asynchronous: true }
                    MouseArea { id: quickMouse; anchors.fill: parent
                                onClicked: { page.reactTo(msgMenu.mid, modelData); msgMenu.close(); } }
                }
            }
            Rectangle {
                width: 52; height: 52; radius: 26
                smooth: true
                color: moreMouse.pressed ? T.pressed : T.elevated
                Image { anchors.centerIn: parent; width: 24; height: 24; sourceSize.width: 24; sourceSize.height: 24
                        source: "images/react-add.png"; smooth: true }
                MouseArea { id: moreMouse; anchors.fill: parent
                            onClicked: { msgMenu.close(); page.openReactionsFor(msgMenu.index); } }
            }
        }
        Item { width: 1; height: msgMenu.sendState === "" ? 6 : 0 }
        SheetItem {
            text: "Reply in thread"; icon: "images/thread.png"
            visible: msgMenu.sendState === "" && !msgMenu.systemMsg
            onClicked: { msgMenu.close(); page.openThreadAt(msgMenu.index); }
        }
        SheetItem {
            text: "Quick reply"; icon: "images/reply.png"
            visible: msgMenu.sendState === "" && !msgMenu.systemMsg
            onClicked: { msgMenu.close(); page.openQuickReply(); }
        }
        SheetItem {
            text: "Copy text"; icon: "images/copy.png"
            visible: msgMenu.body !== ""
            onClicked: { msgMenu.close(); page.app.copy(msgMenu.body); }
        }
        SheetItem {
            text: "Open link"; icon: "images/link-open.png"
            visible: msgMenu.link !== ""
            onClicked: {
                msgMenu.close();
                page.app.openLink(msgMenu.link);
            }
        }
        SheetItem {
            text: "Mention " + msgMenu.author; icon: "images/at-dim.png"
            visible: !msgMenu.mine && !msgMenu.systemMsg && msgMenu.author !== ""
            onClicked: { msgMenu.close(); page.mention(msgMenu.author); }
        }
        SheetItem {
            text: "Copy link"; icon: "images/link.png"
            visible: msgMenu.sendState === "" && page.client.teamDomain !== ""
            onClicked: { msgMenu.close(); page.app.copy(page.client.permalink(page.client.currentChannel, msgMenu.ts)); }
        }
        SheetItem {
            text: "Mark unread"; icon: "images/mark-unread.png"
            visible: msgMenu.sendState === "" && !msgMenu.mine
            onClicked: { msgMenu.close(); page.client.markUnreadFrom(msgMenu.mid); page.app.toast("Marked unread from here."); }
        }
        SheetItem {
            text: "Edit message"; icon: "images/edit.png"
            visible: msgMenu.mine && msgMenu.sendState === "" && !msgMenu.systemMsg && msgMenu.raw !== ""
            onClicked: { msgMenu.close(); page.startEdit(msgMenu.mid, msgMenu.raw); }
        }
        SheetItem {
            text: "Delete message"; icon: "images/trash.png"; danger: true
            visible: msgMenu.mine && msgMenu.sendState === "" && !msgMenu.systemMsg
            onClicked: {
                msgMenu.close();
                deleteDialog.cid = page.client.currentChannel;
                deleteDialog.mid = msgMenu.mid;
                deleteDialog.open();
            }
        }
        SheetItem {
            text: "Retry sending"; icon: "images/retry.png"
            visible: msgMenu.sendState === "failed" || msgMenu.sendState === "queued"
            onClicked: { msgMenu.close(); page.client.retry(msgMenu.nonce); }
        }
        SheetItem {
            text: "Discard"; icon: "images/discard.png"; danger: true
            visible: msgMenu.sendState === "failed" || msgMenu.sendState === "queued"
            onClicked: { msgMenu.close(); page.client.discard(msgMenu.nonce); }
        }
    }

    ReactionPicker {
        id: picker
        client: page.client
        lift: page.kbHeight
        onPicked: { page.reactTo(picker.mid, key); picker.close(); }
    }

    function openMenu(i) {
        var m = client.messageModel.get(i);
        msgMenu.index = i;
        msgMenu.author = m.author;
        msgMenu.body = m.body;
        msgMenu.mid = m.mid;
        msgMenu.nonce = m.nonce;
        msgMenu.sendState = m.sendState;
        msgMenu.systemMsg = m.isSystem;
        msgMenu.mine = m.mine;
        msgMenu.ts = m.ts;
        msgMenu.raw = m.raw;
        msgMenu.reactions = m.reactions;
        msgMenu.when = m.sendState === "" ? U.fullTime(m.ts) : "Not sent yet";
        msgMenu.link = m.link !== "" ? m.link : findLink(m.body);
        app.tap();
        msgMenu.open();
    }

    // Toggle: a reaction you already gave comes off, as tapping its chip does.
    function reactTo(mid, key) {
        var i = client.indexOfMid(mid);
        if (i < 0) return;
        var rs = U.parseReactions(client.messageModel.get(i).reactions), mine = false;
        for (var k = 0; k < rs.length; k++) if (rs[k].key === key && rs[k].me) mine = true;
        client.react(client.currentChannel, mid, key, !mine);
        app.tap();
    }

    function openReactionsFor(i) {
        var m = client.messageModel.get(i);
        if (!m || m.sendState !== "") return;
        picker.openFor(client.currentChannel, m.mid);
    }

    function openThreadAt(i) {
        var m = client.messageModel.get(i);
        if (!m || m.sendState !== "") return;
        saveDraft();
        app.openThread(client.currentChannel, m.threadTs !== "" ? m.threadTs : m.mid);
    }
    function firstThreadIndex() {
        for (var i = 0; i < client.messageModel.count; i++)
            if (client.messageModel.get(i).threadReplies > 0) return i;
        return -1;
    }

    function findLink(text) {
        var url = /https?:\/\/[^\s<>"']+/.exec(text || "");
        if (!url) return "";
        // Trailing punctuation belongs to the sentence, unless it closes a "(".
        var s = url[0], depth = 0, end = 0;
        for (var i = 0; i < s.length; i++) {
            var ch = s.charAt(i);
            if (ch === "(") depth++;
            else if (ch === ")") { if (depth === 0) continue; depth--; }
            else if (/[.,;:!?]/.test(ch)) continue;
            end = i + 1;
        }
        return s.substring(0, end);
    }

    QueryDialog {
        platformInverted: T.isLight
        id: deleteDialog
        property string cid: ""
        property string mid: ""
        titleText: "Delete message?"
        message: "Are you sure you want to delete this message? This can't be undone."
        acceptButtonText: "Delete"
        rejectButtonText: "Cancel"
        onAccepted: {
            if (page.editMid === mid) page.endEdit();
            page.client.deleteMessage(cid, mid);
        }
    }

    // ---- editing your own message in the composer --------------------------------------
    function startEdit(mid, raw) {
        if (editMid === "") draftBeforeEdit = composer.text;
        editSession++;
        editBusy = false;
        editMid = mid;
        setComposerText(raw);
        composer.forceActiveFocus();
        composer.cursorPosition = composer.text.length;
    }
    function endEdit() {
        editSession++;
        editMid = "";
        editBusy = false;
        setComposerText(draftBeforeEdit);
        draftBeforeEdit = "";
    }

    function ownsComposer() {
        // `client` is set once per page; a connection or account change bumps its id.
        return client && client.connectionId === draftConnection;
    }
    function saveDraft() {
        // After sign-out the drafts have been wiped on purpose; don't put this one back.
        if (channelId === "" || !ownsComposer() || !client.signedIn) return;
        client.setDraft(channelId, editMid !== "" ? draftBeforeEdit : composer.text);
    }
    // "@Name " at the end of the draft, then the keyboard: the relay turns it into a mention.
    function mention(name) {
        var t = composer.text;
        composer.text = t + (t === "" || t.charAt(t.length - 1) === " " ? "" : " ") + "@" + name + " ";
        composer.cursorPosition = composer.text.length;
        composer.forceActiveFocus();
        composer.openSoftwareInputPanel();
    }
    function setComposerText(t) {
        page.settingText = true;
        composer.text = t;
        page.settingText = false;
    }
    function syncComposer() {
        if (!client || status !== PageStatus.Active) return;
        var cid = client.currentChannel;
        if (ownsComposer() && channelId === cid) return;
        saveDraft();
        channelId = cid;
        draftConnection = client.connectionId;
        editSession++;
        editMid = "";
        editBusy = false;
        draftBeforeEdit = "";
        photo = "";                  // a picture chosen for another conversation
        setComposerText(cid !== "" ? client.draft(cid) : "");
        if (!showFocus()) jumpToEnd();
    }

    function hop(delta) {
        var cid = client.neighbor(delta);
        if (cid === "") return;
        app.tap();
        client.openChannel(cid);
    }

    function sendNow() {
        if (!ownsComposer() || channelId !== client.currentChannel) {
            // The channel or account changed under the composer: show the right one,
            // keep what was typed, and send nothing until asked again.
            var typed = composer.text;
            syncComposer();
            if (typed !== "") setComposerText(typed);
            app.toast("Check the channel, then send again.");
            return;
        }
        if (composer.text.length > 4000) {  // the relay's MAX_CONTENT: refuse here, not with a 400
            app.toast("That message is too long. The limit is 4000 characters.");
            return;
        }
        if (editMid !== "") {
            if (editBusy) return;          // Enter while the save is in flight
            if (U.trim(composer.text) === "") {
                app.toast("To remove the message, use Delete.");
                return;
            }
            var mid = editMid, session = editSession;
            editBusy = true;
            client.editMessage(channelId, mid, composer.text, function (ok) {
                if (page.editSession !== session || page.editMid !== mid) return;
                page.editBusy = false;
                if (ok) page.endEdit();
            });
            app.tap();
            return;
        }
        if (client.send(composer.text, "", photo)) {
            setComposerText("");
            client.setDraft(page.channelId, "");
            photo = "";
            app.tap();
            jumpToEnd();
        }
    }

    function pickPhoto() {
        var picker2 = pageStack.push(Qt.resolvedUrl("PhotoPickerPage.qml"), app.pages({}));
        var cid = channelId;
        picker2.picked.connect(function (path) {
            if (page.channelId === cid) page.photo = path;   // still the same conversation
        });
    }

    // Opened from search or activity: centre that message if it's among the loaded ones.
    function showFocus() {
        if (!client || client.focusMid === "" || client.messageModel.count === 0) return false;
        var i = client.indexOfMid(client.focusMid);
        client.focusMid = "";
        if (i < 0) return false;
        focusIndex = i;
        list.positionViewAtIndex(i, ListView.Center);
        settle.restart();
        return true;
    }
    function jumpToEnd() {
        focusIndex = -1;
        list.positionViewAtEnd();
        settle.restart();
        newBelow = 0;
    }
    function updateAtBottom() {
        var bottom = list.contentHeight <= list.height || list.contentY + list.height >= list.contentHeight - 40;
        if (bottom !== atBottom) atBottom = bottom;
        if (client) client.viewerAtBottom = bottom;
        if (bottom) newBelow = 0;
    }

    Connections {
        target: page.client
        onAppended: {
            if (page.atBottom || mine) page.jumpToEnd();
            else page.newBelow += count;
        }
        onPrepended: list.positionViewAtIndex(count, ListView.Beginning)
        onReloaded: if (!page.showFocus()) page.jumpToEnd()
        onChannelOpened: page.syncComposer()
    }

    // Second pass after layout settles (text wrapping is measured lazily).
    Timer {
        id: settle
        interval: 60
        onTriggered: {
            if (page.focusIndex >= 0 && page.focusIndex < list.count) list.positionViewAtIndex(page.focusIndex, ListView.Center);
            else list.positionViewAtEnd();
            page.updateAtBottom();
        }
    }

    Component.onCompleted: syncComposer()
    onStatusChanged: {
        if (!client) return;
        client.chatVisible = (status === PageStatus.Active);
        if (status === PageStatus.Active) {
            syncComposer();
            client.scheduleRead();
        } else saveDraft();
    }

    Rectangle { anchors.fill: parent; color: T.bg }

    // ---- header: what this is; tap for details ------------------------------------------
    Rectangle {
        id: header
        width: parent.width
        height: 60
        color: headMouse.pressed ? T.pressed : T.bg
        z: 3
        Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: T.line }

        Image {
            id: headGlyph
            visible: !page.isDm
            x: T.pad; anchors.verticalCenter: parent.verticalCenter
            width: 22; height: 22
            sourceSize.width: 22; sourceSize.height: 22
            source: page.client && page.client.currentKind === "private" ? T.icon("lock-on") : T.icon("hash-on")
            smooth: true
        }
        Avatar {
            id: headAvatar
            visible: page.isDm
            x: T.pad; anchors.verticalCenter: parent.verticalCenter
            size: 34
            square: page.client && page.client.currentKind === "group"
            name: page.title
            uid: page.client ? page.client.currentChannel : ""
            source: page.client && page.client.currentKind === "dm" && page.client.currentIcon !== ""
                    ? page.client.avatarUrl(page.client.currentIcon, 34) : ""
            presence: page.client && page.client.currentKind === "dm" ? page.client.currentPresence : ""
        }
        Column {
            anchors.left: parent.left
            anchors.leftMargin: page.isDm ? T.pad + 34 + 12 : T.pad + 22 + 8
            anchors.right: chev.left; anchors.rightMargin: 6
            anchors.verticalCenter: parent.verticalCenter
            spacing: 1
            Text {
                width: parent.width
                textFormat: Text.PlainText
                text: page.title
                elide: Text.ElideRight
                color: T.textBright
                font.pixelSize: T.fontNormal
                font.bold: true
            }
            Text {
                width: parent.width
                property bool typing: page.client && page.client.typingText !== ""
                visible: text !== ""
                textFormat: Text.PlainText
                text: !page.client ? "" : typing ? page.client.typingText
                      : page.client.currentKind === "dm" ? (page.client.currentPresence === "active" ? "Active" : page.client.currentPresence === "away" ? "Away" : "")
                      : (page.client.currentMembers > 0 ? page.client.currentMembers + (page.client.currentMembers === 1 ? " member" : " members") : "")
                        + (page.client.currentTopic !== "" ? (page.client.currentMembers > 0 ? "  ·  " : "") + page.client.currentTopic : "")
                elide: Text.ElideRight
                color: typing ? T.blue : T.text2
                font.pixelSize: T.fontTiny - 1
                font.italic: typing
            }
        }
        Image {
            id: chev
            anchors.right: parent.right; anchors.rightMargin: T.pad
            anchors.verticalCenter: parent.verticalCenter
            width: 20; height: 20
            sourceSize.width: 20; sourceSize.height: 20
            source: "images/chevron-next.png"
            smooth: true
        }
        MouseArea { id: headMouse; anchors.fill: parent; onClicked: { page.saveDraft(); page.app.openInfo(); } }
    }

    StatusPill {
        client: page.client
        anchors.top: header.bottom; anchors.topMargin: 8
        anchors.horizontalCenter: parent.horizontalCenter
        z: 3
    }

    // ---- messages (inside a horizontal rubber-band Flickable for channel swipes) -------
    Flickable {
        id: swiper
        anchors.top: header.bottom
        anchors.bottom: composerBar.top
        width: parent.width
        contentWidth: width
        contentHeight: height
        flickableDirection: Flickable.HorizontalFlick
        boundsBehavior: Flickable.DragAndOvershootBounds
        clip: true
        // Remember the furthest sideways pull, decide when the gesture ends.
        property real pull: 0
        onContentXChanged: if (Math.abs(contentX) > Math.abs(pull)) pull = contentX
        onMovementEnded: {
            var p = pull;
            pull = 0;
            if (p < -70) page.hop(-1);
            else if (p > 70) page.hop(1);
        }

        ListView {
            id: list
            width: swiper.width
            height: swiper.height
            model: page.client ? page.client.messageModel : null
            cacheBuffer: 400   // px of rows kept built off screen; each one costs heap
            boundsBehavior: Flickable.DragAndOvershootBounds
            delegate: MessageDelegate {
                client: page.client
                onLongPressed: page.openMenu(index)
                onThreadClicked: page.openThreadAt(index)
                onReactionClicked: { page.client.react(page.client.currentChannel, mid, key, on); page.app.tap(); }
                onAddReactionClicked: page.openReactionsFor(index)
                onLinkClicked: page.app.openLink(url)
                onImageClicked: page.app.openImage(full, author, thumbW, thumbH)
            }
            // The start of the conversation: Slack's channel intro.
            header: Item {
                width: list.width
                property bool start: page.client && !page.client.moreBefore && page.client.messageModel.count > 0
                height: start ? introCol.height + 32 : 44
                BusyIndicator {
                    platformInverted: T.isLight
                    anchors.centerIn: parent
                    width: 28; height: 28
                    running: page.client && page.client.loadingOlder
                    visible: running
                }
                Column {
                    id: introCol
                    visible: parent.start
                    x: T.pad; y: 20
                    width: parent.width - 2 * T.pad
                    spacing: 6
                    Rectangle {
                        visible: !page.isDm
                        width: 56; height: 56; radius: 12
                        smooth: true
                        color: T.elevated
                        Image { anchors.centerIn: parent; width: 32; height: 32; sourceSize.width: 32; sourceSize.height: 32
                                source: page.client && page.client.currentKind === "private" ? T.icon("lock-on") : T.icon("hash-on"); smooth: true }
                    }
                    Avatar {
                        visible: page.isDm
                        size: 56
                        name: page.title
                        uid: page.client ? page.client.currentChannel : ""
                        source: page.client && page.client.currentKind === "dm" && page.client.currentIcon !== ""
                                ? page.client.avatarUrl(page.client.currentIcon, 56) : ""
                    }
                    Text {
                        width: parent.width
                        textFormat: Text.PlainText
                        text: page.where
                        elide: Text.ElideRight
                        color: T.textBright
                        font.pixelSize: T.fontLarge
                        font.bold: true
                    }
                    Text {
                        width: parent.width
                        textFormat: Text.PlainText
                        text: page.isDm ? "This conversation is just between you and " + page.title + "."
                                        : "This is the very beginning of the " + page.where + " channel."
                        wrapMode: Text.Wrap
                        color: T.text2
                        font.pixelSize: T.fontSmall
                    }
                    Text {
                        visible: !page.isDm && page.client && page.client.currentTopic !== ""
                        width: parent.width
                        textFormat: Text.PlainText
                        text: page.client ? page.client.currentTopic : ""
                        wrapMode: Text.Wrap
                        color: T.text
                        font.pixelSize: T.fontSmall
                    }
                }
            }
            footer: Item { width: list.width; height: 8 }
            onContentYChanged: {
                page.updateAtBottom();
                if (contentY < 300 && movingVertically && page.client) page.client.loadOlder();
            }
            onContentHeightChanged: page.updateAtBottom()
        }
    }

    // Swipe hints that fade in as you pull sideways.
    Text {
        anchors.verticalCenter: swiper.verticalCenter
        x: 12
        opacity: Math.min(1, -swiper.contentX / 80)
        visible: opacity > 0 && page.client && page.client.neighbor(-1) !== ""
        textFormat: Text.PlainText
        text: "‹ previous"
        color: T.text2; font.pixelSize: T.fontSmall; font.bold: true
    }
    Text {
        anchors.verticalCenter: swiper.verticalCenter
        anchors.right: parent.right; anchors.rightMargin: 12
        opacity: Math.min(1, swiper.contentX / 80)
        visible: opacity > 0 && page.client && page.client.neighbor(1) !== ""
        textFormat: Text.PlainText
        text: "next ›"
        color: T.text2; font.pixelSize: T.fontSmall; font.bold: true
    }

    Skeleton {
        lite: client ? client.liteMode : false
        x: T.pad; y: header.height + 24
        width: parent.width - 2 * T.pad
        visible: page.client && page.client.loadingMessages
                 && page.client.connState !== "offline" && page.client.connState !== "auth"
    }

    // Launched straight into a conversation while the relay is down: say what's wrong.
    EmptyState {
        visible: page.client && !page.client.bootstrapped
                 && (page.client.connState === "offline" || page.client.connState === "auth")
        anchors.centerIn: swiper
        icon: page.client && page.client.connState === "auth" ? "" : "images/offline.png"
        title: page.client && page.client.connState === "auth" ? "The relay rejected the key"
             : page.client && page.client.direct ? "Can't reach Slack" : "Can't reach the relay"
        text: page.client && page.client.connState === "auth" ? "Check RELAY_KEY in the relay's .env." : "Retrying automatically."
        action: "Retry now"
        secondary: "Connection settings"
        onActionClicked: page.client.start()
        onSecondaryClicked: page.app.openSetup(false)
    }
    EmptyState {
        visible: page.client && page.client.messagesFailed && !page.client.loadingMessages
                 && page.client.messageModel.count === 0
        anchors.centerIn: swiper
        title: "Couldn't load this conversation"
        icon: "images/offline.png"
        text: "Check the connection and try again."
        action: "Try again"
        onActionClicked: page.client.openChannel(page.client.currentChannel, true)
    }
    EmptyState {
        visible: page.client && page.client.bootstrapped && !page.client.loadingMessages
                 && !page.client.messagesFailed && page.client.messageModel.count === 0
        anchors.centerIn: swiper
        icon: page.isDm ? "" : "images/hash-big.png"
        title: page.isDm ? "Say hello to " + page.title : "This is the very beginning of " + page.where
        text: page.isDm ? "Messages you send here are just between the two of you." : "Send a message to get the conversation going."
    }

    // "N new messages" when scrolled up and the conversation moves on.
    Rectangle {
        visible: page.newBelow > 0 && !page.atBottom
        anchors.bottom: composerBar.top; anchors.bottomMargin: 10
        anchors.horizontalCenter: parent.horizontalCenter
        width: jumpText.paintedWidth + 36; height: 36; radius: 18
        smooth: true
        color: T.blue
        Text {
            id: jumpText
            anchors.centerIn: parent
            textFormat: Text.PlainText
            text: page.newBelow + (page.newBelow === 1 ? " new message" : " new messages")
            color: "white"; font.pixelSize: T.fontTiny; font.bold: true
        }
        MouseArea { anchors.fill: parent; anchors.margins: -6; onClicked: { page.app.tap(); page.jumpToEnd(); } }
    }

    // ---- composer ------------------------------------------------------------------------
    Composer {
        id: composerBar
        client: page.client
        anchors.bottom: parent.bottom
        anchors.bottomMargin: page.kbHeight
        placeholder: page.client ? "Message " + page.where : ""
        canAttach: page.editMid === "" && page.client && page.client.canUploadPhotos
        canSend: (U.trim(text) !== "" || (page.photo !== "" && page.editMid === "")) && !page.editBusy
        busy: page.editBusy
        sendLabel: page.editMid !== "" ? "Save" : ""
        onSend: page.sendNow()
        onAttach: page.pickPhoto()
        onEdited: if (!page.settingText && page.editMid === "" && text !== "" && page.client) page.client.composing()

        // Editing strip
        Item {
            visible: page.editMid !== ""
            width: parent.width
            height: visible ? 34 : 0
            Rectangle { width: 3; height: 22; radius: 1; anchors.verticalCenter: parent.verticalCenter; color: T.amber }
            Text {
                x: 12
                anchors.verticalCenter: parent.verticalCenter
                textFormat: Text.PlainText
                text: "Editing message"
                color: T.amber; font.pixelSize: T.fontTiny; font.bold: true
            }
            MouseArea {
                anchors.right: parent.right
                width: 48; height: parent.height
                onClicked: page.endEdit()
                Image { anchors.centerIn: parent; width: 18; height: 18; sourceSize.width: 18; sourceSize.height: 18
                        source: "images/close.png"; smooth: true }
            }
        }
        // The picture that goes with the next message.
        Item {
            visible: page.photo !== "" && page.editMid === ""
            width: parent.width
            height: visible ? 60 : 0
            Image {
                id: photoThumb
                width: 52; height: 52
                anchors.verticalCenter: parent.verticalCenter
                sourceSize.width: 52; sourceSize.height: 52
                fillMode: Image.PreserveAspectCrop
                clip: true
                asynchronous: true
                source: page.photo !== "" ? U.fileUrl(page.photo) : ""
                Rectangle { anchors.fill: parent; color: T.skeleton; visible: photoThumb.status !== Image.Ready }
            }
            Text {
                anchors.left: photoThumb.right; anchors.leftMargin: 10
                anchors.right: parent.right; anchors.rightMargin: 48
                anchors.verticalCenter: parent.verticalCenter
                textFormat: Text.PlainText
                text: "Photo attached. Add a message or send it."
                elide: Text.ElideRight
                color: T.text2; font.pixelSize: T.fontTiny
            }
            MouseArea {
                anchors.right: parent.right
                width: 48; height: parent.height
                onClicked: page.photo = ""
                Image { anchors.centerIn: parent; width: 18; height: 18; sourceSize.width: 18; sourceSize.height: 18
                        source: "images/close.png"; smooth: true }
            }
        }
        Text {
            visible: page.client && page.client.rateNote !== ""
            width: parent.width
            height: visible ? 22 : 0
            textFormat: Text.PlainText
            text: page.client ? page.client.rateNote : ""
            color: T.amber; font.pixelSize: T.fontTiny - 1
        }
    }
}
