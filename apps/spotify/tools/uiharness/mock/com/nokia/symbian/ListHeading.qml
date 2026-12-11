import QtQuick 2.15
Rectangle {
    property alias paddingItem: pad
    property bool platformInverted: false
    width: parent ? parent.width : 360; height: 40; color: platformInverted ? "#DCE3EA" : "#1C2733"
    Item { id: pad; anchors.fill: parent; anchors.leftMargin: 12; anchors.rightMargin: 12 }
}
