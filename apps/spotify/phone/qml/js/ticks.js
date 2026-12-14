// Tick times for one FrameMeter (not a .pragma library on purpose: every
// FrameMeter that imports it gets its own copy).

var times = [];

function reset() {
    times = [];
}

function add(t) {
    times.push(t);
}

function all() {
    return times;
}
