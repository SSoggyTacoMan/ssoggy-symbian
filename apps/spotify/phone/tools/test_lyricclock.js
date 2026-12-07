// Frame-by-frame tests for phone/qml/js/lyricclock.js (no Qt needed).
//
//     node phone/tools/test_lyricclock.js
//
// The QML file starts with `.pragma library`, which isn't JavaScript; it is
// blanked out and the rest run in a sandbox, as Qt would.

"use strict";
var fs = require("fs");
var path = require("path");
var vm = require("vm");

var src = fs.readFileSync(path.join(__dirname, "..", "qml", "js", "lyricclock.js"), "utf8")
    .replace(/^\.pragma library/m, "");
var C = {};
vm.createContext(C);
vm.runInContext(src, C);

var failures = 0, passed = 0;
function test(name, fn) {
    try {
        fn();
        passed++;
    } catch (e) {
        failures++;
        console.log("FAIL " + name + "\n  " + (e && e.message));
    }
}
function near(actual, expected, slack, what) {
    if (!isFinite(actual) || Math.abs(actual - expected) > slack)
        throw new Error((what || "value") + ": expected " + expected + " ± " + slack + ", got " + actual);
}
function ok(cond, what) {
    if (!cond)
        throw new Error(what);
}

// A relay that reports every `every` ms, `lag` ms late, at `rate`, starting
// at song position `start`. Frames every 100 ms. Returns displayed positions.
function run(clock, opts) {
    var now = opts.t0 || 0, end = now + opts.duration;
    var every = opts.every || 1000, lag = opts.lag || 0, rate = opts.rate || 1;
    var start = opts.start || 0, disc = opts.disc || "e0";
    var reading = null, nextReport = now, shown = [];
    for (; now <= end; now += 100) {
        if (now >= nextReport + lag) {
            var taken = nextReport;
            var pos = start + (taken - (opts.t0 || 0)) * rate;
            if (opts.corrupt && opts.corrupt(taken))
                pos += opts.corrupt(taken);
            reading = {positionMs: Math.round(pos), sampledAtMs: taken, discontinuity: disc, isPlaying: true};
            nextReport += every;
        }
        if (reading)
            shown.push({now: now, ms: clock.frame(now, reading), truth: start + (now - (opts.t0 || 0)) * rate});
    }
    return shown;
}

test("steady playback tracks the song", function () {
    var c = C.create(0);
    var shown = run(c, {duration: 10000, lag: 300});
    var last = shown[shown.length - 1];
    near(last.ms, last.truth, 60, "position after 10 s");
});

test("never moves backwards without an announced jump", function () {
    var c = C.create(0);
    // Readings jitter ±200 ms around the truth.
    var shown = run(c, {duration: 20000, lag: 150, corrupt: function (t) {
        return (t / 1000) % 2 ? 200 : -200;
    }});
    for (var i = 1; i < shown.length; i++)
        ok(shown[i].ms >= shown[i - 1].ms, "went back at " + shown[i].now + ": " + shown[i - 1].ms + " -> " + shown[i].ms);
});

test("learns a 1.5x rate", function () {
    var c = C.create(0);
    var shown = run(c, {duration: 8000, rate: 1.5});
    var last = shown[shown.length - 1];
    near(c.rate, 1.5, 0.02, "rate");
    near(last.ms, last.truth, 80, "position");
});

test("one bad reading is refused", function () {
    var c = C.create(0);
    var shown = run(c, {duration: 9000, corrupt: function (t) { return t === 5000 ? 8000 : 0; }});
    for (var i = 0; i < shown.length; i++)
        ok(Math.abs(shown[i].ms - shown[i].truth) < 400, "followed the bad reading at " + shown[i].now + ": " + shown[i].ms);
});

test("an unannounced move that two readings agree on is followed", function () {
    var c = C.create(0);
    // From 5 s on the song is 10 s further along (e.g. a seek from another app
    // before the epoch arrived).
    var shown = run(c, {duration: 9000, corrupt: function (t) { return t >= 5000 ? 10000 : 0; }});
    var last = shown[shown.length - 1];
    near(last.ms, last.truth + 10000, 100, "position after the move");
});

test("an announced seek back is taken", function () {
    var c = C.create(0);
    run(c, {duration: 30000});
    var shown = run(c, {t0: 30100, duration: 2000, start: 5000, disc: "e1"});
    var last = shown[shown.length - 1];
    near(last.ms, last.truth, 60, "after seek");
    ok(shown[0].ms < 30000, "first frame after seek should not stay at 30 s");
});

