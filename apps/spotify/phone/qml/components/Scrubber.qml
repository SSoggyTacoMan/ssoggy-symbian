// The song position bar. Drag or tap to pick a spot; it seeks on release
// and holds the chosen spot until the relay confirms it.
import QtQuick 1.1

Item {
    id: bar
    property int value: 0        // ms
    property int maximum: 0      // ms
    property bool dragging: mouse.pressed
    property int dragValue: 0
    property int held: -1        // last chosen spot, until the relay catches up
    signal seek(int ms)

    property int shown: dragging ? dragValue : (held >= 0 ? held : value)
    property real fraction: maximum > 0 ? Math.max(0, Math.min(1, shown / maximum)) : 0

    height: 28

    function valueAt(x) {
        return Math.round(Math.max(0, Math.min(1, x / width)) * maximum);
    }

    Rectangle {
        id: groove
        width: parent.width
        height: 4
        radius: 2
        anchors.verticalCenter: parent.verticalCenter
        color: "#4d4d4d"
    }

    Rectangle {
        height: 4
        radius: 2
        anchors.verticalCenter: parent.verticalCenter
        width: Math.max(4, bar.fraction * bar.width)
        color: bar.dragging ? "#1db954" : "#ffffff"
    }

    Rectangle {
        id: knob
        width: 14
        height: 14
        radius: 7
        color: "#ffffff"
        anchors.verticalCenter: parent.verticalCenter
        x: bar.fraction * bar.width - width / 2
        scale: bar.dragging ? 1.4 : 1
        visible: bar.maximum > 0

        Behavior on scale { NumberAnimation { duration: 100 } }
    }

    MouseArea {
        id: mouse
        anchors.fill: parent
        anchors.topMargin: -12
        anchors.bottomMargin: -12
        enabled: bar.maximum > 0
        onPressed: bar.dragValue = bar.valueAt(mouse.x)
        onPositionChanged: bar.dragValue = bar.valueAt(mouse.x)
        onReleased: {
            bar.held = bar.dragValue;
            holdTimer.restart();
            bar.seek(bar.dragValue);
        }
    }

    // Drop the held spot once the real position is close, or after 3 s.
    onValueChanged: if (held >= 0 && Math.abs(value - held) < 2000) held = -1
    Timer {
        id: holdTimer
        interval: 3000
        onTriggered: bar.held = -1
    }
}
