import QtQuick 2.15
// Stand-in for Belle's SelectionDialog: a sheet with a list of choices.
Item {
    id: d
    property string titleText: ""
    property var model: null
    property int selectedIndex: -1
    signal accepted(int index)
    signal rejected
    // As on Belle: rows show modelData unless the app brings its own delegate.
    property Component delegate: Rectangle {
        width: parent.width; height: 48; color: ma.pressed ? "#335577" : "transparent"
        Text { anchors.verticalCenter: parent.verticalCenter; x: 12; text: modelData; color: "white"; font.pixelSize: 18 }
        MouseArea { id: ma; anchors.fill: parent; onClicked: { d.selectedIndex = index; d.accept() } }
    }
    function accept() { close(); accepted(selectedIndex) }
    visible: false; z: 3000
    function open() { var r = d; while (r.parent) r = r.parent; parent = r; anchors.fill = r; visible = true }
    function close() { visible = false }
    Rectangle { anchors.fill: parent; color: "#AA000000" }
    Rectangle { anchors.bottom: parent.bottom; anchors.bottomMargin: 52; width: parent.width; height: Math.min(parent.height - 120, col.height + 40); color: "#2B2B2B"; border.color: "#444"
        Column { id: col; width: parent.width; y: 8; spacing: 0
            Text { visible: d.titleText !== ""; text: d.titleText; color: "#A6A6A6"; font.pixelSize: 16; x: 12; height: 28 }
            Repeater {
                model: d.model
                delegate: d.delegate
            }
            Rectangle { width: col.width; height: 48; color: ma2.pressed ? "#335577" : "transparent"
                Text { anchors.verticalCenter: parent.verticalCenter; x: 12; text: "Cancel"; color: "#5EA6FF"; font.pixelSize: 18 }
                MouseArea { id: ma2; anchors.fill: parent; onClicked: { d.close(); d.rejected() } } }
        } }
}
