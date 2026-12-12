// A thread: the root message on a raised card, a "N replies" rule, the replies, and a
// composer that can also send the reply to the channel (Slack's checkbox).
import QtQuick 1.1
import com.nokia.symbian 1.1
import "js/theme.js" as T
import "js/util.js" as U

Page {
    id: page
    property variant client
    property variant app
    objectName: "thread"
    orientationLock: PageOrientation.LockPortrait

    property bool broadcast: false
    property string editMid: ""         // your reply being edited in the composer
    property string draftBeforeEdit: "" // the draft the edit pushed aside
    property bool editBusy: false
    property int editSession: 0
    property bool atBottom: true
    property string draftKey: client ? "thread:" + client.threadChannel + ":" + client.threadTs : ""
    property int kbHeight: (typeof inputContext !== "undefined" && inputContext.visible) ? inputContext.height : 0
    property alias composer: composerBar.field
    property alias list: list
    property alias picker: picker
    property alias msgMenu: msgMenu

    tools: ToolBarLayout {
        ToolButton { platformInverted: T.isLight; iconSource: "toolbar-back"; onClicked: page.leave() }
        ToolButton { platformInverted: T.isLight; iconSource: "toolbar-menu"; onClicked: menu.open() }
    }

    Menu {
        platformInverted: T.isLight
        id: menu
        content: MenuLayout {
            MenuItem {
                platformInverted: T.isLight
                text: page.client && page.client.threadFollowing ? "Unfollow thread" : "Get notified about new replies"
                onClicked: page.client.followThread(!page.client.threadFollowing)
            }
            MenuItem { platformInverted: T.isLight; text: "Go to channel"; onClicked: { page.saveDraft(); page.app.openChat(page.client.threadChannel, page.client.threadTs); } }
            MenuItem { platformInverted: T.isLight; text: "Reload"; onClicked: page.client.openThread(page.client.threadChannel, page.client.threadTs) }
        }
    }

    function leave() {
        saveDraft();
        if (client) client.closeThread();
        pageStack.pop();
    }
    function saveDraft() { if (client && draftKey !== "") client.setDraft(draftKey, editMid !== "" ? draftBeforeEdit : composer.text); }

    function startEdit(mid, raw) {
        if (editMid === "") draftBeforeEdit = composer.text;
        editSession++;
        editBusy = false;
        editMid = mid;
        composer.text = raw;
        composer.forceActiveFocus();
        composer.cursorPosition = composer.text.length;
    }
    function endEdit() {
        editSession++;
        editMid = "";
        editBusy = false;
        composer.text = draftBeforeEdit;
        draftBeforeEdit = "";
    }
    function mention(name) {
        var t = composer.text;
        composer.text = t + (t === "" || t.charAt(t.length - 1) === " " ? "" : " ") + "@" + name + " ";
        composer.cursorPosition = composer.text.length;
        composer.forceActiveFocus();
        composer.openSoftwareInputPanel();
    }
    // A reply's link opens the thread in Slack, as the official app's "Copy link" does.
    function replyLink(ts) {
        var cid = client.threadChannel;
        var url = client.permalink(cid, ts);
        return ts === client.threadTs ? url : url + "?thread_ts=" + client.threadTs + "&cid=" + cid;
    }

    function sendNow() {
        if (editMid !== "") {
            if (editBusy) return;          // Enter while the save is in flight
            if (U.trim(composer.text) === "") {
                app.toast("To remove the message, use Delete.");
                return;
            }
            var mid = editMid, session = editSession;
            editBusy = true;
            client.editMessage(client.threadChannel, mid, composer.text, function (ok) {
                if (page.editSession !== session || page.editMid !== mid) return;
                page.editBusy = false;
                if (ok) page.endEdit();
            });
            app.tap();
            return;
        }
        if (!client.send(composer.text, client.threadTs, "", broadcast)) return;
        composer.text = "";
        client.setDraft(draftKey, "");
        broadcast = false;
        app.tap();
        list.positionViewAtEnd();
    }

    function reactTo(mid, key) {
        var i = client.indexIn(client.threadModel, mid);
        if (i < 0) return;
        var rs = U.parseReactions(client.threadModel.get(i).reactions), mine = false;
        for (var k = 0; k < rs.length; k++) if (rs[k].key === key && rs[k].me) mine = true;
        client.react(client.threadChannel, mid, key, !mine);
        app.tap();
    }

    function openMenu(i) {
        var m = client.threadModel.get(i);
        msgMenu.index = i;
        msgMenu.mid = m.mid;
        msgMenu.body = m.body;
        msgMenu.nonce = m.nonce;
        msgMenu.sendState = m.sendState;
        msgMenu.mine = m.mine;
        msgMenu.author = m.author;
        msgMenu.raw = m.raw;
        msgMenu.ts = m.ts;
        msgMenu.systemMsg = m.isSystem;
        msgMenu.header = m.author + "  ·  " + (m.sendState === "" ? U.fullTime(m.ts) : "Not sent yet");
        app.tap();
        msgMenu.open();
    }

    Sheet {
        id: msgMenu
        property int index: -1
        property string mid: ""
        property string body: ""
        property string nonce: ""
        property string sendState: ""
        property string header: ""
        property bool mine: false
        property string author: ""
        property string raw: ""
        property string ts: ""
        property bool systemMsg: false
        Item {
            width: parent.width; height: 28
            Text { x: T.pad + 4; width: parent.width - 2 * T.pad - 8; textFormat: Text.PlainText; text: msgMenu.header
                   elide: Text.ElideRight; color: T.text2; font.pixelSize: T.fontTiny - 1 }
        }
        Row {
            visible: msgMenu.sendState === ""
            x: T.pad - 2
            height: visible ? 60 : 0
            spacing: 4
            Repeater {
                model: page.client ? page.client.topEmoji.slice(0, 5) : []
                delegate: Rectangle {
                    width: 52; height: 52; radius: 26; smooth: true
                    color: qm.pressed ? T.pressed : T.elevated
                    Image { anchors.centerIn: parent; width: 28; height: 28; sourceSize.width: 28; sourceSize.height: 28
                            source: page.client ? page.client.emojiUrl(modelData, 28) : ""; asynchronous: true }
                    MouseArea { id: qm; anchors.fill: parent; onClicked: { page.reactTo(msgMenu.mid, modelData); msgMenu.close(); } }
                }
            }
            Rectangle {
                width: 52; height: 52; radius: 26; smooth: true
                color: mm.pressed ? T.pressed : T.elevated
                Image { anchors.centerIn: parent; width: 24; height: 24; sourceSize.width: 24; sourceSize.height: 24
                        source: "images/react-add.png"; smooth: true }
                MouseArea { id: mm; anchors.fill: parent; onClicked: { msgMenu.close(); picker.openFor(page.client.threadChannel, msgMenu.mid); } }
            }
        }
        Item { width: 1; height: msgMenu.sendState === "" ? 6 : 0 }
        SheetItem { text: "Copy text"; icon: "images/copy.png"; visible: msgMenu.body !== ""; onClicked: { msgMenu.close(); page.app.copy(msgMenu.body); } }
        SheetItem { text: "Mention " + msgMenu.author; icon: "images/at-dim.png"
                    visible: !msgMenu.mine && !msgMenu.systemMsg && msgMenu.author !== ""
                    onClicked: { msgMenu.close(); page.mention(msgMenu.author); } }
        SheetItem { text: "Copy link"; icon: "images/link.png"
                    visible: msgMenu.sendState === "" && page.client && page.client.teamDomain !== ""
                    onClicked: { msgMenu.close(); page.app.copy(page.replyLink(msgMenu.ts)); } }
        SheetItem { text: "Edit message"; icon: "images/edit.png"
                    visible: msgMenu.mine && msgMenu.sendState === "" && !msgMenu.systemMsg && msgMenu.raw !== ""
                    onClicked: { msgMenu.close(); page.startEdit(msgMenu.mid, msgMenu.raw); } }
        SheetItem { text: "Delete message"; icon: "images/trash.png"; danger: true; visible: msgMenu.mine && msgMenu.sendState === ""
                    onClicked: {
                        msgMenu.close();
                        deleteDialog.mid = msgMenu.mid;
                        deleteDialog.open();
                    } }
        SheetItem { text: "Retry sending"; icon: "images/retry.png"; visible: msgMenu.sendState === "failed" || msgMenu.sendState === "queued"
                    onClicked: { msgMenu.close(); page.client.retry(msgMenu.nonce); } }
        SheetItem { text: "Discard"; icon: "images/discard.png"; danger: true; visible: msgMenu.sendState === "failed" || msgMenu.sendState === "queued"
                    onClicked: { msgMenu.close(); page.client.discard(msgMenu.nonce); } }
    }

    QueryDialog {
        platformInverted: T.isLight
        id: deleteDialog
        property string mid: ""
        titleText: "Delete message?"
        message: "Are you sure you want to delete this message? This can't be undone."
        acceptButtonText: "Delete"
        rejectButtonText: "Cancel"
        onAccepted: {
            if (page.editMid === mid) page.endEdit();
            page.client.deleteMessage(page.client.threadChannel, mid);
        }
    }

    ReactionPicker {
        id: picker
        client: page.client
        lift: page.kbHeight
        onPicked: { page.reactTo(picker.mid, key); picker.close(); }
    }

    Connections {
        target: page.client
        onThreadAppended: if (page.atBottom || mine) list.positionViewAtEnd()
        onThreadReloaded: list.positionViewAtEnd()
    }

    onStatusChanged: {
        if (!client) return;
        if (status === PageStatus.Active) {
            client.threadVisible = true;
            if (composer.text === "") composer.text = client.draft(draftKey);
        } else if (status === PageStatus.Inactive) {
            saveDraft();
        }
    }

    Rectangle { anchors.fill: parent; color: T.bg }

    Rectangle {
        id: header
        width: parent.width
        height: 60
        color: T.bg
        z: 3
        Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: T.line }
        Column {
            x: T.pad; anchors.verticalCenter: parent.verticalCenter
            width: parent.width - 2 * T.pad
            spacing: 1
            Text { textFormat: Text.PlainText; text: "Thread"; color: T.textBright; font.pixelSize: T.fontNormal; font.bold: true }
            Text {
                width: parent.width
                textFormat: Text.PlainText
                text: page.client ? page.client.threadWhere : ""
                elide: Text.ElideRight
                color: T.text2
                font.pixelSize: T.fontTiny - 1
            }
        }
    }

    ListView {
        id: list
        anchors.top: header.bottom
        anchors.bottom: alsoSend.top
        width: parent.width
        clip: true
        cacheBuffer: 400
        model: page.client ? page.client.threadModel : null
        delegate: Column {
            width: list.width
            MessageDelegate {
                client: page.client
                inThread: true
                isRoot: index === 0
                onLongPressed: page.openMenu(index)
                onReactionClicked: { page.client.react(page.client.threadChannel, mid, key, on); page.app.tap(); }
                onAddReactionClicked: picker.openFor(page.client.threadChannel, mid)
                onLinkClicked: page.app.openLink(url)
                onImageClicked: page.app.openImage(full, author, thumbW, thumbH)
            }
            // After the root: "N replies" and a rule, as in Slack.
            Item {
                visible: index === 0
                width: parent.width
                height: visible ? 40 : 0
                Text {
                    id: repliesLabel
                    x: T.pad; anchors.verticalCenter: parent.verticalCenter
                    textFormat: Text.PlainText
                    text: list.count <= 1 ? "No replies yet" : (list.count - 1) + (list.count === 2 ? " reply" : " replies")
                    color: T.text2
                    font.pixelSize: T.fontTiny
                    font.bold: true
                }
                Rectangle {
                    anchors.left: repliesLabel.right; anchors.leftMargin: 10
                    anchors.right: parent.right; anchors.rightMargin: T.pad
                    anchors.verticalCenter: parent.verticalCenter
                    height: 1
                    color: T.line
                }
            }
        }
        footer: Item { width: list.width; height: 8 }
        onContentYChanged: page.atBottom = contentHeight <= height || contentY + height >= contentHeight - 40
    }
    ScrollDecorator { platformInverted: T.isLight; flickableItem: list }

    Skeleton {
        x: T.pad; y: header.height + 20
        width: parent.width - 2 * T.pad
        rows: 4
        visible: page.client && page.client.threadLoading && list.count === 0
    }
    EmptyState {
        visible: page.client && page.client.threadFailed && list.count === 0
        anchors.centerIn: list
        title: "Couldn't load this thread"
        icon: "images/offline.png"
        text: "Check the connection and try again."
        action: "Try again"
        onActionClicked: page.client.openThread(page.client.threadChannel, page.client.threadTs)
    }

    // "Also send to #channel"
    Item {
        id: alsoSend
        anchors.bottom: composerBar.top
        width: parent.width
        // Not while editing: an edit can't be sent to the channel too.
        height: page.client && page.client.threadWhere !== "" && page.editMid === "" ? 40 : 0
        visible: height > 0
        Rectangle { anchors.fill: parent; color: alsoMouse.pressed ? T.pressed : T.bg }
        Rectangle {
            id: box
            x: T.pad + 4; anchors.verticalCenter: parent.verticalCenter
            width: 20; height: 20; radius: 4
            smooth: true
            color: page.broadcast ? T.greenDeep : "transparent"
            border.width: page.broadcast ? 0 : 2
            border.color: T.text3
            Image { visible: page.broadcast; anchors.centerIn: parent; width: 14; height: 14; sourceSize.width: 14; sourceSize.height: 14
                    source: "images/check-white.png"; smooth: true }
        }
        Text {
            anchors.left: box.right; anchors.leftMargin: 10
            anchors.right: parent.right; anchors.rightMargin: T.pad
            anchors.verticalCenter: parent.verticalCenter
            textFormat: Text.PlainText
            text: "Also send to " + (page.client ? page.client.threadWhere : "")
            elide: Text.ElideRight
            color: T.text2
            font.pixelSize: T.fontTiny
        }
        MouseArea { id: alsoMouse; anchors.fill: parent; onClicked: { page.app.tap(); page.broadcast = !page.broadcast; } }
    }

    Composer {
        id: composerBar
        client: page.client
        anchors.bottom: parent.bottom
        anchors.bottomMargin: page.kbHeight
        canAttach: false
        placeholder: "Reply…"
        canSend: U.trim(text) !== "" && !page.editBusy
        busy: page.editBusy
        sendLabel: page.editMid !== "" ? "Save" : ""
        onSend: page.sendNow()
        onEdited: if (page.editMid === "" && text !== "" && page.client) page.client.composing()

        // Editing strip, as in the channel
        Item {
            visible: page.editMid !== ""
            width: parent.width
            height: visible ? 34 : 0
            Rectangle { width: 3; height: 22; radius: 1; anchors.verticalCenter: parent.verticalCenter; color: T.amber }
            Text {
                x: 12
                anchors.verticalCenter: parent.verticalCenter
                textFormat: Text.PlainText
                text: "Editing reply"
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
    }
}
