import QtQuick 1.1
import com.nokia.symbian 1.1
import "js/Util.js" as Util

// Starred messages (W6), newest star first. Stars are kept by the relay for this phone only; WhatsApp
// on the main phone does not see them. Tap one to open its chat at that message.
Page {
    id: page
    signal openAt(string chatId, variant row)
    property bool loading: true
    property string error: ""

    tools: ToolBarLayout {
        ToolButton { iconSource: "toolbar-back"; onClicked: pageStack.pop() }
    }

    ListModel { id: stars }

    function load() {
        loading = true;
        error = "";
        app.request("GET", "/starred", null, function (status, data) {
            loading = false;
            if (status !== 200 || !data) {
                error = Util.friendlyError(status, data);
                return;
            }
            stars.clear();
            var list = data.messages || [];
            for (var i = 0; i < list.length; i++) {
                var m = list[i];
                stars.append({ msgId: m.id, chatId: m.chat, name: m.chat_name, initials: m.chat_initials || "?",
                               group: !!m.group, me: !!m.me, author: m.author || "", ts: m.ts,
                               text: Util.messagePreview(m.type, m.body || "") });
            }
        });
    }
    Component.onCompleted: load()

    // Hold a row to unstar it: gone from the list at once, back with a note if the relay says no.
    function unstar(i) {
        var mid = stars.get(i).msgId;
        stars.remove(i);
        app.request("POST", "/messages/" + encodeURIComponent(mid) + "/star", { "on": false }, function (status) {
            if (status !== 200) {
                app.statusMessage("Couldn't unstar that message");
                page.load();
            }
        });
    }

    Rectangle {
        id: header
        anchors { left: parent.left; right: parent.right; top: parent.top }
        height: 52
        color: Qt.rgba(1, 1, 1, 0.06)
        Text {
            anchors { left: parent.left; leftMargin: platformStyle.paddingLarge; verticalCenter: parent.verticalCenter }
            text: "Starred messages"
            color: platformStyle.colorNormalLight
            font.family: platformStyle.fontFamilyRegular
            font.pixelSize: platformStyle.fontSizeLarge
            font.bold: true
        }
        Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Qt.rgba(1, 1, 1, 0.12) }
    }

    ListView {
        id: list
        anchors { left: parent.left; right: parent.right; top: header.bottom; bottom: parent.bottom }
        clip: true
        model: stars
        delegate: ListItem {
            id: item
            height: Math.max(64, words.height + 16)
            onClicked: page.openAt(model.chatId, { chatId: model.chatId, name: model.name, initials: model.initials,
                                                   group: model.group, unread: 0, muted: false, msgId: model.msgId })
            onPressAndHold: page.unstar(index)
            Avatar {
                id: face
                anchors { left: parent.left; leftMargin: platformStyle.paddingLarge; verticalCenter: parent.verticalCenter }
                chatId: model.chatId
                initials: model.initials
                size: 40
            }
            Column {
                id: words
                anchors {
                    left: face.right; leftMargin: platformStyle.paddingMedium
                    right: parent.right; rightMargin: platformStyle.paddingLarge
                    verticalCenter: parent.verticalCenter
                }
                Item {
                    width: parent.width
                    height: who.paintedHeight
                    Text {
        textFormat: Text.PlainText   // remote string: never let rich text auto-detect
                        id: who
                        anchors { left: parent.left; right: when.left; rightMargin: 6 }
                        text: model.me ? "You · " + model.name
                              : (model.group && model.author !== "" ? model.author + " · " + model.name : model.name)
                        elide: Text.ElideRight
                        color: platformStyle.colorNormalLight
                        font.family: platformStyle.fontFamilyRegular
                        font.pixelSize: platformStyle.fontSizeSmall
                        font.bold: true
                    }
                    Text {
                        id: when
                        anchors.right: parent.right
                        text: Util.listTime(model.ts)
                        color: platformStyle.colorNormalMid
                        font.family: platformStyle.fontFamilyRegular
                        font.pixelSize: platformStyle.fontSizeSmall - 2
                    }
                }
                Text {
                    width: parent.width
                    text: model.text
                    wrapMode: Text.Wrap
                    maximumLineCount: 3
                    elide: Text.ElideRight
                    textFormat: Text.PlainText
                    color: platformStyle.colorNormalMid
                    font.family: platformStyle.fontFamilyRegular
                    font.pixelSize: platformStyle.fontSizeMedium
                }
            }
        }
    }
    ScrollDecorator { flickableItem: list }

    BusyIndicator { anchors.centerIn: parent; running: page.loading; visible: running }
    EmptyState {
        anchors.centerIn: parent
        visible: !page.loading && page.error === "" && stars.count === 0
        title: "No starred messages"
        hint: "Hold a message and choose Star to find it here. Hold a starred one here to unstar it."
    }
    Column {
        anchors.centerIn: parent
        visible: !page.loading && page.error !== ""
        spacing: 12
        Label { anchors.horizontalCenter: parent.horizontalCenter; text: page.error; color: platformStyle.colorNormalMid; textFormat: Text.PlainText }  // remote: never auto-detect rich text
        Button { anchors.horizontalCenter: parent.horizontalCenter; text: "Try again"; onClicked: page.load() }
    }
}
