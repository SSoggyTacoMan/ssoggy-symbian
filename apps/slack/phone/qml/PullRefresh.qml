// Pull-to-refresh for a list: drag down past the top by 70 px and let go. Sits over the top
// of the list (anchor it to the list's top); the list itself is untouched.
import QtQuick 1.1
import com.nokia.symbian 1.1
import "js/theme.js" as T

Item {
    id: pr
    property variant flick                  // the ListView
    property bool busy: false               // set by the owner while it reloads
    property int threshold: 70
    property real start: -1                 // contentY when a drag began at the top, else -1
    property real pull: 0                   // furthest pull of this drag
    property real now: flick && start >= 0 ? Math.max(0, start - flick.contentY) : 0
    signal refresh

    width: parent ? parent.width : 360
    height: 44
    visible: busy || now > 6

    Connections {
        target: pr.flick
        onMovementStarted: { pr.start = pr.flick.atYBeginning ? pr.flick.contentY : -1; pr.pull = 0; }
        onContentYChanged: if (pr.start >= 0 && pr.start - pr.flick.contentY > pr.pull) pr.pull = pr.start - pr.flick.contentY
        onMovementEnded: {
            if (pr.start >= 0 && pr.pull >= pr.threshold && !pr.busy) {
                pr.busy = true;
                guard.restart();
                pr.refresh();
            }
            pr.start = -1;
            pr.pull = 0;
        }
    }
    // A reload whose answer never comes (the connection was reset meanwhile) must not
    // leave the spinner up.
    Timer { id: guard; interval: 20000; onTriggered: pr.busy = false }
    onBusyChanged: if (!busy) guard.stop()

    Row {
        anchors.centerIn: parent
        spacing: 8
        BusyIndicator {
            platformInverted: T.isLight
            visible: pr.busy
            running: pr.busy
            width: 22; height: 22
            anchors.verticalCenter: parent.verticalCenter
        }
        Image {
            visible: !pr.busy
            width: 16; height: 16
            sourceSize.width: 16; sourceSize.height: 16
            source: "images/chevron-down.png"
            rotation: pr.pull >= pr.threshold ? 180 : 0
            anchors.verticalCenter: parent.verticalCenter
        }
        Text {
            textFormat: Text.PlainText
            text: pr.busy ? "Refreshing…" : (pr.pull >= pr.threshold ? "Release to refresh" : "Pull to refresh")
            color: T.text2
            font.pixelSize: T.fontTiny
            anchors.verticalCenter: parent.verticalCenter
        }
    }
}
