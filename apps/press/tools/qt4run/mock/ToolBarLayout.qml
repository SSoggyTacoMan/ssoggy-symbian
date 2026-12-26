import QtQuick 1.1
// Belle spreads toolbar buttons over the bar.
Row {
    anchors.fill: parent
    spacing: children.length > 1 ? (width - children.length * 60) / (children.length - 1) : 0
}
