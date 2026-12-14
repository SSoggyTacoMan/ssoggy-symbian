// Tests for phone/qml/js/relay.js request(): the 15 s timeout, the status-0
// answer it gives, and the timeoutMs=0 opt-out the long-poll uses.
//
//     node phone/tools/test_relay.js

"use strict";
var fs = require("fs");
var path = require("path");
var vm = require("vm");

var src = fs.readFileSync(path.join(__dirname, "..", "qml", "js", "relay.js"), "utf8")
    .replace(/^\.pragma library/m, "");

// --- mocks ---------------------------------------------------------------
var xhrs = [];
function FakeXHR() {
    this.readyState = 0;
    this.status = 0;
    this.responseText = "";
    this.aborted = false;
    xhrs.push(this);
}
FakeXHR.prototype.open = function (method, url) { this.method = method; this.url = url; };
FakeXHR.prototype.setRequestHeader = function () {};
FakeXHR.prototype.send = function (body) { this.body = body; };
FakeXHR.DONE = 4;  // the constant relay.js compares readyState against
FakeXHR.prototype.abort = function () {
    this.aborted = true;
    this.readyState = 4;       // Qt fires onreadystatechange with status 0
    this.status = 0;
    if (this.onreadystatechange) this.onreadystatechange();
};
// test helper: the server answers
function respond(xhr, status, obj) {
    xhr.readyState = 4;
    xhr.status = status;
    xhr.responseText = obj === undefined ? "" : JSON.stringify(obj);
    if (xhr.onreadystatechange) xhr.onreadystatechange();
}

var timers = [];
var hub = {
    base: "http://relay",
    timeout: function (ms, fn) {
        var t = { ms: ms, fn: fn, stopped: false,
                  stop: function () { this.stopped = true; } };
        timers.push(t);
        return t;
    }
};

var sandbox = { XMLHttpRequest: FakeXHR, console: console };
vm.createContext(sandbox);
vm.runInContext(src, sandbox);
var Relay = sandbox;
Relay.attach(hub);

var failures = 0, passed = 0;
function check(name, ok) {
    if (ok) passed++;
    else { failures++; console.log("FAIL " + name); }
}

// --- a normal answer ------------------------------------------------------
var got = null;
var h = Relay.request("GET", "http://relay/v1/home", null, function (err, body) { got = [err, body]; });
check("no timer before any answer fires", timers.length === 1 && timers[0].ms === 15000);
respond(xhrs[0], 200, {ok: true});
check("200 -> callback(null, body)", got && got[0] === null && got[1] && got[1].ok === true);
check("timer stopped after the answer", timers[0].stopped);

// --- the timeout aborts and answers exactly once ---------------------------
got = null;
timers = [];
Relay.request("GET", "http://relay/v1/devices", null, function (err, body) { got = got || [err, body]; });
timers[0].fn();  // 15 s pass, relay dead
check("timeout aborts the xhr", xhrs[1].aborted);
check("timeout answers network/0", got && got[0] && got[0].code === "network" && got[0].status === 0);
respond(xhrs[1], 200, {ok: true});  // a late answer must not fire the callback again
check("callback fired exactly once", got[0] && got[0].code === "network");

// --- HTTP error shape -----------------------------------------------------
got = null;
timers = [];
Relay.request("GET", "http://relay/v1/queue", null, function (err, body) { got = [err, body]; });
respond(xhrs[2], 429, {error: "rate_limited", message: "slow down"});
check("429 -> error code from the body", got && got[0].code === "rate_limited" && got[0].status === 429);

// --- timeoutMs 0: the long-poll gets no client timer ----------------------
timers = [];
Relay.request("GET", "http://relay/v1/state?wait=25", null, function () {}, 0);
check("timeoutMs 0 creates no timer", timers.length === 0);

// --- an explicit timeout is honoured ---------------------------------------
timers = [];
Relay.request("POST", "http://relay/v1/cmd", {op: "pause"}, function () {}, 30000);
check("explicit timeoutMs wins", timers.length === 1 && timers[0].ms === 30000);

// --- the returned handle aborts ------------------------------------------
var calls = 0;
h = Relay.request("GET", "http://relay/v1/saved", null, function () { calls++; });
h.abort();
check("abort() silences the callback", calls === 0 && xhrs[xhrs.length - 1].aborted);

console.log(passed + " passed, " + failures + " failed");
process.exit(failures ? 1 : 0);
