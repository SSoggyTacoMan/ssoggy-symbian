import QtQuick 1.1

// The background of one row in a group: only the first and the last row have round corners.
Box {
    id: tile
    property bool first: true
    property bool last: true
    property bool down: false
    property bool quiet: false
    property bool line: !last
    property int inset: ui.pad
    radius: ui.radius
    color: down ? ui.pressed : (quiet ? ui.quiet : ui.card)

    Rectangle { visible: !tile.first; width: parent.width; height: tile.radius; color: tile.color }
    Rectangle { visible: !tile.last; anchors.bottom: parent.bottom; width: parent.width; height: tile.radius; color: tile.color }
    Rectangle {
        visible: tile.line
        anchors.bottom: parent.bottom
        x: tile.inset
        width: parent.width - tile.inset
        height: 1
        color: ui.line
    }
}
