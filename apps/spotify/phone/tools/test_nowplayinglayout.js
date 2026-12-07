// Tests for phone/qml/js/nowplayinglayout.js, Now Playing's portrait and
// landscape layout (no Qt needed).
//
//     node phone/tools/test_nowplayinglayout.js
//
// The QML file starts with `.pragma library`, which isn't JavaScript; it is
// blanked out and the rest run in a sandbox, as Qt would.

"use strict";
var fs = require("fs");
var path = require("path");
var vm = require("vm");

var src = fs.readFileSync(path.join(__dirname, "..", "qml", "js", "nowplayinglayout.js"), "utf8")
    .replace(/^\.pragma library/m, "");
var L = {};
vm.createContext(L);
vm.runInContext(src, L);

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
function eq(actual, expected, what) {
    if (actual !== expected)
        throw new Error((what || "value") + ": expected " + expected + ", got " + actual);
}
function ok(cond, what) {
    if (!cond)
        throw new Error(what);
}

// The N8's page area, between the status bar and the toolbar. The bars'
// heights differ a little by orientation and theme, so landscape is checked
// over a range of heights round the real one.
var PORTRAIT = {w: 360, h: 562};
var LANDSCAPE_HEIGHTS = [260, 270, 282, 290, 300, 320];
var SIDE = 24;                 // the column's right (and portrait left) margin
var PORTRAIT_COLUMN = 360 - 2 * SIDE;   // what the controls were laid out for (MIN_COLUMN)

// The column's width once its margins are in, as the QML anchors give it.
function columnWidth(w, h) {
    return w - L.columnLeftMargin(w, h) - SIDE;
}

// The cover box as the page binds it, from the column's place.
function art(w, h, chromeGone, col) {
    var width = L.artWidth(w, h, chromeGone, col.width);
    var height = L.artHeight(w, h, chromeGone, width);
    return {
        x: L.artX(w, h, col.x),
        y: L.artY(w, h, chromeGone, col.y, col.slotY, height),
        width: width,
        height: height
    };
}

test("orientation follows the page's shape", function () {
    eq(L.isLandscape(360, 562), false, "portrait");
    eq(L.isLandscape(640, 282), true, "landscape");
    eq(L.isLandscape(0, 0), false, "not laid out yet");
    eq(L.isLandscape(400, 400), false, "square");
});

test("portrait is laid out as before landscape existed", function () {
    var w = PORTRAIT.w, h = PORTRAIT.h;
    var col = {x: SIDE, y: 40, width: PORTRAIT_COLUMN, slotY: 44};
    var a = art(w, h, false, col);
    eq(a.x, col.x, "x: over the slot");
    eq(a.y, col.y + col.slotY, "y: over the slot");
    eq(a.width, col.width, "width: the column's");
    eq(a.height, Math.max(150, Math.min(col.width, 290, h - 310)), "height: the old formula");
    eq(L.columnLeftMargin(w, h), SIDE, "column margin");
    eq(L.columnSpacing(w, h), 12, "column spacing");
    eq(L.bandHeight(w, h), 110, "tap band");
    eq(L.hairlineMargin(w, h), 34, "hairline");
});

test("portrait lyrics full screen leave the old room", function () {
    var col = {x: SIDE, y: 10, width: PORTRAIT_COLUMN, slotY: 44};
    var a = art(PORTRAIT.w, PORTRAIT.h, true, col);
    eq(a.height, PORTRAIT.h - 150, "height");
    eq(a.width, col.width, "width");
});

test("portrait cover never shrinks below 150 on a short page", function () {
    eq(L.artHeight(360, 400, false, 312), 150, "short page");
});

LANDSCAPE_HEIGHTS.forEach(function (h) {
    var w = 640;
    // The column's place is ignored in landscape: give nonsense to prove it.
    var col = {x: -999, y: -999, width: 9999, slotY: -999};

    test("landscape " + w + "x" + h + ": square cover on the left, inside the page", function () {
        var a = art(w, h, false, col);
        eq(a.width, a.height, "square");
        eq(a.x, L.MARGIN, "left margin");
        ok(a.y >= L.MARGIN - 0.5, "top margin: y " + a.y);
        ok(a.y + a.height <= h - L.MARGIN + 0.5, "bottom margin: ends at " + (a.y + a.height) + " of " + h);
        eq(a.y, (h - a.height) / 2, "centred");
        ok(a.width <= w / 2, "no more than half the width");
    });

    test("landscape " + w + "x" + h + ": the column sits right of the cover", function () {
        var a = art(w, h, false, col);
        var left = L.columnLeftMargin(w, h);
        eq(left, a.x + a.width + 24, "column starts a gap after the cover");
        ok(columnWidth(w, h) >= PORTRAIT_COLUMN,
           "controls get at least their portrait width: " + columnWidth(w, h) + " < " + PORTRAIT_COLUMN);
        eq(L.columnSpacing(w, h), 6, "tighter spacing");
    });

    test("landscape " + w + "x" + h + ": full-screen lyrics leave the tap band free", function () {
        var a = art(w, h, true, col);
        eq(a.x, L.MARGIN, "x");
        eq(a.y, L.MARGIN, "y");
        eq(a.width, w - 2 * L.MARGIN, "the whole width");
        ok(a.y + a.height <= h - L.bandHeight(w, h), "ends above the band: " + (a.y + a.height));
        ok(a.height > 0, "some room left: " + a.height);
        eq(L.bandHeight(w, h), 60, "shorter band");
        ok(L.hairlineMargin(w, h) < L.bandHeight(w, h), "hairline inside the band");
    });
});

test("the portrait column width is the one the layout keeps", function () {
    eq(L.MIN_COLUMN, PORTRAIT_COLUMN, "MIN_COLUMN");
});

test("landscape cover is capped on a big screen and floored on a tiny one", function () {
    eq(L.landscapeArt(854, 480), L.MAX_ART, "big screen");
    eq(L.landscapeArt(300, 200), L.MIN_ART, "tiny screen");
});

test("turning round and back gives the same portrait layout", function () {
    var col = {x: SIDE, y: 40, width: PORTRAIT_COLUMN, slotY: 44};
    var before = art(PORTRAIT.w, PORTRAIT.h, false, col);
    art(640, 282, false, col);
    var after = art(PORTRAIT.w, PORTRAIT.h, false, col);
    eq(JSON.stringify(after), JSON.stringify(before), "layout");
});

console.log((failures ? "FAILED " : "OK ") + passed + " passed, " + failures + " failed");
process.exit(failures ? 1 : 0);
