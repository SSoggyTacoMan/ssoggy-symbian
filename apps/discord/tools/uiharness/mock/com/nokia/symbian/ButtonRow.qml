import QtQuick 2.15
// Stand-in for Belle's ButtonRow: a horizontal row of exclusive buttons.
Row {
    property int currentIndex: -1
    property bool exclusive: true
    signal clicked(int index)
    onChildrenChanged: { }
    Component.onCompleted: {
        for (var i = 0; i < children.length; i++) {
            var c = children[i];
            if (c.clicked !== undefined) { /* keep */ }
        }
    }
    // Buttons set checked themselves; ButtonRow just lays them out.
    default property alias content: rowChildren.data
    property alias rowChildren: rowChildren
    Row { id: rowChildren; anchors.fill: parent }
}
