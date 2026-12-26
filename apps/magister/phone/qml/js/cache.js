// Persistent store on the phone (QML LocalStorage / SQLite): settings and the last good
// answers so every screen still shows something while the relay is away. Same pattern as
// Symao3's Store.js. Node tests replace openDatabaseSync with a tiny fake.
.pragma library

var _db = null;
var CACHE_LIMIT_SCHEDULE = 60000;
var CACHE_LIMIT_GRADES = 40000;
var CACHE_LIMIT_MESSAGES = 60000;
var CACHE_LIMIT_MESSAGE = 30000;
var CACHE_LIMIT_SESSION = 10000;
var MAX_MESSAGE_DETAILS = 30;

function db() {
    if (!_db) {
        _db = openDatabaseSync("Symmagister", "1.0", "Symmagister", 5000000);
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

function set(k, v) {
    db().transaction(function (tx) {
        if (v === null || v === undefined || v === "")
            tx.executeSql("DELETE FROM kv WHERE k=?", [k]);
        else
            tx.executeSql("INSERT OR REPLACE INTO kv (k, v) VALUES (?, ?)", [k, "" + v]);
    });
}

function remove(k) { set(k, ""); }

function getJson(k, fallback) {
    var v = get(k, null);
    if (v === null || v === undefined || v === "")
        return fallback;
    try {
        return JSON.parse(v);
    } catch (e) {
        return fallback;
    }
}

function setJson(k, obj) {
    if (obj === null || obj === undefined) {
        remove(k);
        return true;
    }
    set(k, JSON.stringify(obj));
    return true;
}

// Store only when the JSON fits the per-screen budget (schedule 60 KB, grades 40 KB,
// messages 60 KB, message body 30 KB). A too-large answer is left out rather than filling
// the database; the screen still has it in memory for this session.
function setJsonBounded(k, obj, maxChars) {
    if (obj === null || obj === undefined) {
        remove(k);
        return true;
    }
    var text = JSON.stringify(obj);
    if (maxChars && text.length > maxChars)
        return false;
    set(k, text);
    return true;
}

function boolPref(key, fallback) {
    var v = get(key, null);
    if (v === null)
        return fallback;
    return v === "1" || v === "true";
}

function setBoolPref(key, value) { set(key, value ? "1" : "0"); }

function prunePrefix(tx, prefix, keep) {
    var r = tx.executeSql("SELECT COUNT(*) AS c FROM kv WHERE k LIKE ?", [prefix + "%"]);
    var n = r.rows.length > 0 ? r.rows.item(0).c : 0;
    if (n > keep)
        tx.executeSql("DELETE FROM kv WHERE k LIKE ? AND rowid IN (SELECT rowid FROM kv WHERE k LIKE ? ORDER BY rowid LIMIT ?)",
                      [prefix + "%", prefix + "%", n - keep]);
}

function cacheMessage(id, obj) {
    if (!setJsonBounded("cache:message:" + id, obj, CACHE_LIMIT_MESSAGE))
        return false;
    db().transaction(function (tx) { prunePrefix(tx, "cache:message:", MAX_MESSAGE_DETAILS); });
    return true;
}

// Drop every cached relay answer. Settings (relay URL, lite mode, child) stay.
function clearCache() {
    db().transaction(function (tx) {
        tx.executeSql("DELETE FROM kv WHERE k LIKE 'cache:%'");
    });
}

// On unpair/logout: cached answers, token and selected child are all forgotten.
function clearSession() {
    db().transaction(function (tx) {
        tx.executeSql("DELETE FROM kv WHERE k LIKE 'cache:%' OR k = 'deviceToken' OR k = 'childId'");
    });
}

// Test helper / full reset.
function clearAll() {
    db().transaction(function (tx) { tx.executeSql("DELETE FROM kv"); });
}
