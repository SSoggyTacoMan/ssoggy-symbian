// A borderless image button with a press effect and a finger-sized target.
import QtQuick 1.1
import "../js/haptic.js" as Haptic

Item {
    id: root
    property url source
    property bool enabled: true
    property alias pressed: mouse.pressed
    // How far the icon shrinks while pressed (1: not at all, for a caller
    // that animates the whole button itself).
    property real pressScale: 0.88
    // What a press means, for the buzz (see js/haptic.js): a play button
    // says "resume", a heart "toggleOn", and so on.
    property string haptic: "tap"
    signal clicked()

    width: 52
    height: 52
    opacity: enabled ? 1 : 0.35

    Image {
        anchors.centerIn: parent
        source: root.source
        smooth: true
        scale: mouse.pressed ? root.pressScale : 1
        opacity: mouse.pressed ? 0.7 : 1

        Behavior on scale { NumberAnimation { duration: 80 } }
    }

    MouseArea {
        id: mouse
        anchors.fill: parent
        anchors.margins: -4
        enabled: root.enabled
        onClicked: {
            Haptic.play(root.haptic);
            root.clicked();
        }
    }
}
