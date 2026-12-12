// Small persistent store on the phone (QML LocalStorage / SQLite): event cursor, drafts, chat list cache.
.pragma library

var _db = null;

function db() {
    if (!_db) {
        // old name kept on purpose: drafts and cached chats of installed copies live in it
        _db = openDatabaseSync("BelleChat", "1.0", "Belle Chat", 2000000);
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

function setJson(k, obj) {
    set(k, JSON.stringify(obj));
}

function draft(chat) { return get("draft:" + chat, ""); }
function saveDraft(chat, text) { set("draft:" + chat, text); }

// on/off preferences that live only on the phone (typing indicator, Enter sends)
function flag(name, fallback) {
    var v = get("pref:" + name, "");
    return v === "" ? fallback : v === "1";
}
function setFlag(name, on) { set("pref:" + name, on ? "1" : "0"); }


// whole-number preferences (quiet hours, reminder interval); fallback when unset or not a number
function num(name, fallback) {
    var v = parseInt(get("pref:" + name, ""), 10);
    return isNaN(v) ? fallback : v;
}
function setNum(name, value) { set("pref:" + name, "" + value); }

// chats archived on this phone only (the WhatsApp-side archive comes from the relay);
// a JSON array of chat ids under one key, so a stray tap never corrupts the list
function archivedIds() { return getJson("archivedChats", []); }

// Lite mode ("Reduce animation" in Settings, default on until the owner's N8 frame
// numbers say otherwise): every animation in the QML reads this. Applies on next start.
function liteMode() { return getJson("liteMode", true) === true; }
function setLiteMode(on) { setJson("liteMode", on ? true : false); }
function setArchivedIds(ids) { setJson("archivedChats", ids); }
