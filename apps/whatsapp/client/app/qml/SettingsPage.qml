import QtQuick 1.1
import com.nokia.symbian 1.1
import "js/Util.js" as Util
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

            ListItem {
                // Forget the pinned certificate: the next connection asks again (the trust dialog).
                subItemIndicator: config.certHint !== ""
                ListItemText { anchors.left: parent.paddingItem.left; anchors.top: parent.paddingItem.top; role: "Title"; text: "Certificate" }
                ListItemText {
                    anchors.left: parent.paddingItem.left; anchors.bottom: parent.paddingItem.bottom; role: "SubTitle"
                    text: config.certHint !== "" ? "SHA-256 " + config.certHint + "..."
                          : config.relayUrl.indexOf("https://") === 0 ? "Not pinned"
                          : config.signsRequests ? "Plain connection, requests signed" : "Plain connection"
                }
                onClicked: if (config.certHint !== "") forgetDialog.open()
            }

            ListItem {
                subItemIndicator: true
                ListItemText { anchors.left: parent.paddingItem.left; anchors.top: parent.paddingItem.top; role: "Title"; text: "Device check" }
                ListItemText { anchors.left: parent.paddingItem.left; anchors.bottom: parent.paddingItem.bottom; role: "SubTitle"; text: "What this phone and the server can do" }
                onClicked: pageStack.push(Qt.resolvedUrl("DeviceCheckPage.qml"))
            }

            ListHeading { ListItemText { anchors.fill: parent.paddingItem; role: "Heading"; text: "Appearance" } }

            Item {
                width: parent.width
                height: 64
                Label {
                    anchors { left: parent.left; leftMargin: platformStyle.paddingLarge; right: liteSwitch.left; verticalCenter: parent.verticalCenter }
                    wrapMode: Text.WordWrap
                    text: "Reduce animation (Lite mode): screens switch instantly"
                }
                Switch {
                    id: liteSwitch
                    anchors { right: parent.right; rightMargin: platformStyle.paddingLarge; verticalCenter: parent.verticalCenter }
                    Component.onCompleted: checked = Store.liteMode()
                    onCheckedChanged: if (Store.liteMode() !== checked) Store.setLiteMode(checked)
                }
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
            ListItem {
                objectName: "quietRow"
                subItemIndicator: true
                ListItemText { anchors.left: parent.paddingItem.left; anchors.top: parent.paddingItem.top; role: "Title"; text: "Quiet hours" }
                ListItemText { anchors.left: parent.paddingItem.left; anchors.bottom: parent.paddingItem.bottom; role: "SubTitle"; text: Util.quietLabel(app.quietFrom, app.quietTo) }
                onClicked: quietMenu.open()
            }
            ListItem {
                objectName: "remindRow"
                subItemIndicator: true
                ListItemText { anchors.left: parent.paddingItem.left; anchors.top: parent.paddingItem.top; role: "Title"; text: "Remind me of unread messages" }
                ListItemText { anchors.left: parent.paddingItem.left; anchors.bottom: parent.paddingItem.bottom; role: "SubTitle"; text: Util.remindLabel(app.remindEvery) }
                onClicked: remindMenu.open()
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
            Item {
                width: parent.width
                height: 64
                Label {
                    anchors { left: parent.left; leftMargin: platformStyle.paddingLarge; right: previewSwitch.left; verticalCenter: parent.verticalCenter }
                    wrapMode: Text.WordWrap
                    text: "Listen to voice notes before sending"
                }
                Switch {
                    id: previewSwitch
                    objectName: "voicePreviewSwitch"
                    anchors { right: parent.right; rightMargin: platformStyle.paddingLarge; verticalCenter: parent.verticalCenter }
                    Component.onCompleted: checked = app.voicePreviewPref
                    onCheckedChanged: if (app.voicePreviewPref !== checked) app.setPref("voicePreview", checked)
                }
            }
            Item {
                width: parent.width
                height: 64
                Label {
                    anchors { left: parent.left; leftMargin: platformStyle.paddingLarge; right: unreadFirstSwitch.left; verticalCenter: parent.verticalCenter }
                    wrapMode: Text.WordWrap
                    text: "Unread chats first"
                }
                Switch {
                    id: unreadFirstSwitch
                    objectName: "unreadFirstSwitch"
                    anchors { right: parent.right; rightMargin: platformStyle.paddingLarge; verticalCenter: parent.verticalCenter }
                    Component.onCompleted: checked = app.unreadFirstPref
                    onCheckedChanged: if (app.unreadFirstPref !== checked) app.setPref("chatsUnreadFirst", checked)
                }
            }

            ListItem {
                objectName: "textSizeRow"
                subItemIndicator: true
                ListItemText { anchors.left: parent.paddingItem.left; anchors.top: parent.paddingItem.top; role: "Title"; text: "Text size" }
                ListItemText { anchors.left: parent.paddingItem.left; anchors.bottom: parent.paddingItem.bottom; role: "SubTitle"; text: Util.textSizeLabel(app.textBoost) }
                onClicked: textSizeMenu.open()
            }

            ListHeading { ListItemText { anchors.fill: parent.paddingItem; role: "Heading"; text: "Storage" } }

            ListItem {
                objectName: "voiceStorageRow"
                ListItemText { anchors.left: parent.paddingItem.left; anchors.top: parent.paddingItem.top; role: "Title"; text: "Played voice notes" }
                ListItemText { anchors.left: parent.paddingItem.left; anchors.bottom: parent.paddingItem.bottom; role: "SubTitle"
                               text: (Util.sizeLabel(page.voiceBytes) || "Nothing kept") + (page.voiceBytes > 0 ? ", tap to clear" : "") }
                onClicked: if (page.voiceBytes > 0) { audioCache.clear(); page.measure(); app.statusMessage("Voice notes cleared"); }
            }
            ListItem {
                objectName: "pictureStorageRow"
                ListItemText { anchors.left: parent.paddingItem.left; anchors.top: parent.paddingItem.top; role: "Title"; text: "Pictures cache" }
                ListItemText { anchors.left: parent.paddingItem.left; anchors.bottom: parent.paddingItem.bottom; role: "SubTitle"
                               text: (Util.sizeLabel(page.pictureBytes) || "Empty") + (page.pictureBytes > 0 ? " of 12 MB, tap to clear" : "") }
                onClicked: if (page.pictureBytes > 0) { storage.clearPictures(); page.measure(); app.statusMessage("Pictures cache cleared"); }
            }
            Label {
                x: platformStyle.paddingLarge
                width: parent.width - 2 * platformStyle.paddingLarge
                wrapMode: Text.WordWrap
                color: platformStyle.colorNormalMid
                font.pixelSize: platformStyle.fontSizeSmall
                text: "Saved photos go to " + downloads.folder("image").replace(/\//g, "\\")
                      + ", videos to " + downloads.folder("video").replace(/\//g, "\\")
                      + ", files to " + downloads.folder("file").replace(/\//g, "\\")
                      + ". Clearing here never touches them."
                      + (page.freeMb >= 0 ? " Free on the memory card: " + Util.sizeLabel(page.freeMb * 1024 * 1024) + "." : "")
            }
            Item { width: 1; height: platformStyle.paddingMedium }

            ListHeading { ListItemText { anchors.fill: parent.paddingItem; role: "Heading"; text: "Account" } }

            Item { width: 1; height: platformStyle.paddingLarge; visible: signOutButton.visible }
            Button {
                id: signOutButton
                visible: !app.gated  // nothing to sign out of on the link screen
                x: platformStyle.paddingLarge
                width: parent.width - 2 * platformStyle.paddingLarge
                text: "Sign out"
                onClicked: signOutDialog.open()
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

    property double voiceBytes: 0
    property double pictureBytes: 0
    property double freeMb: -1
    function measure() {
        voiceBytes = storage.voiceBytes();
        pictureBytes = storage.pictureBytes();
        freeMb = platform.freeSpaceMb("E");
    }
    Component.onCompleted: measure()

    ContextMenu {
        id: textSizeMenu
        MenuLayout {
            MenuItem { text: "Normal"; onClicked: app.setNumPref("textSize", 0) }
            MenuItem { text: "Large"; onClicked: app.setNumPref("textSize", 2) }
            MenuItem { text: "Larger"; onClicked: app.setNumPref("textSize", 4) }
        }
    }

    // Presets, not an hour picker: three taps on a 3.5" screen beat two spinners (W7).
    ContextMenu {
        id: quietMenu
        MenuLayout {
            MenuItem { text: "Off"; onClicked: page.setQuiet(-1, -1) }
            MenuItem { text: "22:00 to 07:00"; onClicked: page.setQuiet(22, 7) }
            MenuItem { text: "23:00 to 08:00"; onClicked: page.setQuiet(23, 8) }
            MenuItem { text: "00:00 to 07:00"; onClicked: page.setQuiet(0, 7) }
        }
    }
    function setQuiet(fromHour, toHour) {
        app.setNumPref("quietFrom", fromHour);
        app.setNumPref("quietTo", toHour);
    }

    ContextMenu {
        id: remindMenu
        MenuLayout {
            MenuItem { text: "Off"; onClicked: app.setNumPref("remindEvery", 0) }
            MenuItem { text: "Every 2 minutes"; onClicked: app.setNumPref("remindEvery", 2) }
            MenuItem { text: "Every 5 minutes"; onClicked: app.setNumPref("remindEvery", 5) }
            MenuItem { text: "Every 15 minutes"; onClicked: app.setNumPref("remindEvery", 15) }
        }
    }

    QueryDialog {
        id: forgetDialog
        titleText: "Forget certificate?"
        message: "This phone stops trusting the server's certificate. On the next connection it shows the fingerprint and asks again."
        acceptButtonText: "Forget"
        rejectButtonText: "Cancel"
        onAccepted: config.forgetCertificate()
    }

    QueryDialog {
        id: signOutDialog
        titleText: "Sign out?"
        message: "WhatsApp on the server is logged out and this phone forgets your chats. You can link again afterwards."
        acceptButtonText: "Sign out"
        rejectButtonText: "Cancel"
        onAccepted: app.signOut()
    }
}
