import QtQuick 1.1
import "js/Store.js" as Store

// Three dots bouncing one after another: the "typing..." animation.
Row {
    id: dots
    property color color: app.green
    property bool running: visible
    spacing: 3

    Repeater {
        model: 3
        Rectangle {
            id: dot
            width: 5
            height: 5
            radius: 2.5
            smooth: true
            color: dots.color
            opacity: 0.35
            SequentialAnimation on opacity {
                running: dots.running && !Store.liteMode()
                loops: Animation.Infinite
                PauseAnimation { duration: index * 160 }
                NumberAnimation { to: 1; duration: 240 }
                NumberAnimation { to: 0.35; duration: 240 }
                PauseAnimation { duration: (2 - index) * 160 + 200 }
            }
        }
    }
}
