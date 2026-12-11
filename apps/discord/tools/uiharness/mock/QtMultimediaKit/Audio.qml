import QtQuick 2.15
// Stand-in for QtMultimediaKit's Audio: "plays" for 3 s so the voice-note UI can be exercised.
Item {
    property string source: ""
    property bool autoLoad: true
    property real volume: 1
    property bool playing: false
    property bool paused: false
    property int position: 0
    property int duration: 3000
    property int status: 0
    property string errorString: ""
    signal error
    function play() { playing = true; paused = false; status = 6; t.start() }
    function pause() { paused = true; t.stop() }
    function stop() { playing = false; paused = false; position = 0; t.stop() }
    Timer { id: t; interval: 100; repeat: true
        onTriggered: { position += 100; if (position >= duration) { stop(); status = 7 } } }
}
