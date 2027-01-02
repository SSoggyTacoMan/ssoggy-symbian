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
    assert.equal(A.rowProgressLabel({ chapters: 5, progress: { ch: 2, page: 1 } }), "Chapter 3 of 5, page 2");
    assert.equal(A.rowProgressLabel({ chapters: 5, progress: { ch: 9, page: 0 } }), "Chapter 10 of 5, page 1");
    assert.equal(A.rowProgressLabel({ chapters: 5, progress: { ch: -1, page: 0 } }), "Chapter 0 of 5, page 1");
    assert.equal(A.bookProgressLabel({ chapters: [1, 2, 3], progress: { ch: 0, page: 0 } }), "Chapter 1 of 3, page 1");
    assert.equal(A.bookProgressLabel({ chapters: [1], progress: null }), "");
});

test("rowPlaceShort names the chapter, or the page of a one-chapter work", () => {
    assert.equal(A.rowPlaceShort({ chapters: 5, progress: null }), "");
    assert.equal(A.rowPlaceShort({ chapters: 5, progress: { ch: 2, page: 1 } }), "Chapter 3");
    assert.equal(A.rowPlaceShort({ chapters: 1, progress: { ch: 0, page: 2 } }), "Page 3");
    assert.equal(A.rowPlaceShort(null), "");
});

test("httpErrText says what to do, and never shows a proxy's HTML", () => {
    assert.match(A.httpErrText(403, "forbidden"), /key is wrong/);
    assert.match(A.httpErrText(429, ""), /Wait a few seconds/);
    assert.equal(A.httpErrText(400, "not an EPUB"), "not an EPUB");
    assert.equal(A.httpErrText(502, "<html>Bad Gateway</html>"), "The relay had a problem (error 502). Try again later.");
});

test("dialogText cannot look like markup", () => {
    assert.ok(!/<|&lt;/.test(A.dialogText("<b>x</b> &lt;i&gt;")));
    assert.equal(A.dialogText("Tom & Jerry"), "Tom & Jerry");
});

test("rowSubtitle names the author and the length", () => {
    assert.equal(A.rowSubtitle({ author: "me & you", words: 4510 }), "me & you, 4,510 words");
    assert.equal(A.rowSubtitle({ author: "", words: 0 }), "Anonymous");
    assert.equal(A.rowSubtitle(null), "");
});

test("page and toc labels", () => {
    assert.equal(A.pageLabel({ title: "Two", page: 0, pages: 4 }), "Page 1 of 4");
    assert.equal(A.pageLabel(null), "");
    assert.equal(A.tocLabel({ title: "Two", pages: 12 }, 1), "2. Two");
    assert.equal(A.tocLabel({ title: "Chapter 2" }, 1), "Chapter 2");   // not "2. Chapter 2"
    assert.equal(A.tocLabel({ title: "2. Two" }, 1), "2. Two");
    assert.equal(A.tocPages({ pages: 12 }), "12 pages");
    assert.equal(A.tocPages({ pages: 1 }), "1 page");
    assert.equal(A.tocPages({}), "");
    assert.equal(A.tocLabel({}, 0), "Chapter 1");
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
    assert.equal(A.etaLabel(10000, 10, 4, 0, 2), "30 min left");   // 40% read -> 6000/200
    assert.equal(A.etaLabel(0, 10, 0, 0, 1), "");
    assert.equal(A.etaLabel(10000, 0, 0, 0, 1), "");
    assert.equal(A.etaLabel(10000, 10, 0, 0, 1), "50 min left");   // at the start
    assert.equal(A.etaLabel(10000, 10, 9, 0, 1), "5 min left");     // 90% read
    assert.equal(A.etaLabel(10000, 10, 99, 0, 1), "less than a minute left");    // past the end clamps
    assert.equal(A.etaLabel(10000, 10, -5, 0, 1), "50 min left");   // negative clamps to start
    assert.equal(A.etaLabel(25000, 10, 0, 0, 1), "2 h 5 min left");
});

