// Tests for phone/qml/js/phonetest.js, the Phone test page's summary (no Qt needed).
//
//     node phone/tools/test_phonetest.js

"use strict";
var assert = require("assert");
var fs = require("fs");
var path = require("path");
var vm = require("vm");

var src = fs.readFileSync(path.join(__dirname, "..", "qml", "js", "phonetest.js"), "utf8")
    .replace(/^\.pragma library/m, "");
var P = {};
vm.createContext(P);
vm.runInContext(src, P);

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

test("nothing tested says so on every line", function () {
    var lines = P.summaryLines({app: "1.4.0", qt: "4.7.4", ssl: true});
    assert.equal(lines[0], "Symspot 1.4.0 · Qt 4.7.4 · SSL yes");
    assert.deepEqual(lines.slice(1), ["HTTPS: not tested", "Sound: not tested", "Keys: not tested", "Frames: not measured"]);
});

test("a TLS failure keeps its reason", function () {
    assert.equal(P.tlsLine({error: "no SSL"}), "HTTPS: failed (no SSL)");
    assert.equal(P.tlsLine({protocol: "TLSv1", cipher: "AES128-SHA", ms: 840}), "HTTPS: TLSv1 AES128-SHA 840 ms");
});

test("a sound run shows time, stalls, underruns and the median skip", function () {
    var line = P.runLine({fmt: "pcm", minutes: 30, played_s: 1799, stalls: 1, underruns: 3, skips_ms: [900, 300, 600, 1200],
                          end: "finished"});
    assert.equal(line, "PCM 29:59 of 30 min, 1 stalls, 3 underruns, skip 750 ms");
});

test("MP3 has no underrun count and an early end is named", function () {
    var line = P.runLine({fmt: "mp3", minutes: 10, played_s: 61, stalls: 0, underruns: null, skips_ms: [], end: "Back pressed"});
    assert.equal(line, "MP3 1:01 of 10 min, 0 stalls (Back pressed)");
});

test("only the last three sound runs fit on the screen", function () {
    var runs = [];
    for (var i = 0; i < 5; i++)
        runs.push({fmt: "pcm", minutes: i + 1, played_s: 60, stalls: 0});
    var lines = P.summaryLines({audio: runs});
    assert.equal(lines.filter(function (l) { return l.indexOf("PCM") === 0; }).length, 3);
    assert.ok(lines[2].indexOf("of 3 min") > 0);
});

test("keys and frames", function () {
    assert.equal(P.keysLine({available: false}), "Keys: not available in this build");
    assert.equal(P.keysLine({available: true, volume_up: 2, next: 1}), "Keys: vol+ 2, vol- 0, play 0, next 1, prev 0");
    assert.equal(P.frameLine({samples: 120, avg_fps: 27.5, worst_ms: 90, lite: true}),
                 "Frames: 27.5 fps average, worst 90 ms (Lite mode)");
});

// S5: relay health lines.
var st = {version: "0.4.0", canary: {librespot: "broken", detail: "no sound for 25 s"},
          tools: {librespot: "librespot 0.8.0", ffmpeg: "ffmpeg 7"},
          quota: {web_api_calls: 12, last_limited_ms: 0}, disk_free_mb: 900};

test("relay not checked yet says so", function () {
    assert.equal(P.relayLines(null)[0], "Relay: not checked");
});

test("relay error is shown as is", function () {
    assert.equal(P.relayLines({error: "Can't reach the relay."})[0], "Relay: Can't reach the relay.");
});

test("relay health lines", function () {
    var rl = P.relayLines(st);
    assert.equal(rl[0], "Relay 0.4.0 · player broken (no sound for 25 s)");
    assert.ok(rl[1].indexOf("librespot 0.8.0") >= 0);
    assert.equal(rl[2], "Spotify: 12 calls · never limited");
    assert.equal(rl[3], "Relay disk free: 900 MB");
});

test("a used-up quota is named", function () {
    var q = {quota: {last_limited_ms: 1765400000000, last_limited_reason: "QUOTA_EXCEEDED"}};
    assert.ok(P.relayLines(q)[2].indexOf("quota used up") >= 0);
});

test("summary carries the relay line", function () {
    assert.ok(P.summaryLines({relay_status: st}).join("\n").indexOf("player broken") >= 0);
});

console.log(passed + " passed, " + failures + " failed");
process.exit(failures ? 1 : 0);
