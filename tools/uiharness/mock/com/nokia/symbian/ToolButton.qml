import QtQuick 2.15
Rectangle {
    id: b
    property string iconSource: ""
    property string text: ""
    property bool flat: true
    property bool checkable: false
    property bool checked: false
    property bool platformInverted: false
    signal clicked
    width: 72; height: 52
    color: ma.pressed ? "#335577" : "transparent"
    property var glyphs: ({"toolbar-back": "<", "toolbar-menu": "=", "toolbar-refresh": "R", "toolbar-settings": "S", "toolbar-add": "+"})
    Text { anchors.centerIn: parent; text: b.text !== "" ? b.text : (b.glyphs[b.iconSource] || "?"); color: "white"; font.pixelSize: 24; font.bold: true }
    MouseArea { id: ma; anchors.fill: parent; enabled: b.enabled; onClicked: b.clicked() }
}
