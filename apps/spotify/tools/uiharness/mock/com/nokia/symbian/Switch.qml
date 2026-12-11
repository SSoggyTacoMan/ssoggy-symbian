import QtQuick 2.15
Rectangle {
    id: s
    property bool checked: false
    property bool platformInverted: false
    signal clicked
    width: 64; height: 32; radius: 16; color: checked ? "#3B78C4" : (platformInverted ? "#BBB" : "#555")
    Rectangle { width: 28; height: 28; radius: 14; y: 2; x: s.checked ? s.width - 30 : 2; color: "white" }
    MouseArea { anchors.fill: parent; onClicked: { s.checked = !s.checked; s.clicked() } }
}
