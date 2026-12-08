// One action row in a Sheet. Hidden rows take no space.
import QtQuick 1.1
import "js/theme.js" as T

Item {
    id: si
    property string text: ""
    property string icon: ""
    property bool danger: false
    signal clicked

    width: parent ? parent.width : 360
    height: visible ? 52 : 0

    Rectangle { anchors.fill: parent; color: mouse.pressed ? T.pressed : "transparent" }
    Image {
        visible: si.icon !== ""
        x: T.pad + 4; anchors.verticalCenter: parent.verticalCenter
        width: 22; height: 22
        sourceSize.width: 22; sourceSize.height: 22
        source: si.icon
        smooth: true
    }
    Text {
        anchors.left: parent.left; anchors.leftMargin: si.icon !== "" ? T.pad + 40 : T.pad + 4
        anchors.right: parent.right; anchors.rightMargin: T.pad
        anchors.verticalCenter: parent.verticalCenter
        textFormat: Text.PlainText
        text: si.text
        elide: Text.ElideRight
        color: si.danger ? T.red : T.textBright
        font.pixelSize: T.fontNormal - 2
    }
    MouseArea { id: mouse; anchors.fill: parent; onClicked: si.clicked() }
}
