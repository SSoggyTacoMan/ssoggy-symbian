// Protocol URLs, the central XHR, schedule rows and grade arithmetic.  node --test apps/magister/phone/tests/*.test.js
"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

function load(rel, extra = {}) {
    const src = fs.readFileSync(path.join(__dirname, "..", "qml", "js", rel), "utf8").replace(/^\.pragma library/m, "");
    const ctx = Object.assign({}, extra);
    vm.createContext(ctx);
    vm.runInContext(src, ctx);
    return ctx;
}
const API = load("api.js", {
    XMLHttpRequest: class FakeXHR {}
});
const plain = (v) => JSON.parse(JSON.stringify(v));

class FakeXHR {
    constructor() {
        this.headers = {};
        this.readyState = 0;
        this.status = 0;
        this.responseText = "";
        this.sentBody = null;
        this.timeout = 0;
        this.responseHeaders = {};
        FakeXHR.last = this;
    }
    open(method, url, async) { this.method = method; this.url = url; this.async = async; }
    setRequestHeader(k, v) { this.headers[k] = v; }
    getResponseHeader(k) { return this.responseHeaders[k] || null; }
    send(body) { this.sentBody = body; }
    respond(status, text, headers = {}) {
        this.status = status;
        this.responseText = text;
        this.responseHeaders = headers;
        this.readyState = 4;
        if (this.onreadystatechange) this.onreadystatechange();
    }
}
const XHRAPI = load("api.js", { XMLHttpRequest: FakeXHR });

test("normalizeBase and validBase", () => {
    assert.equal(API.normalizeBase("  http://192.168.1.2:8787/  "), "http://192.168.1.2:8787");
    assert.equal(API.normalizeBase("192.168.1.2:8787"), "http://192.168.1.2:8787");
    assert.equal(API.normalizeBase("https://relay.example/sub///"), "https://relay.example/sub");
    assert.equal(API.normalizeBase(""), "");
    assert.equal(API.validBase("192.168.1.2:8787"), true);
    assert.equal(API.validBase("https://relay.example"), true);
    assert.equal(API.validBase("ftp://x"), false);
    assert.equal(API.validBase("nonsense"), true);  // becomes http://nonsense, hostname-shaped
    assert.equal(API.validBase("http://"), false);
    assert.equal(API.validBase("http://bad host"), false);
});

test("endpoint URLs encode ids and queries", () => {
    const b = "http://127.0.0.1:8787";
    assert.equal(API.healthUrl(b), b + "/api/v1/health");
    assert.equal(API.pairUrl(b), b + "/api/v1/pair");
    assert.equal(API.unpairUrl(b), b + "/api/v1/unpair");
    assert.equal(API.sessionUrl(b), b + "/api/v1/session");
    assert.equal(API.scheduleUrl(b, "", "", ""), b + "/api/v1/schedule");
    assert.equal(API.scheduleUrl(b, "2026-12-15", "2026-12-21", "7"),
                 b + "/api/v1/schedule?from=2026-12-15&to=2026-12-21&child=7");
    assert.equal(API.gradesUrl(b, "9026", "7"), b + "/api/v1/grades?year=9026&child=7");
    assert.equal(API.messagesUrl(b, "1", "a b", 25, 25),
                 b + "/api/v1/messages?folder=1&q=a%20b&skip=25&limit=25");
    assert.equal(API.messageUrl(b, "9012"), b + "/api/v1/messages/9012");
    assert.equal(API.readUrl(b, "9012"), b + "/api/v1/messages/9012/read");
    assert.equal(API.attachmentUrl(b, "9012", "8101"), b + "/api/v1/messages/9012/attachments/8101");
    assert.equal(API.eventsUrl(b, 7, 25), b + "/api/v1/events?since=7&timeout=25");
    assert.equal(API.eventsUrl(b, "", 25), b + "/api/v1/events?timeout=25");
    assert.equal(API.refreshUrl(b), b + "/api/v1/refresh");
});

test("parseJson never throws; errorFromResponse reads relay error and Retry-After", () => {
    assert.deepEqual(plain(API.parseJson('{"a":1}')), { ok: true, data: { a: 1 }, error: "" });
    const bad = API.parseJson("<html>429</html>");
    assert.equal(bad.ok, false);
    assert.equal(bad.data, null);
    assert.ok(bad.error.length > 0);
    const e = API.errorFromResponse(429, '{"error":{"code":"rate_limited","message":"Wacht even.","retry_after":12}}', "");
    assert.equal(e.code, "rate_limited");
    assert.equal(e.message, "Wacht even.");
    assert.equal(e.retry_after, 12);
    const e2 = API.errorFromResponse(403, "nope", "9");
    assert.equal(e2.code, "http_403");
    assert.equal(e2.retry_after, 9);
    assert.equal(e2.message, "");
    assert.equal(API.isUnpaired(401, null), true);
    assert.equal(API.isUnpaired(403, { code: "unpaired" }), true);
    assert.equal(API.isUnpaired(403, { code: "code_invalid" }), false);
});

