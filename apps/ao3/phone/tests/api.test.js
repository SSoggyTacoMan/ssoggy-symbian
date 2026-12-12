// Tests for qml/js/Api.js (what the reader shows and where it navigates).  node --test apps/ao3/phone/tests/*.test.js
"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const SRC = fs.readFileSync(path.join(__dirname, "..", "qml", "js", "Api.js"), "utf8").replace(/^\.pragma library/m, "");
const ctx = {};
vm.createContext(ctx);
vm.runInContext(SRC, ctx);
const A = ctx;
// Objects built inside the vm have another realm's prototypes: round-trip them for deepEqual.
const plain = (v) => JSON.parse(JSON.stringify(v));

test("joinUrl trims slashes and adds the missing one", () => {
    assert.equal(A.joinUrl("https://r.example/ao3/", "/v1/library"), "https://r.example/ao3/v1/library");
    assert.equal(A.joinUrl("https://r.example/ao3", "v1/library"), "https://r.example/ao3/v1/library");
    assert.equal(A.joinUrl("", "/v1/health"), "/v1/health");
});

test("endpoint urls encode ids and queries", () => {
    assert.equal(A.libUrl("https://r"), "https://r/v1/library");
    assert.equal(A.bookUrl("https://r", "abc123"), "https://r/v1/book/abc123");
    assert.equal(A.chUrl("https://r", "a b", 3, 2), "https://r/v1/book/a%20b/ch/3?page=2");
    assert.equal(A.coverUrl("https://r", "x", true), "https://r/v1/book/x/cover?inline=1");
    assert.equal(A.coverUrl("https://r", "x", false), "https://r/v1/book/x/cover");
    assert.equal(A.searchUrl("https://r", "x", "a&b =?"), "https://r/v1/book/x/search?q=a%26b%20%3D%3F");
    assert.equal(A.progressUrl("https://r", "x"), "https://r/v1/book/x/progress");
    assert.equal(A.healthUrl("https://r"), "https://r/v1/health");
});

test("parseJson never throws", () => {
    assert.deepEqual(plain(A.parseJson('{"a":1}')), { ok: true, data: { a: 1 }, error: "" });
    const bad = A.parseJson("<html>429</html>");
    assert.equal(bad.ok, false);
    assert.equal(bad.data, null);
    assert.ok(bad.error.length > 0);
});

test("progress labels are empty without progress and 1-based with it", () => {
    assert.equal(A.rowProgressLabel({ chapters: 5, progress: null }), "");
    assert.equal(A.rowProgressLabel({ chapters: 5, progress: { ch: 2, page: 1 } }), "Ch 3/5 · p 2");
    assert.equal(A.bookProgressLabel({ chapters: [1, 2, 3], progress: { ch: 0, page: 0 } }), "Ch 1/3 · p 1");
    assert.equal(A.bookProgressLabel({ chapters: [1], progress: null }), "");
});

test("page and toc labels", () => {
    assert.equal(A.pageLabel({ title: "Two", page: 0, pages: 4 }), "Two · 1/4");
    assert.equal(A.pageLabel(null), "");
    assert.equal(A.tocLabel({ title: "Two", pages: 12 }, 1), "2. Two (12 p)");
    assert.equal(A.tocLabel({}, 0), "1. Chapter 1");
});

test("base64 round-trips arbitrary bytes", () => {
    for (const len of [0, 1, 2, 3, 4, 100, 255]) {
        let s = "";
        for (let i = 0; i < len; i++) s += String.fromCharCode((i * 37 + len) % 256);
        assert.equal(A.b64decode(A.b64encode(s)), s, "len " + len);
    }
    // known vector: "Man" -> "TWFu", "Ma" -> "TWE=", "M" -> "TQ=="
    assert.equal(A.b64encode("Man"), "TWFu");
    assert.equal(A.b64encode("Ma"), "TWE=");
    assert.equal(A.b64encode("M"), "TQ==");
    assert.equal(A.b64decode("TWFu"), "Man");
    assert.equal(A.b64decode("TWE="), "Ma");
    assert.equal(A.b64decode("TQ=="), "M");
});

test("dataUri builds an image data URI", () => {
    assert.equal(A.dataUri("image/png", "AAAA"), "data:image/png;base64,AAAA");
});

