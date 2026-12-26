import QtQuick 1.1

// Something to know before reading on, in the colour of how bad it is.
Item {
    id: notice
    property string text: ""
    property string icon: "warn"
    property string tone: "warn"
    property bool tappable: false
    signal clicked
    visible: text !== ""
    width: parent ? parent.width : 360
    height: visible ? box.height : 0
    Box {
        id: box
        x: ui.margin
        width: parent.width - 2 * ui.margin
        height: Math.max(ui.touch, words.height + 20)
        radius: ui.radius
        color: ui.fill(notice.tone)
        opacity: area.pressed ? 0.7 : 1
        Icon { x: ui.pad - 2; anchors.verticalCenter: parent.verticalCenter; name: notice.icon }
        Par {
            id: words
            x: ui.pad + 32
            width: parent.width - x - ui.pad
            anchors.verticalCenter: parent.verticalCenter
            text: notice.text
            color: ui.tone(notice.tone)
            font.pixelSize: ui.small
        }
    }
    MouseArea { id: area; anchors.fill: parent; enabled: notice.tappable; onClicked: notice.clicked() }
}
