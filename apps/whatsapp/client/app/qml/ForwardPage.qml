import QtQuick 1.1
import com.nokia.symbian 1.1
import "js/Util.js" as Util

// Forward one message: pick a chat. Only chats that already exist here, like every other send.
Page {
    id: page
    objectName: "forwardPage"
    orientationLock: PageOrientation.LockPortrait

    property string msgId: ""
    property string preview: ""
    property Item sourceChat: null
    property bool busy: false
    property string retryDestination: ""
    property string retryClientId: ""

    tools: ToolBarLayout {
        ToolButton {
            iconSource: "toolbar-back"
            onClicked: pageStack.pop()
        }
    }

    function forwardTo(chatId, name) {
        if (busy || !app.beginAction("Not forwarded", sourceChat ? sourceChat.retryIn * 1000 : 0))
            return;
        if (retryDestination !== chatId || retryClientId === "") {
            retryDestination = chatId;
            retryClientId = Util.clientId();
        }
        busy = true;
        app.request("POST", "/messages/" + encodeURIComponent(msgId) + "/forward",
                    { to: chatId, client_id: retryClientId }, function (status, data) {
            page.busy = false;
            if ((status === 202 || status === 200) && data) {
                page.retryClientId = "";
                app.statusMessage("Forwarded to " + name);
                if (pageStack.currentPage === page)
                    pageStack.pop();
            } else {
                if (status >= 400 && status < 500 && status !== 429)
                    page.retryClientId = "";
                app.statusMessage(app.actionError("Not forwarded", status, data));
            }
        });
    }

    Rectangle {
        id: header
        anchors { left: parent.left; right: parent.right; top: parent.top }
        height: 70
        color: Qt.rgba(1, 1, 1, 0.06)
        Column {
            anchors {
                left: parent.left; leftMargin: platformStyle.paddingLarge
                right: parent.right; rightMargin: platformStyle.paddingLarge
                verticalCenter: parent.verticalCenter
            }
            spacing: 2
            Text {
                text: "Forward to..."
                color: platformStyle.colorNormalLight
                font.family: platformStyle.fontFamilyRegular
                font.pixelSize: platformStyle.fontSizeLarge + 4
                font.bold: true
            }
            Text {
                width: parent.width
                text: page.preview
                elide: Text.ElideRight
                textFormat: Text.PlainText
                color: platformStyle.colorNormalMid
                font.family: platformStyle.fontFamilyRegular
                font.pixelSize: platformStyle.fontSizeSmall
            }
        }
        Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Qt.rgba(1, 1, 1, 0.12) }
    }

    ListView {
        id: list
        anchors { left: parent.left; right: parent.right; top: header.bottom; bottom: parent.bottom }
        clip: true
        model: app.chats
        enabled: !page.busy
        opacity: page.busy ? 0.5 : 1
        delegate: ChatDelegate {
            onClicked: page.forwardTo(model.chatId, model.name)
        }
    }

    ScrollDecorator { flickableItem: list }

    BusyIndicator {
        anchors.centerIn: list
        running: page.busy
        visible: running
    }
}
