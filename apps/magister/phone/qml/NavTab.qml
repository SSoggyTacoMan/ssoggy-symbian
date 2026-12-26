import QtQuick 1.1

// One tab of NavBar: an icon in a pill that lights up, its name, and a number when something waits there.
Item {
    id: tab
    property string icon: ""
    property string label: ""
    property bool on: false
    property int count: 0
    property bool alert: false
    signal clicked
    height: 52

    Box {
        anchors.horizontalCenter: parent.horizontalCenter
        y: 3
        width: 54
        height: 28
        radius: 14
        visible: tab.on || area.pressed
        color: tab.on ? ui.accentFill : ui.pressed
    }
    Icon {
        anchors.horizontalCenter: parent.horizontalCenter
        y: 5
        name: tab.icon
        accent: tab.on
        opacity: tab.on ? 1 : 0.75
    }
    Box {
        visible: tab.count > 0 || tab.alert
        x: parent.width / 2 + 5
        y: 1
        width: tab.alert ? 10 : Math.max(20, number.paintedWidth + 9)
        height: tab.alert ? 10 : 20
        radius: height / 2
        color: tab.alert ? ui.warn : ui.solid
        Txt {
            id: number
            visible: !tab.alert
            anchors.centerIn: parent
            text: tab.count > 99 ? "99+" : tab.count
            elide: Text.ElideNone
            color: ui.ink
            font.pixelSize: ui.tiny
            font.bold: true
        }
    }
    Txt {
        anchors.horizontalCenter: parent.horizontalCenter
        y: 33
        text: tab.label
        elide: Text.ElideNone
        color: tab.on ? ui.accent : ui.sub
        font.pixelSize: 13
        font.bold: tab.on
    }
    MouseArea { id: area; anchors.fill: parent; onClicked: tab.clicked() }
}