test("progressFrac: fraction of the book read, clamped to [0, 1]", () => {
    assert.equal(A.progressFrac(null), 0);
    assert.equal(A.progressFrac({}), 0);
    assert.equal(A.progressFrac({ chapters: 0, ch: 0, page: 0, pages: 1 }), 0);
    assert.equal(A.progressFrac({ chapters: 10, ch: 0, page: 0, pages: 2 }), 0);        // start
    assert.equal(A.progressFrac({ chapters: 10, ch: 4, page: 1, pages: 2 }), 0.45);     // ch 5 of 10, half its pages
    assert.equal(A.progressFrac({ chapters: 10, ch: 9, page: 0, pages: 1 }), 0.9);      // last chapter
    assert.equal(A.progressFrac({ chapters: 10, ch: 99, page: 0, pages: 1 }), 1);       // past end clamps
    assert.equal(A.progressFrac({ chapters: 10, ch: -5, page: 0, pages: 1 }), 0);       // negative clamps
    assert.equal(A.progressFrac({ chapters: 4, ch: 1, page: 0, pages: 0 }), 0.25);     // pages=0 counts as chapter start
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

test("hitPlaceLabel says where a search hit is", () => {
    assert.equal(A.hitPlaceLabel({ title: "Long Sample", ch: 2, page: 4 }), "Long Sample, chapter 3, page 5");
    assert.equal(A.hitPlaceLabel({ ch: 2, page: 4 }), "Chapter 3, page 5");
    assert.equal(A.hitPlaceLabel(null), "");
    assert.equal(A.hitPlaceLabel({}), "Chapter 1, page 1");
});

test("bookmarkUrl and bookmarkLabel", () => {
    assert.equal(A.bookmarkUrl("https://r", "abc"), "https://r/v1/book/abc/bookmark");
    assert.equal(A.bookmarkUrl("https://r", "abc", 3), "https://r/v1/book/abc/bookmark/3");
    assert.equal(A.bookmarkLabel({ ch: 2, page: 4, note: "the good part" }), "Chapter 3, page 5: the good part");
    assert.equal(A.bookmarkLabel({ ch: 0, page: 0, note: "" }), "Chapter 1, page 1");
    assert.equal(A.bookmarkLabel(null), "");
});

test("bookProgressFrac: exact pages-based fraction, clamped", () => {
    const book = { pages: 10, chapters: [{ pages: 4 }, { pages: 3 }, { pages: 3 }], progress: { ch: 1, page: 1 } };
    assert.equal(A.bookProgressFrac(null), 0);
    assert.equal(A.bookProgressFrac({}), 0);
    assert.equal(A.bookProgressFrac(book), 0.5);                       // 4 done + page 1 of ch 2 -> 5/10
    assert.equal(A.bookProgressFrac({ pages: 10, chapters: [{ pages: 4 }], progress: { ch: 5, page: 9 } }), 0.9); // ch clamps to last chapter
    assert.equal(A.bookProgressFrac({ pages: 10, chapters: [{ pages: 4 }], progress: { ch: 0, page: 99 } }), 1); // page past end clamps
    assert.equal(A.bookProgressFrac({ pages: 10, chapters: [{ pages: 4 }], progress: { ch: -1, page: -2 } }), 0); // clamps
    assert.equal(A.bookProgressFrac({ pages: 10, chapters: [{ pages: 4 }], progress: null }), 0);
});

test("fmtNum groups thousands with commas", () => {
    assert.equal(A.fmtNum(0), "0");
    assert.equal(A.fmtNum(999), "999");
    assert.equal(A.fmtNum(1234), "1,234");
    assert.equal(A.fmtNum(1234567), "1,234,567");
    assert.equal(A.fmtNum(undefined), "0");
});

test("bookStatsLabel and bookPlaceLabel", () => {
    const book = { pages: 10, words: 5000, chapters: [{ pages: 4 }, { pages: 6 }], progress: { ch: 1, page: 2 } };
    assert.equal(A.bookStatsLabel(null), "");
    assert.equal(A.bookStatsLabel({}), "");
    assert.equal(A.bookStatsLabel(book), "2 chapters, 10 pages, 5,000 words");
    assert.equal(A.bookPlaceLabel(book), "Chapter 2 of 2, page 3 (60% read)");  // 4 + 2 = 6/10
    assert.equal(A.bookPlaceLabel({ pages: 1, chapters: [{ pages: 1 }], progress: null }), "");
    assert.equal(A.bookStatsLabel({ pages: 1234, words: 0, chapters: [{ pages: 3 }], progress: null }), "1 chapter, 1,234 pages");
});

test("clampChars clamps the re-chunk page size into [1000, 20000]", () => {
    assert.equal(A.clampChars(5000), 5000);
    assert.equal(A.clampChars(1), 1000);
    assert.equal(A.clampChars(999999), 20000);
    assert.equal(A.clampChars("abc"), 5000);       // not a number -> default
    assert.equal(A.clampChars(undefined), 5000);
    assert.equal(A.clampChars("  3000 "), 3000);   // parseInt tolerates spaces
});

test("rechunkUrl builds the re-page URL with a clamped chars param", () => {
    assert.equal(A.rechunkUrl("http://r/", "abc", 5000), "http://r/v1/book/abc/rechunk?chars=5000");
    assert.equal(A.rechunkUrl("http://r", "a b", 1), "http://r/v1/book/a%20b/rechunk?chars=1000");
});

test("refToGlobal/globalToRef convert between {ch,page} and the book-wide page index", () => {
    const toc = [{ pages: 4 }, { pages: 3 }, { pages: 3 }];  // 10 pages total
    assert.equal(A.refToGlobal(toc, 0, 0), 0);
    assert.equal(A.refToGlobal(toc, 0, 3), 3);
    assert.equal(A.refToGlobal(toc, 1, 0), 4);
    assert.equal(A.refToGlobal(toc, 2, 2), 9);
    assert.equal(A.refToGlobal(toc, 99, 0), 7);   // ch clamps to the last chapter
    assert.equal(A.refToGlobal(null, 1, 1), 0);
    assert.deepEqual(plain(A.globalToRef(toc, 0)), { ch: 0, page: 0 });
    assert.deepEqual(plain(A.globalToRef(toc, 3)), { ch: 0, page: 3 });
    assert.deepEqual(plain(A.globalToRef(toc, 4)), { ch: 1, page: 0 });
    assert.deepEqual(plain(A.globalToRef(toc, 6)), { ch: 1, page: 2 });
    assert.deepEqual(plain(A.globalToRef(toc, 9)), { ch: 2, page: 2 });
    assert.deepEqual(plain(A.globalToRef(toc, 999)), { ch: 2, page: 2 });  // clamps to the end
    assert.deepEqual(plain(A.globalToRef(toc, -5)), { ch: 0, page: 0 });
    assert.deepEqual(plain(A.globalToRef(null, 5)), { ch: 0, page: 0 });
    // round trip
    for (var g = 0; g < 10; g++)
        assert.equal(A.refToGlobal(toc, A.globalToRef(toc, g).ch, A.globalToRef(toc, g).page), g);
});

test("continueBook picks the book with the newest progress", () => {
    const books = [
        { title: "a", progress: { ch: 0, page: 0, at: 100 } },
        { title: "b", progress: null },
        { title: "c", progress: { ch: 2, page: 1, at: 300 } },
        { title: "d", progress: { ch: 1, page: 0, at: 200 } },
    ];
    assert.equal(A.continueBook(books).title, "c");
    assert.equal(A.continueBook([{ title: "b", progress: null }]), null);
    assert.equal(A.continueBook([]), null);
    assert.equal(A.continueBook(null), null);
    // no progress timestamps: first book with progress wins
    assert.equal(A.continueBook([{ title: "x", progress: { ch: 0, page: 0 } }]).title, "x");
});

test("continueAt uses stored progress or the first page", () => {
    assert.deepEqual(plain(A.continueAt({ chapters: [1, 2], progress: { ch: 1, page: 3 } })), { ch: 1, page: 3 });
    assert.deepEqual(plain(A.continueAt({ chapters: [1, 2], progress: null })), { ch: 0, page: 0 });
    assert.deepEqual(plain(A.continueAt(null)), { ch: 0, page: 0 });
});
