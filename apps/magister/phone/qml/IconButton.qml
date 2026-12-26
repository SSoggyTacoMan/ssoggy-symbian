import QtQuick 1.1

Item {
    id: button
    property string icon: ""
    property bool accent: false
    signal clicked
    width: ui.touch
    height: ui.touch
    opacity: enabled ? 1 : 0.35

    Box {
        anchors.centerIn: parent
        width: 40
        height: 40
        radius: 20
        visible: area.pressed
        color: ui.pressed
    }
    Icon { anchors.centerIn: parent; name: button.icon; accent: button.accent }
    MouseArea { id: area; anchors.fill: parent; onClicked: button.clicked() }
}
