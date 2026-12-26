// Dates, times, grades and sizes in Dutch, with no Intl and no Qt: node-tested in
// tests/format.test.js. Times arrive as ISO 8601 with Amsterdam's offset and are
// displayed using their own date/time fields (the phone never has to know the offset).
.pragma library

var weekdays = ["zondag", "maandag", "dinsdag", "woensdag", "donderdag", "vrijdag", "zaterdag"];
var weekdaysShort = ["zo", "ma", "di", "wo", "do", "vr", "za"];
var months = ["januari", "februari", "maart", "april", "mei", "juni", "juli",
              "augustus", "september", "oktober", "november", "december"];
var monthsShort = ["jan", "feb", "mrt", "apr", "mei", "jun", "jul", "aug", "sep", "okt", "nov", "dec"];

function pad2(n) {
    return n < 10 ? "0" + n : "" + n;
}

function dateParts(dateStr) {
    if (!dateStr || dateStr.length < 10) return null;
    var y = parseInt(dateStr.substring(0, 4), 10);
    var m = parseInt(dateStr.substring(5, 7), 10);
    var d = parseInt(dateStr.substring(8, 10), 10);
    if (isNaN(y) || isNaN(m) || isNaN(d)) return null;
    return { y: y, m: m, d: d };
}

function weekdayIndex(dateStr) {
    var p = dateParts(dateStr);
    if (!p) return 0;
    return new Date(Date.UTC(p.y, p.m - 1, p.d)).getUTCDay();
}

function dateToEpoch(dateStr) {
    var p = dateParts(dateStr);
    if (!p) return NaN;
    return Date.UTC(p.y, p.m - 1, p.d);
}

// 2026-12-15 -> "dinsdag 15 december"
function formatDateLong(dateStr) {
    var p = dateParts(dateStr);
    if (!p) return "";
    return weekdays[weekdayIndex(dateStr)] + " " + p.d + " " + months[p.m - 1];
}

// 2026-12-15 -> "15 dec"
function formatDateShort(dateStr) {
    var p = dateParts(dateStr);
    if (!p) return "";
    return p.d + " " + monthsShort[p.m - 1];
}

// 2026-12-15 -> "ma 15 dec"
function formatDayAbbr(dateStr) {
    var p = dateParts(dateStr);
    if (!p) return "";
    return weekdaysShort[weekdayIndex(dateStr)] + " " + p.d + " " + monthsShort[p.m - 1];
}

// 2026-12-15 -> "ma"
function weekdayShort(dateStr) {
    return weekdaysShort[weekdayIndex(dateStr)];
}

// 2026-12-15 -> "15"
function dayNumber(dateStr) {
    var p = dateParts(dateStr);
    return p ? "" + p.d : "";
}

function isoDate(iso) {
    return iso && iso.length >= 10 ? iso.substring(0, 10) : "";
}

// 2026-12-15T10:00:00+01:00 -> "10:00"
function formatTime(iso) {
    return iso && iso.length >= 16 ? iso.substring(11, 16) : "";
}

// 2026-12-15T08:30:00+01:00, ...09:20... -> "08:30–09:20"
function formatTimeRange(start, end) {
    var a = formatTime(start), b = formatTime(end);
    if (!a) return "";
    return b && b !== a ? a + "–" + b : a;
}

// timezone-aware epoch milliseconds for a relay ISO timestamp (for "3 uur geleden")
function isoEpoch(iso) {
    if (!iso) return NaN;
    var m = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})([+-])(\d{2}):(\d{2})$/.exec(iso);
    if (!m) {
        var t = Date.parse(iso);
        return isNaN(t) ? NaN : t;
    }
    var ms = Date.UTC(parseInt(m[1], 10), parseInt(m[2], 10) - 1, parseInt(m[3], 10),
                      parseInt(m[4], 10), parseInt(m[5], 10), parseInt(m[6], 10));
    var off = (parseInt(m[8], 10) * 60 + parseInt(m[9], 10)) * 60000;
    return m[7] === "+" ? ms - off : ms + off;
}

// The relay's time by now, "2026-12-15T10:05:00": `now` in its answer plus the time since that answer came in.
// Only the difference between two readings of the phone's clock counts, so that clock may be wrong. "" if unknown.
function clockAt(schedule, ms) {
    var got = schedule && schedule.now ? parseInt(schedule.got, 10) : NaN;
    if (isNaN(got) || ms < got) return "";
    var p = dateParts(schedule.now), at = schedule.now;
    var t = new Date(Date.UTC(p.y, p.m - 1, p.d, parseInt(at.substring(11, 13), 10), parseInt(at.substring(14, 16), 10),
                              parseInt(at.substring(17, 19), 10)) + ms - got);
    return t.getUTCFullYear() + "-" + pad2(t.getUTCMonth() + 1) + "-" + pad2(t.getUTCDate()) + "T" +
           pad2(t.getUTCHours()) + ":" + pad2(t.getUTCMinutes()) + ":" + pad2(t.getUTCSeconds());
}