test("request sends bearer header, JSON body and parses success/error/204", () => {
    const calls = [];
    XHRAPI.request({ method: "POST", url: "http://r/api/v1/messages/1/read", token: "tok", body: {} },
        (status, data, err) => calls.push({ status, data, err }));
    let x = FakeXHR.last;
    assert.equal(x.method, "POST");
    assert.equal(x.url, "http://r/api/v1/messages/1/read");
    assert.equal(x.headers.Authorization, "Bearer tok");
    assert.equal(x.headers["Content-Type"], "application/json");
    x.respond(200, '{"read":true}');
    assert.equal(calls.length, 1);
    assert.equal(calls[0].status, 200);
    assert.equal(calls[0].data.read, true);
    assert.equal(calls[0].err, null);

    XHRAPI.request({ method: "GET", url: "http://r/api/v1/session", token: "tok" }, (status, data, err) => calls.push({ status, data, err }));
    x = FakeXHR.last;
    assert.equal(x.sentBody, null);
    assert.equal(x.headers["Content-Type"], undefined);
    x.respond(401, '{"error":{"code":"unpaired","message":"Deze telefoon is niet (meer) gekoppeld."}}');
    assert.equal(calls[1].status, 401);
    assert.equal(calls[1].err.code, "unpaired");
    assert.ok(calls[1].err.message.length > 0);

    XHRAPI.request({ method: "GET", url: "http://r/api/v1/events?timeout=25", token: "tok", longpoll: true },
        (status, data, err) => calls.push({ status, data, err }));
    x = FakeXHR.last;
    x.respond(204, "");
    assert.equal(calls[2].status, 204);
    assert.equal(calls[2].data, null);
    assert.equal(calls[2].err, null);

    XHRAPI.request({ method: "GET", url: "http://r/api/v1/events?timeout=25", token: "tok", longpoll: true },
        (status, data, err) => calls.push({ status, data, err }));
    x = FakeXHR.last;
    x.respond(0, "");               // the connection died
    assert.equal(calls[3].status, 0);
    assert.equal(calls[3].err.code, "timeout");

    XHRAPI.request({ method: "GET", url: "http://r/api/v1/session", token: "tok" },
        (status, data, err) => calls.push({ status, data, err }));
    x = FakeXHR.last;
    x.respond(200, "not json");
    assert.equal(calls[4].err.code, "bad_response");
});

test("a request that never answers is aborted by the lent timer, once", () => {
    const calls = [];
    let fire = null;
    let cancelled = 0;
    const later = (ms, fn) => { assert.equal(ms, 15000); fire = fn; return () => { cancelled++; }; };
    XHRAPI.request({ url: "http://relay/api/v1/session", later }, (status, data, err) => calls.push({ status, err }));
    const x = FakeXHR.last;
    x.abort = () => { x.aborted = true; x.respond(0, ""); };     // Qt fires readyState 4 on abort
    fire();
    assert.equal(x.aborted, true);
    assert.equal(calls.length, 1);
    assert.equal(calls[0].err.code, "network");
    XHRAPI.request({ url: "http://relay/x", longpoll: true, later: (ms, fn) => { assert.equal(ms, 32000); fire = fn; return () => { cancelled++; }; } },
        (status, data, err) => calls.push({ status, err }));
    FakeXHR.last.abort = () => {};
    fire();
    assert.equal(calls[1].err.code, "timeout");
    XHRAPI.request({ url: "http://relay/y", later }, (status) => calls.push({ status }));
    FakeXHR.last.respond(204, "");
    assert.equal(cancelled, 1);                                   // only the answered one cancels its timer
});

