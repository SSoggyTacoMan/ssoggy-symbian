// One of the tiles across the top of the song menu: an icon over a word.
import QtQuick 1.1
import "../js/haptic.js" as Haptic

Item {
    id: tile
    property url icon
    property string label: ""
    signal clicked()

    height: parent ? parent.height : 84

    Rectangle {
        anchors.fill: parent
        anchors.margins: 4
        radius: 8
        color: mouse.pressed ? "#40ffffff" : "#14ffffff"
    }

    Column {
        anchors.centerIn: parent
        spacing: 4

        Image {
            anchors.horizontalCenter: parent.horizontalCenter
            sourceSize.width: 32
            sourceSize.height: 32
            source: tile.icon
        }
        Text {
            anchors.horizontalCenter: parent.horizontalCenter
            color: platformStyle.colorNormalLight
            font.family: platformStyle.fontFamilyRegular
            font.pixelSize: platformStyle.fontSizeSmall
            text: tile.label
        }
    }

    MouseArea {
        id: mouse
        anchors.fill: parent
        onClicked: {
            Haptic.play("select");
            tile.clicked();
        }
    }
}
