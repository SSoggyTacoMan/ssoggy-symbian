// Frame meter (quality plan S4): slides a full-width panel across and back,
// the motion BitChord's D2 page slide would use, while a 16 ms Timer notes
// when it actually fires. A busy UI thread fires it late, so the gaps give
// average fps and the worst frame (js/framestats.js). Numbers from a desktop
// mean nothing; only the N8's count (docs/HARDWARE.md, row M-frames).
import QtQuick 1.1
import "../js/framestats.js" as FrameStats
import "../js/ticks.js" as Ticks

Item {
    id: meter
    property bool lite: false
    property int durationMs: 3000
    property bool measuring: false
    property variant result: null
    signal finished(variant stats)

    clip: true

    function start() {
        if (measuring)
            return;
        Ticks.reset();
        measuring = true;
        slide.start();
    }

    function stop() {
        if (!measuring)
            return;
        // Closing tick before the Timer stops, unless one just fired in the
        // same millisecond: the last gap is part of the measurement.
        var stopped = new Date().getTime();
        var ticks = Ticks.all();
        if (ticks.length === 0 || stopped > ticks[ticks.length - 1])
            Ticks.add(stopped);
        measuring = false;
        slide.stop();
        panel.x = -meter.width;
        result = FrameStats.summarize(Ticks.all(), lite);
        finished(result);
    }

    Rectangle {
        anchors.fill: parent
        color: "#181818"
    }

    // The page stand-in: a full-size panel with a cover-sized block and text
    // rows, about what a real page repaints while it slides.
    Rectangle {
        id: panel
        width: meter.width
        height: meter.height
        x: -meter.width
        color: "#282828"

        Rectangle {
            x: 12
            y: 12
            width: Math.min(parent.height - 24, 96)
            height: width
            color: "#1db954"
        }
        Column {
            x: 120
            y: 16
            spacing: 8
            Repeater {
                model: 3
                Rectangle { width: 160 - index * 30; height: 12; radius: 6; color: "#535353" }
            }
        }
    }

    Timer {
        interval: 16
        repeat: true
        running: meter.measuring
        triggeredOnStart: true
        onTriggered: Ticks.add(new Date().getTime())
    }

    SequentialAnimation {
        id: slide
        NumberAnimation { target: panel; property: "x"; from: -meter.width; to: 0; duration: meter.durationMs / 2 }
        NumberAnimation { target: panel; property: "x"; from: 0; to: meter.width; duration: meter.durationMs / 2 }
        ScriptAction { script: meter.stop() }
    }
}