test("todayDay, nowNext and scheduleRows merge items and breaks in clock order", () => {
    const schedule = {
        days: [
            { date: "2026-12-15", is_today: true, known: true, items: [
                { id: "a", title: "Les", start: "2026-12-15T08:30:00+01:00", end: "2026-12-15T09:20:00+01:00" },
                { id: "b", title: "Toets", start: "2026-12-15T10:30:00+01:00", end: "2026-12-15T11:20:00+01:00" }
            ], breaks: [{ start: "2026-12-15T09:20:00+01:00", end: "2026-12-15T10:10:00+01:00" }] },
            { date: "2026-12-16", is_today: false, known: false, items: [], breaks: [] },
            { date: "2026-12-17", is_today: false, known: true, items: [{ id: "c" }], breaks: [] }
        ],
        now_id: "a", next_id: "b"
    };
    assert.equal(API.todayDay(schedule).date, "2026-12-15");
    assert.equal(API.todayDay({ days: [{ date: "2026-12-16", is_today: false }] }).date, "2026-12-16");
    assert.equal(API.nowNext(schedule).isNow, true);
    assert.equal(API.nowNext(schedule).item.id, "a");
    assert.equal(API.nowNext({ days: [], next_id: "" }).item, null);
    // by the clock: now, between two lessons, after the last one, a cancelled one, another day
    const at = (clock) => { const c = API.nowNext(schedule, clock); return [c.item && c.item.id, c.isNow]; };
    assert.deepEqual(at("2026-12-15T09:19:59"), ["a", true]);
    assert.deepEqual(at("2026-12-15T09:20:00"), ["b", false]);
    assert.deepEqual(at("2026-12-15T10:30:00"), ["b", true]);
    assert.deepEqual(at("2026-12-15T11:20:00"), [null, false]);
    const cancelled = { days: [{ items: [{ id: "x", status: "cancelled", start: "2026-12-15T08:30:00+01:00", end: "2026-12-15T09:20:00+01:00" }] }] };
    assert.equal(API.nowNext(cancelled, "2026-12-15T09:00:00").item, null);
    assert.equal(API.todayDay(schedule, "2026-12-16").date, "2026-12-16");
    assert.deepEqual(plain(API.todayDay(schedule, "2026-12-30")), { date: "2026-12-30", is_today: true, known: false, items: [], breaks: [] });
    assert.equal(typeof API.received({}).got, "string");
    const rows = API.scheduleRows(schedule.days[0]);
    assert.deepEqual(plain(rows.map((r) => r.rowType === "break" ? "break" : r.item.id)), ["a", "break", "b"]);
    assert.deepEqual(plain(API.scheduleRows(schedule.days[1])), []);
    // all-day items first
    const allDay = API.scheduleRows({ known: true, items: [
        { id: "later", start: "2026-12-15T10:00:00+01:00", all_day: false },
        { id: "trip", start: "2026-12-15T00:00:00+01:00", all_day: true }
    ], breaks: [] });
    assert.equal(allDay[0].item.id, "trip");
    assert.equal(API.nextSchoolDay(schedule.days, 0), 2);
    assert.equal(API.nextSchoolDay(schedule.days, 2), -1);
});

test("subjectGrades keeps the subject's order; latestGrades slices newest", () => {
    const data = {
        subjects: [{ id: "3", grades: ["g3", "g1"] }],
        grades: [
            { id: "g1", value: "7.5" }, { id: "g2", value: "6.0" }, { id: "g3", value: "8.0" },
            { id: "g4", value: null }
        ]
    };
    assert.deepEqual(plain(API.subjectGrades(data, "3")).map((g) => g.id), ["g3", "g1"]);
    assert.deepEqual(plain(API.subjectGrades(data, "99")), []);
    assert.deepEqual(plain(API.latestGrades(data, 2)).map((g) => g.id), ["g1", "g2"]);
    assert.deepEqual(plain(API.latestGrades({ grades: [data.grades[3], data.grades[0]] }, 3)).map((g) => g.id), ["g1"]);
    assert.equal(API.findSubject(data, "3").id, "3");
});

test("neededGrade and projectedAverage follow the protocol formulas", () => {
    const subject = { points: 46.2, weight_sum: 7.0, average: 6.6, weights_complete: true };
    // (7.5 * (7 + 3) - 46.2) / 3 = 9.6
    const need = API.neededGrade(subject, 7.5, 3);
    assert.equal(need.ok, true);
    assert.ok(Math.abs(need.value - 9.6) < 1e-9);
    // (46.2 + 8 * 3) / (7 + 3) = 7.02
    const proj = API.projectedAverage(subject, 8, 3);
    assert.equal(proj.ok, true);
    assert.ok(Math.abs(proj.value - 7.02) < 1e-9);
    assert.equal(API.hasWeights(subject), true);
    assert.equal(API.hasWeights({ points: null, weight_sum: null, weights_complete: false }), false);
    assert.equal(API.neededGrade({ weights_complete: false }, 7, 1).reason, "no_weights");
    assert.equal(API.projectedAverage(subject, 11, 1).reason, "bad_input");
    assert.equal(API.neededGrade(subject, 7, 0).reason, "bad_input");
    // edge: no counting grades yet
    const empty = { points: 0, weight_sum: 0, weights_complete: true };
    assert.ok(Math.abs(API.neededGrade(empty, 7, 2).value - 7) < 1e-9);
    assert.ok(Math.abs(API.projectedAverage(empty, 8, 2).value - 8) < 1e-9);
});

