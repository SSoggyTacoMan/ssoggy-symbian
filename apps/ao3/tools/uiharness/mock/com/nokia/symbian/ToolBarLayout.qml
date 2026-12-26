import QtQuick 2.15
// Belle spreads toolbar buttons: first at the left edge, last at the right, the rest evenly.
Row {
    anchors.fill: parent
    property int shown: { var n = 0; for (var i = 0; i < children.length; i++) if (children[i].visible) n++; return n; }
    property real used: { var w = 0; for (var i = 0; i < children.length; i++) if (children[i].visible) w += children[i].width; return w; }
    spacing: shown > 1 ? (width - used) / (shown - 1) : 0
}
