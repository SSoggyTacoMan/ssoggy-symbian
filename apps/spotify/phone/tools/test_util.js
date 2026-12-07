// Tests for the pure helpers in phone/qml/js/util.js (no Qt needed).
//
//     node phone/tools/test_util.js

"use strict";
var fs = require("fs");
var path = require("path");
var vm = require("vm");

var src = fs.readFileSync(path.join(__dirname, "..", "qml", "js", "util.js"), "utf8")
    .replace(/^\.pragma library/m, "");
var U = {};
vm.createContext(U);
vm.runInContext(src, U);

var failures = 0, passed = 0;
function check(name, ok) {
    if (ok) {
        passed++;
    } else {
        failures++;
        console.log("FAIL " + name);
    }
}

check("fold drops accents and case", U.fold("Beyoncé ÅSA Straße") === "beyonce asa strasse");
check("fold copes with null", U.fold(null) === "");
check("blank query matches all", U.matchesWords("Anything", "   "));
check("every word, any order", U.matchesWords("Late Night Drive", "drive late"));
check("a missing word fails", !U.matchesWords("Late Night Drive", "drive morning"));
check("accents ignored both ways", U.matchesWords("Café del Mar", "cafe") && U.matchesWords("Cafe del Mar", "café"));
check("words are substrings", U.matchesWords("Workout Mix", "work"));

console.log(passed + " passed, " + failures + " failed");
process.exit(failures ? 1 : 0);
