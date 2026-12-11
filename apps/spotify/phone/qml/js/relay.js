.pragma library
// Talking to the relay: JSON over HTTP, shared by every screen.
//
// This is a library (one copy for the whole app), so screens call it
// directly with their callbacks. Calling a function on another QML object
// instead would pass the callback through QVariant, which drops functions.
//
// callback(error, body): error is null on success, otherwise
// {code, message, status}. The pairing token is added by the C++ network
// layer, so it never appears here.

var hub = null;   // the Store: base address, toasts, unpairing

function attach(store) {
    hub = store;
}

function url(path) {
    return hub ? hub.base + path : path;
}

function request(method, fullUrl, body, callback) {
    var xhr = new XMLHttpRequest();
    var done = false;

    function finish(error, data) {
        if (done)
            return;
        done = true;
        if (callback)
            callback(error, data);
    }

    xhr.onreadystatechange = function () {
        if (xhr.readyState !== XMLHttpRequest.DONE)
            return;
        var status = xhr.status;
        var data = null;
        if (xhr.responseText) {
            try {
                data = JSON.parse(xhr.responseText);
            } catch (e) {
                data = null;
            }
        }
        if (status >= 200 && status < 300) {
            finish(null, data);
        } else if (status === 0) {
            finish({code: "network", message: "", status: 0}, null);
        } else {
            finish({
                code: (data && data.error) || "http_" + status,
                message: (data && data.message) || "",
                status: status,
                retry: (data && data.retry_s) || 0
            }, data);
        }
    };
    xhr.open(method, fullUrl);
    if (body !== undefined && body !== null) {
        xhr.setRequestHeader("Content-Type", "application/json");
        xhr.send(JSON.stringify(body));
    } else {
        xhr.send();
    }
    return {
        abort: function () {
            done = true;
            xhr.abort();
        }
    };
}

function checked(callback) {
    return function (error, body) {
        if (error && error.code === "unpaired" && hub)
            hub.handleUnpaired();
        if (callback)
            callback(error, body);
    };
}

// GET a relay path such as "/v1/home".
function get(path, callback) {
    return request("GET", url(path), null, checked(callback));
}

// POST JSON to a relay path such as "/v1/quality".
function post(path, body, callback) {
    return request("POST", url(path), body, checked(callback));
}

// Run a player command; failures are shown as a toast.
function command(op, args, callback) {
    var body = {};
    for (var k in args || {})
        body[k] = args[k];
    body.op = op;
    return request("POST", url("/v1/cmd"), body, checked(function (error, result) {
        if (error && error.code !== "unpaired" && hub)
            hub.reportError(error.code, error.message);
        if (callback)
            callback(error, result);
    }));
}
