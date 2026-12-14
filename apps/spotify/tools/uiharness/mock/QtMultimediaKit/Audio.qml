import QtQuick 2.15
// Stand-in for QtMultimediaKit's Audio: "plays" for 3 s so the players can be exercised.
Item {
    enum Status { UnknownStatus, NoMedia, Loading, Loaded, Stalled, Buffering, Buffered, EndOfMedia, InvalidMedia }
    enum Error { NoError, ResourceError, FormatError, NetworkError, AccessDenied, ServiceMissing }
    property bool seekable: true
    signal error()
    property string errorString: ""
    property string source: ""
    property bool autoLoad: true
    property real volume: 1
    property bool playing: false
    property bool paused: false
    property int position: 0
    property int duration: 3000
    property int status: 0
    function play() { playing = true; paused = false; status = 6; t.start() }
    function pause() { paused = true; t.stop() }
    function stop() { playing = false; paused = false; position = 0; t.stop() }
    Timer { id: t; interval: 100; repeat: true
        onTriggered: { position += 100; if (position >= duration) { stop(); status = 7 } } }
}