test("fontPixelSize clamps the boost", () => {
    assert.equal(A.fontPixelSize(0), 18);
    assert.equal(A.fontPixelSize(-99), 14);
    assert.equal(A.fontPixelSize(99), 28);
    assert.equal(A.fontPixelSize(1), 21);
});

test("etaLabel estimates minutes left from the fraction read", () => {
    // 10 000 words, 10 chapters, 200 wpm
    assert.equal(A.etaLabel(10000, 10, 4, 0, 2), "~30 min left");   // 40% read -> 6000/200
    assert.equal(A.etaLabel(0, 10, 0, 0, 1), "");
    assert.equal(A.etaLabel(10000, 0, 0, 0, 1), "");
    assert.equal(A.etaLabel(10000, 10, 0, 0, 1), "~50 min left");   // at the start
    assert.equal(A.etaLabel(10000, 10, 9, 0, 1), "~5 min left");     // 90% read
    assert.equal(A.etaLabel(10000, 10, 99, 0, 1), "~0 min left");    // past the end clamps
    assert.equal(A.etaLabel(10000, 10, -5, 0, 1), "~50 min left");   // negative clamps to start
});

test("sortBooks: title alphabetical, recent puts newest progress first", () => {
    const books = [
        { title: "zebra", progress: null },
        { title: "Apple", progress: { ch: 0, page: 0, at: 100 } },
        { title: "mango", progress: { ch: 2, page: 1, at: 300 } },
    ];
    const byTitle = plain(A.sortBooks(books, "title"));
    assert.deepEqual(byTitle.map((b) => b.title), ["Apple", "mango", "zebra"]);
    const byRecent = plain(A.sortBooks(books, "recent"));
    assert.deepEqual(byRecent.map((b) => b.title), ["mango", "Apple", "zebra"]);
    // input not mutated, unknown mode falls back to title, empty input ok
    assert.equal(books[0].title, "zebra");
    assert.deepEqual(plain(A.sortBooks(books, "bogus")).map((b) => b.title), ["Apple", "mango", "zebra"]);
    assert.deepEqual(plain(A.sortBooks([], "recent")), []);
    assert.deepEqual(plain(A.sortBooks(null, "recent")), []);
});

test("filterBooks matches title or author, case-insensitive, empty q returns all", () => {
    const books = [{ title: "Long Sample", author: "writer one" }, { title: "Tale", author: "Writer Two" }];
    assert.equal(A.filterBooks(books, "").length, 2);
    assert.equal(A.filterBooks(books, "  ").length, 2);
    assert.deepEqual(plain(A.filterBooks(books, "LONG")).map((b) => b.title), ["Long Sample"]);
    assert.deepEqual(plain(A.filterBooks(books, "writer")).length, 2);
    assert.deepEqual(plain(A.filterBooks(books, "zzz")), []);
    assert.deepEqual(plain(A.filterBooks(null, "x")), []);
});

test("globalHitLabel formats a /v1/search hit", () => {
    assert.equal(A.globalHitLabel({ title: "Long Sample", ch: 2, page: 4, snippet: "…a needle…" }),
                 "Long Sample — Ch 3 p 5: …a needle…");
    assert.equal(A.globalHitLabel(null), "");
    assert.equal(A.globalHitLabel({}), "? — Ch 1 p 1: ");
});

test("bookmarkUrl and bookmarkLabel", () => {
    assert.equal(A.bookmarkUrl("https://r", "abc"), "https://r/v1/book/abc/bookmark");
    assert.equal(A.bookmarkUrl("https://r", "abc", 3), "https://r/v1/book/abc/bookmark/3");
    assert.equal(A.bookmarkLabel({ ch: 2, page: 4, note: "the good part" }), "Ch 3 p 5 — the good part");
    assert.equal(A.bookmarkLabel({ ch: 0, page: 0, note: "" }), "Ch 1 p 1");
    assert.equal(A.bookmarkLabel(null), "");
});

test("continueAt uses stored progress or the first page", () => {
    assert.deepEqual(plain(A.continueAt({ chapters: [1, 2], progress: { ch: 1, page: 3 } })), { ch: 1, page: 3 });
    assert.deepEqual(plain(A.continueAt({ chapters: [1, 2], progress: null })), { ch: 0, page: 0 });
    assert.deepEqual(plain(A.continueAt(null)), { ch: 0, page: 0 });
});
