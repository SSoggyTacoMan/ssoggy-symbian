// Tests for phone/qml/js/framestats.js, js/ticks.js and js/motion.js (no Qt needed).
//
//     node phone/tools/test_framestats.js

"use strict";
var assert = require("assert");
var fs = require("fs");
var path = require("path");
var vm = require("vm");

function load(name) {
    var src = fs.readFileSync(path.join(__dirname, "..", "qml", "js", name), "utf8").replace(/^\.pragma library/m, "");
    var ctx = {};
    vm.createContext(ctx);
    vm.runInContext(src, ctx);
    return ctx;
}
var F = load("framestats.js");
var M = load("motion.js");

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

test("steady 20 ms ticks are 50 fps with no slow frames", function () {
    var t = [];
    for (var i = 0; i <= 50; i++)
        t.push(1000 + i * 20);
    var s = F.summarize(t, true);
    assert.equal(s.avg_fps, 50);
    assert.equal(s.worst_ms, 20);
    assert.equal(s.slow_frames, 0);
    assert.equal(s.lite, true);
});

test("one long stall shows as the worst frame and a slow frame", function () {
    var s = F.summarize([0, 16, 32, 140, 156], false);
    assert.equal(s.worst_ms, 108);
    assert.equal(s.slow_frames, 1);
    assert.equal(s.avg_fps, 25.6);
});

test("too few ticks is not a measurement", function () {
    assert.equal(F.summarize([], false).samples, 0);
    assert.equal(F.verdictText(F.summarize([5], false)), "Not measured yet.");
});

test("the verdict line names the mode", function () {
    assert.equal(F.verdictText({samples: 10, avg_fps: 31.2, worst_ms: 64, slow_frames: 2, lite: false}),
                 "31.2 fps on average, slowest frame 64 ms, 2 frames under 20 fps (full motion).");
});

test("only gaps longer than 50 ms are slow frames", function () {
    var s = F.summarize([1000, 1050, 1101, 1153], true);
    assert.strictEqual(s.samples, 4);
    assert.strictEqual(s.slow_frames, 2);
    assert.strictEqual(s.worst_ms, 52);
    assert.strictEqual(s.avg_fps, 19.6);
});

test("duplicate timestamps cannot produce infinite frame rates", function () {
    var s = F.summarize([42, 42, 42], false);
    assert.strictEqual(s.samples, 3);
    assert.strictEqual(s.avg_fps, 0);
    assert.strictEqual(s.worst_ms, 0);
    assert.strictEqual(s.slow_frames, 0);
});

test("a missing measurement has no samples or verdict", function () {
    assert.strictEqual(F.summarize(null, true).samples, 0);
    assert.strictEqual(F.verdictText(null), "Not measured yet.");
});

test("a completed Lite run is labeled in the verdict", function () {
    assert.strictEqual(F.verdictText(F.summarize([100, 150], true)),
                       "20 fps on average, slowest frame 50 ms, 0 frames under 20 fps (Lite mode).");
});

test("unset QSettings values use the supplied default", function () {
    [undefined, null, ""].forEach(function (value) {
        assert.strictEqual(M.parseFlag(value, true), true);
        assert.strictEqual(M.parseFlag(value, false), false);
    });
});

test("QSettings flags preserve explicit choices regardless of case or default", function () {
    [false, 0, "FALSE", "0", "oFf", "NO"].forEach(function (value) {
        assert.strictEqual(M.parseFlag(value, true), false, String(value));
    });
    [true, 1, "TRUE", "1", "On", "YES"].forEach(function (value) {
        assert.strictEqual(M.parseFlag(value, false), true, String(value));
    });
});

test("motion defaults to Lite and can switch both ways", function () {
    var motion = load("motion.js");
    assert.strictEqual(motion.lite, true);
    motion.setLite(false);
    assert.strictEqual(motion.lite, false);
    motion.setLite(true);
    assert.strictEqual(motion.lite, true);
});

test("starting a new measurement discards old timestamps", function () {
    var ticks = load("ticks.js");
    assert.strictEqual(ticks.all().length, 0);
    ticks.add(100);
    ticks.add(117);
    assert.strictEqual(ticks.all().join(","), "100,117");
    ticks.reset();
    assert.strictEqual(ticks.all().length, 0);
    ticks.add(900);
    assert.strictEqual(ticks.all().join(","), "900");
});

console.log(passed + " passed, " + failures + " failed");
process.exit(failures ? 1 : 0);
