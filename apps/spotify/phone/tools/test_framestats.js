// Tests for phone/qml/js/framestats.js and js/motion.js (no Qt needed).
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

test("lite flag parsing from QSettings values", function () {
    assert.equal(M.parseFlag(undefined, true), true);
    assert.equal(M.parseFlag("false", true), false);
    assert.equal(M.parseFlag("0", true), false);
    assert.equal(M.parseFlag(false, true), false);
    assert.equal(M.parseFlag("true", false), true);
    assert.equal(M.parseFlag(1, false), true);
});

console.log(passed + " passed, " + failures + " failed");
process.exit(failures ? 1 : 0);
