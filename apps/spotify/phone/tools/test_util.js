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

check("lyrics source names", U.lyricsSource("lrclib") === "LRCLIB" && U.lyricsSource("newone") === "newone"
      && U.lyricsSource("") === "" && U.lyricsSource("toString") === "toString");
check("scrobble line", U.scrobbleLine([]) === "" && U.scrobbleLine(undefined) === ""
      && U.scrobbleLine([{name: "lastfm", user: ""}]) === ""
      && U.scrobbleLine([{name: "listenbrainz", user: "alice", waiting: 0}, {name: "lastfm", user: "bob", waiting: 1}])
         === "Songs are added to ListenBrainz as alice.\nSongs are added to Last.fm as bob (1 song waiting)."
      && /Connect it again/.test(U.scrobbleLine([{name: "lastfm", user: "bob", rejected: true}])));
check("moved up", U.movedUp(["a", "b", "c"], 2).join("") === "acb" && U.movedUp(["a", "b"], 0).join("") === "ab"
      && U.movedUp(["a", "b"], 5).join("") === "ab" && U.movedUp([], 0).length === 0);

check("thousands grouped", U.groupThousands(1234567) === "1,234,567" && U.groupThousands(999) === "999");
check("thousands copes with junk", U.groupThousands(null) === "0" && U.groupThousands(-5) === "0" && U.groupThousands(1000.7) === "1,000");
check("replay line", U.replayLine(12, 40 * 60000) === "12 plays \u00b7 40 min");
check("replay line, one play under a minute", U.replayLine(1, 20000) === "1 play");
check("replay line, hours", U.replayLine(3, 125 * 60000) === "3 plays \u00b7 2 h 5 min");
check("private host: home WLAN and loopback", U.isPrivateHost("192.168.1.5") && U.isPrivateHost("127.0.0.1")
      && U.isPrivateHost("10.0.0.2") && U.isPrivateHost("172.20.1.1"));
check("private host: public and names are not", !U.isPrivateHost("203.0.113.9") && !U.isPrivateHost("symspot.ssoggy.com")
      && !U.isPrivateHost("172.32.0.1"));
check("private host: leading zeros in first two octets are not", !U.isPrivateHost("0127.0.0.1")
      && !U.isPrivateHost("010.0.0.1") && !U.isPrivateHost("172.016.1.1"));

console.log(passed + " passed, " + failures + " failed");
process.exit(failures ? 1 : 0);
