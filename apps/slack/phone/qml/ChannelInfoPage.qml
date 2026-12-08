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

    property bool scrolled: false
    property bool isDm: client && (client.currentKind === "dm" || client.currentKind === "group")
    property bool muted: client && client.sidebarRev >= 0 && client.isMuted(client.currentChannel)

    // A group DM has no one name to search in, so no Search there.
    function actions(isMuted, kind) {
        var a = [{ key: "mute", label: isMuted ? "Unmute" : "Mute", icon: isMuted ? T.icon("bell-off") : T.icon("bell") }];
        if (kind !== "group") a.push({ key: "search", label: "Search", icon: T.icon("search-on") });
        a.push({ key: "link", label: "Copy link", icon: T.icon("link-on") });
        return a;
    }
    function act(key) {
        var cid = client.currentChannel;
        app.tap();
        if (key === "mute") {
            client.setConversationMuted(cid, !muted);
        } else if (key === "search") {
            // Slack's own modifier; for a DM it names the person (VERIFY-LIVE).
            app.openSearch("in:" + (isDm ? "@" : "#") + client.currentChannelName + " ");
        } else if (key === "link") {
            app.copy(client.conversationLink(cid));
        }
    }

    tools: ToolBarLayout {
        ToolButton { platformInverted: T.isLight; iconSource: "toolbar-back"; onClicked: pageStack.pop() }
    }

    Rectangle { anchors.fill: parent; color: T.bg }

    ListView {
        id: list
        anchors.fill: parent
        clip: true
        model: page.client ? page.client.pinModel : null
        onMovementStarted: page.scrolled = true
        header: Column {
            width: list.width
            // The header grows as the topic, actions and pins arrive; keep its top in view
            // until the reader scrolls, or the view is left part-way down.
            onHeightChanged: if (!page.scrolled) list.positionViewAtBeginning()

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
                                source: page.client && page.client.currentKind === "private" ? T.icon("lock-on") : T.icon("hash-on"); smooth: true }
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

            // ---- actions, round buttons as in Slack's details
            Row {
                anchors.horizontalCenter: parent.horizontalCenter
                spacing: 12
                height: 92
                Repeater {
                    model: page.actions(page.muted, page.client ? page.client.currentKind : "")
                    delegate: Item {
                        width: 84; height: 84
                        Rectangle {
                            id: disc
                            anchors.horizontalCenter: parent.horizontalCenter
                            width: 52; height: 52; radius: 26
                            smooth: true
                            color: actMouse.pressed ? T.pressed : T.elevated
                            Image { anchors.centerIn: parent; width: 22; height: 22; sourceSize.width: 22; sourceSize.height: 22
                                    source: modelData.icon; smooth: true }
                        }
                        Text {
                            anchors.top: disc.bottom; anchors.topMargin: 6
                            width: parent.width
                            horizontalAlignment: Text.AlignHCenter
                            textFormat: Text.PlainText
                            text: modelData.label
                            elide: Text.ElideRight
                            color: T.text
                            font.pixelSize: T.fontTiny
                        }
                        MouseArea { id: actMouse; anchors.fill: parent; onClicked: page.act(modelData.key) }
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
                platformInverted: T.isLight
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
    ScrollDecorator { platformInverted: T.isLight; flickableItem: list }
}
