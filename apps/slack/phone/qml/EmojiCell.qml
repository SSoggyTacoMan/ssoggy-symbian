// One emoji in the reaction picker: a 48 px target around a 28 px image.
import QtQuick 1.1
import "js/theme.js" as T

Item {
    id: cell
    property string name: ""
    property variant client
    signal picked
    width: 48; height: 48
    Rectangle { anchors.fill: parent; anchors.margins: 2; radius: 8; color: mouse.pressed ? T.pressed : "transparent" }
    Image {
        anchors.centerIn: parent
        width: 28; height: 28
        sourceSize.width: 28; sourceSize.height: 28
        source: cell.client ? cell.client.emojiUrl(cell.name, 28) : ""
        asynchronous: true
    }
    MouseArea { id: mouse; anchors.fill: parent; onClicked: cell.picked() }
}
