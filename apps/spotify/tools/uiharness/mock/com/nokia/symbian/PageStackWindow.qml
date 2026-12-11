import QtQuick 2.15
// Approximation of the Belle window: status bar, page area, bottom toolbar showing the page's tools.
Rectangle {
    id: win
    width: 360; height: 640
    color: platformInverted ? "#F1F1F1" : "#0B0B0B"
    property bool showStatusBar: true
    property bool showToolBar: true
    property var initialPage
    property bool platformSoftwareInputPanelEnabled: false
    property bool platformInverted: false
    property alias pageStack: stack
    default property alias content: extra.data

    // platformInverted: Belle's light (inverted) style for the status bar and toolbar.
    Rectangle { id: sbar; width: parent.width; height: showStatusBar ? 26 : 0; color: win.platformInverted ? "#F2F2F2" : "black"; z: 5
        Text { anchors.right: parent.right; anchors.rightMargin: 8; anchors.verticalCenter: parent.verticalCenter; text: "12:34"; color: win.platformInverted ? "black" : "white"; font.pixelSize: 14 } }
    PageStack { id: stack; anchors { top: sbar.bottom; left: parent.left; right: parent.right; bottom: tbar.top } }
    Rectangle { id: tbar; width: parent.width; height: showToolBar ? 52 : 0; anchors.bottom: parent.bottom; z: 5
        gradient: Gradient { GradientStop { position: 0; color: win.platformInverted ? "#FAFAFA" : "#2E2E2E" } GradientStop { position: 1; color: win.platformInverted ? "#DCDCDC" : "#0E0E0E" } }
        Rectangle { width: parent.width; height: 1; color: win.platformInverted ? "#C8C8C8" : "#4A4A4A" }
        Item { id: toolHost; anchors.fill: parent }
    }
    Item { id: extra; anchors.fill: parent; z: 10 }

    function showTools(page) {
        for (var i = 0; i < toolHost.children.length; i++) toolHost.children[i].visible = false;
        if (page && page.tools) { page.tools.parent = toolHost; page.tools.anchors.fill = toolHost; page.tools.visible = true; }
    }
    Connections { target: stack; function onCurrentPageChanged() { win.showTools(stack.currentPage) } }
}
