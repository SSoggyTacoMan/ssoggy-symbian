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
    // Icon-only tabs (MainPage sets only iconSource) show a glyph, as ToolButton does.
    property var glyphs: ({ "toolbar-home": "⌂", "toolbar-search": "⌕", "toolbar-list": "☰" })
    Text { anchors.centerIn: parent; text: tb.text !== "" ? tb.text : (tb.glyphs[tb.iconSource] || "?")
           color: tb.platformInverted && !tb.checked ? "#121212" : "white"; font.pixelSize: tb.text !== "" ? 18 : 26 }
    MouseArea { anchors.fill: parent; onClicked: { if (tb.group) tb.group.currentTab = tb.tab; tb.clicked() } }
}
