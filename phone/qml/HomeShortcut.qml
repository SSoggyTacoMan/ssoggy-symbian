// A fixed row at the top of Home ("Threads", "Mentions & reactions"), like Slack's.
import QtQuick 1.1
import "js/theme.js" as T

Item {
    id: sc
    property string icon: ""
    property real iconOpacity: 1
    property string title: ""
    property int count: 0
    signal clicked

    width: parent ? parent.width : 360
    height: 44

    Rectangle {
        x: 6; width: parent.width - 12; height: parent.height
        radius: 6
        smooth: true
        color: mouse.pressed ? T.pressed : "transparent"
    }
    Image {
        x: T.pad + 4; anchors.verticalCenter: parent.verticalCenter
        width: 20; height: 20
        sourceSize.width: 20; sourceSize.height: 20
        source: sc.icon
        opacity: sc.iconOpacity
        smooth: true
    }
    Text {
        anchors.left: parent.left; anchors.leftMargin: T.pad + 36
        anchors.verticalCenter: parent.verticalCenter
        textFormat: Text.PlainText
        text: sc.title
        color: sc.count > 0 ? T.textBright : T.text2
        font.pixelSize: T.fontNormal - 1
        font.bold: sc.count > 0
    }
    Badge {
        anchors.right: parent.right; anchors.rightMargin: T.pad + 4
        anchors.verticalCenter: parent.verticalCenter
        mentions: sc.count
    }
    MouseArea { id: mouse; anchors.fill: parent; onClicked: sc.clicked() }
}
