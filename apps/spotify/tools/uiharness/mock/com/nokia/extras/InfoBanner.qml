import QtQuick 2.15
Rectangle {
    id: banner
    property alias text: t.text
    property alias timeout: timer.interval
    property bool interactive: false
    property bool platformInverted: false
    signal clicked
    function open() { visible = true; timer.restart() }
    function close() { visible = false }
    visible: false; z: 1000
    Component.onCompleted: { var r = parent; while (r && r.parent) r = r.parent; if (r) parent = r }
    width: 360; height: t.paintedHeight + 24; y: 26; color: "#E6333333"
    Text { id: t; anchors.centerIn: parent; width: parent.width - 24; wrapMode: Text.WordWrap; color: "white"; font.pixelSize: 18 }
    Timer { id: timer; interval: 3000; onTriggered: banner.close() }
}
