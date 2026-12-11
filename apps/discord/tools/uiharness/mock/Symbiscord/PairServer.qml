import QtQuick 2.15
// Stand-in for the native "sign in from a computer" page server.
Item {
    property bool running: false
    property string error: ""
    property string url: ""
    signal changed
    signal tokenReceived(string token)
    function start() { running = true; url = "http://127.0.0.1:8686/AB12CD"; changed() }
    function stop() { running = false; changed() }
}
