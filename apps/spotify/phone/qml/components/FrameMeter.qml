// The frame meter (quality plan 4.3): measures whether the N8 can animate the UI
// at a decent rate. A bar sweeps left and right while a 16 ms Timer counts ticks;
// each tick is one frame the UI got to draw. Reports average fps and the worst
// single frame (ms) when done. This component must animate even in Lite mode —
// it is the instrument, not decoration — so qmlcheck exempts it by name.
import QtQuick 1.1

Item {
    id: meter
    property bool running: false
    property real seconds: 10
    property int frames: 0
    property variant startedAt: 0   // ms; variant, qreal is float32 on ARM
    property real lastTick: 0
    property real worstMs: 0
    signal done(real avgFps, real worstMs)

    function start() {
        frames = 0;
        worstMs = 0;
        lastTick = 0;
        startedAt = new Date().getTime();
        slide.restart();
        timer.restart();
        running = true;
    }

    function stop() {
        running = false;
        timer.stop();
        slide.stop();
    }

    // The measured animation: a bar sweeping the width and back.
    Rectangle {
        id: bar
        width: 60
        height: 24
        radius: 4
        color: "#1db954"
    }

    SequentialAnimation {
        id: slide
        loops: Animation.Infinite
        NumberAnimation { target: bar; property: "x"; from: 0; to: Math.max(0, meter.width - bar.width)
                         duration: 1200; easing.type: Easing.InOutSine }
        NumberAnimation { target: bar; property: "x"; to: 0; duration: 1200; easing.type: Easing.InOutSine }
    }

    Timer {
        id: timer
        interval: 16          // one 60 fps frame
        repeat: true
        onTriggered: {
            var t = new Date().getTime();
            if (meter.lastTick > 0) {
                var gap = t - meter.lastTick;
                if (gap > meter.worstMs)
                    meter.worstMs = gap;
            }
            meter.lastTick = t;
            meter.frames++;
            if (t - meter.startedAt >= meter.seconds * 1000) {
                var elapsed = t - meter.startedAt;
                meter.stop();
                meter.done(meter.frames * 1000 / elapsed, meter.worstMs);
            }
        }
    }
}
