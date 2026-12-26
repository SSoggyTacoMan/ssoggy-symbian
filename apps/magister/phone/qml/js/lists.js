// The relay's school lists as rows the phone can draw: {id, title, sub, extra, badge, tone}.
// tone is "good", "bad", "warn" or "". Pure and node-tested (ES3, Qt Quick 1.1).
.pragma library

var MONTHS = ["jan", "feb", "mrt", "apr", "mei", "jun", "jul", "aug", "sep", "okt", "nov", "dec"];
var WEEKDAYS = ["zo", "ma", "di", "wo", "do", "vr", "za"];
var ABSENCE = { absent: "Afwezig", late: "Te laat", sick: "Ziek", removed: "Uit de les gestuurd",
                exempt: "Vrijstelling", books: "Boeken vergeten", homework: "Huiswerk niet gemaakt", unknown: "Verzuim" };

// "2026-12-15T08:25:00+01:00" -> "di 15 dec"; "" for nothing
function day(iso) {
    if (!iso || iso.length < 10) return "";
    var y = parseInt(iso.substring(0, 4), 10), m = parseInt(iso.substring(5, 7), 10), d = parseInt(iso.substring(8, 10), 10);
    return WEEKDAYS[new Date(Date.UTC(y, m - 1, d)).getUTCDay()] + " " + d + " " + MONTHS[m - 1];
}

function time(iso) { return iso && iso.length >= 16 ? iso.substring(11, 16) : ""; }

function moment(iso) { var d = day(iso); return d ? d + " " + time(iso) : ""; }

function join(parts) {
    var out = [];
    for (var i = 0; i < parts.length; i++) {
        if (parts[i]) out.push(parts[i]);
    }
    return out.join(" · ");
}

// The first `n` unread messages.
function unread(list, n) {
    var out = [];
    for (var i = 0; list && i < list.length && out.length < n; i++) {
        if (list[i].unread) out.push(list[i]);
    }
    return out;
}

// `list` with `rows` below it, without the ones it has already.
function append(list, rows) {
    var seen = {}, out = [], i;
    for (i = 0; i < list.length; i++) {
        seen["m" + list[i].id] = true;
        out.push(list[i]);
    }
    for (i = 0; i < rows.length; i++) {
        if (!seen["m" + rows[i].id]) out.push(rows[i]);
    }
    return out;
}

// What was loaded below the first page, now that this page has been asked for again.
function below(list, first) {
    var last = first.length > 0 ? first[first.length - 1].id : "";
    for (var i = 0; i < list.length; i++) {
        if (list[i].id === last) return list.slice(i + 1);
    }
    return [];
}

function row(id, title, sub, extra, badge, tone) {
    return { id: id, title: title, sub: sub, extra: extra || "", badge: badge || "", tone: tone || "" };
}

// Both ends carry the same Amsterdam offset rules, so the strings compare in time order
// except during the repeated hour in October.
function assignmentState(a, nowIso) {
    if (a.status === "graded") return { badge: "Beoordeeld", tone: "good" };
    if (a.status === "submitted") return { badge: "Ingeleverd", tone: "good" };
    if (a.status === "closed") return { badge: "Gesloten", tone: "" };
    if (a.due && nowIso && a.due < nowIso) return { badge: "Te laat", tone: "bad" };
    return { badge: "Open", tone: "warn" };
}

function assignmentRow(a, nowIso) {
    var s = assignmentState(a, nowIso);
    return row(a.id, a.title, join([a.subject, a.due ? "inleveren " + day(a.due) : ""]), "", s.badge, s.tone);
}

function studyRow(s) {
    return row(s.id, s.title, join([s.kind === "project" ? "Project" : "Studiewijzer", s.to ? "t/m " + day(s.to) : ""]));
}

function sectionRow(s) {
    var range = s.from && s.to ? day(s.from) + " t/m " + day(s.to) : (s.to ? "t/m " + day(s.to) : "");
    return row(s.id, s.title, range);
}

function activityRow(a) {
    var sub = a.open ? (a.sign_up_to ? "inschrijven t/m " + day(a.sign_up_to) : "")
                     : (a.sign_up_from ? "inschrijving " + day(a.sign_up_from) + " t/m " + day(a.sign_up_to) : "");
    return row(a.id, a.title, sub, "", a.open ? "Open" : "Dicht", a.open ? "good" : "");
}

function absenceRow(a) {
    var span = a.start && a.end ? time(a.start) + "–" + time(a.end) : time(a.start);
    return row(a.id, ABSENCE[a.type] || ABSENCE.unknown,
               join([day(a.start), span, a.lesson ? "lesuur " + a.lesson : ""]),
               a.description && a.description !== ABSENCE[a.type] ? a.description : "",
               a.allowed ? "Geoorloofd" : "Ongeoorloofd", a.allowed ? "" : "bad");
}

