// Every request still on its way (not .pragma library: one instance, imported by main.qml only).
// A pending XMLHttpRequest that nothing in script refers to can be garbage collected, and its answer
// then never arrives: a send made just before leaving a chat page stayed "pending" for good. Holding
// each one here until it is done keeps it alive.
var live = [];

function hold(x) {
    live.push(x);
}

function release(x) {
    for (var i = 0; i < live.length; i++) {
        if (live[i] === x) {
            live.splice(i, 1);
            return;
        }
    }
}

function count() {
    return live.length;
}
