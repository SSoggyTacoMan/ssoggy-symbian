// The app's button: filled, or outlined when `quiet`.
import QtQuick 1.1
import "../js/theme.js" as T

Rectangle {
    id: b
    property string text: ""
    property bool quiet: false
    signal clicked

    width: parent ? parent.width : 300
    height: T.touch
    radius: 6
    color: b.quiet ? (mouse.pressed ? T.pressed : T.card) : (!b.enabled ? T.card : (mouse.pressed ? T.accentDeep : T.accent))
    border.width: b.quiet ? 1 : 0
    border.color: T.pressed

    PlainText {
        anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter; margins: 8 }
        horizontalAlignment: Text.AlignHCenter
        wrapMode: Text.WordWrap         // a long label takes two lines; the button is high enough
        maximumLineCount: 2
        elide: Text.ElideRight
        text: b.text
        color: b.quiet ? T.text : (b.enabled ? "#1A0E05" : T.text3)
        font.pixelSize: T.small + 1
        font.bold: true
    }
    MouseArea { id: mouse; anchors.fill: parent; enabled: b.enabled; onClicked: b.clicked() }
}
