// Frames per second and the longest wait between two, for the performance pass on the phone (H6).
// It moves a dot so that there is always something to draw; a busy phone moves it less often.
import QtQuick 1.1
import "../js/strings.js" as S
import "../js/theme.js" as T

Rectangle {
    id: meter
    property int fps: 0
    property int gap: 0
    property int frames: 0
    property int longest: 0
    property variant since: 0       // milliseconds: a real would be a 32-bit float on the phone
    property variant last: 0

    function frame() {
        var now = new Date().getTime();
        if (!last) {
            since = last = now;
            return;
        }
        longest = Math.max(longest, now - last);
        last = now;
        frames++;
        if (now - since >= 1000) {
            fps = Math.round(frames * 1000 / (now - since));
            gap = longest;
            frames = longest = 0;
            since = now;
        }
    }

    width: words.width + 30
    height: 24
    radius: 4
    color: "#E0000000"

    Rectangle {
        width: 6; height: 6
        y: 9
        radius: 3
        color: T.accent
        onXChanged: meter.frame()
        NumberAnimation on x { from: 4; to: 12; duration: 1000; loops: Animation.Infinite }
    }
    PlainText {
        id: words
        anchors { left: parent.left; leftMargin: 22; verticalCenter: parent.verticalCenter }
        elide: Text.ElideNone
        text: S.meterText(meter.fps, meter.gap)
        font.pixelSize: T.tiny
    }
}
