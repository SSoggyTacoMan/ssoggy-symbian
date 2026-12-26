// The school lists as phone rows, the week view and the school URLs.  node --test apps/magister/phone/tests/*.test.js
"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

function load(rel) {
    const src = fs.readFileSync(path.join(__dirname, "..", "qml", "js", rel), "utf8").replace(/^\.pragma library/m, "");
    const ctx = {};
    vm.createContext(ctx);
    vm.runInContext(src, ctx);
    return ctx;
}
const L = load("lists.js");
const API = load("api.js");
const plain = (v) => JSON.parse(JSON.stringify(v));
const NOW = "2026-12-15T10:00:00+01:00";

test("assignments say where they stand, late ones against the relay's clock", () => {
    const items = [
        { id: "1", title: "Verslag", subject: "Natuurkunde", status: "open", due: "2026-12-17T23:59:00+01:00" },
        { id: "2", title: "Oud", subject: "", status: "open", due: "2026-12-01T23:59:00+01:00" },
        { id: "3", title: "In", status: "submitted", due: null }, { id: "4", title: "Cijfer", status: "graded" },
        { id: "5", title: "Dicht", status: "closed", due: "2026-12-01T00:00:00+01:00" }];
    const rows = L.rows("assignments", { items }, NOW);
    assert.deepEqual(plain(rows.map((r) => [r.badge, r.tone])),
        [["Open", "warn"], ["Te laat", "bad"], ["Ingeleverd", "good"], ["Beoordeeld", "good"], ["Gesloten", ""]]);
    assert.equal(rows[0].sub, "Natuurkunde · inleveren do 17 dec");
    assert.equal(rows[2].sub, "");
});

test("hidden and archived study guides and parts stay away", () => {
    const studies = { items: [
        { id: "1", title: "A", kind: "studiewijzer", to: "2027-01-14T10:00:00+01:00", visible: true, archived: false },
        { id: "2", title: "B", kind: "project", visible: false }, { id: "3", title: "C", archived: true }] };
    assert.deepEqual(plain(L.rows("studies", studies, NOW)),
        [{ id: "1", title: "A", sub: "Studiewijzer · t/m do 14 jan", extra: "", badge: "", tone: "" }]);
    const guide = { sections: [{ id: "9", title: "P1", from: "2026-12-01T00:00:00+01:00", to: "2026-12-08T00:00:00+01:00" },
                               { id: "8", title: "Weg", visible: false }] };
    assert.deepEqual(plain(L.rows("guide", guide, NOW).map((r) => r.sub)), ["di 1 dec t/m di 8 dec"]);
});

test("activities and absences", () => {
    const acts = L.rows("activities", { items: [
        { id: "1", title: "Reis", open: true, sign_up_to: "2026-12-25T10:00:00+01:00" },
        { id: "2", title: "Herkansing", open: false, sign_up_from: "2026-11-25T10:00:00+01:00", sign_up_to: "2026-12-05T10:00:00+01:00" }] }, NOW);
    assert.equal(acts[0].sub, "inschrijven t/m vr 25 dec");
    assert.equal(acts[1].badge, "Dicht");
    const data = { items: [
        { id: "1", type: "late", start: "2026-12-15T08:25:00+01:00", end: "2026-12-15T08:30:00+01:00", allowed: true, description: "Te laat", lesson: 1 },
        { id: "2", type: "nieuw", start: "2026-12-12T09:00:00+01:00", allowed: false, description: "Tandarts" }] };
    const rows = L.rows("absences", data, NOW);
    assert.equal(rows[0].sub, "di 15 dec · 08:25–08:30 · lesuur 1");
    assert.equal(rows[0].extra, "");
    assert.deepEqual(plain([rows[1].title, rows[1].extra, rows[1].badge, rows[1].tone]), ["Verzuim", "Tandarts", "Ongeoorloofd", "bad"]);
    assert.equal(L.absenceLine(data, "2026-12-15"), "Verzuim vandaag: Te laat 08:25");
    assert.equal(L.absenceLine(data, "2026-12-12"), "Verzuim vandaag: Verzuim 09:00 (ongeoorloofd)");
    assert.equal(L.absenceLine(data, "2026-12-16"), "");
    assert.equal(L.absenceLine(null, "2026-12-15"), "");
    const ill = [8, 9, 10].map((h) => ({ type: "sick", start: `2026-12-15T${h < 10 ? "0" : ""}${h}:30:00+01:00`, allowed: true }));
    const late = { type: "late", start: "2026-12-15T13:05:00+01:00", allowed: false };
    assert.equal(L.absenceLine({ items: [...ill, late] }, "2026-12-15"), "Verzuim vandaag: Ziek, 3 lessen, Te laat 13:05 (ongeoorloofd)");
    assert.deepEqual(plain(L.rows("absences", null, NOW)), []);
});

