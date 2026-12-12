import QtQuick 1.1
import com.nokia.symbian 1.1
import "js/Store.js" as Store

// "Replying to Mila" / "Edit message" above the composer, with a close button.
// Part of ChatPage.qml: uses its ids (page, msgs, list, header, contextBar, ...).
Rectangle {
    id: contextBar
    property bool shown: page.replyId !== "" || page.editId !== ""
    property bool stick: false  // at the newest message when it opened: stay there as it grows
    onShownChanged: {
        stick = page.atBottom;
        if (stick)
            stickTimer.restart();
    }
    Timer { id: stickTimer; interval: 170; onTriggered: page.scrollToEnd() }
    height: shown ? 58 : 0
    clip: true
    color: Qt.rgba(0, 0, 0, 0.25)
    Behavior on height { enabled: !Store.liteMode();  NumberAnimation { duration: 150; easing.type: Easing.OutQuad } }

    Rectangle {
        anchors { fill: parent; leftMargin: 8; rightMargin: 8; topMargin: 6; bottomMargin: 0 }
        radius: 8
        smooth: true
        color: Qt.rgba(1, 1, 1, 0.08)
        Rectangle { width: 4; height: parent.height; radius: 2; color: app.green }
        Column {
            anchors {
                left: parent.left; leftMargin: 14; right: contextClose.left
                verticalCenter: parent.verticalCenter
            }
            spacing: 2
            Text {
                width: parent.width
                text: page.editId !== "" ? "Edit message" : "Replying to " + page.replyWho
                elide: Text.ElideRight
                color: app.green
                font.family: platformStyle.fontFamilyRegular
                font.pixelSize: platformStyle.fontSizeSmall
                font.bold: true
            }
            Text {
                width: parent.width
                text: page.replyText
                elide: Text.ElideRight
                textFormat: Text.PlainText
                color: platformStyle.colorNormalMid
                font.family: platformStyle.fontFamilyRegular
                font.pixelSize: platformStyle.fontSizeSmall
            }
        }
        Item {
            id: contextClose
            anchors { right: parent.right; top: parent.top; bottom: parent.bottom }
            width: 44
            Image { anchors.centerIn: parent; source: "../images/close.png" }
            MouseArea { anchors.fill: parent; onClicked: page.closeContext() }
        }
    }
}
