import QtQuick 1.1
import com.nokia.symbian 1.1

// Chats archived in WhatsApp, plus chats archived on this phone only (long-press to undo those).
Page {
    id: page
    objectName: "archivedPage"
    orientationLock: PageOrientation.LockPortrait

    property Item listPage: null           // the chat list, which knows how to open a chat
    property string menuChatId: ""         // long-pressed row, for the phone-only unarchive

    ListModel { id: combined }             // WhatsApp-archived plus archived-on-this-phone

    function refill() {
        combined.clear();
        var i, c;
        for (i = 0; i < app.archived.count; i++) {
            c = app.archived.get(i);
            combined.append({ chatId: c.chatId, name: c.name, initials: c.initials, group: c.group,
                              snippet: c.snippet, snippetMe: c.snippetMe, snippetType: c.snippetType,
                              ts: c.ts, unread: c.unread, muted: c.muted, typing: c.typing,
                              typingUntil: c.typingUntil, localArch: false });
        }
        for (i = 0; i < app.localArchived.count; i++) {
            c = app.localArchived.get(i);
            combined.append({ chatId: c.chatId, name: c.name, initials: c.initials, group: c.group,
                              snippet: c.snippet, snippetMe: c.snippetMe, snippetType: c.snippetType,
                              ts: c.ts, unread: c.unread, muted: c.muted, typing: c.typing,
                              typingUntil: c.typingUntil, localArch: true });
        }
    }

    Connections {
        target: app
        onLocalArchiveChanged: page.refill()
        onChatsUpdated: page.refill()
    }

    ContextMenu {
        id: localMenu
        MenuLayout {
            MenuItem {
                text: "Unarchive on this phone"
                onClicked: app.setLocalArchived(page.menuChatId, false)
            }
        }
    }

    tools: ToolBarLayout {
        ToolButton {
            iconSource: "toolbar-back"
            onClicked: pageStack.pop()
        }
    }

    Rectangle {
        id: header
        anchors { left: parent.left; right: parent.right; top: parent.top }
        height: 52
        color: Qt.rgba(1, 1, 1, 0.06)

        Text {
            anchors { left: parent.left; leftMargin: platformStyle.paddingLarge; verticalCenter: parent.verticalCenter }
            text: "Archived"
            color: platformStyle.colorNormalLight
            font.family: platformStyle.fontFamilyRegular
            font.pixelSize: platformStyle.fontSizeLarge + 4
            font.bold: true
        }
        Rectangle {
            anchors.bottom: parent.bottom
            width: parent.width
            height: 1
            color: Qt.rgba(1, 1, 1, 0.12)
        }
    }

    ListView {
        id: list
        anchors { left: parent.left; right: parent.right; top: header.bottom; bottom: parent.bottom }
        clip: true
        model: combined
        cacheBuffer: 400
        delegate: ChatDelegate {
            onClicked: page.listPage.openChat(model.chatId, model)
            onPressAndHold: {
                if (model.localArch) {
                    page.menuChatId = model.chatId;
                    localMenu.open();
                }
            }
        }
    }

    ScrollDecorator { flickableItem: list }

    EmptyState {  // the last one was unarchived while this page was open
        anchors.centerIn: list
        width: list.width - 4 * platformStyle.paddingLarge
        visible: list.count === 0
        icon: "chat"
        title: "No archived chats"
        hint: "Chats you archive in WhatsApp — or on this phone — show up here."
    }

    Component.onCompleted: refill()

    onStatusChanged: {
        if (status === PageStatus.Activating) {
            app.openChat = "";
            refill();
        }
    }
}
