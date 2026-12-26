// Tests for phone/qml/js/snapshot.js: what is kept offline, and that a phone
// without LocalStorage keeps nothing instead of failing (S5).
//
//     node phone/tools/test_snapshot.js

"use strict";
var fs = require("fs");
var path = require("path");
var vm = require("vm");

var src = fs.readFileSync(path.join(__dirname, "..", "qml", "js", "snapshot.js"), "utf8")
    .replace(/^\.pragma library/m, "");

var failures = 0, passed = 0;
function check(name, ok) {
    if (ok) { passed++; } else { failures++; console.log("FAIL " + name); }
}

// A tiny in-memory stand-in for QML's openDatabaseSync (only what snapshot.js uses).
function fakeDb() {
    var rows = {};
    function exec(sql, args) {
        if (/^INSERT OR REPLACE/.test(sql)) rows[args[0]] = {v: args[1], at: args[2]};
        else if (/^DELETE FROM lists WHERE k NOT IN/.test(sql)) {
            var keep = Object.keys(rows).sort(function (a, b) { return rows[b].at - rows[a].at; })
                .slice(0, parseInt(/LIMIT (\d+)/.exec(sql)[1], 10));
            Object.keys(rows).forEach(function (k) { if (keep.indexOf(k) < 0) delete rows[k]; });
        } else if (/^DELETE FROM lists$/.test(sql)) rows = {};
        else if (/^SELECT/.test(sql)) {
            var hit = rows[args[0]];
            return {rows: {length: hit ? 1 : 0, item: function () { return hit; }}};
        }
        return {rows: {length: 0}};
    }
    var db = {
        transaction: function (fn) { fn({executeSql: exec}); },
        readTransaction: function (fn) { fn({executeSql: exec}); }
    };
    return {open: function () { return db; }, rows: function () { return rows; }};
}

function load(withDb) {
    var ctx = {JSON: JSON};
    var fake = fakeDb();
    if (withDb)
        ctx.openDatabaseSync = fake.open;
    vm.createContext(ctx);
    vm.runInContext(src, ctx);
    ctx.fake = fake;
    return ctx;
}

var S = load(true);
var items = [];
for (var i = 0; i < 80; ++i)
    items.push({uri: "spotify:track:" + i, name: "Song " + i});
check("save and load", S.save("/v1/liked", {items: items, total: 80, next: 50}, 1000));
var got = S.load("/v1/liked");
check("loads what was saved, first 50 rows", got && got.at === 1000 && got.body.items.length === 50
      && got.body.total === 80);
check("unknown key", S.load("/v1/nope") === null);
var big = [];
for (var j = 0; j < 50; ++j)
    big.push({name: new Array(2000).join("x")});
check("too big is not kept", S.save("/v1/big", {items: big}) === false && S.load("/v1/big") === null);
check("home sections are trimmed", (function () {
    var secs = [];
    for (var k = 0; k < 12; ++k)
        secs.push({id: "s" + k, items: items.slice(0, 30)});
    S.save("/v1/home", {sections: secs}, 2000);
    var h = S.load("/v1/home").body;
    return h.sections.length === 8 && h.sections[0].items.length === 12;
})());
for (var n = 0; n < 40; ++n)
    S.save("/k" + n, {items: []}, 3000 + n);
check("at most MAX_ENTRIES kept, oldest dropped", Object.keys(S.fake.rows()).length === S.MAX_ENTRIES
      && S.load("/v1/liked") === null && S.load("/k39") !== null);
S.clear();
check("clear forgets everything", Object.keys(S.fake.rows()).length === 0);

var none = load(false);
check("no LocalStorage: save says no", none.save("/v1/liked", {items: []}) === false);
check("no LocalStorage: load is null", none.load("/v1/liked") === null);
none.clear();

check("falls back for network and Spotify trouble, not for not_found",
      S.worthFallback("network") && S.worthFallback("quota_exceeded") && S.worthFallback("http_502")
      && !S.worthFallback("not_found") && !S.worthFallback("unpaired"));

console.log(passed + " passed, " + failures + " failed");
process.exit(failures ? 1 : 0);
