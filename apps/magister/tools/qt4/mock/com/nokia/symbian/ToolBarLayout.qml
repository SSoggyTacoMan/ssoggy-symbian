import QtQuick 1.1
// Belle spreads toolbar buttons: first at the left edge, last at the right, the rest evenly.
Row {
    anchors.fill: parent
    property int shown: count()
    function count() { var n = 0; for (var i = 0; i < children.length; i++) if (children[i].visible) n++; return n; }
    spacing: shown > 1 ? (width - shown * 60) / (shown - 1) : 0
}
