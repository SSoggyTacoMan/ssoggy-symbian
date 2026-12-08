// Channel or conversation details: who/what it is, its topic, and pinned messages.
import QtQuick 1.1
import com.nokia.symbian 1.1
import "js/theme.js" as T
import "js/util.js" as U

Page {
    id: page
    property variant client
    property variant app
    objectName: "info"
    orientationLock: PageOrientation.LockPortrait

    property bool isDm: client && (client.currentKind === "dm" || client.currentKind === "group")

    tools: ToolBarLayout {
        ToolButton { iconSource: "toolbar-back"; onClicked: pageStack.pop() }
    }

    Rectangle { anchors.fill: parent; color: T.bg }

    ListView {
        id: list
        anchors.fill: parent
        clip: true
        model: page.client ? page.client.pinModel : null
        header: Column {
            width: list.width

            // ---- identity
            Item {
                width: parent.width
                height: idCol.height + 40
                Column {
                    id: idCol
                    y: 24
                    width: parent.width
                    spacing: 8
                    Rectangle {
                        visible: !page.isDm
                        anchors.horizontalCenter: parent.horizontalCenter
                        width: 72; height: 72; radius: 16
                        smooth: true
                        color: T.elevated
                        Image { anchors.centerIn: parent; width: 40; height: 40; sourceSize.width: 40; sourceSize.height: 40
                                source: page.client && page.client.currentKind === "private" ? "images/lock-on.png" : "images/hash-on.png"; smooth: true }
                    }
                    Avatar {
                        visible: page.isDm
                        anchors.horizontalCenter: parent.horizontalCenter
                        size: 72
                        square: page.client && page.client.currentKind === "group"
                        name: page.client ? page.client.currentChannelName : ""
                        uid: page.client ? page.client.currentChannel : ""
                        source: page.client && page.client.currentKind === "dm" && page.client.currentIcon !== ""
                                ? page.client.avatarUrl(page.client.currentIcon, 72) : ""
                        presence: page.client && page.client.currentKind === "dm" ? page.client.currentPresence : ""
                    }
                    Text {
                        width: parent.width - 2 * T.pad
                        anchors.horizontalCenter: parent.horizontalCenter
                        horizontalAlignment: Text.AlignHCenter
                        textFormat: Text.PlainText
                        text: page.client ? (page.isDm ? "" : "#") + page.client.currentChannelName : ""
                        elide: Text.ElideRight
                        color: T.textBright
                        font.pixelSize: T.fontLarge
                        font.bold: true
                    }
                    Text {
                        anchors.horizontalCenter: parent.horizontalCenter
                        textFormat: Text.PlainText
                        text: !page.client ? "" : page.client.currentKind === "dm" ? T.presenceLabel(page.client.currentPresence)
                              : page.client.currentMembers > 0 ? page.client.currentMembers + " members" : ""
                        color: T.text2
                        font.pixelSize: T.fontSmall
                    }
                }
            }

            // ---- topic
            Rectangle {
                visible: page.client && page.client.currentTopic !== ""
                x: T.pad
                width: parent.width - 2 * T.pad
                height: visible ? topicCol.height + 24 : 0
                radius: 10
                smooth: true
                color: T.raised
                Column {
                    id: topicCol
                    x: 14; y: 12
                    width: parent.width - 28
                    spacing: 4
                    Text { textFormat: Text.PlainText; text: page.isDm ? "About" : "Topic"; color: T.text2
                           font.pixelSize: T.fontTiny - 1; font.bold: true }
                    Text { width: parent.width; textFormat: Text.PlainText; text: page.client ? page.client.currentTopic : ""
                           wrapMode: Text.Wrap; color: T.text; font.pixelSize: T.fontSmall }
                }
            }

            Item { width: 1; height: 8 }
            SectionLabel { text: "Pinned messages" + (list.count > 0 ? " · " + list.count : "") }
            Text {
                visible: page.client && !page.client.pinsLoading && list.count === 0
                x: T.pad + 2
                width: parent.width - 2 * T.pad
                height: visible ? 40 : 0
                textFormat: Text.PlainText
                text: page.client && page.client.pinsFailed ? "Couldn't load pinned messages." : "Nothing is pinned here yet."
                wrapMode: Text.Wrap
                color: T.text3
                font.pixelSize: T.fontSmall
            }
            BusyIndicator {
                visible: page.client && page.client.pinsLoading && list.count === 0
                running: visible
                anchors.horizontalCenter: parent.horizontalCenter
                width: 28; height: visible ? 28 : 0
            }
        }
        delegate: MessageDelegate {
            client: page.client
            inThread: true
            onLongPressed: if (body !== "") page.app.copy(body)
            onImageClicked: page.app.openImage(full, author, thumbW, thumbH)
        }
        footer: Item { width: list.width; height: 16 }
    }
    ScrollDecorator { flickableItem: list }
}
