import QtQuick 2.15
// Stand-in for the native TLS WebSocket (direct mode). The harness runs relay mode.
Item {
    signal opened
    signal message(string text)
    signal closed(int code, string reason)
    function open(url, origin) { }
    function send(text) { }
    function close(code) { }
}
