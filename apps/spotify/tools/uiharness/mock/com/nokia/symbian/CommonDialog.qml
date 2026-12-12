import QtQuick 2.15
// CommonDialog: title, any content, a row of buttons (buttonClicked(index)).
Item {
    id: d
    property string titleText: ""
    property var buttonTexts: []
    property alias content: holder.data
    property bool platformInverted: false
    property int status: visible ? 2 : 0
    signal buttonClicked(int index)
    signal accepted
    signal rejected
    visible: false; z: 3000
    function open() { var r = d; while (r.parent) r = r.parent; parent = r; anchors.fill = r; visible = true }
    function close() { visible = false }
    function accept() { close(); accepted() }
    function reject() { close(); rejected() }
    Rectangle { anchors.fill: parent; color: "#AA000000"; MouseArea { anchors.fill: parent; onClicked: d.reject() } }
    Rectangle { anchors.centerIn: parent; width: parent.width - 32; height: c.height + 24; color: d.platformInverted ? "#F4F4F4" : "#2B2B2B"; radius: 6
        MouseArea { anchors.fill: parent }
        Column { id: c; x: 12; y: 12; width: parent.width - 24; spacing: 12
            Text { text: d.titleText; color: d.platformInverted ? "black" : "white"; font.pixelSize: 22; font.bold: true }
            Item { id: holder; width: parent.width; height: childrenRect.height }
            Row { spacing: 12
                Repeater { model: d.buttonTexts
                    Button { width: 140; text: modelData; onClicked: { d.close(); d.buttonClicked(index); if (index === 0) d.accepted(); else d.rejected() } } } } } }
}