test("totalUnread sums folders and linkIsSafe only allows http(s)/mailto", () => {
    assert.equal(API.totalUnread([{ unread: 3 }, { unread: 0 }, { unread: "2" }]), 5);
    assert.equal(API.totalUnread([]), 0);
    assert.equal(API.totalUnread(null), 0);
    assert.equal(API.linkIsSafe("https://example.org/museum"), true);
    assert.equal(API.linkIsSafe("http://example.org"), true);
    assert.equal(API.linkIsSafe("mailto:a@example.org"), true);
    assert.equal(API.linkIsSafe("javascript:alert(1)"), false);
    assert.equal(API.linkIsSafe("file:///etc/passwd"), false);
    assert.equal(API.linkIsSafe("data:text/html,x"), false);
});

test("a request that is called off is aborted and never answers", () => {
    const calls = [];
    let cancelled = 0;
    const off = XHRAPI.request({ url: "http://relay/api/v1/events", longpoll: true, later: () => () => { cancelled++; } },
        (status) => calls.push(status));
    const x = FakeXHR.last;
    x.abort = () => { x.aborted = (x.aborted || 0) + 1; x.respond(0, ""); };
    off();
    off();
    assert.deepEqual([x.aborted, cancelled, calls.length], [1, 1, 0]);
    const late = XHRAPI.request({ url: "http://relay/x" }, (status) => calls.push(status));
    const y = FakeXHR.last;
    y.abort = () => { y.aborted = true; };
    y.respond(204, "");
    late();
    assert.deepEqual([calls.length, y.aborted], [1, undefined]);
});

test("an error inside a 200 is an error, with the relay's own words", () => {
    const calls = [];
    XHRAPI.request({ url: "http://relay/x" }, (status, data, err) => calls.push({ status, data, err }));
    const x = FakeXHR.last;
    assert.equal(x.headers["X-Status-In-Body"], "1");
    x.respond(200, '{"status":503,"error":{"code":"rate_limited","message":"Even wachten.","retry_after":7}}');
    assert.deepEqual(plain(calls[0]), { status: 503, data: null, err: { code: "rate_limited", message: "Even wachten.", retry_after: 7 } });
    XHRAPI.request({ url: "http://relay/y" }, (status, data, err) => calls.push({ status, data, err }));
    FakeXHR.last.respond(200, '{"status":"ok","items":[]}');
    assert.equal(calls[1].err, null);
});

test("a request that fails at once leaves nothing to call off", () => {
    const calls = [];
    const open = FakeXHR.prototype.open;
    FakeXHR.prototype.open = () => { throw new Error("bad url"); };
    const off = XHRAPI.request({ url: "x" }, (status, data, err) => calls.push(err.code));
    FakeXHR.prototype.open = open;
    assert.deepEqual([calls.length, calls[0], off], [1, "bad_url", null]);
});

test("a day is one block: round at its ends, a line only between two lessons", () => {
    const at = (h) => `2026-12-15T${h}:00+01:00`;
    const day = { known: true, items: [{ id: "a", start: at("08:30"), end: at("09:20") }, { id: "b", start: at("09:20"), end: at("10:10") },
        { id: "x", status: "cancelled", start: at("10:30"), end: at("11:20") }, { id: "c", kind: "test", start: at("11:20"), end: at("12:10") }],
        breaks: [{ start: at("10:10"), end: at("10:30") }] };
    assert.deepEqual(plain(API.scheduleRows(day).map((r) => [r.first, r.last, r.line])),
        [[true, false, true], [false, false, false], [false, false, false], [false, false, true], [false, true, false]]);
    assert.equal(API.lessonAfter(day, day.items[1]).id, "c");
    assert.equal(API.lessonAfter(day, day.items[3]), null);
    assert.equal(API.lessonAfter(null, null), null);
    assert.deepEqual([API.hasTest(day), API.hasTest({ items: [{ kind: "test", status: "cancelled" }] }), API.hasTest(null)], [true, false, false]);
});

