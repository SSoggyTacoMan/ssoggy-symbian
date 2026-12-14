// Small persistent store on the phone (QML LocalStorage / SQLite): relay URL and key, font
// boost, and the last good library JSON so the list still shows while offline.
// Same openDatabaseSync pattern as Symchat's Store.js.
.pragma library

var _db = null;

function db() {
    if (!_db) {
        // estimated size 20 MB: cached book pages of a large book must fit, or writes fail
        _db = openDatabaseSync("Symao3", "1.0", "Symao3 reader", 20000000);
        _db.transaction(function (tx) {
            tx.executeSql("CREATE TABLE IF NOT EXISTS kv (k TEXT PRIMARY KEY, v TEXT)");
        });
    }
    return _db;
}

function get(k, fallback) {
    var v = fallback;
    db().readTransaction(function (tx) {
        var r = tx.executeSql("SELECT v FROM kv WHERE k=?", [k]);
        if (r.rows.length > 0)
            v = r.rows.item(0).v;
    });
    return v;
}

// Cached book pages/info are capped: a re-read page gets a fresh rowid (INSERT OR REPLACE),
// so pruning oldest-first by rowid keeps the most recently read pages and stops the 20 MB
// database from filling up until every write fails.
var MAX_CACHED_CONTENT = 600;   // ~5 KB per page JSON: ~3 MB of the 20 MB database

function pruneContentCache(tx) {
    var r = tx.executeSql("SELECT COUNT(*) AS c FROM kv WHERE k LIKE 'page:%' OR k LIKE 'book:%'");
    var n = r.rows.length > 0 ? r.rows.item(0).c : 0;
    if (n > MAX_CACHED_CONTENT)
        tx.executeSql("DELETE FROM kv WHERE (k LIKE 'page:%' OR k LIKE 'book:%') AND rowid IN " +
            "(SELECT rowid FROM kv WHERE k LIKE 'page:%' OR k LIKE 'book:%' ORDER BY rowid LIMIT ?)",
            [n - MAX_CACHED_CONTENT]);
}

function set(k, v) {
    db().transaction(function (tx) {
        if (v === null || v === undefined || v === "")
            tx.executeSql("DELETE FROM kv WHERE k=?", [k]);
        else
            tx.executeSql("INSERT OR REPLACE INTO kv (k, v) VALUES (?, ?)", [k, "" + v]);
        if (k.indexOf("page:") === 0 || k.indexOf("book:") === 0)
            pruneContentCache(tx);
    });
}

function getJson(k, fallback) {
    var v = get(k, null);
    if (v === null)
        return fallback;
    try {
        return JSON.parse(v);
    } catch (e) {
        return fallback;
    }
}

function setJson(k, obj) { set(k, JSON.stringify(obj)); }

// whole-number preferences (font boost); fallback when unset or not a number
function num(name, fallback) {
    var v = parseInt(get("pref:" + name, ""), 10);
    return isNaN(v) ? fallback : v;
}
function setNum(name, value) { set("pref:" + name, "" + value); }

function cachedLibrary() { return get("cache:library", ""); }
function cacheLibrary(text) { set("cache:library", text); }

// Drop the cached book info and pages (offline re-reading then needs the relay once).
// Settings/library text keys stay.
function clearContentCache() {
    db().transaction(function (tx) {
        tx.executeSql("DELETE FROM kv WHERE k LIKE 'page:%' OR k LIKE 'book:%'");
    });
}
