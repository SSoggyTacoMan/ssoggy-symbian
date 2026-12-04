import QtQuick 1.1
import com.nokia.symbian 1.1

Page {
    id: page
    objectName: "chatListPage"
    orientationLock: PageOrientation.LockPortrait
    property int menuIndex: -1
    property bool refreshing: false

    tools: ToolBarLayout {
        ToolButton {
            iconSource: "toolbar-back"
            onClicked: platform.minimize()  // keeps running so new messages still notify; Exit is in the menu
        }
        ToolButton {
            iconSource: "toolbar-refresh"
            onClicked: page.refresh()
        }
        ToolButton {
            iconSource: "toolbar-menu"
            onClicked: mainMenu.open()
        }
    }

    function refresh() {
        refreshing = true;
        app.refreshMe(null);
        app.loadChats(function () { page.refreshing = false; });
        app.startPolling();
    }

    function openChat(i) {
        var c = app.chats.get(i);
        pageStack.push(Qt.resolvedUrl("ChatPage.qml"), {
            chatId: c.chatId, chatName: c.name, initials: c.initials, isGroup: c.group,
            unreadAtOpen: c.unread, muted: c.muted
        });
    }

    Rectangle {
        id: header
        anchors { left: parent.left; right: parent.right; top: parent.top }
        height: 52
        color: Qt.rgba(1, 1, 1, 0.06)

        Text {
            anchors { left: parent.left; leftMargin: platformStyle.paddingLarge; verticalCenter: parent.verticalCenter }
            text: "Chats"
            color: platformStyle.colorNormalLight
            font.family: platformStyle.fontFamilyRegular
            font.pixelSize: platformStyle.fontSizeLarge + 4
            font.bold: true
        }
        BusyIndicator {
            anchors { right: parent.right; rightMargin: platformStyle.paddingLarge; verticalCenter: parent.verticalCenter }
            width: 28
            height: 28
            running: page.refreshing
            visible: running
        }
        Rectangle {
            anchors.bottom: parent.bottom
            width: parent.width
            height: 1
            color: Qt.rgba(1, 1, 1, 0.12)
        }
    }

    Column {
        id: banners
        anchors { left: parent.left; right: parent.right; top: header.bottom }

        Banner {
            visible: app.keyRejected
            kind: "error"
            text: "The server no longer accepts your key. Tap to open settings."
            onClicked: pageStack.push(Qt.resolvedUrl("SettingsPage.qml"))
        }
        Banner {
            visible: !app.keyRejected && !app.online
            kind: "warn"
            text: "Reconnecting..."
            onClicked: page.refresh()
        }
        Banner {
            visible: app.online && app.gatewayDown
            kind: "warn"
            text: "The WhatsApp gateway on the server isn't answering."
        }
        Banner {
            visible: app.online && !app.gatewayDown && (app.accountState === "unlinked" || app.accountState === "linking")
            kind: "error"
            text: "Your WhatsApp account isn't linked. Tap to link it."
            onClicked: app.showLink()
        }
        Banner {
            visible: app.online && !app.gatewayDown && app.accountState === "connecting"
            kind: "info"
            text: "Connecting to WhatsApp..."
        }
    }

    ListView {
        id: list
        anchors { left: parent.left; right: parent.right; top: banners.bottom; bottom: parent.bottom }
        clip: true
        model: app.chats
        cacheBuffer: 400
        delegate: ChatDelegate {
            onClicked: page.openChat(index)
            onPressAndHold: {
                page.menuIndex = index;
                chatMenu.open();
            }
        }
    }

    ScrollDecorator { flickableItem: list }

    Label {
        anchors.centerIn: list
        width: list.width - 2 * platformStyle.paddingLarge
        visible: app.chats.count === 0
        horizontalAlignment: Text.AlignHCenter
        wrapMode: Text.WordWrap
        color: platformStyle.colorNormalMid
        text: app.accountState === "ready" ? "No chats yet. New messages will show up here." : "Waiting for your account..."
    }

    ContextMenu {
        id: chatMenu
        MenuLayout {
            MenuItem {
                text: "Mark as read"
                onClicked: app.markRead(app.chats.get(page.menuIndex).chatId)
            }
            MenuItem {
                text: page.menuIndex >= 0 && page.menuIndex < app.chats.count && app.chats.get(page.menuIndex).muted ? "Unmute notifications" : "Mute notifications"
                onClicked: {
                    var c = app.chats.get(page.menuIndex);
                    var muted = !c.muted;
                    app.setChatField(c.chatId, "muted", muted);
                    app.request("POST", "/chats/" + encodeURIComponent(c.chatId) + "/mute", { muted: muted }, null);
                }
            }
            MenuItem {
                text: "Hide chat"
                onClicked: hideDialog.open()
            }
        }
    }

    QueryDialog {
        id: hideDialog
        titleText: "Hide chat?"
        message: "It comes back when a new message arrives. Nothing is deleted in WhatsApp."
        acceptButtonText: "Hide"
        rejectButtonText: "Cancel"
        onAccepted: {
            var c = app.chats.get(page.menuIndex);
            app.request("DELETE", "/chats/" + encodeURIComponent(c.chatId), null, null);
            app.chats.remove(page.menuIndex);
            app.saveChats();
        }
    }

    Menu {
        id: mainMenu
        MenuLayout {
            MenuItem { text: "Settings"; onClicked: pageStack.push(Qt.resolvedUrl("SettingsPage.qml")) }
            MenuItem { text: "Link account"; onClicked: app.showLink() }
            MenuItem { text: "Exit"; onClicked: Qt.quit() }
        }
    }

    onStatusChanged: {
        if (status === PageStatus.Activating)
            app.openChat = "";
    }
}
