import QtQuick 2.15
// SelectionDialog: a titled list; the delegate sets selectedIndex and calls accept().
Item {
    id: d
    property string titleText: ""
    property var model
    property Component delegate
    property int selectedIndex: -1
    property bool platformInverted: false
    property int status: visible ? 2 : 0
    signal accepted
    signal rejected
    visible: false; z: 3000
    function open() { var r = d; while (r.parent) r = r.parent; parent = r; anchors.fill = r; visible = true }
    function close() { visible = false }
    function accept() { close(); accepted() }
    function reject() { close(); rejected() }
    Rectangle { anchors.fill: parent; color: "#AA000000"; MouseArea { anchors.fill: parent; onClicked: d.reject() } }
    Rectangle { anchors.centerIn: parent; width: parent.width - 32; height: Math.min(parent.height - 80, list.contentHeight + 60); color: "#2B2B2B"; radius: 6
        Text { x: 12; y: 12; text: d.titleText; color: "white"; font.pixelSize: 22; font.bold: true }
        ListView { id: list; y: 48; width: parent.width; height: parent.height - 52; clip: true; model: d.model; delegate: d.delegate } }
}
