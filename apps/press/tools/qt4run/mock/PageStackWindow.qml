import QtQuick 1.1
// The harness window for QtQuick 1.1: status bar, page area, toolbar showing the page's tools.
Rectangle {
    id: win
    width: 360; height: 640
    color: "#0B0B0B"
    property bool showStatusBar: true
    property bool showToolBar: true
    property bool platformInverted: false
    property alias pageStack: stack
    default property alias content: extra.data

    Rectangle { id: sbar; width: parent.width; height: 26; color: "black"; z: 5 }
    PageStack { id: stack; anchors { top: sbar.bottom; left: parent.left; right: parent.right; bottom: tbar.top }
                onCurrentPageChanged: win.showTools(stack.currentPage) }
    Rectangle { id: tbar; width: parent.width; height: 52; anchors.bottom: parent.bottom; z: 5; color: "#222"
                Item { id: toolHost; anchors.fill: parent } }
    Item { id: extra; anchors.fill: parent; z: 10 }

    function showTools(page) {
        for (var i = 0; i < toolHost.children.length; i++)
            toolHost.children[i].visible = false;
        if (page && page.tools) {
            page.tools.parent = toolHost;
            page.tools.anchors.fill = toolHost;
            page.tools.visible = true;
        }
    }
}
