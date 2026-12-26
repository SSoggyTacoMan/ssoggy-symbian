// Dates and small labels. Qt 4.7's JavaScript can't read ISO dates and has no Intl.
.pragma library

var DAYS = ["zondag", "maandag", "dinsdag", "woensdag", "donderdag", "vrijdag", "zaterdag"];
var MONTHS = ["januari", "februari", "maart", "april", "mei", "juni", "juli", "augustus", "september", "oktober", "november", "december"];

function two(n) { return (n < 10 ? "0" : "") + n; }

// "2026-12-16T07:42:00Z" to milliseconds, or 0.
function parseIso(text) {
    var m = /^(\d{4})-(\d\d)-(\d\d)T(\d\d):(\d\d)(?::(\d\d))?/.exec(String(text || ""));
    return m ? Date.UTC(+m[1], m[2] - 1, +m[3], +m[4], +m[5], m[6] ? +m[6] : 0) : 0;
}

function clock(ms) {
    var d = new Date(ms);
    return two(d.getHours()) + ":" + two(d.getMinutes());
}

// Whole days between two moments, counted in local calendar days.
function daysAgo(ms, now) {
    var a = new Date(ms), b = new Date(now);
    var day = function (d) { return Date.UTC(d.getFullYear(), d.getMonth(), d.getDate()) / 86400000; };
    return Math.round(day(b) - day(a));
}

// Heading above a group of articles: "Vandaag", "Gisteren", "maandag 14 december".
function dayLabel(ms, now, todayText, yesterdayText) {
    if (!ms)
        return "";
    var ago = daysAgo(ms, now), d = new Date(ms);
    if (ago <= 0)
        return todayText;
    if (ago === 1)
        return yesterdayText;
    var label = DAYS[d.getDay()] + " " + d.getDate() + " " + MONTHS[d.getMonth()];
    return d.getFullYear() === new Date(now).getFullYear() ? label : label + " " + d.getFullYear();
}

// Under a title in the reader: "vandaag 08:42", "gisteren 21:10", "14 december 2026, 09:00".
function longDate(ms, now) {
    if (!ms)
        return "";
    var ago = daysAgo(ms, now), d = new Date(ms);
    if (ago <= 0)
        return "vandaag " + clock(ms);
    if (ago === 1)
        return "gisteren " + clock(ms);
    return d.getDate() + " " + MONTHS[d.getMonth()] + " " + d.getFullYear() + ", " + clock(ms);
}

// "bijgewerkt om 08:15", or with the date when that was another day.
function updated(ms, now, atText, onText) {
    if (!ms)
        return "";
    var d = new Date(ms);
    return daysAgo(ms, now) === 0 ? atText + clock(ms) : onText + d.getDate() + " " + MONTHS[d.getMonth()] + " " + clock(ms);
}

// Playing time in m:ss or h:mm:ss.
function duration(ms) {
    var s = Math.max(0, Math.floor(ms / 1000)), h = Math.floor(s / 3600), m = Math.floor(s / 60) % 60;
    return (h ? h + ":" + two(m) : m) + ":" + two(s % 60);
}

function megabytes(bytes) { return bytes ? Math.max(1, Math.round(bytes / 1000000)) + " MB" : ""; }

function badge(n) { return n > 999 ? "999+" : "" + n; }
