// js/cache.js against a real SQLite, through a small copy of QML's LocalStorage interface.
"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const { DatabaseSync } = require("node:sqlite");
const { load, plain } = require("./load.js");

function fresh(broken) {
    const db = new DatabaseSync(":memory:");
    const executeSql = (sql, args = []) => {
        if (broken) throw new Error("disk full");
        const st = db.prepare(sql);
        const rows = /^\s*SELECT/i.test(sql) ? st.all(...args) : (st.run(...args), []);
        return { rows: { length: rows.length, item: (i) => rows[i] } };
    };
    return load("cache.js", { openDatabaseSync: () => ({ transaction: (fn) => fn({ executeSql }) }) });
}

test("settings and values", () => {
    const C = fresh();
    assert.equal(C.get("base", "x"), "x");
    C.set("base", "http://r");
    assert.equal(C.get("base", "x"), "http://r");
    assert.equal(C.flag("lite", true), true);
    C.setFlag("lite", false);
    assert.equal(C.flag("lite", true), false);
    assert.equal(C.number("textStep", 2), 2);
    C.set("set:textStep", 4);
    assert.equal(C.number("textStep", 2), 4);
    C.set("queue", "{kapot");
    assert.deepEqual(plain(C.getJson("queue", [])), []);
});

test("lists", () => {
    const C = fresh();
    assert.equal(C.list("unread"), null);
    C.setList("unread", { at: 5, entries: [{ id: 1 }] });
    assert.deepEqual(plain(C.list("unread")), { at: 5, entries: [{ id: 1 }] });
});

test("at most 50 articles, the longest unopened go first and starred ones stay", () => {
    const C = fresh();
    for (let id = 1; id <= 50; id++) C.setArticle(id, { id, starred: id === 1 }, id);
    assert.deepEqual(plain(C.article(2, 1000)), { id: 2, starred: false });      // opening makes it recent
    C.setArticle(51, { id: 51 }, 1001);
    C.setArticle(52, { id: 52 }, 1002);
    assert.deepEqual([1, 2, 3, 4, 5, 52].map((id) => C.hasArticle(id)), [true, true, false, false, true, true]);
    C.starArticle(1, false);
    C.setArticle(53, { id: 53 }, 1003);
    assert.equal(C.hasArticle(1), false);
});

test("at most 2 MB, and nothing that is huge by itself", () => {
    const C = fresh();
    for (let id = 1; id <= 45; id++) C.setArticle(id, { id, markup: "x".repeat(50000) }, id);
    let kept = 0;
    for (let id = 1; id <= 45; id++) kept += C.hasArticle(id) ? 1 : 0;
    assert.ok(kept >= 35 && kept * 50000 <= C.MAX_BYTES, String(kept));
    assert.ok(C.hasArticle(45));
    C.setArticle(99, { markup: "x".repeat(70000) }, 99);
    assert.equal(C.hasArticle(99), false);
});

test("disconnecting forgets everything but the look of the app", () => {
    const C = fresh();
    C.set("token", "geheim");
    C.set("base", "http://r");
    C.setList("unread", { at: 1, entries: [] });
    C.setArticle(1, { id: 1 }, 1);
    C.setFlag("lite", false);
    C.forget();
    assert.deepEqual([C.get("token", ""), C.get("base", ""), C.list("unread"), C.article(1), C.flag("lite", true)], ["", "", null, null, false]);
});

test("a full or broken disk doesn't stop the app", () => {
    const C = fresh(true);
    C.set("a", "b");
    C.setArticle(1, { id: 1 }, 1);
    C.clearArticles();
    C.forget();
    assert.equal(C.get("a", "terugval"), "terugval");
    assert.equal(C.article(1), null);
    assert.equal(C.hasArticle(1), false);
});

test("disconnecting says whether the phone's copy is really gone", () => {
    assert.equal(fresh().forget(), true);
    assert.equal(fresh(true).forget(), false);
});
