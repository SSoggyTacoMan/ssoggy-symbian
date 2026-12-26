// Symmagister: Magister for Symbian Belle. This file holds the window, public state
// (account, capabilities, settings), one central relay client, the long-poll and toasts.
// Pages never touch XMLHttpRequest themselves.
import QtQuick 1.1
import com.nokia.symbian 1.1
import com.nokia.extras 1.1
import "js/api.js" as Api
import "js/cache.js" as Store
import "js/format.js" as Format
import "js/strings.js" as Strings

PageStackWindow {
    id: app

    showStatusBar: true
    showToolBar: true
    platformInverted: false

    // ---- persisted settings and live account state
    property string baseUrl: Store.get("baseUrl", "")
    property string deviceToken: Store.get("deviceToken", "")
    property bool configured: baseUrl !== "" && deviceToken !== ""
    property bool liteMode: Store.boolPref("liteMode", true)
    property string childId: Store.get("childId", "")

    property variant account: null
    property variant kids: []
    property variant capabilities: []
    property bool demo: false
    property bool sessionLoaded: false
    property string sessionError: ""
    property int lastEventId: 0
    property string nowIso: ""
    property bool relayOffline: false
    property int dataRev: 0
    property bool handlingAuth: false

    property bool eventsRunning: false
    property bool eventInFlight: false
    property int eventFails: 0
    property bool hasDownloader: typeof downloader !== "undefined" && downloader !== null
    property string appVersionText: typeof appVersion !== "undefined" ? appVersion : "0.1.0"

    // ---- palette: calm Magister blue/navy, readable on the N8's AMOLED
    property color pageColor: "#0B1622"
    property color headerColor: "#102A43"
    property color cardColor: "#14293E"
    property color borderColor: "#254563"
    property color textColor: "#F3F8FC"
    property color subColor: "#9DB8D0"
    property color accent: "#2F80D1"
    property color accentLight: "#7CB6F0"
    property color warnColor: "#F2C14E"
    property color testColor: "#FF8A8A"
    property color successColor: "#69CF97"
    property color dangerColor: "#FF9A9A"

    signal messageMarkedRead(string id)

    function reloadSettings() {
        baseUrl = Store.get("baseUrl", "");
        deviceToken = Store.get("deviceToken", "");
        configured = baseUrl !== "" && deviceToken !== "";
        liteMode = Store.boolPref("liteMode", true);
        childId = Store.get("childId", "");
    }

    function childKey() { return childId !== "" ? childId : "-"; }

    function hasCapability(name) {
        for (var i = 0; i < capabilities.length; i++) {
            if (capabilities[i] === name) return true;
        }
        return false;
    }

    function setLiteMode(value) {
        liteMode = value;
        Store.setBoolPref("liteMode", value);
    }

    function setChild(id) {
        if (childId === id) return;
        childId = id;
        Store.set("childId", id);
        dataRev++;
    }

    function toast(text) {
        banner.text = String(text).replace(/</g, "‹").replace(/>/g, "›");
        banner.open();
    }

    // Lite mode skips the page slide.
    function openPage(file, props) { pageStack.push(Qt.resolvedUrl(file), props, liteMode); }
    function goBack() { pageStack.pop(undefined, liteMode); }

    function openTab(name) {
        var p = pageStack.currentPage;
        if (p && p.openTab) p.openTab(name);
    }

    function openLink(url) {
        if (!Api.linkIsSafe(url)) {
            toast("Deze link kan niet worden geopend.");
            return;
        }
        if (typeof Qt !== "undefined" && Qt.openUrlExternally)
            Qt.openUrlExternally(url);
        else
            toast(Strings.error({ code: "network" }));
    }

    function saveAttachment(url, name) {
        if (!hasDownloader) {
            toast(Strings.noDownloader);
            return;
        }
        toast(Strings.savingAttachment);
        downloader.save(String(url), deviceToken, String(name));
    }

    Connections {
        target: app.hasDownloader ? downloader : null
        onSaved: {
            app.toast(Strings.downloadedAt + path);
            var url = "file:///" + path.replace(/^\//, "");
            if (/\.(png|jpe?g|gif)$/i.test(path))
                app.openPage("ImagePage.qml", { source: url, heading: path.substring(path.lastIndexOf("/") + 1) });
            else
                Qt.openUrlExternally(url);
        }
        onFailed: app.toast(Strings.downloadFailed + message)
    }

    // ---- navigation
    function goSetup(notice) {
        eventsRunning = false;
        eventTimer.stop();
        pageStack.clear();
        pageStack.push(Qt.resolvedUrl("SetupPage.qml"), { notice: notice || "" }, true);
    }

    function goHome() {
        pageStack.clear();
        pageStack.push(Qt.resolvedUrl("HomePage.qml"), {}, true);
    }

    function finishPair(url, token) {
        Store.clearCache();
        Store.remove("childId");
        Store.set("baseUrl", url);
        Store.set("deviceToken", token);
        reloadSettings();
        account = null;
        kids = [];
        capabilities = [];
        sessionLoaded = false;
        sessionError = "";
        relayOffline = false;
        lastEventId = 0;
        goHome();
        loadSession(function () {});
    }

    // Forget this phone's token and all cached school data (also on 401).
    function clearLocalSession() {
        eventsRunning = false;
        eventTimer.stop();
        Store.clearSession();
        reloadSettings();
        account = null;
        kids = [];
        capabilities = [];
        sessionLoaded = false;
        sessionError = "";
        lastEventId = 0;
        relayOffline = false;
        dataRev++;
    }

    function handleUnpaired() {
        if (handlingAuth) return;
        handlingAuth = true;
        clearLocalSession();
        handlingAuth = false;
        if (pageStack.currentPage && pageStack.currentPage.objectName === "setup")
            pageStack.currentPage.notice = Strings.unpairedNotice;
        else
            goSetup(Strings.unpairedNotice);
    }

    function unpairDevice() {
        var url = Api.unpairUrl(baseUrl);
        var token = deviceToken;
        eventsRunning = false;
        eventTimer.stop();
        send({ method: "POST", url: url, token: token, body: {} }, function () {
            clearLocalSession();
            goSetup(Strings.unpairedByUser);
        });
    }

    // ---- relay requests: all go through send() (auth header, client-side timeout, errors)
    Component {
        id: timerComponent
        Timer {}
    }

    // Run fn once after ms milliseconds; the result cancels it.
    function later(ms, fn) {
        var timer = timerComponent.createObject(app, { interval: ms });
        var live = true;
        timer.triggered.connect(function () {
            if (!live) return;
            live = false;
            timer.destroy();
            fn();
        });
        timer.start();
        return function () {
            if (!live) return;
            live = false;
            timer.stop();
            timer.destroy();
        };
    }

    function send(opts, cb) {
        opts.later = app.later;
        Api.request(opts, cb);
    }

    function apiCall(method, url, body, timeout, longpoll, cb) {
        send({ method: method, url: url, token: deviceToken, body: body,
               timeout: timeout, longpoll: longpoll }, function (status, data, err) {
            if (Api.isUnpaired(status, err)) {
                handleUnpaired();
                return;
            }
            if (cb) cb(status, data, err);
        });
    }

    function getJson(url, cb) {
        apiCall("GET", url, null, Api.TIMEOUT_MS, false, cb);
    }

    function postJson(url, body, cb) {
        apiCall("POST", url, body || {}, Api.TIMEOUT_MS, false, cb);
    }

    function manualRefresh() {
        if (!configured) return;
        postJson(Api.refreshUrl(baseUrl), {}, function (status, data, err) {
            dataRev++;
            if (status === 200) toast("Bijgewerkt.");
            else toast(Strings.error(err));
        });
    }

    // ---- session
    function copyAccount(a, state) {
        if (!a) return null;
        var out = {};
        for (var k in a) out[k] = a[k];
        out.state = state;
        return out;
    }

    function applySession(data, fromCache) {
        if (!data) return;
        // The pages start loading as soon as there is an account: everything they ask about comes first.
        capabilities = data.capabilities || [];
        demo = !!data.demo;
        if (data.last_event_id !== undefined && data.last_event_id !== null)
            lastEventId = data.last_event_id;
        nowIso = data.now || "";
        kids = data.account && data.account.children ? data.account.children : [];
        account = data.account ? copyAccount(data.account, data.account.state) : null;
        sessionLoaded = true;
        if (childId !== "") {
            var found = false;
            for (var i = 0; i < kids.length; i++) {
                if (kids[i].id === childId) found = true;
            }
            if (!found) {
                childId = "";
                Store.remove("childId");
            }
        }
        if (!fromCache)
            Store.setJsonBounded("cache:session", data, Store.CACHE_LIMIT_SESSION);
    }

    function loadSession(done) {
        var hadCache = false;
        var cached = Store.getJson("cache:session", null);
        if (cached && !sessionLoaded) {
            applySession(cached, true);
            hadCache = true;
        }
        var oldName = account && account.name ? account.name : "";
        var oldSchool = account && account.school ? account.school : "";
        getJson(Api.sessionUrl(baseUrl), function (status, data, err) {
            if (status === 200 && data) {
                var newName = data.account && data.account.name ? data.account.name : "";
                var newSchool = data.account && data.account.school ? data.account.school : "";
                if (oldName !== "" && (oldName !== newName || oldSchool !== newSchool))
                    Store.clearCache();
                applySession(data, false);
                sessionError = "";
                relayOffline = false;
                if (oldName !== "" && (oldName !== newName || oldSchool !== newSchool))
                    dataRev++;
                if (!eventsRunning) startEvents();
                if (done) done(true);
            } else {
                sessionError = Strings.error(err);
                relayOffline = true;
                if (sessionLoaded) startEvents();       // the long-poll notices when the relay is back
                if (done) done(false);
            }
        });
    }

    // ---- long-poll: /events?since=..&timeout=25 with a 32 s watchdog
    function stopEvents() {
        eventsRunning = false;
        eventTimer.stop();
        eventInFlight = false;
        eventFails = 0;
    }

    function startEvents() {
        if (eventsRunning || !configured) return;
        eventsRunning = true;
        eventFails = 0;
        eventTimer.interval = 100;
        eventTimer.restart();
    }

    function pollEvents() {
        if (!eventsRunning || !configured || eventInFlight) return;
        eventInFlight = true;
        var url = Api.eventsUrl(baseUrl, lastEventId, relayOffline ? 0 : Api.LONGPOLL_SERVER_SECONDS);
        send({ method: "GET", url: url, token: deviceToken,
               timeout: Api.LONGPOLL_TIMEOUT_MS, longpoll: true }, function (status, data, err) {
            eventInFlight = false;
            if (!eventsRunning) return;
            if (status === 204) {
                eventFails = 0;
                relayAnswered();
                scheduleEventPoll(100);
                return;
            }
            if (status === 200 && data) {
                eventFails = 0;
                relayAnswered();
                if (data.last_id !== undefined && data.last_id !== null)
                    lastEventId = data.last_id;
                if (data.reset) dataRev++;
                var events = data.events || [];
                for (var i = 0; i < events.length; i++) handleEvent(events[i]);
                scheduleEventPoll(100);
                return;
            }
            if (Api.isUnpaired(status, err)) {
                handleUnpaired();
                return;
            }
            eventFails++;
            if (eventFails >= 3) {
                relayOffline = true;
                scheduleEventPoll(60000);
            } else {
                scheduleEventPoll(2000);
            }
        });
    }

    // After an outage everything on screen may be old: ask again.
    function relayAnswered() {
        if (!relayOffline) return;
        relayOffline = false;
        loadSession(function () {});
        dataRev++;
    }

    function scheduleEventPoll(ms) {
        if (!eventsRunning) return;
        eventTimer.interval = ms;
        eventTimer.restart();
    }

    function handleEvent(ev) {
        if (!ev) return;
        var type = ev.type || "";
        var d = ev.data || {};
        if (type === "message.new") {
            toast("Nieuw bericht: " + Format.trimText(d.subject || "", 50));
            dataRev++;
        } else if (type === "grade.new") {
            var val = Format.gradeValue(d.value);
            toast("Nieuw cijfer: " + (d.subject || "") + (val !== "—" ? " " + val : ""));
            dataRev++;
        } else if (type === "grade.changed") {
            if (d.reason !== "weights")
                toast("Cijfer gewijzigd: " + (d.subject || ""));
            dataRev++;
        } else if (type === "schedule.changed") {
            toast("Rooster gewijzigd");
            dataRev++;
        } else if (type === "auth.expired") {
            account = copyAccount(account, "needs_login");
            loadSession(function () {});
        } else if (type === "account.changed") {
            loadSession(function () {});
            dataRev++;
        } else {
            dataRev++;
        }
    }

    Timer {
        id: eventTimer
        interval: 100
        repeat: false
        onTriggered: app.pollEvents()
    }

    InfoBanner {
        id: banner
        z: 20
    }

    Component.onCompleted: {
        reloadSettings();
        if (!configured) {
            goSetup("");
            return;
        }
        goHome();
        loadSession(function () {});
    }
}
