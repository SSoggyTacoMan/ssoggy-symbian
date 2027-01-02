// Answers that arrive late or out of order: runs the pages' own functions with a fake relay.
"use strict";
const test = require("node:test");
const assert = require("node:assert");
const fs = require("fs");
const path = require("path");
const vm = require("vm");

// The named top-level functions of a QML file (they end at the first "    }" line).
function load(file, names, ctx) {
    const src = fs.readFileSync(path.join(__dirname, "..", "qml", file), "utf8");
    vm.createContext(ctx);
    for (const name of names) {
        const m = src.match(new RegExp("^    function " + name + "\\([\\s\\S]*?^    }$", "m"));
        assert.ok(m, file + " has no function " + name);
        vm.runInContext(m[0], ctx);
    }
    return ctx;
}

function fakeApp(calls) {
    return { configured: true, getJson: (url, cb) => calls.push(cb) };
}

function reader(calls) {
    return load("ReaderPage.qml", ["search", "closeSearch", "go"], {
        app: fakeApp(calls), bookId: "ab", searchSeq: 0, results: [], searchNote: "",
        searching: true, showToc: false, ch: 0, page: 0, flick: { contentY: 9 }, load() {},
    });
}

test("library: a refresh that works clears an earlier refresh's error", () => {
    const calls = [];
    const page = load("LibraryPage.qml", ["refresh"], {
        app: fakeApp(calls), Store: { cacheLibrary() {} }, loadCached() {}, apply() {},
        error: "", loading: false, allBooks: [],
    });
    page.refresh();
    page.refresh();
    calls[0](0, null, "No answer");
    assert.strictEqual(page.error, "No answer");
    calls[1](200, { books: [{ id: "1" }] }, "");
    assert.strictEqual(page.error, "");
});

test("reader: only the latest search changes what is shown", () => {
    const calls = [], page = reader(calls);
    page.search("old");
    page.search("new");
    calls[1](0, null, "No answer");
    calls[0](200, { results: [{ ch: 0 }] }, "");
    assert.strictEqual(page.results.length, 0);
    assert.strictEqual(page.searchNote, "No answer");
});

test("reader: an answer after the search closed, or after a page turn, is dropped", () => {
    for (const leave of [(p) => p.closeSearch(), (p) => p.go({ ch: 1, page: 2 })]) {
        const calls = [], page = reader(calls);
        page.search("word");
        leave(page);
        calls[0](200, { results: [{ ch: 0 }] }, "");
        assert.strictEqual(page.results.length, 0);
        assert.strictEqual(page.searchNote, "");
        assert.strictEqual(page.searching, false);
    }
});
