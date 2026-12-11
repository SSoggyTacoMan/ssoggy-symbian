import QtQuick 2.15
Rectangle {
    default property alias content: row.data
    property bool platformInverted: false
    height: 48; color: platformInverted ? "#E4E4E4" : "#1A1A1A"
    Row { id: row; anchors.fill: parent }
}
