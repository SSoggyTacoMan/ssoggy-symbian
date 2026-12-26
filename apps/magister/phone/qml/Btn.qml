import QtQuick 1.1

// The one thing to do on a page (`primary`), or a quieter one.
Box {
    id: button
    property string text: ""
    property string icon: ""
    property bool primary: false
    signal clicked
    width: parent ? parent.width : 200
    height: 48
    radius: ui.radius
    opacity: enabled ? 1 : 0.4
    color: primary ? ui.solid : (area.pressed ? ui.pressed : ui.raised)

    Box { anchors.fill: parent; radius: parent.radius; visible: button.primary && area.pressed; color: "#000000"; opacity: 0.18 }
    Row {
        anchors.centerIn: parent
        spacing: 8
        Icon { visible: button.icon !== ""; name: button.icon; anchors.verticalCenter: parent.verticalCenter }
        Txt {
            anchors.verticalCenter: parent.verticalCenter
            text: button.text
            elide: Text.ElideNone
            color: button.primary ? ui.ink : ui.text
            font.bold: true
        }
    }
    MouseArea { id: area; anchors.fill: parent; onClicked: button.clicked() }
}