// "F. Yilmaz" -> "FY", "Roostermaker" -> "R"
function initials(name) {
    var parts = String(name || "").replace(/[^A-Za-z\u00c0-\u017f0-9]+/g, " ").split(" "), words = [];
    for (var i = 0; i < parts.length; i++) {
        if (parts[i] !== "") words.push(parts[i]);
    }
    if (words.length === 0) return "?";
    var first = words[0].charAt(0).toUpperCase();
    return words.length === 1 ? first : first + words[words.length - 1].charAt(0).toUpperCase();
}

// Whole minutes from one moment to another on the same clock, rounded up; both start with "2026-12-15T10:05:00".
function minutesBetween(from, to) {
    var a = isoEpoch(from.substring(0, 19) + "+00:00"), b = isoEpoch(to.substring(0, 19) + "+00:00");
    return Math.ceil((b - a) / 60000);
}

// 50 -> "50 min", 95 -> "1 u 35"
function duration(minutes) {
    if (minutes < 60) return minutes + " min";
    var rest = minutes % 60;
    return Math.floor(minutes / 60) + " u" + (rest ? " " + pad2(rest) : "");
}

// When a lesson that is still to come starts: "over 25 min", "om 13:30", "morgen om 08:30", "maandag om 08:30".
function startsIn(clock, start) {
    if (!start) return "";
    var today = isoDate(clock), day = isoDate(start), at = "om " + formatTime(start);
    if (!today) return at;
    if (day === today) {
        var minutes = minutesBetween(clock, start);
        return minutes > 0 && minutes < 60 ? "over " + minutes + " min" : at;
    }
    var days = Math.round((dateToEpoch(day) - dateToEpoch(today)) / 86400000);
    if (days === 1) return "morgen " + at;
    return (days > 1 && days < 7 ? weekdays[weekdayIndex(day)] : formatDateShort(day)) + " " + at;
}

// "Vandaag", "Morgen", else "Donderdag"
function dayName(dateStr, today) {
    var days = today ? Math.round((dateToEpoch(dateStr) - dateToEpoch(today)) / 86400000) : NaN;
    if (days === 0) return "Vandaag";
    if (days === 1) return "Morgen";
    var name = weekdays[weekdayIndex(dateStr)];
    return name.charAt(0).toUpperCase() + name.substring(1);
}

// ISO week: the one with the year's first Thursday is week 1
function weekNumber(dateStr) {
    var t = dateToEpoch(dateStr);
    if (isNaN(t)) return 0;
    var thursday = new Date(t + (4 - (weekdayIndex(dateStr) || 7)) * 86400000);
    return Math.floor((thursday.getTime() - Date.UTC(thursday.getUTCFullYear(), 0, 1)) / 86400000 / 7) + 1;
}

// "3 uur geleden", "12 min geleden", "gisteren", "15 dec"
function formatRelative(iso, nowIso) {
    var a = isoEpoch(iso), b = isoEpoch(nowIso);
    if (isNaN(a) || isNaN(b)) return formatDateShort(isoDate(iso));
    var diff = b - a;
    if (diff < 0) diff = 0;
    var mins = Math.floor(diff / 60000);
    if (mins < 1) return "zojuist";
    if (mins < 60) return mins + " min geleden";
    var hours = Math.floor(mins / 60);
    if (hours < 24) return hours + (hours === 1 ? " uur geleden" : " uur geleden");
    var days = Math.floor(hours / 24);
    if (days === 1) return "gisteren";
    if (days < 7) return days + " dagen geleden";
    return formatDateShort(isoDate(iso));
}

// "vandaag 07:00", "gisteren 14:02", "15 dec"
function formatMessageDate(iso, nowIso) {
    var day = isoDate(iso), today = isoDate(nowIso);
    if (!day) return "";
    if (day === today) return "vandaag " + formatTime(iso);
    if (!isNaN(isoEpoch(day + "T00:00:00+00:00")) && !isNaN(isoEpoch(today + "T00:00:00+00:00"))) {
        var diff = Math.round((isoEpoch(today + "T00:00:00+00:00") - isoEpoch(day + "T00:00:00+00:00")) / 86400000);
        if (diff === 1) return "gisteren " + formatTime(iso);
    }
    return formatDateShort(day);
}

// "bijgewerkt om 10:00" / "bijgewerkt"
// Not today (by `nowIso`): "bijgewerkt gisteren 10:00", "bijgewerkt 15 dec".
function updatedLabel(updatedAt, nowIso) {
    var t = formatTime(updatedAt);
    if (!t) return "bijgewerkt";
    return "bijgewerkt " + (nowIso && isoDate(nowIso) !== isoDate(updatedAt) ? formatMessageDate(updatedAt, nowIso) : "om " + t);
}

