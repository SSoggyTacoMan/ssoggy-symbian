"use strict";
process.env.TZ = "Europe/Amsterdam";
const test = require("node:test");
const assert = require("node:assert/strict");
const { load, plain } = require("./load.js");

const U = load("util.js");
const F = load("format.js");
const S = load("strings.js");

test("relayUrl completes what people type", () => {
    const cases = {
        "192.168.1.10": "http://192.168.1.10:8790", " 192.168.1.10:9000/ ": "http://192.168.1.10:9000", "HTTP://mac.local": "http://mac.local:8790",
        "https://pers.example/": "https://pers.example", "https://pers.example/sympress/": "https://pers.example/sympress",
        "": "", "ftp://x": "", "http://": "", "http://a@b": "", "a?b": "",
    };
    for (const typed in cases) assert.equal(U.relayUrl(typed), cases[typed], typed);
});

test("codes", () => {
    assert.ok(U.hasCode("123 456"));
    assert.equal(U.cleanCode(" 123 456 "), "123456");
    for (const bad of ["12345", "1234567", "abcdef", ""]) assert.ok(!U.hasCode(bad));
});

test("rows always have the same keys and types", () => {
    const full = plain(U.row({ id: 1, feed_id: 2, feed_title: "NOS", title: "a", summary: "b", published_at: "x", unread: true, starred: false, audio: {} }, 5, "Vandaag", "08:00"));
    const bare = plain(U.row({ id: 3, feed_id: 2, title: null, audio: null }, 0, "", ""));
    assert.deepEqual(Object.keys(full), Object.keys(bare));
    for (const k in full) assert.equal(typeof full[k], typeof bare[k], k);
    assert.equal(full.hasAudio, true);
});

test("next unread goes on from the open article and wraps", () => {
    const list = [{ id: 1, unread: true }, { id: 2, unread: false }, { id: 3, unread: true }, { id: 4, unread: false }];
    assert.equal(U.nextUnread(list, 1).id, 3);
    assert.equal(U.nextUnread(list, 3).id, 1);
    assert.equal(U.nextUnread(list, 99).id, 1);
    assert.equal(U.nextUnread([{ id: 1, unread: true }], 1), null);
    assert.equal(U.nextUnread([], 1), null);
});

test("newest is the `before` of mark all read", () => {
    assert.equal(U.newest([{ published_at: "2026-12-15T09:00:00Z" }, { published_at: "2026-12-16T09:00:00Z" }, {}]), "2026-12-16T09:00:00Z");
    assert.equal(U.newest([]), "");
});

test("the queue keeps the last wish per entry", () => {
    let q = [];
    q = U.queueAdd(q, 1, "read", true);
    q = U.queueAdd(q, 1, "star", true);
    q = U.queueAdd(q, 1, "read", false);
    q = U.queueAdd(q, 2, "read", false);
    assert.deepEqual(plain(q), [{ id: 1, kind: "star", on: true }, { id: 1, kind: "read", on: false }, { id: 2, kind: "read", on: false }]);
});

test("the queue goes out in as few requests as possible", () => {
    let q = [];
    for (const [id, kind, on] of [[1, "read", true], [2, "star", true], [3, "read", true], [4, "read", false]]) q = U.queueAdd(q, id, kind, on);
    const sent = [];
    for (let next; (next = U.queueNext(q)); q = U.queueDone(q, next.items)) sent.push(plain([next.path, next.body]));
    assert.deepEqual(sent, [["/entries/read", { ids: [1, 3], read: true }], ["/entries/2/star", { starred: true }], ["/entries/read", { ids: [4], read: false }]]);
    assert.equal(U.queueNext([]), null);
});

test("a change made while a request was under way stays in the queue", () => {
    let q = U.queueAdd([], 1, "read", true);
    const next = U.queueNext(q);
    q = U.queueAdd(q, 1, "read", false);
    assert.deepEqual(plain(U.queueDone(q, next.items)), [{ id: 1, kind: "read", on: false }]);
});

test("lists from the relay show what is still in the queue", () => {
    const q = [{ id: 1, kind: "read", on: true }, { id: 2, kind: "star", on: true }, { id: 9, kind: "read", on: true }];
    const list = U.withQueue([{ id: 1, unread: true, starred: false }, { id: 2, unread: true, starred: false }], q);
    assert.deepEqual(plain(list), [{ id: 1, unread: false, starred: false }, { id: 2, unread: true, starred: true }]);
});

test("markup becomes blocks", () => {
    const markup = "Een <b>vet</b> woord &amp; meer.\n\n[[img:1]]\n\n<b>Kop &lt;1&gt;</b>\n\n• punt\n\n12. twaalf\n\n&gt; Citaat\n\nA &amp;lt; B\n\n[[img:7]]\n\n<b>a</b> en <b>b</b>";
    assert.deepEqual(plain(U.blocks(markup, ["/api/v1/x"])), [
        { kind: "text", text: "Een <b>vet</b> woord &amp; meer.", rich: true, image: "" },
        { kind: "image", text: "", rich: false, image: "/api/v1/x" },
        { kind: "head", text: "Kop <1>", rich: false, image: "" },
        { kind: "item", text: "• punt", rich: false, image: "" },
        { kind: "item", text: "12. twaalf", rich: false, image: "" },
        { kind: "quote", text: "Citaat", rich: false, image: "" },
        { kind: "text", text: "A &lt; B", rich: false, image: "" },
        { kind: "text", text: "<b>a</b> en <b>b</b>", rich: true, image: "" },
    ]);
    assert.deepEqual(plain(U.blocks("", [])), []);
    assert.deepEqual(plain(U.blocks(null)), []);
});

