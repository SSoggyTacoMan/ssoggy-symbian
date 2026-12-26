// Dutch dates, times, grades and sizes for the phone UI.  node --test apps/magister/phone/tests/*.test.js
"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const src = fs.readFileSync(path.join(__dirname, "..", "qml", "js", "format.js"), "utf8").replace(/^\.pragma library/m, "");
const ctx = {};
vm.createContext(ctx);
vm.runInContext(src, ctx);
const F = ctx;

test("long, short and chip dates are Dutch (no Intl)", () => {
    assert.equal(F.formatDateLong("2026-12-15"), "dinsdag 15 december");
    assert.equal(F.formatDateLong("2026-12-16"), "woensdag 16 december");
    assert.equal(F.formatDateLong("2026-12-25"), "vrijdag 25 december");
    assert.equal(F.formatDateLong(""), "");
    assert.equal(F.formatDateShort("2026-12-15"), "15 dec");
    assert.equal(F.formatDateShort("2026-03-01"), "1 mrt");
    assert.equal(F.formatDayAbbr("2026-12-15"), "di 15 dec");
    assert.equal(F.weekdayShort("2026-12-28"), "ma");
    assert.equal(F.dayNumber("2026-12-28"), "28");
    assert.equal(F.dayChipLabel("2026-12-28"), "ma 28");
});

test("ISO times use their own offset fields", () => {
    const start = "2026-12-17T08:30:00+01:00";
    const end = "2026-12-17T09:20:00+01:00";
    assert.equal(F.isoDate(start), "2026-12-17");
    assert.equal(F.formatTime(start), "08:30");
    assert.equal(F.formatTimeRange(start, end), "08:30–09:20");
    assert.equal(F.formatTimeRange(start, start), "08:30");
    assert.equal(F.formatTimeRange("", end), "");
    assert.equal(F.isoEpoch("2026-12-17T08:30:00+01:00"), Date.UTC(2026, 11, 17, 7, 30));
    assert.equal(F.isoEpoch("2026-12-17T08:30:00+00:00"), Date.UTC(2026, 11, 17, 8, 30));
});

test("message dates are vandaag / gisteren / short date", () => {
    const now = "2026-12-25T22:00:00+01:00";
    assert.equal(F.formatMessageDate("2026-12-25T07:00:00+01:00", now), "vandaag 07:00");
    assert.equal(F.formatMessageDate("2026-12-24T14:02:00+01:00", now), "gisteren 14:02");
    assert.equal(F.formatMessageDate("2026-12-15T14:02:00+01:00", now), "15 dec");
    assert.equal(F.formatMessageDate("", now), "");
    assert.equal(F.formatRelative("2026-12-25T19:00:00+01:00", now), "3 uur geleden");
    assert.equal(F.formatRelative("2026-12-25T21:45:00+01:00", now), "15 min geleden");
    assert.equal(F.formatRelative("2026-12-25T21:59:40+01:00", now), "zojuist");
    assert.equal(F.formatRelative("2026-12-24T20:00:00+01:00", now), "gisteren");
});

test("stale and updated labels", () => {
    assert.equal(F.updatedLabel("2026-12-15T10:00:00+01:00"), "bijgewerkt om 10:00");
    assert.equal(F.updatedLabel(""), "bijgewerkt");
    assert.equal(F.staleLabel("2026-12-15T10:00:00+01:00"), "offline — bijgewerkt om 10:00");
    assert.equal(F.staleLabel(""), "offline — oude gegevens");
    assert.equal(F.updatedLabel("2026-12-15T10:00:00+01:00", "2026-12-15T23:00:00"), "bijgewerkt om 10:00");
    assert.equal(F.staleLabel("2026-12-15T10:00:00+01:00", "2026-12-16T08:00:00"), "offline — bijgewerkt gisteren 10:00");
    assert.equal(F.staleLabel("2026-12-15T10:00:00+01:00", "2026-12-20T08:00:00"), "offline — bijgewerkt 15 dec");
});

test("grades, averages, weights and input numbers use a comma", () => {
    assert.equal(F.gradeValue("7.5"), "7,5");
    assert.equal(F.gradeValue("V"), "V");
    assert.equal(F.gradeValue(null), "—");
    assert.equal(F.formatAverage(6.6), "6,6");
    assert.equal(F.formatAverage(6.65), "6,7");
    assert.equal(F.formatNeeded(7.04), "7,1");
    assert.equal(F.formatNeeded(7), "7,0");
    assert.equal(F.formatNeeded((6 * 3 - 11) / 1), "7,0");
    assert.equal(F.formatAverage(null), "—");
    assert.equal(F.formatWeight(3), "3");
    assert.equal(F.formatWeight(2.5), "2,5");
    assert.equal(F.formatWeight(null), "?");
    assert.equal(F.parseNumber("7,5"), 7.5);
    assert.equal(F.parseNumber(" 8 "), 8);
    assert.equal(F.parseNumber(""), Number.NaN);
    assert.equal(F.parseNumber("abc"), Number.NaN);
    assert.equal(F.parseNumber("7,5,1"), Number.NaN);
    assert.ok(Number.isNaN(F.parseNumber("7,5,1")));
});

