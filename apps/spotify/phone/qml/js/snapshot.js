.pragma library
// The last answer of a few library lists, kept on the phone (QML
// LocalStorage, SQLite) so Symspot opens with something to show when the
// relay can't be reached (quality plan S5, offline mode). Only the first
// page of a list is kept, and only lists the caller names: Home, Library,
// Liked Songs, playlists. No tokens or relay addresses are stored.
//
// Memory and disk budget for the N8: an entry is at most MAX_CHARS of JSON
// (about 50 rows), and at most MAX_ENTRIES entries; the oldest go first.
// Every call is wrapped: a phone (or desktop harness) without LocalStorage
// just keeps nothing.

var MAX_CHARS = 60000;
var MAX_ENTRIES = 24;

var _db = null;
var _failed = false;

function db() {
    if (_db || _failed)
        return _db;
    try {
        _db = openDatabaseSync("Symspot", "1.0", "Symspot saved lists", 2000000);
        _db.transaction(function (tx) {
            tx.executeSql("CREATE TABLE IF NOT EXISTS lists (k TEXT PRIMARY KEY, v TEXT, at INTEGER)");
        });
    } catch (e) {
        _failed = true;
        _db = null;
    }
    return _db;
}

// Keep at most `limit` rows of each list in `body` (items, sections[].items).
function trimmed(body, limit) {
    if (!body || typeof body !== "object")
        return body;
    var out = {};
    for (var k in body) {
        if (!body.hasOwnProperty(k))
            continue;
        var v = body[k];
        if (k === "items" && v && v.length > limit)
            v = v.slice(0, limit);
        else if (k === "sections" && v && v.length) {
            var secs = [];
            for (var i = 0; i < v.length && i < 8; ++i)
                secs.push(trimmed(v[i], 12));
            v = secs;
        }
        out[k] = v;
    }
    return out;
}

// The text that would be stored for `body`, or "" if it is too big.
function encode(body) {
    var text = JSON.stringify(trimmed(body, 50));
    return text && text.length <= MAX_CHARS ? text : "";
}

function save(key, body, now) {
    var d = db();
    var text = encode(body);
    if (!d || !text)
        return false;
    try {
        d.transaction(function (tx) {
            tx.executeSql("INSERT OR REPLACE INTO lists (k, v, at) VALUES (?, ?, ?)",
                          [key, text, now || new Date().getTime()]);
            tx.executeSql("DELETE FROM lists WHERE k NOT IN (SELECT k FROM lists ORDER BY at DESC LIMIT " + MAX_ENTRIES + ")");
        });
        return true;
    } catch (e) {
        return false;
    }
}

// {body, at} or null.
function load(key) {
    var d = db();
    if (!d)
        return null;
    var found = null;
    try {
        d.readTransaction(function (tx) {
            var rs = tx.executeSql("SELECT v, at FROM lists WHERE k = ?", [key]);
            if (rs.rows.length > 0)
                found = {body: JSON.parse(rs.rows.item(0).v), at: rs.rows.item(0).at};
        });
    } catch (e) {
        found = null;
    }
    return found;
}

// Forget everything (unpair, sign out: the lists were someone's library).
function clear() {
    var d = db();
    if (!d)
        return;
    try {
        d.transaction(function (tx) { tx.executeSql("DELETE FROM lists"); });
    } catch (e) {
    }
}

// Errors after which a saved copy is better than an error screen.
function worthFallback(code) {
    return code === "network" || code === "spotify_unreachable" || code === "rate_limited"
        || code === "quota_exceeded" || code === "spotify_error" || /^http_5/.test(code || "");
}
