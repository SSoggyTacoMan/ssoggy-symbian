// The only file that uses XMLHttpRequest. Not a .pragma library on purpose: Qt 4.7 looks up the
// QML context of the calling script when a request is opened.

var TIMEOUT = 15000;        // every request, so no screen waits for ever
var TIMEOUT_ADD = 45000;    // adding a feed: the relay fetches it first, maybe after a web page
var TIMEOUT_POLL = 32000;   // the relay holds a long-poll for 25 s

// Send one request. cb(result) is called once: {ok, status, data, code, message}. status 0 means no answer.
//   opts: {base, token, method, path, body, timeout, later, texts}
//   later(ms, fn) is a one-shot timer that returns {cancel()}; texts are js/strings.js
// Returns {abort()}; after an abort cb is not called.
function send(opts, cb) {
    var xhr = new XMLHttpRequest(), over = false, timer = null;
    function finish(status, text) {
        if (over)
            return;
        over = true;
        if (timer)
            timer.cancel();
        if (cb)
            cb(result(status, text, opts.texts));
    }
    // Qt 4 loses an error answer at the end: after a 400 the status is 0 and the text gone, after a 403 or
    // 404 the text is gone. So what was there while it came in is kept.
    var errorStatus = 0, errorText = "";
    xhr.onreadystatechange = function () {
        if (xhr.readyState === 4) {
            finish(xhr.status || errorStatus, xhr.responseText || errorText);
        } else if (xhr.readyState >= 2 && xhr.status >= 400) {
            errorStatus = xhr.status;
            errorText = xhr.responseText || errorText;
        }
    };
    xhr.open(opts.method, opts.base + "/api/v1" + opts.path);
    if (opts.token)
        xhr.setRequestHeader("Authorization", "Bearer " + opts.token);
    timer = opts.later(opts.timeout || TIMEOUT, function () {
        timer = null;
        finish(0, "");
        xhr.abort();
    });
    if (opts.body !== undefined && opts.body !== null) {
        xhr.setRequestHeader("Content-Type", "application/json");
        xhr.send(JSON.stringify(opts.body));
    } else {
        xhr.send();
    }
    return { abort: function () {
        if (over)
            return;
        over = true;
        if (timer)
            timer.cancel();
        xhr.abort();
    } };
}

// The answer in one shape, with a Dutch message for everything that went wrong.
function result(status, text, texts) {
    var data = null, bad = false;
    if (text) {
        try { data = JSON.parse(text); } catch (e) { bad = true; }
    }
    var r = { ok: status >= 200 && status < 300 && !bad, status: status, data: data, code: "", message: "" };
    if (r.ok)
        return r;
    if (!status) {
        r.code = "offline";
        r.message = texts.errOffline;
    } else if (data && data.error && data.error.message) {
        r.code = data.error.code || "";
        r.message = data.error.message;
    } else if (status >= 200 && status < 300) {
        r.code = "bad_answer";
        r.message = texts.errAnswer;
    } else {
        r.code = "server";
        r.message = texts.errServer + " (" + status + ").";
    }
    return r;
}

function query(params) {
    var parts = [];
    for (var k in params)
        if (params[k] !== undefined && params[k] !== null && params[k] !== "")
            parts.push(k + "=" + encodeURIComponent(params[k]));
    return parts.length ? "?" + parts.join("&") : "";
}
