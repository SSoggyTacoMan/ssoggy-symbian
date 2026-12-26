import QtQuick 1.1

// The middle of a page that has nothing to show: what is going on, and what to do about it.
Column {
    id: empty
    property string icon: ""
    property string title: ""
    property string text: ""
    property string action: ""
    signal clicked
    width: parent ? parent.width - 64 : 296
    anchors.horizontalCenter: parent ? parent.horizontalCenter : undefined
    spacing: 10

    Box {
        anchors.horizontalCenter: parent.horizontalCenter
        width: 64
        height: 64
        radius: 32
        color: ui.card
        Icon { anchors.centerIn: parent; name: empty.icon; opacity: 0.8 }
    }
    Par {
        width: parent.width
        horizontalAlignment: Text.AlignHCenter
        text: empty.title
        font.pixelSize: ui.strong
        font.bold: true
    }
    Par {
        width: parent.width
        visible: text !== ""
        horizontalAlignment: Text.AlignHCenter
        text: empty.text
        color: ui.sub
        font.pixelSize: ui.small
    }
    Item { width: 1; height: 4; visible: empty.action !== "" }
    Btn { visible: empty.action !== ""; text: empty.action; onClicked: empty.clicked() }
}