test("file sizes and preview trimming", () => {
    assert.equal(F.formatSize(69), "69 B");
    assert.equal(F.formatSize(1536), "1,5 kB");
    assert.equal(F.formatSize(1572864), "1,5 MB");
    assert.equal(F.formatSize(-1), "");
    assert.equal(F.trimText("  hallo\n   wereld  ", 50), "hallo wereld");
    assert.equal(F.trimText("een lange zin", 8), "een lan…");
    assert.equal(F.trimText("kort", 50), "kort");
    assert.equal(F.trimText(null, 10), "");
});

test("relay markup becomes what Qt 4.7 StyledText can draw", () => {
    const markup = '<b><a href="https://x.test/?a=1&amp;b=2">site</a></b> <u>onder</u><br>a &lt; b <i>c</i>';
    const out = F.styled(markup, "#7CB6F0");
    assert.equal(out, '<b><font color="#7CB6F0">site</font></b> onder<br>a &lt; b <i>c</i>');
    assert.ok(!/<(?!\/?(b|i|br|font)\b)/.test(out));
    assert.equal(F.styled(undefined, "#fff"), "");
});

test("news that arrives together gets one banner", () => {
    const grade = { type: "grade.new", data: { subject: "Wiskunde B", value: "7.5" } };
    const mail = { type: "message.new", data: { subject: "Museumdag" } };
    assert.equal(F.newsText([]), "");
    assert.equal(F.newsText([grade]), "Nieuw cijfer: Wiskunde B 7,5");
    assert.equal(F.newsText([mail, { type: "account.changed" }]), "Nieuw bericht: Museumdag");
    assert.equal(F.newsText([grade, grade, mail, { type: "schedule.changed" }]), "1 nieuw bericht, 2 nieuwe cijfers, rooster gewijzigd");
    assert.equal(F.newsText([{ type: "schedule.changed" }, { type: "schedule.changed" }]), "Rooster gewijzigd");
    assert.equal(F.newsText([{ type: "grade.changed", data: { reason: "weights" } }, { type: "iets.anders" }]), "");
});

test("the relay's clock runs on between answers", () => {
    const schedule = { now: "2026-12-15T10:00:00+01:00", got: "1800000000000" };
    assert.equal(F.clockAt(schedule, 1800000000000), "2026-12-15T10:00:00");
    assert.equal(F.clockAt(schedule, 1800000000000 + 65 * 60000), "2026-12-15T11:05:00");
    assert.equal(F.clockAt(schedule, 1800000000000 + 14 * 3600000), "2026-12-16T00:00:00");
    assert.equal(F.clockAt(schedule, 1799999999999), "");        // the phone's clock was set back
    assert.equal(F.clockAt({ now: schedule.now }, 1800000000000), "");
    assert.equal(F.clockAt(null, 1), "");
});

test("initials, durations, days and weeks", () => {
    assert.deepEqual(["F. Yilmaz", "Sam de Vries", "Roostermaker", "Concië rge", "", null].map(F.initials), ["FY", "SV", "R", "CR", "?", "?"]);
    assert.deepEqual([50, 60, 95].map(F.duration), ["50 min", "1 u", "1 u 35"]);
    assert.equal(F.minutesBetween("2026-12-15T10:00:30", "2026-12-15T10:10:00+01:00"), 10);
    const start = (iso) => F.startsIn("2026-12-15T10:05:00", iso);
    assert.equal(start("2026-12-15T10:30:00+01:00"), "over 25 min");
    assert.equal(start("2026-12-15T13:30:00+01:00"), "om 13:30");
    assert.equal(start("2026-12-16T08:30:00+01:00"), "morgen om 08:30");
    assert.equal(start("2026-12-18T08:30:00+01:00"), "vrijdag om 08:30");
    assert.equal(F.startsIn("", "2026-12-18T08:30:00+01:00"), "om 08:30");
    assert.deepEqual(["2026-12-15", "2026-12-16", "2026-12-18"].map((d) => F.dayName(d, "2026-12-15")), ["Vandaag", "Morgen", "Vrijdag"]);
    assert.equal(F.dayName("2026-12-15", ""), "Dinsdag");
    assert.deepEqual(["2026-12-15", "2026-01-01", "2027-01-01", "2024-12-30"].map(F.weekNumber), [51, 1, 53, 1]);
});
