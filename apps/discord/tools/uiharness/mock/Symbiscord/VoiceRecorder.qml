import QtQuick 2.15
// Stand-in for the native recorder: stop() "records" for the elapsed time and emits finished.
Item {
    property bool recording: false
    property int seconds: 0
    property string error: ""
    signal changed
    signal finished(string path, int ms)
    signal failed
    property int _t0: 0
    function start() { recording = true; _t0 = Date.now(); changed() }
    function stop() { recording = false; var ms = Date.now() - _t0; seconds = Math.round(ms / 1000); changed(); finished("harness-rec.wav", ms) }
    function cancel() { recording = false; changed() }
}