// The banner for news that arrived together: the one thing that happened, or how much of each.
function newsText(events) {
    var n = { "message.new": 0, "grade.new": 0, "grade.changed": 0, "schedule.changed": 0 };
    var one = "", total = 0;
    for (var i = 0; i < events.length; i++) {
        var type = events[i].type, d = events[i].data || {};
        if (n[type] === undefined || d.reason === "weights") continue;      // our own fetching of weights is no news
        n[type]++;
        total++;
        if (type === "message.new") one = "Nieuw bericht: " + trimText(d.subject || "", 50);
        else if (type === "grade.new") one = "Nieuw cijfer: " + (d.subject || "") + (gradeValue(d.value) !== "—" ? " " + gradeValue(d.value) : "");
        else if (type === "grade.changed") one = "Cijfer gewijzigd: " + (d.subject || "");
        else one = "Rooster gewijzigd";
    }
    if (total < 2) return one;
    var parts = [];
    if (n["message.new"]) parts.push(n["message.new"] + (n["message.new"] === 1 ? " nieuw bericht" : " nieuwe berichten"));
    if (n["grade.new"]) parts.push(n["grade.new"] + (n["grade.new"] === 1 ? " nieuw cijfer" : " nieuwe cijfers"));
    if (n["grade.changed"]) parts.push(n["grade.changed"] + (n["grade.changed"] === 1 ? " cijfer gewijzigd" : " cijfers gewijzigd"));
    if (n["schedule.changed"]) parts.push("rooster gewijzigd");
    var text = parts.join(", ");
    return text.charAt(0).toUpperCase() + text.substring(1);
}

// "offline — bijgewerkt om 10:00" or "offline — oude gegevens"
function staleLabel(updatedAt, nowIso) {
    return "offline — " + (formatTime(updatedAt) ? updatedLabel(updatedAt, nowIso) : "oude gegevens");
}

// "7,5" (server sends "7.5" or a letter like "V")
function gradeValue(value) {
    if (value === null || value === undefined || value === "") return "—";
    var s = "" + value;
    return s.replace(".", ",");
}

// round to one decimal and use a comma
function formatAverage(n) {
    if (n === null || n === undefined || isNaN(n)) return "—";
    return (Math.round(n * 10) / 10).toFixed(1).replace(".", ",");
}

// The grade that is needed, rounded up: rounding it down would name one that is just too low.
function formatNeeded(n) {
    return formatAverage(Math.ceil(n * 10 - 1e-6) / 10);
}

function formatWeight(w) {
    if (w === null || w === undefined || isNaN(w)) return "?";
    var v = (Math.round(w * 10) / 10);
    var s = "" + v;
    return s.replace(".", ",");
}

// "7,5" / "7.5" -> 7.5; NaN when empty/invalid
function parseNumber(text) {
    var s = ("" + (text === undefined || text === null ? "" : text)).replace(/\s+/g, "");
    if (s === "") return NaN;
    s = s.replace(",", ".");
    if (!/^[0-9]+(\.[0-9]+)?$/.test(s)) return NaN;
    return parseFloat(s);
}

// 69 -> "69 B", 1536 -> "1,5 kB", 1572864 -> "1,5 MB"
function formatSize(bytes) {
    var n = parseInt(bytes, 10);
    if (isNaN(n) || n < 0) return "";
    if (n < 1024) return n + " B";
    if (n < 1024 * 1024) return (n / 1024).toFixed(1).replace(".", ",") + " kB";
    return (n / (1024 * 1024)).toFixed(1).replace(".", ",") + " MB";
}

// The relay's markup for Qt 4.7's StyledText, which only knows <b>, <i>, <br> and <font>: an unknown
// tag there also upsets the tags around it. Links become coloured text; they're tapped in the list below.
function styled(markup, linkColor) {
    return ("" + (markup || "")).replace(/<\/?u>/g, "")
        .replace(/<a href="[^"]*">/g, "<font color=\"" + linkColor + "\">")
        .replace(/<\/a>/g, "</font>");
}

// trim long plain text for previews (ES3: no String.trim)
function trimText(text, max) {
    var s = ("" + (text === undefined || text === null ? "" : text)).replace(/^\s+|\s+$/g, "");
    s = s.replace(/\s+/g, " ");
    if (!max || s.length <= max) return s;
    return s.substring(0, max - 1) + "…";
}

// "ma 15 dec" for a date chip; kept separate so tests can pin it
function dayChipLabel(dateStr) {
    var p = dateParts(dateStr);
    if (!p) return "";
    return weekdaysShort[weekdayIndex(dateStr)] + " " + p.d;
}
