// Everything Symmagister knows about the relay protocol: URLs, one central XHR with the
// 15 s timeout / 32 s long-poll watchdog, error parsing, schedule rows and grade maths.
// No Qt and no DOM in the pure helpers, so node tests them directly.
.pragma library

var TIMEOUT_MS = 15000;
var LONGPOLL_TIMEOUT_MS = 32000;
var LONGPOLL_SERVER_SECONDS = 25;
var MESSAGES_PAGE = 25;

// ---------------------------------------------------------------- URLs

function trim(s) {
    return ("" + (s === undefined || s === null ? "" : s)).replace(/^\s+|\s+$/g, "");
}

function normalizeBase(url) {
    var s = trim(url);
    if (s === "") return "";
    if (!/^https?:\/\//i.test(s)) s = "http://" + s;
    while (s.length > 0 && s.charAt(s.length - 1) === "/")
        s = s.substring(0, s.length - 1);
    return s;
}

function validBase(url) {
    var s = normalizeBase(url);
    return /^https?:\/\/[A-Za-z0-9._~%\-]+(:\d+)?(\/[^\s]*)?$/.test(s);
}

function joinUrl(base, path) {
    base = "" + (base === undefined || base === null ? "" : base);
    while (base.length > 0 && base.charAt(base.length - 1) === "/")
        base = base.substring(0, base.length - 1);
    if (path.charAt(0) !== "/")
        path = "/" + path;
    return base + path;
}

function healthUrl(base) { return joinUrl(base, "/api/v1/health"); }
function pairUrl(base) { return joinUrl(base, "/api/v1/pair"); }
function registerUrl(base) { return joinUrl(base, "/api/v1/register"); }
function linkUrl(base) { return joinUrl(base, "/api/v1/link"); }
function unpairUrl(base) { return joinUrl(base, "/api/v1/unpair"); }
function sessionUrl(base) { return joinUrl(base, "/api/v1/session"); }
function refreshUrl(base) { return joinUrl(base, "/api/v1/refresh"); }

function scheduleUrl(base, from, to, child) {
    var q = [];
    if (from) q.push("from=" + encodeURIComponent(from));
    if (to) q.push("to=" + encodeURIComponent(to));
    if (child) q.push("child=" + encodeURIComponent(child));
    return joinUrl(base, "/api/v1/schedule" + (q.length ? "?" + q.join("&") : ""));
}

function gradesUrl(base, year, child) {
    var q = [];
    if (year) q.push("year=" + encodeURIComponent(year));
    if (child) q.push("child=" + encodeURIComponent(child));
    return joinUrl(base, "/api/v1/grades" + (q.length ? "?" + q.join("&") : ""));
}

function messagesUrl(base, folder, query, skip, limit) {
    var q = [];
    if (folder) q.push("folder=" + encodeURIComponent(folder));
    if (query) q.push("q=" + encodeURIComponent(query));
    if (skip) q.push("skip=" + encodeURIComponent(skip));
    if (limit) q.push("limit=" + encodeURIComponent(limit));
    return joinUrl(base, "/api/v1/messages" + (q.length ? "?" + q.join("&") : ""));
}

function messageUrl(base, id) {
    return joinUrl(base, "/api/v1/messages/" + encodeURIComponent(id));
}

function readUrl(base, id) {
    return joinUrl(base, "/api/v1/messages/" + encodeURIComponent(id) + "/read");
}

function attachmentUrl(base, messageId, attachmentId) {
    return joinUrl(base, "/api/v1/messages/" + encodeURIComponent(messageId)
                   + "/attachments/" + encodeURIComponent(attachmentId));
}

// The school lists take the same `child` as the timetable.
function withChild(url, child) {
    return child ? url + (url.indexOf("?") < 0 ? "?" : "&") + "child=" + encodeURIComponent(child) : url;
}

function assignmentsUrl(base, child) { return withChild(joinUrl(base, "/api/v1/assignments"), child); }
function studiesUrl(base, child) { return withChild(joinUrl(base, "/api/v1/studiewijzers"), child); }

function studyUrl(base, id, child) {
    return withChild(joinUrl(base, "/api/v1/studiewijzers/" + encodeURIComponent(id)), child);
}

function sectionUrl(base, guideId, sectionId, child) {
    return withChild(joinUrl(base, "/api/v1/studiewijzers/" + encodeURIComponent(guideId)
                             + "/sections/" + encodeURIComponent(sectionId)), child);
}

function sectionFileUrl(base, guideId, sectionId, fileId, child) {
    return withChild(joinUrl(base, "/api/v1/studiewijzers/" + encodeURIComponent(guideId) + "/sections/"
                             + encodeURIComponent(sectionId) + "/attachments/" + encodeURIComponent(fileId)), child);
}

function activitiesUrl(base, child) { return withChild(joinUrl(base, "/api/v1/activities"), child); }

function activityUrl(base, id, child) {
    return withChild(joinUrl(base, "/api/v1/activities/" + encodeURIComponent(id)), child);
}

function signupUrl(base, activityId, elementId, subscribe, child) {
    return withChild(joinUrl(base, "/api/v1/activities/" + encodeURIComponent(activityId) + "/elements/"
                             + encodeURIComponent(elementId) + (subscribe ? "/subscribe" : "/unsubscribe")), child);
}

function absencesUrl(base, from, to, child) {
    var q = [];
    if (from) q.push("from=" + encodeURIComponent(from));
    if (to) q.push("to=" + encodeURIComponent(to));
    return withChild(joinUrl(base, "/api/v1/absences" + (q.length ? "?" + q.join("&") : "")), child);
}

function contactsUrl(base, query) { return joinUrl(base, "/api/v1/contacts?q=" + encodeURIComponent(query)); }

function eventsUrl(base, since, timeout) {
    var q = [];
    if (since !== null && since !== undefined && since !== "")
        q.push("since=" + encodeURIComponent(since));
    q.push("timeout=" + encodeURIComponent(timeout === undefined || timeout === null ? LONGPOLL_SERVER_SECONDS : timeout));
    return joinUrl(base, "/api/v1/events?" + q.join("&"));
}

// ---------------------------------------------------------------- JSON and errors

// text -> { ok, data, error }; never throws on remote text
function parseJson(text) {
    try {
        return { ok: true, data: JSON.parse(text), error: "" };
    } catch (e) {
        return { ok: false, data: null, error: "" + e };
    }
}

function errorFromResponse(status, text, retryHeader) {
    var p = parseJson(text);
    var e = { code: "http_" + status, message: "", retry_after: 0 };
    if (p.ok && p.data && p.data.error && typeof p.data.error === "object") {
        e.code = "" + (p.data.error.code || e.code);
        e.message = "" + (p.data.error.message || "");
        e.retry_after = parseInt(p.data.error.retry_after, 10) || 0;
    }
    if (!e.retry_after && retryHeader) {
        var n = parseInt(retryHeader, 10);
        if (!isNaN(n) && n > 0) e.retry_after = n;
    }
    return e;
}

function isUnpaired(status, err) {
    return status === 401 || (err && err.code === "unpaired");
}

// One XHR for the whole app. opts = {method, url, token, body, timeout, longpoll, later};
// cb(status, data, err) with err = {code, message, retry_after} or null.
// Qt 4.7's XMLHttpRequest has no timeout, so the caller lends a timer: later(ms, fn) returns a
// function that cancels it. When it fires the request is aborted and reported as failed.
// Returns a function that calls the request off: it is aborted and cb never hears of it. Null when cb was
// called already.
function request(opts, cb) {
    var x = null;
    try {
        x = new XMLHttpRequest();
    } catch (e) {
        cb(0, null, { code: "network", message: "", retry_after: 0 });
        return null;
    }
    var method = opts.method || "GET";
    var body = null;
    if (opts.body !== undefined && opts.body !== null) {
        body = typeof opts.body === "string" ? opts.body : JSON.stringify(opts.body);
    }
    var done = false;
    var cancel = null;
    function finish(status, data, err) {
        if (done) return;
        done = true;
        if (cancel) cancel();
        cb(status, data, err);
    }
    function complete() {
        if (done) return;
        var status = x.status === 1223 ? 204 : x.status;
        if (status === 0) {
            finish(0, null, { code: opts.longpoll ? "timeout" : "network", message: "", retry_after: 0 });
            return;
        }
        if (status === 204) {
            finish(204, null, null);
            return;
        }
        var text = "";
        try { text = x.responseText; } catch (e) { text = ""; }
        if (status >= 200 && status < 300) {
            if (text === "" || text === null || text === undefined) {
                finish(status, null, null);
                return;
            }
            var p = parseJson(text);
            if (!p.ok)
                finish(status, null, { code: "bad_response", message: "", retry_after: 0 });
            else if (p.data && p.data.error && p.data.status >= 400)
                finish(p.data.status, null, errorFromResponse(p.data.status, text, ""));
            else
                finish(status, p.data, null);
            return;
        }
        var retry = "";
        try { if (x.getResponseHeader) retry = x.getResponseHeader("Retry-After"); } catch (e2) { retry = ""; }
        finish(status, null, errorFromResponse(status, text, retry));
    }
    try {
        x.open(method, opts.url, true);
        // Qt 4 hides most error answers (status 0, no text), so the relay sends them as a 200 with the status inside.
        x.setRequestHeader("X-Status-In-Body", "1");
        if (opts.token) x.setRequestHeader("Authorization", "Bearer " + opts.token);
        if (body !== null) x.setRequestHeader("Content-Type", "application/json");
        x.onreadystatechange = function () {
            if (x.readyState === 4) complete();
        };
        x.send(body);
        if (opts.later && !done) {
            cancel = opts.later(opts.timeout || (opts.longpoll ? LONGPOLL_TIMEOUT_MS : TIMEOUT_MS), function () {
                cancel = null;
                finish(0, null, { code: opts.longpoll ? "timeout" : "network", message: "", retry_after: 0 });
                x.abort();
            });
        }
    } catch (e3) {
        finish(0, null, { code: "bad_url", message: "", retry_after: 0 });
    }
    return done ? null : function () {
        if (done) return;
        done = true;
        if (cancel) cancel();
        x.abort();
    };
}

// ---------------------------------------------------------------- schedule helpers

// Notes when an answer came in, for Format.clockAt. A string: a number this long may not survive the N8's 32-bit qreal.
function received(schedule) {
    schedule.got = "" + new Date().getTime();
    return schedule;
}

// `today` is the date by now (Format.clockAt), or "" to go by what was today when the relay answered.
function todayIndex(days, today) {
    for (var i = 0; i < days.length; i++) {
        if (today ? days[i].date === today : days[i].is_today) return i;
    }
    return -1;
}

function todayDay(schedule, today) {
    if (!schedule || !schedule.days || schedule.days.length === 0) return null;
    var i = todayIndex(schedule.days, today);
    if (i < 0 && today) return { date: today, is_today: true, known: false, items: [], breaks: [] };
    return schedule.days[i < 0 ? 0 : i];
}

function findItem(schedule, id) {
    if (!schedule || !schedule.days || !id) return null;
    for (var i = 0; i < schedule.days.length; i++) {
        var items = schedule.days[i].items || [];
        for (var j = 0; j < items.length; j++) {
            if (items[j].id === id) return items[j];
        }
    }
    return null;
}

// Which card the Today screen shows: the lesson going on now, else the next one. `clock` is the time by now
// (Format.clockAt), or "" to go by what the relay said when it answered.
function nowNext(schedule, clock) {
    if (!schedule) return { item: null, isNow: false };
    if (clock) {
        for (var d = 0; d < schedule.days.length; d++) {
            var items = schedule.days[d].items || [];
            for (var i = 0; i < items.length; i++) {
                var it = items[i];
                if (it.all_day || it.status === "cancelled" || !it.start) continue;
                if (it.start.substring(0, 19) > clock) return { item: it, isNow: false };
                if (it.end && clock < it.end.substring(0, 19)) return { item: it, isNow: true };
            }
        }
        return { item: null, isNow: false };
    }
    if (schedule.now_id) {
        var nowItem = findItem(schedule, schedule.now_id);
        if (nowItem) return { item: nowItem, isNow: true };
    }
    if (schedule.next_id) {
        var nextItem = findItem(schedule, schedule.next_id);
        if (nextItem) return { item: nextItem, isNow: false };
    }
    return { item: null, isNow: false };
}

// One day -> flat rows in clock order: all-day items first, then lessons/tests/homework
// with breaks ("Pauze") between them. Unknown days return an empty list.
function scheduleRows(day) {
    if (!day || !day.known) return [];
    var rows = [];
    var items = day.items || [];
    var i;
    for (i = 0; i < items.length; i++) {
        rows.push({ rowType: "item", start: items[i].start || "", end: items[i].end || "",
                    allDay: !!items[i].all_day, item: items[i] });
    }
    var breaks = day.breaks || [];
    for (i = 0; i < breaks.length; i++) {
        rows.push({ rowType: "break", start: breaks[i].start || "", end: breaks[i].end || "", allDay: false });
    }
    rows.sort(function (a, b) {
        if (a.allDay !== b.allDay) return a.allDay ? -1 : 1;
        if (a.start < b.start) return -1;
        if (a.start > b.start) return 1;
        if (a.rowType !== b.rowType) return a.rowType === "item" ? -1 : 1;
        return 0;
    });
    for (i = 0; i < rows.length; i++) {         // the day is drawn as one block; a line only between two lessons
        rows[i].first = i === 0;
        rows[i].last = i === rows.length - 1;
        rows[i].line = !rows[i].last && rows[i].rowType === "item" && rows[i + 1].rowType === "item";
    }
    return rows;
}

// The lesson after `item` on the same day, or null.
function lessonAfter(day, item) {
    var items = day && day.items && item ? day.items : [];
    for (var i = 0; i < items.length; i++) {
        var it = items[i];
        if (!it.all_day && it.status !== "cancelled" && it.start && it.start >= item.end) return it;
    }
    return null;
}

function hasTest(day) {
    var items = day && day.items ? day.items : [];
    for (var i = 0; i < items.length; i++) {
        if (items[i].kind === "test" && items[i].status !== "cancelled") return true;
    }
    return false;
}

// Index of the next day after `from` that has lessons, or -1.
function nextSchoolDay(days, from) {
    if (!days) return -1;
    for (var i = (from || 0) + 1; i < days.length; i++) {
        if (days[i].known && days[i].items && days[i].items.length > 0)
            return i;
    }
    return -1;
}

// ---------------------------------------------------------------- grades helpers

function findSubject(gradesData, subjectId) {
    if (!gradesData || !gradesData.subjects) return null;
    for (var i = 0; i < gradesData.subjects.length; i++) {
        if (gradesData.subjects[i].id === subjectId) return gradesData.subjects[i];
    }
    return null;
}

// The subject's grades in the order the relay lists them (newest first).
function subjectGrades(gradesData, subjectId) {
    if (!gradesData) return [];
    var subject = findSubject(gradesData, subjectId);
    if (!subject || !subject.grades) return [];
    var byId = {};
    var all = gradesData.grades || [];
    for (var i = 0; i < all.length; i++) byId[all[i].id] = all[i];
    var out = [];
    for (var j = 0; j < subject.grades.length; j++) {
        if (byId[subject.grades[j]]) out.push(byId[subject.grades[j]]);
    }
    return out;
}

// The average to show: the weighted one, else what can be had. NaN when there is none.
function averageOf(subject) {
    if (!subject) return NaN;
    if (subject.average !== null && subject.average !== undefined) return subject.average;
    if (subject.average_unweighted !== null && subject.average_unweighted !== undefined) return subject.average_unweighted;
    return NaN;
}

// A fail, as it is shown and as a report rounds it: to one decimal. False for NaN.
function fails(average) { return Math.round(average * 10) / 10 < 5.5; }

// All that Cijfers shows about its subjects: {id, name, average, last}, and the overall picture.
function subjectRows(gradesData) {
    var out = [], subjects = gradesData && gradesData.subjects ? gradesData.subjects : [];
    for (var i = 0; i < subjects.length; i++) {
        var grades = subjectGrades(gradesData, subjects[i].id), last = null;
        for (var j = 0; j < grades.length && !last; j++) {      // a missed test has no value yet
            if (grades[j].value !== null && grades[j].value !== undefined) last = grades[j];
        }
        out.push({ id: subjects[i].id, name: subjects[i].name || "", average: averageOf(subjects[i]),
                   magister: subjects[i].average_magister || "", last: last });
    }
    return out;
}

function overall(rows) {
    var sum = 0, n = 0, low = 0;
    for (var i = 0; i < rows.length; i++) {
        if (isNaN(rows[i].average)) continue;
        sum += rows[i].average;
        n++;
        if (fails(rows[i].average)) low++;
    }
    return { average: n > 0 ? sum / n : NaN, subjects: n, low: low };
}

// The grades that count, oldest first, for the chart; at most the last twelve.
function chartPoints(grades) {
    var out = [];
    for (var i = 0; i < grades.length && out.length < 12; i++) {
        var g = grades[i];
        if (g.counts === false || g.number === null || g.number === undefined) continue;
        out.unshift({ v: Math.max(1, Math.min(10, g.number)), ok: g.sufficient !== false });
    }
    return out;
}

// What the newest grade did to the weighted average: {by, name}, or null when that can't be said.
function lastEffect(subject, grades) {
    if (!subject || !subject.weights_complete || isNaN(parseFloat(subject.average))) return null;
    for (var i = 0; i < grades.length; i++) {
        var g = grades[i];
        if (g.counts === false || g.number === null || g.number === undefined || !g.weight) continue;
        var rest = subject.weight_sum - g.weight;
        if (rest <= 0) return null;
        var by = Math.round((subject.average - (subject.points - g.number * g.weight) / rest) * 10) / 10;
        return by === 0 ? null : { by: by, name: g.description || "" };
    }
    return null;
}

function latestGrades(gradesData, n) {
    var out = [], list = gradesData && gradesData.grades ? gradesData.grades : [];
    for (var i = 0; i < list.length && out.length < (n || 3); i++) {
        if (list[i].value !== null && list[i].value !== undefined) out.push(list[i]);      // not a test still to be made
    }
    return out;
}

function hasWeights(subject) {
    return !!(subject && subject.weights_complete === true
              && typeof subject.points === "number" && typeof subject.weight_sum === "number");
}

// "Wat heb ik nodig voor een t?" for a next grade with weight w:
// needed = (t * (weight_sum + w) - points) / w
function neededGrade(subject, target, weight) {
    if (!hasWeights(subject)) return { ok: false, reason: "no_weights" };
    if (isNaN(target) || isNaN(weight) || target < 1 || target > 10 || weight <= 0)
        return { ok: false, reason: "bad_input" };
    var value = (target * (subject.weight_sum + weight) - subject.points) / weight;
    return { ok: true, value: value };
}

// "Wat als ik een x haal?" with weight w: (points + x * w) / (weight_sum + w)
function projectedAverage(subject, x, weight) {
    if (!hasWeights(subject)) return { ok: false, reason: "no_weights" };
    if (isNaN(x) || isNaN(weight) || x < 1 || x > 10 || weight <= 0)
        return { ok: false, reason: "bad_input" };
    var value = (subject.points + x * weight) / (subject.weight_sum + weight);
    return { ok: true, value: value };
}

function totalUnread(folders) {
    var n = 0;
    if (!folders) return 0;
    for (var i = 0; i < folders.length; i++) {
        var u = parseInt(folders[i].unread, 10);
        if (!isNaN(u) && u > 0) n += u;
    }
    return n;
}

function linkIsSafe(url) {
    return /^(https?:\/\/|mailto:)/i.test("" + (url || ""));
}
