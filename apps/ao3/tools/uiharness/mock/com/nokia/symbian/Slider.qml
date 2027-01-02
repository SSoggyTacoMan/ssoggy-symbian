import QtQuick 2.15
Item {
    id: s
    property real minimumValue: 0
    property real maximumValue: 100
    property real value: 0
    property bool pressed: false
    property bool platformInverted: false
    width: 200; height: 24
    Rectangle { anchors.fill: parent; radius: 4; color: "#333" }
    Rectangle {
        width: 12; height: parent.height; radius: 3; color: "#5EA6FF"
        x: s.maximumValue > s.minimumValue
           ? (s.value - s.minimumValue) / (s.maximumValue - s.minimumValue) * (s.width - 12) : 0
    }
}