test("a near announced jump glides instead of snapping", function () {
    var c = C.create(0);
    run(c, {duration: 10000});
    // Seek 1 s back: well inside GLIDE_MAX_MS.
    var shown = run(c, {t0: 10100, duration: 1000, start: 9100, disc: "e1"});
    ok(shown[0].ms > shown[0].truth, "first frame should still be easing from the old spot");
    near(shown[shown.length - 1].ms, shown[shown.length - 1].truth, 30, "landed");
});

test("pause holds the position", function () {
    var c = C.create(0);
    run(c, {duration: 5000});
    var paused = {positionMs: 5050, sampledAtMs: 5100, discontinuity: "e0", isPlaying: false};
    var a = c.frame(5200, paused);
    var b = c.frame(9000, paused);
    ok(a === b, "moved while paused: " + a + " -> " + b);
});

test("resume after pause starts from the held spot", function () {
    var c = C.create(0);
    run(c, {duration: 5000});
    c.frame(5200, {positionMs: 5050, sampledAtMs: 5100, discontinuity: "e0", isPlaying: false});
    var shown = run(c, {t0: 20000, duration: 3000, start: 5050});
    near(shown[shown.length - 1].ms, shown[shown.length - 1].truth, 60, "after resume");
});

test("a seek while paused takes effect immediately and stays put", function () {
    var c = C.create(0);
    run(c, {duration: 5000});
    var paused = {positionMs: 2000, sampledAtMs: 5100, discontinuity: "e1", isPlaying: false};
    near(c.frame(5200, paused), 2000, 0, "paused seek");
    near(c.frame(9000, paused), 2000, 0, "still paused");
});

test("an old report cannot steer playback away from a newer sample", function () {
    var c = C.create(0);
    run(c, {duration: 5000, start: 10000});
    var stale = {positionMs: 4800, sampledAtMs: 4800, discontinuity: "e0", isPlaying: true};
    near(c.frame(5100, stale), 15100, 0, "first late report");
    stale = {positionMs: 4900, sampledAtMs: 4900, discontinuity: "e0", isPlaying: true};
    c.frame(5200, stale);
    near(c.frame(5500, stale), 15500, 0, "after two agreeing late reports");
});

test("an announced seek can use a sample older than the last anchor", function () {
    var c = C.create(0);
    run(c, {duration: 5000, start: 10000});
    var seek = {positionMs: 2000, sampledAtMs: 4900, discontinuity: "e1", isPlaying: true};
    near(c.frame(5100, seek), 2200, 0, "seek position projected to this frame");
});

test("a future timestamp is treated as a sample taken now", function () {
    var c = C.create(0);
    var reading = {positionMs: 2000, sampledAtMs: 1500, discontinuity: "e0", isPlaying: true};
    near(c.frame(1000, reading), 2000, 0, "first frame");
    near(c.frame(1200, reading), 2200, 0, "advance from arrival time");
});

test("resuming from a paused sample does not extrapolate through the pause", function () {
    var c = C.create(0);
    c.frame(1000, {positionMs: 3000, sampledAtMs: 1000, discontinuity: "e0", isPlaying: false});
    var resumed = {positionMs: 3000, sampledAtMs: 1000, discontinuity: "e0", isPlaying: true};
    near(c.frame(10000, resumed), 3000, 0, "position on resume");
    near(c.frame(10200, resumed), 3200, 0, "progress after resume");
});

test("currentIndex favors the last line at a shared timestamp", function () {
    var lines = [{t: 500}, {t: 1000}, {t: 1000}, {t: 1500}];
    near(C.currentIndex(lines, 999), 0, 0, "before the shared timestamp");
    near(C.currentIndex(lines, 1000), 2, 0, "at the shared timestamp");
});

test("currentIndex picks the last passed line", function () {
    var lines = [{t: 0}, {t: 1000}, {t: 2000}, {t: 5000}];
    ok(C.currentIndex(lines, -1) === -1, "before first");
    ok(C.currentIndex(lines, 0) === 0, "at first");
    ok(C.currentIndex(lines, 1999) === 1, "inside second");
    ok(C.currentIndex(lines, 2000) === 2, "on a stamp");
    ok(C.currentIndex(lines, 99999) === 3, "after last");
    ok(C.currentIndex([], 10) === -1, "empty");
});

test("scrollLead stays within 350-500 ms", function () {
    var lines = [{t: 0}, {t: 200}, {t: 5000}];
    ok(C.scrollLead(lines, 0) === 350, "short slot");
    ok(C.scrollLead(lines, 1) === 500, "long slot");
    ok(C.scrollLead(lines, 2) === 350, "last line");
    ok(C.scrollLead(lines, -1) === 350, "before first");
});

console.log(passed + " passed, " + failures + " failed");
process.exit(failures ? 1 : 0);
