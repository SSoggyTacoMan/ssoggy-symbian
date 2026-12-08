import QtQuick 2.15
Rectangle {
    id: mi
    property string text: ""
    property bool platformInverted: false
    property bool platformSubItemIndicator: false
    signal clicked
    width: parent ? parent.width : 360; height: 52
    color: ma.pressed ? "#2A4F7A" : "transparent"
    Text { anchors.verticalCenter: parent.verticalCenter; x: 16; text: mi.text; color: mi.platformInverted ? "black" : "white"; font.pixelSize: 20 }
    MouseArea { id: ma; anchors.fill: parent
        onClicked: { var p = mi.parent; while (p && p.close === undefined) p = p.parent; if (p) p.close(); mi.clicked() } }
}
