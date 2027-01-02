// A forum channel's posts (threads with a title, tags, reply count, last activity).
// Tapping a post opens it like a channel. Sort: latest activity / newest. Tag filter
// from the forum's available_tags. D4 of the quality plan.
import QtQuick 1.1
import com.nokia.symbian 1.1
import "js/theme.js" as T

Page {
    id: page
    property variant client
    property variant app
    property string forumId: ""
    property string forumName: ""
    objectName: "forum"
    orientationLock: PageOrientation.LockPortrait

    tools: ToolBarLayout {
        ToolButton { iconSource: "toolbar-back"; onClicked: pageStack.pop() }
        ToolButton {
            iconSource: "toolbar-add"   // a new post, with the tag being filtered on
            onClicked: page.app.openNewThread(page.forumId, "", page.tagFilter, "")
        }
        ToolButton {
            iconSource: "toolbar-refresh"
            enabled: page.client && !page.client.forumLoading
            onClicked: page.client.loadForum(page.forumId, 0, page.tagFilter)
        }
    }

    property string tagFilter: ""
    property int sortMode: 0   // 0 = latest activity, 1 = newest

    Rectangle { anchors.fill: parent; color: T.bgChat }

    PageHeader {
        id: header
        title: "#" + page.forumName
        client: page.client
    }

    // tag chips + sort toggle
    Row {
        id: toolbar
        anchors.top: header.bottom
        width: parent.width
        spacing: platformStyle.paddingSmall
        visible: page.client && page.client.forumTags.length > 0
        height: visible ? chipRow.height + 2 * platformStyle.paddingSmall : 0
        Item {
            id: chipRow
            width: parent.width
            height: 44
            Flickable {
                anchors.fill: parent
                contentWidth: chips.width; contentHeight: height
                clip: true
                interactive: chips.width > width
                Row {
                    id: chips
                    spacing: platformStyle.paddingSmall
                    height: parent.height
                    Repeater {
                        model: page.client ? page.client.forumTags : []
                        delegate: Rectangle {
                            width: chipText.width + 24
                            height: parent.height
                            radius: height / 2
                            color: page.tagFilter === modelData.id ? T.accent : T.bgRaised
                            border.color: T.accent; border.width: page.tagFilter === modelData.id ? 0 : 1
                            Text {
                                id: chipText
                                anchors.centerIn: parent
                                textFormat: Text.PlainText
                                text: modelData.name
                                color: page.tagFilter === modelData.id ? "#ffffff" : T.accent
                                font.pixelSize: T.fontSmall
                            }
                            MouseArea {
                                anchors.fill: parent
                                onClicked: {
                                page.tagFilter = (page.tagFilter === modelData.id) ? "" : modelData.id;
                                if (page.client) page.client.loadForum(page.forumId, 0, page.tagFilter,
                                                                      page.sortMode);
                            }
                            }
                        }
                    }
                    Rectangle {
                        width: sortText.width + 24
                        height: parent.height
                        radius: height / 2
                        color: T.bgRaised
                        border.color: T.accent; border.width: 1
                        Text {
                            id: sortText
                            anchors.centerIn: parent
                            text: page.sortMode === 0 ? "Latest activity" : "Newest"
                            color: T.accent
                            font.pixelSize: T.fontSmall
                        }
                        MouseArea {
                            anchors.fill: parent
                            onClicked: {
                                page.sortMode = page.sortMode === 0 ? 1 : 0;
                                if (page.client) page.client.loadForum(page.forumId, 0, page.tagFilter,
                                                                      page.sortMode);
                            }
                        }
                    }
                }
            }
        }
    }

    ListView {
        id: list
        anchors.top: toolbar.visible ? toolbar.bottom : header.bottom
        anchors.bottom: parent.bottom
        width: parent.width
        clip: true
        model: page.client ? page.client.forumModel : null
        cacheBuffer: 400
        delegate: ListItem {
            id: item
            onClicked: page.app.openChat(cid)
            Column {
                anchors.left: item.paddingItem.left
                anchors.right: badge.left; anchors.rightMargin: platformStyle.paddingMedium
                anchors.verticalCenter: parent.verticalCenter
                ListItemText {
                    role: "Title"
                    width: parent.width
                    textFormat: Text.PlainText  // remote strings: never auto-detect rich text
                    text: name
                    elide: Text.ElideRight
                    color: hasUnread ? platformStyle.colorNormalLight : platformStyle.colorNormalMid
                }
                ListItemText {
                    role: "SubTitle"
                    width: parent.width
                    textFormat: Text.PlainText
                    text: (replies || 0) + (replies === 1 ? " reply" : " replies") + (tags !== "" ? ", " + tags : "")
                          + (locked ? ", locked" : "") + (archived ? ", archived" : "")
                    color: platformStyle.colorNormalMid
                    font.pixelSize: T.fontTiny
                }
            }
            Badge {
                lite: page.client ? page.client.liteMode : false
                id: badge
                anchors.right: item.paddingItem.right
                anchors.verticalCenter: parent.verticalCenter
                mentions: model.mentions
                unread: model.hasUnread && model.mentions === 0
            }
        }
    }

    ScrollDecorator { flickableItem: list }

    BusyIndicator {
        anchors.centerIn: parent
        visible: page.client && page.client.forumLoading && list.count === 0
        running: visible
    }

    Text {
        textFormat: Text.PlainText
        visible: page.client && !page.client.forumLoading && list.count === 0
        anchors.centerIn: parent
        width: parent.width - 48
        horizontalAlignment: Text.AlignHCenter
        wrapMode: Text.Wrap
        text: "No posts here yet."
        color: platformStyle.colorNormalMid
        font.pixelSize: T.fontNormal
    }

    Component.onCompleted: {
        if (page.client) page.client.loadForum(page.forumId, 0, "");
    }
}
