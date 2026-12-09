// The outbox's request in flight (not .pragma library: imported by Outbox.qml only), so a send that
// never answers can be aborted. Aborting frees its connection: Qt opens at most six per server, and
// the long-poll and picture loads use the others.
var xhr = null;

function set(x) { xhr = x; }
function abort() {
    var x = xhr;
    xhr = null;
    if (x)
        x.abort();
}
