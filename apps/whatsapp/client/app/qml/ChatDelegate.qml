import QtQuick 1.1
import com.nokia.symbian 1.1
import "js/Util.js" as Util

// One row of the chat list: avatar, name, time, last message, unread badge (green, grey if muted).
ListItem {
    id: root
    height: 76 + 2 * app.textBoost
    width: ListView.view ? ListView.view.width : 360

    Avatar {
        id: avatar
        anchors { left: root.paddingItem.left; verticalCenter: parent.verticalCenter }
        chatId: model.chatId
        initials: model.initials
        size: 48
    }

    Text {
        id: time
        anchors { right: root.paddingItem.right; top: root.paddingItem.top; topMargin: 2 }
        text: Util.listTime(model.ts)
        color: model.unread > 0 && !model.muted ? app.green : platformStyle.colorNormalMid
        font.family: platformStyle.fontFamilyRegular
        font.pixelSize: platformStyle.fontSizeSmall
    }

    Text {
        textFormat: Text.PlainText   // remote string: never let rich text auto-detect
        id: name
        anchors {
            left: avatar.right; leftMargin: platformStyle.paddingLarge
            right: time.left; rightMargin: platformStyle.paddingMedium
            top: root.paddingItem.top
        }
        text: model.name
        elide: Text.ElideRight
        color: platformStyle.colorNormalLight
        font.family: platformStyle.fontFamilyRegular
        font.pixelSize: platformStyle.fontSizeLarge + app.textBoost
        font.bold: model.unread > 0
    }

    Row {
        id: badges
        anchors { right: root.paddingItem.right; bottom: root.paddingItem.bottom; bottomMargin: 2 }
        spacing: platformStyle.paddingSmall

        Image {
            anchors.verticalCenter: parent.verticalCenter
            source: "../images/muted.png"
            visible: model.muted
        }

        Rectangle {
            id: badge
            property int value: model.unread
            visible: model.unread > 0
            anchors.verticalCenter: parent.verticalCenter
            onValueChanged: if (value > 0) pop.restart()
            SequentialAnimation {  // a new message gives the badge a small bounce
                id: pop
                NumberAnimation { target: badge; property: "scale"; to: 1.35; duration: 120; easing.type: Easing.OutQuad }
                NumberAnimation { target: badge; property: "scale"; to: 1; duration: 220; easing.type: Easing.OutBack }
            }
            height: 22
            width: Math.max(22, count.paintedWidth + 12)
            radius: 11
            smooth: true
            color: model.muted ? "#7A8A90" : app.green

            Text {
                id: count
                anchors.centerIn: parent
                text: model.unread > 99 ? "99+" : model.unread
                color: "white"
                font.family: platformStyle.fontFamilyRegular
                font.pixelSize: platformStyle.fontSizeSmall
                font.bold: true
            }
        }
    }

    Text {  // last message, or "typing..." in green while they type
        id: snippet
        property bool typing: model.typing !== undefined && model.typing !== ""
        anchors {
            left: name.left
            right: badges.left; rightMargin: platformStyle.paddingMedium
            bottom: root.paddingItem.bottom
        }
        text: typing ? model.typing + "..." : Util.snippetText({ snippet: model.snippet, snippet_me: model.snippetMe })
        elide: Text.ElideRight
        maximumLineCount: 1
        textFormat: Text.PlainText
        color: typing ? app.green : platformStyle.colorNormalMid
        font.family: platformStyle.fontFamilyRegular
        font.pixelSize: platformStyle.fontSizeMedium + app.textBoost
        font.italic: typing
        onTypingChanged: fade.restart()
        NumberAnimation { id: fade; target: snippet; property: "opacity"; from: 0.2; to: 1; duration: 250 }
    }
}
