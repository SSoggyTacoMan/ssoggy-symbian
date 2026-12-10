import QtQuick 1.1
import com.nokia.symbian 1.1
import "js/Store.js" as Store

Page {
    id: page
    orientationLock: PageOrientation.LockPortrait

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
            text: "Settings"
            color: platformStyle.colorNormalLight
            font.family: platformStyle.fontFamilyRegular
            font.pixelSize: platformStyle.fontSizeLarge + 4
            font.bold: true
        }
        Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Qt.rgba(1, 1, 1, 0.12) }
    }

    Flickable {
        id: flick
        anchors { left: parent.left; right: parent.right; top: header.bottom; bottom: parent.bottom }
        contentHeight: column.height + platformStyle.paddingLarge
        clip: true

        Column {
            id: column
            width: parent.width

            ListHeading { ListItemText { anchors.fill: parent.paddingItem; role: "Heading"; text: "Server" } }

            ListItem {
                subItemIndicator: true
                ListItemText { anchors.left: parent.paddingItem.left; anchors.top: parent.paddingItem.top; role: "Title"; text: "Server and key" }
                ListItemText { anchors.left: parent.paddingItem.left; anchors.bottom: parent.paddingItem.bottom; role: "SubTitle"; text: config.address + "  " + config.keyHint }
                onClicked: pageStack.push(Qt.resolvedUrl("WelcomePage.qml"), { fromSettings: true })
            }

            ListHeading { ListItemText { anchors.fill: parent.paddingItem; role: "Heading"; text: "Notifications" } }

            Item {
                width: parent.width
                height: 64
                Label {
                    anchors { left: parent.left; leftMargin: platformStyle.paddingLarge; right: notifySwitch.left; verticalCenter: parent.verticalCenter }
                    wrapMode: Text.WordWrap
                    text: "Check for messages in the background"
                }
                Switch {
                    id: notifySwitch
                    anchors { right: parent.right; rightMargin: platformStyle.paddingLarge; verticalCenter: parent.verticalCenter }
                    Component.onCompleted: checked = config.notifications
                    onCheckedChanged: if (config.notifications !== checked) config.notifications = checked
                }
            }
            Item {
                width: parent.width
                height: 64
                Label {
                    anchors { left: parent.left; leftMargin: platformStyle.paddingLarge; right: toneSwitch.left; verticalCenter: parent.verticalCenter }
                    wrapMode: Text.WordWrap
                    text: "Message tone (follows your profile)"
                }
                Switch {
                    id: toneSwitch
                    anchors { right: parent.right; rightMargin: platformStyle.paddingLarge; verticalCenter: parent.verticalCenter }
                    Component.onCompleted: checked = config.tone
                    onCheckedChanged: if (config.tone !== checked) config.tone = checked
                }
            }
            Item {
                width: parent.width
                height: 64
                Label {
                    anchors { left: parent.left; leftMargin: platformStyle.paddingLarge; verticalCenter: parent.verticalCenter }
                    text: "Vibrate on new messages"
                }
                Switch {
                    anchors { right: parent.right; rightMargin: platformStyle.paddingLarge; verticalCenter: parent.verticalCenter }
                    Component.onCompleted: checked = config.vibrate
                    onCheckedChanged: if (config.vibrate !== checked) config.vibrate = checked
                }
            }

            ListHeading { ListItemText { anchors.fill: parent.paddingItem; role: "Heading"; text: "Chats" } }

            Item {
                width: parent.width
                height: 64
                Label {
                    anchors { left: parent.left; leftMargin: platformStyle.paddingLarge; right: typingSwitch.left; verticalCenter: parent.verticalCenter }
                    wrapMode: Text.WordWrap
                    text: "Show others when I'm typing"
                }
                Switch {
                    id: typingSwitch
                    anchors { right: parent.right; rightMargin: platformStyle.paddingLarge; verticalCenter: parent.verticalCenter }
                    Component.onCompleted: checked = app.sendTypingPref
                    onCheckedChanged: if (app.sendTypingPref !== checked) app.setPref("typing", checked)
                }
            }
            Item {
                width: parent.width
                height: 64
                Label {
                    anchors { left: parent.left; leftMargin: platformStyle.paddingLarge; right: enterSwitch.left; verticalCenter: parent.verticalCenter }
                    wrapMode: Text.WordWrap
                    text: "Enter key sends the message"
                }
                Switch {
                    id: enterSwitch
                    anchors { right: parent.right; rightMargin: platformStyle.paddingLarge; verticalCenter: parent.verticalCenter }
                    Component.onCompleted: checked = app.enterSendsPref
                    onCheckedChanged: if (app.enterSendsPref !== checked) app.setPref("enterSends", checked)
                }
            }

            ListHeading { ListItemText { anchors.fill: parent.paddingItem; role: "Heading"; text: "Account" } }

            ListItem {
                ListItemText { anchors.left: parent.paddingItem.left; anchors.verticalCenter: parent.verticalCenter; role: "Title"; text: "Link account" }
                onClicked: app.showLink()
            }
            ListItem {
                ListItemText { anchors.left: parent.paddingItem.left; anchors.verticalCenter: parent.verticalCenter; role: "Title"; text: "Unlink and forget this account" }
                onClicked: unlinkDialog.open()
            }
            ListItem {
                ListItemText { anchors.left: parent.paddingItem.left; anchors.verticalCenter: parent.verticalCenter; role: "Title"; text: "Clear saved voice notes" }
                onClicked: { audioCache.clear(); app.statusMessage("Voice notes cleared"); }
            }

            ListHeading { ListItemText { anchors.fill: parent.paddingItem; role: "Heading"; text: "About" } }

            Label {
                x: platformStyle.paddingLarge
                width: parent.width - 2 * platformStyle.paddingLarge
                wrapMode: Text.WordWrap
                color: platformStyle.colorNormalMid
                font.pixelSize: platformStyle.fontSizeSmall
                text: "Symchat " + config.version
                      + (config.certHint !== "" ? "\nServer certificate " + config.certHint : "")
                      + "\n\nAn unofficial client. Not affiliated with, endorsed by or connected to WhatsApp or Meta. "
                      + "Your messages go through the Symchat server of the person who gave you your key, on their home network.\n\n"
                      + "Linking an unofficial client can get a number restricted or banned. Sending is limited on purpose."
            }
        }
    }

    ScrollDecorator { flickableItem: flick }

    QueryDialog {
        id: unlinkDialog
        titleText: "Unlink account?"
        message: "WhatsApp on the server is logged out and this phone forgets your chats. You can link again afterwards."
        acceptButtonText: "Unlink"
        rejectButtonText: "Cancel"
        onAccepted: {
            app.request("POST", "/link/reset", {}, function (status, data) {
                app.chats.clear();
                app.archived.clear();
                Store.setJson("chats:" + config.relayUrl, []);
                app.forgetLinked(data ? data.seq : -1);  // a new link may be another number; drops older replies and events
                app.accountState = "unlinked";
                app.showLink();
            });
        }
    }
}
