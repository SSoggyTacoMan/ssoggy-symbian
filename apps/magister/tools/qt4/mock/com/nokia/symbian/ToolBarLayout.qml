import QtQuick 1.1
// Belle spreads toolbar buttons: first at the left edge, last at the right, the rest evenly.
Row {
    anchors.fill: parent
    property int shown: count()
    function count() { var n = 0; for (var i = 0; i < children.length; i++) if (children[i].visible) n++; return n; }
    // As Nokia's own ToolBarLayout.qml does: a child gets its implicitWidth, which is 0 for an Item that sets only width.
    Component.onCompleted: { for (var i = 0; i < children.length; i++) children[i].width = children[i].implicitWidth; }
    spacing: shown > 1 ? (width - shown * 60) / (shown - 1) : 0
}
