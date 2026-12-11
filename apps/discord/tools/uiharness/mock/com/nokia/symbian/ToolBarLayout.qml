import QtQuick 2.15
Row {
    anchors.fill: parent
    spacing: (width - children.length * 72) / Math.max(1, children.length - 1)
}
