import QtQuick 2.15
// ButtonRow: buttons side by side, equal widths; `exclusive` is kept by the app's own `checked` bindings.
Row {
    id: r
    // Callers that set no width (the tab row in a ToolBarLayout, which only
    // positions children) get three 60 px buttons instead of a 0-width row;
    // an explicit caller width (Settings) wins over this default.
    width: 180
    property bool exclusive: true
    property var checkedButton: null
    property bool platformInverted: false
    onWidthChanged: layout()
    onChildrenChanged: layout()
    onVisibleChildrenChanged: layout()
    function layout() {
        var n = 0, i;
        for (i = 0; i < children.length; i++) if (children[i].visible !== false) n++;
        for (i = 0; i < children.length; i++) if (n) children[i].width = r.width / n;
    }
}
