import QtQuick 2.15
Rectangle {
    id: tb
    property Item tab: null
    property string text: ""
    property string iconSource: ""
    property bool platformInverted: false
    property var group: { var g = tab ? tab.parent : null; while (g && g.currentTab === undefined) g = g.parent; return g }
    property bool checked: group !== null && group.currentTab === tab
    signal clicked
    width: parent ? parent.width / parent.children.length : 180; height: 48
    color: checked ? "#2D5D99" : "transparent"
    Text { anchors.centerIn: parent; text: tb.text; color: tb.platformInverted && !tb.checked ? "#121212" : "white"; font.pixelSize: 18 }
    MouseArea { anchors.fill: parent; onClicked: { if (tb.group) tb.group.currentTab = tb.tab; tb.clicked() } }
}
