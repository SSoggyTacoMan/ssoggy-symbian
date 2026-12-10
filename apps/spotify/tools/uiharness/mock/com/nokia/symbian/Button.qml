import QtQuick 2.15
Rectangle {
    id: b
    property string text: ""
    property bool platformInverted: false
    property bool checkable: false
    property bool checked: false
    property string iconSource: ""
    signal clicked
    height: 52; width: 200; radius: 6
    color: !enabled ? "#333" : (ma.pressed || b.checked ? "#3B78C4" : "#2D5D99")
    Text { anchors.centerIn: parent; text: b.text; color: b.enabled ? "white" : "#888"; font.pixelSize: 20 }
    MouseArea { id: ma; anchors.fill: parent; enabled: b.enabled; onClicked: { if (b.checkable) b.checked = !b.checked; b.clicked() } }
}
