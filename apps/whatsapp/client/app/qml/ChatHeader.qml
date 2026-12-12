import QtQuick 1.1
import com.nokia.symbian 1.1
import "js/Store.js" as Store

// The conversation's top bar: avatar, name and the typing line.
// Part of ChatPage.qml: uses its ids (page, msgs, list, header, contextBar, ...).
Rectangle {
    id: header
    height: 56
    color: Qt.rgba(1, 1, 1, 0.06)

    Avatar {
        id: avatar
        anchors { left: parent.left; leftMargin: platformStyle.paddingLarge; verticalCenter: parent.verticalCenter }
        chatId: page.chatId
        initials: page.initials
        size: 38
    }
    Column {  // name, and under it "typing..." with bouncing dots while they type
        anchors {
            left: avatar.right; leftMargin: platformStyle.paddingMedium
            right: parent.right; rightMargin: platformStyle.paddingLarge
            verticalCenter: parent.verticalCenter
        }
        Text {
        textFormat: Text.PlainText   // remote string: never let rich text auto-detect
            width: parent.width
            text: page.chatName
            elide: Text.ElideRight
            color: platformStyle.colorNormalLight
            font.family: platformStyle.fontFamilyRegular
            font.pixelSize: platformStyle.fontSizeLarge
            font.bold: true
        }
        Item {
            width: parent.width
            height: page.typingText !== "" ? typingLabel.paintedHeight : 0
            clip: true
            Behavior on height { enabled: !Store.liteMode();  NumberAnimation { duration: 150; easing.type: Easing.OutQuad } }
            Row {
                spacing: 5
                opacity: page.typingText !== "" ? 1 : 0
                Behavior on opacity { enabled: !Store.liteMode();  NumberAnimation { duration: 150 } }
                Text {
        textFormat: Text.PlainText   // remote string: never let rich text auto-detect
                    id: typingLabel
                    text: page.typingText
                    color: app.green
                    font.family: platformStyle.fontFamilyRegular
                    font.pixelSize: platformStyle.fontSizeSmall
                }
                TypingDots {
                    anchors.verticalCenter: parent.verticalCenter
                    anchors.verticalCenterOffset: 2
                    visible: page.typingText !== ""
                }
            }
        }
    }
    Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Qt.rgba(1, 1, 1, 0.12) }
    MouseArea {  // a group's header opens its info (W6)
        anchors.fill: parent
        z: -1
        enabled: page.isGroup
        onClicked: page.openGroupInfo()
    }
}