// kind: "assignments", "studies", "guide", "activities" or "absences"
function rows(kind, data, nowIso) {
    var out = [], list = data ? (kind === "guide" ? data.sections : data.items) : null;
    for (var i = 0; list && i < list.length; i++) {
        var it = list[i];
        if (kind === "assignments") out.push(assignmentRow(it, nowIso));
        else if (kind === "studies") { if (it.visible !== false && !it.archived) out.push(studyRow(it)); }
        else if (kind === "guide") { if (it.visible !== false) out.push(sectionRow(it)); }
        else if (kind === "activities") out.push(activityRow(it));
        else if (kind === "absences") out.push(absenceRow(it));
    }
    return out;
}

function find(list, id) {
    for (var i = 0; list && i < list.length; i++) {
        if (list[i].id === id) return list[i];
    }
    return null;
}

// Vandaag's line about today's absences; "" when there are none.
function absenceLine(data, date) {
    var groups = [], parts = [], list = data ? data.items : null, i;
    for (i = 0; list && date && i < list.length; i++) {
        var a = list[i];
        if (!a.start || a.start.substring(0, 10) !== date) continue;
        var word = ABSENCE[a.type] || ABSENCE.unknown, after = a.allowed ? "" : " (ongeoorloofd)", g = 0;
        while (g < groups.length && (groups[g].word !== word || groups[g].after !== after)) g++;
        if (g === groups.length) groups.push({ word: word, after: after, at: time(a.start), n: 0 });
        groups[g].n++;
    }
    for (i = 0; i < groups.length; i++)     // a day ill is one thing, not eight
        parts.push(groups[i].word + (groups[i].n > 1 ? ", " + groups[i].n + " lessen" : " " + groups[i].at) + groups[i].after);
    return parts.length ? "Verzuim vandaag: " + parts.join(", ") : "";
}

// Everything about one lesson, for its own page: [{icon, text}]
function lessonFacts(it) {
    var when = day(it.start) + (it.all_day ? ", hele dag" : ", " + time(it.start) + " \u2013 " + time(it.end));
    return facts([["clock", when + (it.period_label ? ", uur " + it.period_label : "")], ["pin", it.location],
                  ["person", it.teachers && it.teachers.length ? it.teachers.join(", ") : ""]]);
}

function assignmentFacts(a) {
    return facts([["book", a.subject], ["clock", a.due ? "Inleveren v\u00f3\u00f3r " + moment(a.due) : ""],
                  ["check", a.submitted_at ? "Ingeleverd op " + moment(a.submitted_at) : ""],
                  ["grades", a.graded_at ? "Beoordeeld op " + moment(a.graded_at) : ""],
                  ["person", a.teachers && a.teachers.length ? a.teachers.join(", ") : ""]]);
}

function facts(pairs) {
    var out = [];
    for (var i = 0; i < pairs.length; i++) {
        if (pairs[i][1]) out.push({ icon: pairs[i][0], text: pairs[i][1] });
    }
    return out;
}

// The word that stands out on a lesson, and its colour; the most important one first.
function lessonTags(it) {
    var out = [];
    if (it.status === "cancelled") out.push({ text: "Vervalt", tone: "" });
    if (it.status === "changed") out.push({ text: "Gewijzigd", tone: "warn" });
    if (it.kind === "test") out.push({ text: it.label || "Toets", tone: "bad" });
    if (it.kind === "homework") out.push({ text: it.done ? "Huiswerk af" : "Huiswerk", tone: it.done ? "good" : "accent" });
    return out;
}

// The whole week as one list: a header per day, then its lessons.
function weekRows(days) {
    var out = [];
    for (var i = 0; days && i < days.length; i++) {
        var d = days[i], items = d.items || [];
        out.push({ header: true, index: i, time: "", text: day(d.date), sub: "", tone: "" });
        if (!d.known || items.length === 0) {
            out.push({ header: false, index: i, time: "", text: d.known ? "Geen lessen" : "Niet opgehaald", sub: "", tone: "off",
                       first: true, last: true, id: "" });
            continue;
        }
        for (var j = 0; j < items.length; j++) {
            var it = items[j];
            out.push({ header: false, index: i, time: it.all_day ? "dag" : time(it.start), text: it.title || "",
                       sub: it.location || "", first: j === 0, last: j === items.length - 1, id: it.id,
                       tone: it.status === "cancelled" ? "off" : (it.kind === "test" ? "bad" : (it.status === "changed" ? "warn" : "")) });
        }
    }
    return out;
}

// Names one message to the relay, which then never sends it twice.
function nonce() {
    var s = "";
    while (s.length < 24) s += Math.floor(Math.random() * 0x10000000).toString(16);
    return new Date().getTime().toString(16) + "-" + s.substring(0, 24);
}
