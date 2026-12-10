// Tests for phone/qml/js/quality.js (no Qt needed).
//
//     node phone/tools/test_quality.js

"use strict";
var assert = require("assert");
var fs = require("fs");
var path = require("path");
var vm = require("vm");

var src = fs.readFileSync(path.join(__dirname, "..", "qml", "js", "quality.js"), "utf8")
    .replace(/^\.pragma library/m, "");
var Q = {};
vm.createContext(Q);
vm.runInContext(src, Q);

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
function pick(q, remote, pcm, mp3) {
    var c = Q.choose(q, remote, pcm === undefined ? true : pcm, mp3 === undefined ? true : mp3);
    return c.fmt + " " + c.kbps;
}

test("same choices as the relay's quality.resolve", function () {
    assert.equal(pick("auto", false), "pcm 1411");
    assert.equal(pick("auto", true), "mp3 160");
    assert.equal(pick("high", false), "pcm 1411");
    assert.equal(pick("high", true), "mp3 320");
    assert.equal(pick("low", false), "mp3 128");
    assert.equal(pick("low", true), "mp3 128");
});

test("a build without PCM falls back to MP3", function () {
    assert.equal(pick("auto", false, false), "mp3 160");
});

test("without the local proxy, HTTPS can only do PCM", function () {
    assert.equal(pick("low", true, true, false), "pcm 1411");
});

test("the estimate is one plain sentence", function () {
    assert.equal(Q.describe(Q.choose("auto", true, true, true)), "160 kbit/s MP3, about 72 MB per hour.");
    assert.equal(Q.describe(Q.choose("auto", false, true, true)), "CD-quality PCM, about 635 MB per hour.");
});

test("the old format setting becomes a quality", function () {
    assert.equal(Q.fromOldFormat("", "mp3"), "low");
    assert.equal(Q.fromOldFormat(undefined, "pcm"), "auto");
    assert.equal(Q.fromOldFormat("high", "mp3"), "high");
    assert.equal(Q.fromOldFormat("bogus", "pcm"), "auto");
});

console.log(passed + " passed, " + failures + " failed");
process.exit(failures ? 1 : 0);
