// Per-window state for the long-poll (not .pragma library: one instance, imported by main.qml only).
var xhr = null;
var watchdogFired = false;

function setXhr(x) { xhr = x; watchdogFired = false; }
function abortStale() {
    if (xhr) {
        watchdogFired = true;
        xhr.abort();
    }
}
function wasStale() { return watchdogFired; }