test("what Cijfers says about the subjects", () => {
    const grade = (id, number, weight, more) => ({ id, value: number === null ? null : "" + number, number, weight, ...more });
    const data = { grades: [grade("n", null, 1), grade("a", 7.5, 3, { description: "H2" }), grade("b", 4.8, 1, { sufficient: false }),
                            grade("c", 6.3, 3), grade("d", 9, 1, { counts: false })],
        subjects: [{ id: "3", name: "Wiskunde B", average: 6.6, points: 46.2, weight_sum: 7, weights_complete: true, grades: ["n", "a", "b", "c", "d"] },
                   { id: "4", name: "Gym", average: null, average_unweighted: null, average_magister: "V", grades: [] },
                   { id: "5", name: "Engels", average: null, average_unweighted: 5, grades: ["b"] }] };
    const rows = API.subjectRows(data);
    assert.deepEqual(plain(rows.map((r) => [r.name, r.last && r.last.id])), [["Wiskunde B", "a"], ["Gym", null], ["Engels", "b"]]);
    assert.ok(Number.isNaN(rows[1].average));
    assert.deepEqual(plain(API.overall(rows)), { average: 5.8, subjects: 2, low: 1 });
    assert.equal(API.overall([]).subjects, 0);
    const grades = API.subjectGrades(data, "3");
    assert.deepEqual(plain(API.chartPoints(grades)), [{ v: 6.3, ok: true }, { v: 4.8, ok: false }, { v: 7.5, ok: true }]);
    assert.equal(API.chartPoints(Array.from({ length: 30 }, (_, i) => grade("g" + i, 6, 1))).length, 12);
    // (46.2 - 22.5) / 4 = 5.9 before the 7.5
    assert.deepEqual(plain(API.lastEffect(data.subjects[0], grades)), { by: 0.7, name: "H2" });
    assert.equal(API.lastEffect({ ...data.subjects[0], weights_complete: false }, grades), null);
    assert.equal(API.lastEffect({ average: 7, points: 7, weight_sum: 1, weights_complete: true }, [grade("a", 7, 1)]), null);
});

test("the built-in relay is the one whose certificate the app carries", () => {
    const read = (f) => fs.readFileSync(path.join(__dirname, "..", f), "utf8");
    const url = new URL(/var relay = "([^"]+)"/.exec(read("qml/js/config.js"))[1]);
    assert.equal(url.protocol, "https:");
    assert.ok(read("src/main.cpp").includes(`QLatin1String("${url.hostname}"), QLatin1String(":/certs/relay.crt")`));
    assert.ok(read("app.qrc").includes("<file>certs/relay.crt</file>"));
    assert.doesNotMatch(read("certs/relay.crt"), /PRIVATE/);
    const cert = new (require("node:crypto").X509Certificate)(read("certs/relay.crt"));
    assert.ok(Date.parse(cert.validTo) > Date.now() + 365 * 86400e3, "the certificate runs out within a year");
});

test("a refresh only says so when there is something new", () => {
    const S = load("strings.js");
    assert.equal(S.refreshed({}), "Bijgewerkt.");
    assert.equal(S.refreshed(undefined), "Bijgewerkt.");
    assert.match(S.refreshed({ grades: { code: "stale", message: "x" } }), /geen nieuw antwoord/);
    assert.equal(S.refreshed({ grades: { code: "rate_limited", message: "Wacht 5 s." } }), "Wacht 5 s.");
});

test("all text can be read: WCAG contrast of 4.5 on what it is drawn on, in both themes", () => {
    const source = fs.readFileSync(path.join(__dirname, "../qml/Theme.qml"), "utf8");
    const luminance = (hex) => [1, 3, 5].map((i) => parseInt(hex.substr(i, 2), 16) / 255)
        .map((c) => c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4)
        .reduce((sum, c, i) => sum + c * [0.2126, 0.7152, 0.0722][i], 0);
    const pairs = ["text page", "text card", "text pressed", "sub page", "sub card", "sub quiet", "sub raised", "sub accentFill", "faint page", "faint card",
                   "accent page", "accent card", "accent accentFill", "ink solid", "bad page", "bad card", "bad badFill", "warn page", "warn card",
                   "warn warnFill", "good card", "good goodFill"];
    for (const light of [true, false]) {
        const colour = (name) => new RegExp(`property color ${name}: light \\? "(#\\w{6})" : "(#\\w{6})"`).exec(source)[light ? 1 : 2];
        for (const pair of pairs) {
            const [low, high] = pair.split(" ").map((name) => luminance(colour(name))).sort((a, b) => a - b);
            const ratio = (high + 0.05) / (low + 0.05);
            assert.ok(ratio >= 4.5, `${pair} is ${ratio.toFixed(2)} in the ${light ? "light" : "dark"} theme`);
        }
    }
});

test("a fail is what is shown as one: 5,46 reads 5,5", () => {
    assert.deepEqual([5.44, 5.46, 5.5, NaN].map((v) => API.fails(v)), [true, false, false, false]);
});
