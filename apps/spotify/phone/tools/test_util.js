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
check("contains and toggled", U.contains([1, 2], 2) && !U.contains([], 0) && U.toggled([1, 2], 2).join() === "1"
      && U.toggled([1], 0).join() === "1,0");

// Every move of every row, checked against doing the same to the whole list at Spotify:
// range_start = from, insert_before = to (+ 1 when moving down). Places 2 and 5 are holes.
(function () {
    var ok = true;
    for (var from = 0; from < 5; ++from)
        for (var to = 0; to < 5; ++to) {
            if (from === to)
                continue;
            var whole = ["a", "b", null, "c", "d", null, "e"], shown = ["a", "b", "c", "d", "e"], places = [0, 1, 3, 4, 6];
            shown.splice(to, 0, shown.splice(from, 1)[0]);
            places.splice(to, 0, places.splice(from, 1)[0]);
            var m = U.placesAfterMove(places, from, to);
            whole.splice(m.to, 0, whole.splice(m.from, 1)[0]);
            for (var i = 0; i < shown.length; ++i)
                ok = ok && whole[m.places[i]] === shown[i];
            ok = ok && whole.filter(function (x) { return x; }).join("") === shown.join("");
        }
    check("places after a move", ok);
})();

(function () {
    var s = {label: "This week", minutes: 1234, songs: 1, artists: 2, top_songs: [{name: "S", artists: "A", img: "s", plays: 3, listened_ms: 60000}],
             top_artists: [{name: "A", img: "", plays: 3, listened_ms: 60000}], top_albums: []};
    var c = U.storyCards(s);
    check("story cards", c.length === 3 && c[0].title === "1,234 min" && c[0].sub === "1 song by 2 artists"
          && c[1].title === "S" && c[2].img === "s");
    s.top_songs.push({name: "T"});
    check("story of the top songs", U.storyCards(s)[3].rows.join() === "S,T");
    check("story of nothing", U.storyCards({label: "This week", minutes: 0, songs: 0, artists: 0}).length === 1);
})();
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

// S5: error catalogue texts, waits, stream hints, "saved at".
check("every relay error code has its own sentence", ["quota_exceeded", "signed_out", "spotify_unreachable",
      "track_unavailable", "not_found", "spotify_error"].every(function (c) {
          return U.errorText(c, "") !== U.errorText("zzz", "");
      }));
check("wait in seconds", /wait 42 s/.test(U.errorWithWait("rate_limited", "", 42)));
check("wait in minutes", /wait 5 min/.test(U.errorWithWait("quota_exceeded", "", 300)));
check("no wait for other errors", U.errorWithWait("not_found", "", 30) === U.errorText("not_found", ""));
check("stream hint only when the phone plays", U.streamHint({degraded: "no_audio"}, false) === ""
      && U.streamHint({degraded: "no_audio"}, true) !== "" && U.streamHint({degraded: ""}, true) === ""
      && U.streamHint(undefined, true) === "");
check("no hint for a missing listener (the phone reconnects by itself)",
      U.streamHint({degraded: "no_listener"}, true) === "");
var at = new Date(2026, 11, 11, 9, 5).getTime();
check("saved at today", U.savedAt(at, at + 3600000) === "09:05");
check("saved at days ago", U.savedAt(at, at + 2 * 86400000 + 1) === "09:05, 2 days ago");
check("saved at nothing", U.savedAt(0) === "");

// S6: podcasts.
var ep = {kind: "episode", ms: 3600000, resume_ms: 600000, done: false, date: "2026-11-02"};
check("resume where you stopped", U.resumeFrom(ep) === 600000);
check("a played episode starts over", U.resumeFrom({kind: "episode", ms: 3600000, resume_ms: 600000, done: true}) === 0);
check("near the end starts over", U.resumeFrom({kind: "episode", ms: 3600000, resume_ms: 3590000}) === 0);
check("songs never resume", U.resumeFrom({kind: "track", ms: 200000, resume_ms: 5000}) === 0);
check("no resume point is 0", U.resumeFrom({kind: "episode", ms: 3600000}) === 0);
check("episode line: date and time left", U.episodeLine(ep, 2026) === "2 Nov · 50 min left");
check("episode line: other year", U.episodeLine({kind: "episode", ms: 1800000, date: "2025-03-14"}, 2026) === "14 Mar 2025 · 30 min");
check("episode line: played", U.episodeLine({kind: "episode", ms: 1800000, done: true, date: "2026-01-05"}, 2026) === "5 Jan · Played");
check("episode line: month-only date", U.episodeLine({kind: "episode", ms: 60000, date: "2019-06"}, 2026) === "Jun 2019 · 1 min");

console.log(passed + " passed, " + failures + " failed");
process.exit(failures ? 1 : 0);