test("the note says why there is only a summary", () => {
    assert.equal(U.sourceNote({ partial: false }, S), "Volledig artikel");
    assert.equal(U.sourceNote({ partial: false, truncated: true }, S), "Volledig artikel. Het artikel is ingekort.");
    assert.equal(U.sourceNote({ partial: true, reason: "consent" }, S), "Samenvatting. De site vraagt eerst om cookies.");
    assert.equal(U.sourceNote({ partial: true, reason: "iets nieuws" }, S), "Samenvatting");
    assert.match(U.sourceNote({ partial: true, pending: true }, S), /haalt het artikel nog op/);
});

test("which saved articles are good enough", () => {
    assert.ok(U.articleIsFinal({ partial: false }));
    assert.ok(U.articleIsFinal({ partial: true, reason: "paywall" }));
    for (const d of [null, { partial: true, pending: true }, { partial: true, reason: "timeout" }]) assert.ok(!U.articleIsFinal(d));
});

test("small things", () => {
    assert.deepEqual([1, 2, 3, 4, 50].map((n) => U.backoff(n)), [2000, 5000, 15000, 60000, 60000]);
    assert.equal(U.textSize(-1), 16);
    assert.equal(U.textSize(9), 27);
    assert.equal(U.letter("De Telegraaf"), "T");
    assert.equal(U.letter(""), "?");
    assert.equal(U.plain("<b>x"), "‹b>x");
    assert.ok(U.safeLink("https://a.example/x"));
    for (const bad of ["javascript:x", "file:///e:/x", "", null, "tel:112"]) assert.ok(!U.safeLink(bad));
});

test("dates", () => {
    const now = F.parseIso("2026-12-16T09:00:00Z");
    assert.equal(now, Date.UTC(2026, 11, 16, 9));
    assert.equal(F.parseIso("onzin"), 0);
    assert.equal(F.clock(now), "10:00");
    const day = (iso) => F.dayLabel(F.parseIso(iso), now, "Vandaag", "Gisteren");
    assert.equal(day("2026-12-15T23:30:00Z"), "Vandaag");       // 00:30 in the Netherlands
    assert.equal(day("2026-12-15T22:30:00Z"), "Gisteren");
    assert.equal(day("2026-12-14T09:00:00Z"), "maandag 14 december");
    assert.equal(day("2025-12-14T09:00:00Z"), "zondag 14 december 2025");
    assert.equal(day(""), "");
    assert.equal(F.longDate(F.parseIso("2026-12-16T07:42:00Z"), now), "vandaag 08:42");
    assert.equal(F.longDate(F.parseIso("2026-12-15T20:10:00Z"), now), "gisteren 21:10");
    assert.equal(F.longDate(F.parseIso("2026-12-01T08:00:00Z"), now), "1 december 2026, 09:00");
    assert.equal(F.updated(now, now, "om ", "op "), "om 10:00");
    assert.equal(F.updated(now - 86400000, now, "om ", "op "), "op 15 december 10:00");
    assert.equal(F.updated(0, now, "om ", "op "), "");
});

test("a day after the clock changed is still one day ago", () => {
    assert.equal(F.daysAgo(F.parseIso("2026-10-24T20:00:00Z"), F.parseIso("2026-10-25T20:00:00Z")), 1);
});

test("durations and numbers", () => {
    assert.equal(F.duration(65000), "1:05");
    assert.equal(F.duration(3725000), "1:02:05");
    assert.equal(F.megabytes(98992329), "99 MB");
    assert.equal(F.megabytes(null), "");
    assert.equal(F.badge(1000), "999+");
});

test("links in an article get a colour that can be read on black", () => {
    const [b] = U.blocks('Zie <a href="https://x.example/?a=1&amp;b=2"><b>dit</b> stuk</a> en <a href="https://y.example/">dat</a>.', [], "#7DB7FF");
    assert.equal(b.text, 'Zie <a href="https://x.example/?a=1&amp;b=2"><font color="#7DB7FF"><b>dit</b> stuk</font></a> en <a href="https://y.example/"><font color="#7DB7FF">dat</font></a>.');
});

test("a new account is fetching until one feed has answered", () => {
    assert.equal(U.stillFetching([]), false);
    assert.equal(U.stillFetching([{ last_ok_at: null, last_error: null }, {}]), true);
    assert.equal(U.stillFetching([{ last_ok_at: null, last_error: null }, { last_ok_at: "2026-12-26T10:00:00Z" }]), false);
    assert.equal(U.stillFetching([{ last_error: "De site is niet bereikbaar." }]), false);
});

test("link colour and the article's own text colours are readable on the app's black", () => {
    const T = load("theme.js");
    const light = (hex) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255)
        .map((c) => (c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4)).reduce((sum, c, i) => sum + c * [0.2126, 0.7152, 0.0722][i], 0);
    const contrast = (a, b) => (Math.max(light(a), light(b)) + 0.05) / (Math.min(light(a), light(b)) + 0.05);
    for (const fg of [T.link, T.text, T.text2, T.text3, T.accent, T.red]) assert.ok(contrast(fg, T.bg) >= 4.5, fg);
});

test("a feed that is switched off is not waited for", () => {
    assert.equal(U.stillFetching([{ enabled: false }]), false);
    assert.equal(U.stillFetching([{ enabled: false }, { enabled: true }]), true);
    assert.equal(U.stillFetching([{ enabled: false }, { enabled: true, last_ok_at: "2026-12-26T10:00:00Z" }]), false);
});
