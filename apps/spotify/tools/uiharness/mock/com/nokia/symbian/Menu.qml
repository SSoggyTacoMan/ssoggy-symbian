import QtQuick 2.15
// Menu and ContextMenu: a sheet that slides up over the window.
Item {
    id: m
    default property alias content: col.data
    property var visualParent: null
    property int status: visible ? 2 : 0
    property bool platformInverted: false
    visible: false
    z: 2000
    function open() {
        var r = m.parent;
        if (!r)
            return;
        while (r.parent) r = r.parent;
        parent = r; anchors.fill = r; visible = true;
    }
    function close() { visible = false }
    Rectangle { anchors.fill: parent; color: "#99000000"; MouseArea { anchors.fill: parent; onClicked: m.close() } }
    Rectangle { anchors.bottom: parent.bottom; anchors.bottomMargin: 52; width: parent.width; height: col.height + 8; color: m.platformInverted ? "#F4F4F4" : "#2B2B2B"; border.color: m.platformInverted ? "#CCC" : "#444"
        Column { id: col; width: parent.width; y: 4 } }
}
