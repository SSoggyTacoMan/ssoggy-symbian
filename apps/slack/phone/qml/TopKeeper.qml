// Keeps a list at its top while it fills and its header grows, until the finger moves it.
// Qt Quick otherwise leaves the top of a header that grew (or arrived before the rows) above
// the view. Call settle() from the header's onHeightChanged.
import QtQuick 1.1

Item {
    id: keeper
    property Item view
    property bool moved: false

    function settle() {
        if (!moved && view)
            timer.restart();
    }

    Connections {
        target: keeper.view
        onMovementStarted: keeper.moved = true
        onCountChanged: {
            if (keeper.view.count === 0)
                keeper.moved = false;   // a new list starts at its top again
            else
                keeper.settle();
        }
    }

    Timer {
        id: timer
        interval: 1   // 0 fires inside restart() on Qt 4, laying out once per row
        onTriggered: keeper.view.positionViewAtBeginning()
    }
}
