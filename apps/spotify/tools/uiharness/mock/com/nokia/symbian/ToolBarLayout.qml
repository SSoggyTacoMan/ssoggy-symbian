import QtQuick 2.15
// Belle spreads toolbar buttons: first at the left edge, last at the right, the rest evenly.
Row {
    anchors.fill: parent
    // Row positions only visible children with a nonzero width; count and
    // measure exactly those, so a zero-width child cannot eat a spacing slot.
    property int shown: { var n = 0; for (var i = 0; i < children.length; i++) if (children[i].visible && children[i].width > 0) n++; return n; }
    property real totalWidth: { var w = 0; for (var i = 0; i < children.length; i++) if (children[i].visible && children[i].width > 0) w += children[i].width; return w; }
    spacing: shown > 1 ? (width - totalWidth) / (shown - 1) : 0
}
