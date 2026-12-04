// The one in-flight request of a component, so it can be cancelled.
// Not a library: every component that imports this gets its own copy.
var request = null;

function set(r) {
    request = r;
}

function clear() {
    request = null;
}

function abort() {
    if (request && request.abort)
        request.abort();
    request = null;
}
