// Direct mode's "relay inside the app": wires js/direct.js to the phone.
//
// direct.js speaks the relay protocol (docs/PROTOCOL.md) in process and talks to slack.com
// itself. This item gives it what it needs from Qt: timers, XMLHttpRequest, the settings
// database and the C++ `native` helpers. The network manager (pinning.h) adds the Slack
// session headers XHR may not set, and keeps the `d` cookie Slack sets at sign-in.
// Client.qml creates it only in direct mode.
import QtQuick 1.1
import "js/direct.js" as D
import "js/render.js" as R
import "js/emoji.js" as Emoji

Item {
    id: backend
    visible: false
    property bool stopped: false
    property bool active: true          // the app is in front (Client.appActive)

    // ---- what Client.qml calls ----
    function request(method, path, body, cb, timeoutMs) { return D.request(method, path, body, cb, timeoutMs); }
    function imageUrl(path) { return D.imageUrl(path); }
    function shutdown() {
        if (stopped) return;
        stopped = true;
        D.shutdown();
        nativeApi.setSlackSession("", "");
    }

    // ---- timers: a handle object, so a fired (destroyed) Timer is never touched again
    Component { id: timerComponent; Timer { repeat: false } }

    function setTimeout(fn, ms) {
        var h = { timer: null, done: false };
        h.timer = timerComponent.createObject(backend, { interval: Math.max(0, Math.floor(ms || 0)) });
        h.timer.triggered.connect(function () {
            if (h.done) return;
            h.done = true;
            h.timer.destroy();
            if (!backend.stopped) fn();
        });
        h.timer.start();
        return h;
    }

    function clearTimeout(h) {
        if (!h || h.done) return;
        h.done = true;
        h.timer.stop();
        h.timer.destroy();
    }

    // ---- HTTP to slack.com: GET and POST only, which Qt 4.7's XHR allows.
    function http(method, url, headers, body, cb) {
        var xhr = new XMLHttpRequest();
        var finished = false;
        var guard = setTimeout(function () {
            if (finished) return;
            finished = true;
            xhr.abort();
            cb(0, "", null);
        }, 25000);
        xhr.onreadystatechange = function () {
            if (xhr.readyState !== 4 || finished) return;
            finished = true;
            clearTimeout(guard);
            var retry = null;
            try { retry = xhr.getResponseHeader("Retry-After"); } catch (e) { retry = null; }
            if (!backend.stopped) cb(xhr.status, xhr.responseText, retry || null);
        };
        xhr.open(method, url);
        for (var k in headers) {
            if (headers.hasOwnProperty(k) && headers[k] !== null && headers[k] !== undefined)
                xhr.setRequestHeader(k, String(headers[k]));
        }
        if (body !== null && body !== undefined) xhr.send(body);
        else xhr.send();
    }

    // ---- storage: the app's private settings database (in this mode it also holds the
    // Slack session; docs/DIRECT-MODE.md says what that risks)
    function db() { return openDatabaseSync("symbslack", "1.0", "Symbslack settings", 100000); }

    function kvGet(k) {
        var v = null;
        db().transaction(function (tx) {
            tx.executeSql("CREATE TABLE IF NOT EXISTS direct_kv(k TEXT UNIQUE, v TEXT)");
            var r = tx.executeSql("SELECT v FROM direct_kv WHERE k=?", [k]);
            if (r.rows.length > 0) v = r.rows.item(0).v;
        });
        return v;
    }

    function kvSet(k, v) {
        db().transaction(function (tx) {
            tx.executeSql("CREATE TABLE IF NOT EXISTS direct_kv(k TEXT UNIQUE, v TEXT)");
            if (v === null || v === undefined) tx.executeSql("DELETE FROM direct_kv WHERE k=?", [k]);
            else tx.executeSql("INSERT OR REPLACE INTO direct_kv VALUES(?, ?)", [k, String(v)]);
        });
    }

    Component.onCompleted: {
        R.setEmoji(Emoji);
        D.init({
            now: function () { return new Date().getTime(); },
            // closures, not bare method references: safest across Qt 4.7/4.8
            setTimeout: function (fn, ms) { return backend.setTimeout(fn, ms); },
            clearTimeout: function (h) { backend.clearTimeout(h); },
            log: function (s) { console.log(s); },
            http: function (m, u, h, b, cb) { backend.http(m, u, h, b, cb); },
            kvGet: function (k) { return backend.kvGet(k); },
            kvSet: function (k, v) { backend.kvSet(k, v); },
            setSession: function (token, d) { nativeApi.setSlackSession(token || "", d || ""); },
            signInCookie: function () { return nativeApi.signInCookie(); },
            clearSignInCookie: function () { nativeApi.clearSignInCookie(); },
            randomHex: function (n) { return nativeApi.randomHex(n); },
            active: function () { return backend.active; },
            render: R,
            emoji: Emoji,
            highlightWords: []
        });
    }
    Component.onDestruction: shutdown()
}