test("the week view lists every day, empty and unknown ones too", () => {
    const rows = L.weekRows([
        { date: "2026-12-18", known: true, items: [
            { title: "Nederlands", start: "2026-12-18T11:20:00+01:00", status: "changed", kind: "lesson", location: "B104" },
            { title: "Weg", start: "2026-12-18T12:40:00+01:00", status: "cancelled", kind: "test" }] },
        { date: "2026-12-19", known: true, items: [] }, { date: "2026-12-20", known: false, items: [] }]);
    assert.deepEqual(plain(rows.map((r) => r.header ? r.text : r.time + " " + r.text)),
        ["vr 18 dec", "11:20 Nederlands", "12:40 Weg", "za 19 dec", " Geen lessen", "zo 20 dec", " Niet opgehaald"]);
    assert.deepEqual(plain(rows.slice(1, 3).map((r) => r.tone)), ["warn", "off"]);
});

test("a nonce the relay accepts, different every time", () => {
    const a = L.nonce(), b = L.nonce();
    assert.match(a, /^[A-Za-z0-9-]{8,64}$/);
    assert.notEqual(a, b);
});

test("school URLs", () => {
    const b = "http://r";
    assert.equal(API.assignmentsUrl(b, ""), "http://r/api/v1/assignments");
    assert.equal(API.studiesUrl(b, "7"), "http://r/api/v1/studiewijzers?child=7");
    assert.equal(API.studyUrl(b, "1", ""), "http://r/api/v1/studiewijzers/1");
    assert.equal(API.sectionUrl(b, "1", "2", ""), "http://r/api/v1/studiewijzers/1/sections/2");
    assert.equal(API.sectionFileUrl(b, "1", "2", "3", "7"), "http://r/api/v1/studiewijzers/1/sections/2/attachments/3?child=7");
    assert.equal(API.activitiesUrl(b, ""), "http://r/api/v1/activities");
    assert.equal(API.activityUrl(b, "4", ""), "http://r/api/v1/activities/4");
    assert.equal(API.signupUrl(b, "4", "5", true, ""), "http://r/api/v1/activities/4/elements/5/subscribe");
    assert.equal(API.signupUrl(b, "4", "5", false, "7"), "http://r/api/v1/activities/4/elements/5/unsubscribe?child=7");
    assert.equal(API.absencesUrl(b, "", "", ""), "http://r/api/v1/absences");
    assert.equal(API.absencesUrl(b, "2026-12-01", "2026-12-02", "7"), "http://r/api/v1/absences?from=2026-12-01&to=2026-12-02&child=7");
    assert.equal(API.contactsUrl(b, "van dijk"), "http://r/api/v1/contacts?q=van%20dijk");
});

test("a message list keeps its lower pages when the first one comes in again", () => {
    const ids = (rows) => plain(rows).map((r) => r.id);
    const list = (...n) => n.map((id) => ({ id: "" + id }));
    assert.deepEqual(ids(L.append(list(9, 8), list(8, 7))), ["9", "8", "7"]);
    // one new message pushed "6" down to the second page
    const old = list(9, 8, 7, 6, 5, 4), first = list(10, 9, 8, 7);
    assert.deepEqual(ids(L.append(first, L.below(old, first))), ["10", "9", "8", "7", "6", "5", "4"]);
    assert.deepEqual(ids(L.below(old, list(30, 29))), []);      // another list
    assert.deepEqual(ids(L.below(old, [])), []);
    assert.deepEqual(ids(L.below([], first)), []);
});

test("a lesson's own page and its tags", () => {
    const lesson = { kind: "test", label: "Proefwerk", status: "changed", start: "2026-12-15T13:30:00+01:00", end: "2026-12-15T14:20:00+01:00",
                     period_label: "6", location: "C201", teachers: ["J. Kuipers"] };
    assert.deepEqual(plain(L.lessonFacts(lesson)), [{ icon: "clock", text: "di 15 dec, 13:30 \u2013 14:20, uur 6" },
        { icon: "pin", text: "C201" }, { icon: "person", text: "J. Kuipers" }]);
    assert.deepEqual(plain(L.lessonFacts({ all_day: true, start: "2026-12-15T00:00:00+01:00", teachers: [] })),
        [{ icon: "clock", text: "di 15 dec, hele dag" }]);
    assert.deepEqual(plain(L.lessonTags(lesson)).map((t) => t.text + ":" + t.tone), ["Gewijzigd:warn", "Proefwerk:bad"]);
    assert.deepEqual(plain(L.lessonTags({ kind: "homework", status: "normal", done: true })), [{ text: "Huiswerk af", tone: "good" }]);
    assert.deepEqual(plain(L.lessonTags({ kind: "lesson", status: "normal" })), []);
    assert.deepEqual(plain(L.unread([{ id: 1 }, { id: 2, unread: true }, { id: 3, unread: true }], 1)), [{ id: 2, unread: true }]);
});
