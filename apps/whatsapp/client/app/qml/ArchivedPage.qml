import QtQuick 1.1
import com.nokia.symbian 1.1

// Chats archived in WhatsApp. Read from the list as it is there; archiving itself stays on the main phone.
Page {
    id: page
    objectName: "archivedPage"
    orientationLock: PageOrientation.LockPortrait

    property Item listPage: null           // the chat list, which knows how to open a chat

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
        model: app.archived
        cacheBuffer: 400
        delegate: ChatDelegate {
            onClicked: page.listPage.openChat(model.chatId, model)
        }
    }

    ScrollDecorator { flickableItem: list }

    EmptyState {  // the last one was unarchived while this page was open
        anchors.centerIn: list
        width: list.width - 4 * platformStyle.paddingLarge
        visible: list.count === 0
        icon: "chat"
        title: "No archived chats"
        hint: "Chats you archive in WhatsApp show up here."
    }

    onStatusChanged: {
        if (status === PageStatus.Activating)
            app.openChat = "";
    }
}
