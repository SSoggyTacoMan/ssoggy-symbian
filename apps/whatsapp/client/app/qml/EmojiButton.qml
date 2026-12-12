import QtQuick 1.1
import "js/Store.js" as Store

// One emoji to tap in the reaction picker; a soft ring when it's the reaction already chosen.
Item {
    id: root
    property string emoji: ""
    property alias source: img.source
    property bool selected: false
    signal picked
    width: 42
    height: 42

    Rectangle {
        anchors.centerIn: parent
        width: 40
        height: 40
        radius: 20
        smooth: true
        color: Qt.rgba(1, 1, 1, 0.16)
        visible: root.selected
    }
    Image {
        id: img
        anchors.centerIn: parent
        width: 32
        height: 32
        smooth: true
        asynchronous: true
        scale: mouse.pressed ? 1.25 : 1
        Behavior on scale { enabled: !Store.liteMode();  NumberAnimation { duration: 90 } }
    }
    MouseArea {
        id: mouse
        anchors.fill: parent
        onClicked: root.picked()
    }
}
