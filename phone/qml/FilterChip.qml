// A filter pill (Activity views, DMs All/Unread): white and bold when on, outlined when off.
import QtQuick 1.1
import "js/theme.js" as T

Rectangle {
    id: chip
    property string text: ""
    property bool on: false
    signal clicked

    width: label.paintedWidth + 26
    height: 34
    radius: 17
    smooth: true
    color: on ? T.textBright : (mouse.pressed ? T.pressed : T.bg)
    border.width: on ? 0 : 1
    border.color: T.lineStrong
    Text {
        id: label
        anchors.centerIn: parent
        textFormat: Text.PlainText
        text: chip.text
        color: chip.on ? "#000000" : T.text
        font.pixelSize: T.fontTiny + 1
        font.bold: chip.on
    }
    MouseArea { id: mouse; anchors.fill: parent; anchors.margins: -4; onClicked: chip.clicked() }
}
