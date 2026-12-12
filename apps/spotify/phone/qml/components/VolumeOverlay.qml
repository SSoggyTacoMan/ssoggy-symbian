// Shown for a moment when the volume keys are pressed.
import QtQuick 1.1

Rectangle {
    id: overlay
    property Item store

    width: 240
    height: 64
    radius: 10
    color: "#e6202020"
    border.color: "#3a3a3a"
    opacity: 0
    visible: opacity > 0

    Behavior on opacity { enabled: !overlay.store.liteMode; NumberAnimation { duration: 150 } }

    Text {
        textFormat: Text.PlainText   // remote string: never auto-detect rich text
        id: label
        anchors.left: parent.left
        anchors.leftMargin: 16
        anchors.top: parent.top
        anchors.topMargin: 8
        color: platformStyle.colorNormalLight
        font.family: platformStyle.fontFamilyRegular
        font.pixelSize: platformStyle.fontSizeSmall
        text: overlay.store && overlay.store.device
              ? "Volume · " + (overlay.store.phoneIsPlayer ? "this phone" : overlay.store.device.name)
              : "Volume"
        width: parent.width - 32 - percent.width
        elide: Text.ElideRight
    }

    Text {
        textFormat: Text.PlainText   // remote string: never auto-detect rich text
        id: percent
        anchors.right: parent.right
        anchors.rightMargin: 16
        anchors.top: label.top
        color: platformStyle.colorNormalMid
        font.family: platformStyle.fontFamilyRegular
        font.pixelSize: platformStyle.fontSizeSmall
        text: overlay.store ? Math.max(0, overlay.store.shownVolume) + "%" : ""
    }

    Rectangle {
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        anchors.margins: 16
        height: 6
        radius: 3
        color: "#4d4d4d"

        Rectangle {
            height: parent.height
            radius: 3
            color: "#1db954"
            width: overlay.store ? parent.width * Math.max(0, overlay.store.shownVolume) / 100 : 0
        }
    }

    Timer {
        id: hide
        interval: 1500
        onTriggered: overlay.opacity = 0
    }

    Connections {
        target: overlay.store
        onVolumeKey: {
            overlay.opacity = 1;
            hide.restart();
        }
    }
}
