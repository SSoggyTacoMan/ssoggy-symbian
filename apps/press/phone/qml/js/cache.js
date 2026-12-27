// What the phone keeps, in QML LocalStorage (SQLite in the app's own folder): settings, the last
// lists, the texts of articles, and read marks the relay hasn't heard of yet.
// Chosen over files on E: because it needs no C++, is written atomically and stays private.
.pragma library

var MAX_ARTICLES = 50;
var MAX_BYTES = 2000000;     // characters of article text in all
var MAX_ARTICLE = 60000;

var _db = null;

function db() {
    if (!_db) {
        _db = openDatabaseSync("Sympress", "1.0", "Sympress", 6000000);
        _db.transaction(function (tx) {
            tx.executeSql("CREATE TABLE IF NOT EXISTS kv(k TEXT PRIMARY KEY, v TEXT)");
            tx.executeSql("CREATE TABLE IF NOT EXISTS articles(id INTEGER PRIMARY KEY, body TEXT, size INTEGER, used INTEGER, starred INTEGER)");
        });
    }
    return _db;
}

// Storage that is full or broken must not stop the app: it then works like a phone without a cache.
function run(fn, fallback) {
    try {
        db().transaction(function (tx) { fallback = fn(tx, fallback); });
    } catch (e) {
        // nothing to do: the fallback is the answer
    }
    return fallback;
}

function get(k, fallback) {
    return run(function (tx, other) {
        var r = tx.executeSql("SELECT v FROM kv WHERE k = ?", [k]);
        return r.rows.length ? r.rows.item(0).v : other;
    }, fallback);
}

function set(k, v) {
    run(function (tx) { tx.executeSql("INSERT OR REPLACE INTO kv(k, v) VALUES(?, ?)", [k, "" + v]); });
}

function getJson(k, fallback) {
    try {
        var v = JSON.parse(get(k, "null"));
        return v === null ? fallback : v;
    } catch (e) {
        return fallback;
    }
}

function setJson(k, v) { set(k, JSON.stringify(v)); }

function flag(k, fallback) { return get("set:" + k, fallback ? "1" : "0") === "1"; }
function setFlag(k, on) { set("set:" + k, on ? "1" : "0"); }
function number(k, fallback) {
    var n = parseInt(get("set:" + k, ""), 10);
    return isNaN(n) ? fallback : n;
}

// ---- lists: {at: milliseconds, entries|feeds: [...]}
function list(name) { return getJson("list:" + name, null); }
function setList(name, value) { setJson("list:" + name, value); }

// ---- articles
function article(id, now) {
    var body = run(function (tx, none) {
        var r = tx.executeSql("SELECT body FROM articles WHERE id = ?", [id]);
        if (!r.rows.length)
            return none;
        if (now)
            tx.executeSql("UPDATE articles SET used = ? WHERE id = ?", [now, id]);
        return r.rows.item(0).body;
    }, null);
    try {
        return JSON.parse(body);
    } catch (e) {
        return null;
    }
}

function hasArticle(id) {
    return run(function (tx) { return tx.executeSql("SELECT 1 FROM articles WHERE id = ?", [id]).rows.length > 0; }, false);
}

function setArticle(id, detail, now) {
    var body = JSON.stringify(detail);
    if (body.length > MAX_ARTICLE)
        return;
    run(function (tx) {
        tx.executeSql("INSERT OR REPLACE INTO articles(id, body, size, used, starred) VALUES(?, ?, ?, ?, ?)",
                      [id, body, body.length, now, detail.starred ? 1 : 0]);
        trim(tx);
    });
}

// Too many or too much: the ones not opened for the longest time go first, starred ones last.
function trim(tx) {
    var r = tx.executeSql("SELECT id, size FROM articles ORDER BY starred DESC, used DESC"), kept = 0, bytes = 0, gone = [], i;
    for (i = 0; i < r.rows.length; i++) {
        var a = r.rows.item(i);
        if (kept < MAX_ARTICLES && bytes + a.size <= MAX_BYTES) {
            kept++;
            bytes += a.size;
        } else {
            gone.push(a.id);
        }
    }
    for (i = 0; i < gone.length; i++)
        tx.executeSql("DELETE FROM articles WHERE id = ?", [gone[i]]);
}

function starArticle(id, on) {
    run(function (tx) { tx.executeSql("UPDATE articles SET starred = ? WHERE id = ?", [on ? 1 : 0, id]); });
}

function clearArticles() { run(function (tx) { tx.executeSql("DELETE FROM articles"); }); }

// Disconnecting: only the settings about how the app looks stay.
// false when the storage refused: what was there is then still there.
function forget() {
    return run(function (tx) {
        tx.executeSql("DELETE FROM articles");
        tx.executeSql("DELETE FROM kv WHERE k NOT LIKE 'set:%'");
        return true;
    }, false);
}
