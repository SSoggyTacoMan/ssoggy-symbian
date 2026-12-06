// A borderless image button with a press effect and a finger-sized target.
import QtQuick 1.1
import "../js/haptic.js" as Haptic

Item {
    id: root
    property url source
    property bool enabled: true
    signal clicked()

    width: 52
    height: 52
    opacity: enabled ? 1 : 0.35

    Image {
        anchors.centerIn: parent
        source: root.source
        smooth: true
        scale: mouse.pressed ? 0.88 : 1
        opacity: mouse.pressed ? 0.7 : 1

        Behavior on scale { NumberAnimation { duration: 80 } }
    }

    MouseArea {
        id: mouse
        anchors.fill: parent
        anchors.margins: -4
        enabled: root.enabled
        onClicked: {
            Haptic.play("tap");
            root.clicked();
        }
    }
}
