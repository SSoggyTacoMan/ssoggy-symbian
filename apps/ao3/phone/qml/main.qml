import QtQuick 1.1
import com.nokia.symbian 1.1
import com.nokia.extras 1.1
import "js/Api.js" as Api
import "js/Store.js" as Store

PageStackWindow {
    id: app

    showStatusBar: true
    showToolBar: true
    initialPage: LibraryPage { }
    platformInverted: light || sepia   // Belle's light chrome (status bar, toolbar)

    // ---- state shared by the pages
    property string baseUrl: Store.get("baseUrl", "")
    property string relayKey: Store.get("relayKey", "")
    property int fontBoost: Store.num("fontBoost", 0)
    property string theme: Store.get("theme", "dark")
    property string sortMode: Store.get("sortMode", "title")
    property int rechunkChars: Store.num("rechunkChars", 5000)
    property bool configured: baseUrl !== "" && relayKey !== ""

    // ---- theme colors (the system chrome follows platformInverted; app text is ours)
    property bool light: theme === "light"
    property bool sepia: theme === "sepia"
    property color textColor: sepia ? "#3B2F1E" : (light ? "#1A1A1A" : "#FFFFFF")
    property color subColor: sepia ? "#7A6A52" : (light ? "#4D4D4D" : "#A6A6A6")
    property color pageColor: sepia ? "#F4ECD8" : (light ? "#F2F2F2" : "#000000")
    property color accentColor: light || sepia ? "#2B5797" : "#8FB4E8"   // the app icon's blue
    property color lineColor: sepia ? "#DCCFB0" : (light ? "#D0D0D0" : "#2A2A2A")

    function reloadSettings() {
        baseUrl = Store.get("baseUrl", "");
        relayKey = Store.get("relayKey", "");
        fontBoost = Store.num("fontBoost", 0);
        theme = Store.get("theme", "dark");
        sortMode = Store.get("sortMode", "title");
        rechunkChars = Store.num("rechunkChars", 5000);
        configured = baseUrl !== "" && relayKey !== "";
    }

    function toast(text) {
        banner.text = text;
        banner.open();
    }

    function cycleSort() {
        sortMode = sortMode === "recent" ? "title" : "recent";
        Store.set("sortMode", sortMode);
    }

    // One XHR per call; cb(status, text). The key rides in a header, never in the URL.
    // 30 s timeout: a hung relay must not leave the spinner running forever (status 0 on timeout).
    // The address whose self-signed certificate may be kept (src/pinning.h). The UI harness has
    // no native part.
    function trust(url) {
        if (typeof relayTrust !== "undefined")
            relayTrust.setRelayUrl(url);
    }

    function request(method, url, body, cb) {
        trust(baseUrl);
        var x = new XMLHttpRequest();
        x.open(method, url, true);
        x.timeout = 30000;
        x.setRequestHeader("X-Relay-Key", relayKey);
        if (body !== null && body !== undefined)
            x.setRequestHeader("Content-Type", "application/json");
        x.onreadystatechange = function () {
            if (x.readyState === 4) {
                var status = x.status === 1223 ? 204 : x.status; // old IE-style code, some Symbian builds report it
                cb(status, x.responseText);
            }
        };
        x.send(body === null || body === undefined ? null : body);
    }

    // status 0 means the XHR never got an answer (timeout / network down), not an HTTP error
    function errText(status, text) {
        if (status === 0 && typeof relayTrust !== "undefined" && relayTrust.certificateChanged())
            return "The relay's certificate changed. If you expected that, forget the old one in Settings.";
        if (status === 0)
            return "The relay didn't answer. Check your connection and try again.";
        return Api.httpErrText(status, text);
    }

    function getJson(path, cb) {
        request("GET", Api.joinUrl(baseUrl, path), null, function (status, text) {
            var p = Api.parseJson(text);
            cb(status, p.ok ? p.data : null, status === 200 && p.ok ? "" : errText(status, text));
        });
    }

    function postJson(path, obj, cb) {
        request("POST", Api.joinUrl(baseUrl, path), JSON.stringify(obj), function (status, text) {
            var p = Api.parseJson(text);
            cb(status, p.ok ? p.data : null,
               status >= 200 && status < 300 && p.ok ? "" : errText(status, text));
        });
    }

    function deleteBook(id, cb) {
        request("DELETE", Api.bookUrl(baseUrl, id), null, function (status, text) {
            var ok = status === 200 || status === 204;
            cb(ok, ok ? "" : errText(status, text));
        });
    }

    InfoBanner {
        id: banner
        z: 10
    }
}
