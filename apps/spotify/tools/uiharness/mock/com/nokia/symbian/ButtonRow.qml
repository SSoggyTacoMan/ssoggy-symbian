import QtQuick 2.15
// ButtonRow: buttons side by side, equal widths; `exclusive` is kept by the app's own `checked` bindings.
Row {
    id: r
    property bool exclusive: true
    property var checkedButton: null
    property bool platformInverted: false
    onWidthChanged: layout()
    onChildrenChanged: layout()
    function layout() {
        var n = 0, i;
        for (i = 0; i < children.length; i++) if (children[i].visible !== false) n++;
        for (i = 0; i < children.length; i++) if (n) children[i].width = r.width / n;
    }
}
