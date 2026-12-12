import QtQuick 2.15
Item {
    id: d
    property string titleText: ""
    property string message: ""
    property string acceptButtonText: ""
    property string rejectButtonText: ""
    property bool platformInverted: false
    signal accepted
    signal rejected
    visible: false; z: 3000
    function open() { var r = d; while (r.parent) r = r.parent; parent = r; anchors.fill = r; visible = true }
    function close() { visible = false }
    function accept() { close(); accepted() }
    function reject() { close(); rejected() }
    Rectangle { anchors.fill: parent; color: "#AA000000"; MouseArea { anchors.fill: parent } }
    Rectangle { anchors.centerIn: parent; width: parent.width - 32; height: c.height + 24; color: d.platformInverted ? "#F4F4F4" : "#2B2B2B"; radius: 6
        Column { id: c; x: 12; y: 12; width: parent.width - 24; spacing: 12
            Text { text: d.titleText; color: d.platformInverted ? "black" : "white"; font.pixelSize: 22; font.bold: true }
            Text { width: parent.width; text: d.message; color: d.platformInverted ? "#333" : "#DDD"; font.pixelSize: 18; wrapMode: Text.WordWrap }
            Row { spacing: 12
                Button { width: 140; text: d.acceptButtonText; onClicked: d.accept() }
                Button { width: 140; text: d.rejectButtonText; onClicked: d.reject() } } } }
}
