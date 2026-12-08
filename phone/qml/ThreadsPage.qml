// Threads: every thread you follow, newest activity first. Each card shows where it is,
// the root message and the latest reply; unread ones are marked.
import QtQuick 1.1
import com.nokia.symbian 1.1
import "js/theme.js" as T
import "js/util.js" as U

Page {
    id: page
    property variant client
    property variant app
    objectName: "threads"
    orientationLock: PageOrientation.LockPortrait

    tools: ToolBarLayout {
        ToolButton { platformInverted: T.isLight; iconSource: "toolbar-back"; onClicked: pageStack.pop() }
        ToolButton { platformInverted: T.isLight; iconSource: "toolbar-refresh"; onClicked: page.client.loadThreads() }
    }

    Rectangle { anchors.fill: parent; color: T.bg }

    Rectangle {
        id: header
        width: parent.width
        height: 56
        color: T.aubergine
        z: 2
        Text {
            x: T.pad + 2; anchors.verticalCenter: parent.verticalCenter
            textFormat: Text.PlainText
            text: "Threads"
            color: "white"
            font.pixelSize: T.fontLarge
            font.bold: true
        }
    }

    ListView {
        id: list
        anchors.top: header.bottom
        anchors.bottom: parent.bottom
        width: parent.width
        clip: true
        cacheBuffer: 600
        model: page.client ? page.client.threadsModel : null
        header: Item { width: list.width; height: 6 }
        delegate: Item {
            width: list.width
            height: card.height + 10
            Rectangle {
                id: card
                x: 8; y: 4
                width: parent.width - 16
                height: cardCol.height + 24
                radius: 10
                smooth: true
                color: mouse.pressed ? T.pressed : T.raised
                border.width: 1
                border.color: model.unread ? T.unreadLine : T.line
                Column {
                    id: cardCol
                    x: 12; y: 12
                    width: parent.width - 24
                    spacing: 8
                    Item {
                        width: parent.width
                        height: whereText.height
                        Rectangle {
                            visible: model.unread
                            anchors.verticalCenter: parent.verticalCenter
                            width: 8; height: 8; radius: 4
                            smooth: true
                            color: T.blue
                        }
                        Text {
                            id: whereText
                            x: model.unread ? 14 : 0
                            width: parent.width - x
                            textFormat: Text.PlainText
                            text: model.where
                            elide: Text.ElideRight
                            color: T.textBright
                            font.pixelSize: T.fontSmall
                            font.bold: true
                        }
                    }
                    Row {
                        spacing: 10
                        width: parent.width
                        Avatar { size: 28; corners: "raised"; name: model.rootAuthor
                                 source: model.rootAvatar !== "" && page.client ? page.client.avatarUrl(model.rootAvatar, 28) : "" }
                        Column {
                            width: parent.width - 38
                            Text { textFormat: Text.PlainText; text: model.rootAuthor; color: T.textBright
                                   font.pixelSize: T.fontTiny; font.bold: true }
                            Text { width: parent.width; textFormat: Text.StyledText; text: model.rootHtml
                                   wrapMode: Text.Wrap; maximumLineCount: 3; elide: Text.ElideRight
                                   color: T.text; font.pixelSize: T.fontTiny + 1 }
                        }
                    }
                    Text {
                        textFormat: Text.PlainText
                        text: model.replies + (model.replies === 1 ? " reply" : " replies")
                        color: T.link
                        font.pixelSize: T.fontTiny - 1
                        font.bold: true
                    }
                    Row {
                        visible: model.lastAuthor !== ""
                        spacing: 10
                        width: parent.width
                        Avatar { size: 28; corners: "raised"; name: model.lastAuthor
                                 source: model.lastAvatar !== "" && page.client ? page.client.avatarUrl(model.lastAvatar, 28) : "" }
                        Column {
                            width: parent.width - 38
                            Row {
                                spacing: 8
                                Text { textFormat: Text.PlainText; text: model.lastAuthor; color: T.textBright
                                       font.pixelSize: T.fontTiny; font.bold: true }
                                Text { textFormat: Text.PlainText; text: U.ago(model.lastTs); color: T.text3
                                       font.pixelSize: T.fontTiny - 2 }
                            }
                            Text { width: parent.width; textFormat: Text.StyledText; text: model.lastHtml
                                   wrapMode: Text.Wrap; maximumLineCount: 2; elide: Text.ElideRight
                                   color: T.text; font.pixelSize: T.fontTiny + 1 }
                        }
                    }
                }
                MouseArea { id: mouse; anchors.fill: parent; onClicked: page.app.openThread(model.cid, model.ts) }
            }
        }
        footer: Item { width: list.width; height: 12 }
    }
    ScrollDecorator { platformInverted: T.isLight; flickableItem: list }

    Skeleton {
        x: T.pad; y: header.height + 20
        width: parent.width - 2 * T.pad
        rows: 4
        visible: page.client && page.client.threadsLoading && list.count === 0
    }
    EmptyState {
        anchors.centerIn: list
        visible: page.client && !page.client.threadsLoading && list.count === 0
        icon: page.client && page.client.threadsFailed ? "images/offline.png" : "images/thread.png"
        title: page.client && page.client.threadsFailed ? "Couldn't load threads" : "No threads yet"
        text: page.client && page.client.threadsFailed ? "Check the connection and try again."
              : "Threads you start, reply to or follow show up here."
        action: page.client && page.client.threadsFailed ? "Try again" : ""
        onActionClicked: page.client.loadThreads()
    }
}
