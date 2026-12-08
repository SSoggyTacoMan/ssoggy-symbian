// Unread indicator: a raspberry pill with a count for mentions, a small white dot for plain unread.
import QtQuick 1.1
import "js/theme.js" as T

Item {
    property int mentions: 0
    property bool unread: false

    width: mentions > 0 ? Math.max(24, label.paintedWidth + 14) : (unread ? 9 : 0)
    height: mentions > 0 ? 22 : 9
    visible: mentions > 0 || unread

    Rectangle {
        anchors.fill: parent
        radius: height / 2
        color: mentions > 0 ? T.red : T.textBright
        smooth: true
    }
    Text {
        id: label
        anchors.centerIn: parent
        visible: mentions > 0
        textFormat: Text.PlainText
        text: mentions > 99 ? "99+" : mentions
        color: "white"
        font.pixelSize: 14
        font.bold: true
    }
}
