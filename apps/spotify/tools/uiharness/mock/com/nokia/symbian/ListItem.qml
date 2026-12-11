import QtQuick 2.15
Item {
    id: li
    property string mode: ma.pressed ? "pressed" : "normal"
    property alias paddingItem: pad
    property bool subItemIndicator: false
    property bool platformInverted: false
    signal clicked
    signal pressAndHold
    width: parent ? parent.width : 360
    height: 64
    Rectangle { anchors.fill: parent; color: ma.pressed ? "#2A4F7A" : "transparent" }
    Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: li.platformInverted ? "#D4D4D4" : "#262626" }
    MouseArea { id: ma; anchors.fill: parent; onClicked: li.clicked(); onPressAndHold: li.pressAndHold() }
    Item { id: pad; anchors.fill: parent; anchors.leftMargin: 12; anchors.rightMargin: 12; anchors.topMargin: 8; anchors.bottomMargin: 8 }
    Text { visible: li.subItemIndicator; anchors.right: parent.right; anchors.rightMargin: 12; anchors.verticalCenter: parent.verticalCenter; text: ">"; color: "#888"; font.pixelSize: 20 }
}
