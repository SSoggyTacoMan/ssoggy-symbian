// A picture you can tap. The touch area is at least 48 px, whatever the size of the picture.
import QtQuick 1.1
import "../js/theme.js" as T

Item {
    id: b
    property string icon: ""        // file name in qml/images
    signal clicked

    width: 48
    height: 48
    Rectangle { anchors.fill: parent; radius: 6; color: mouse.pressed ? T.pressed : "transparent" }
    Image {
        anchors.centerIn: parent
        width: 28; height: 28
        sourceSize.width: 28; sourceSize.height: 28
        source: b.icon !== "" ? "../images/" + b.icon : ""
        opacity: b.enabled ? 1 : 0.35
    }
    MouseArea { id: mouse; anchors.fill: parent; enabled: b.enabled; onClicked: b.clicked() }
}
