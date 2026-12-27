// Symmagister: Magister for Symbian Belle. This file holds the window, public state
// (account, capabilities, settings), one central relay client, the long-poll and toasts.
// Pages never touch XMLHttpRequest themselves.
import QtQuick 1.1
import com.nokia.symbian 1.1
import com.nokia.extras 1.1
import "js/api.js" as Api
import "js/config.js" as Config
import "js/cache.js" as Store
import "js/format.js" as Format
import "js/lists.js" as Lists
import "js/poll.js" as Poll
import "js/strings.js" as Strings

PageStackWindow {
    id: app

    showStatusBar: true
    showToolBar: true
    platformInverted: ui.light

    // ---- persisted settings and live account state
    property string baseUrl: Store.get("baseUrl", "")
    property string deviceToken: Store.get("deviceToken", "")
    property bool configured: baseUrl !== "" && deviceToken !== ""
    property bool liteMode: Store.boolPref("liteMode", false)
    property string childId: Store.get("childId", "")

    property variant account: null
    property variant kids: []
    property variant capabilities: []
    property bool demo: false
    property bool openRelay: false          // the public one: this phone signs in to Magister by itself
    property bool sessionLoaded: false
    property string sessionError: ""
    property int lastEventId: 0
    property variant nowFrom: null          // {now, got}: the relay's clock, and when it said so
    property string nowIso: ""              // that clock by now, moved on once a day: "vandaag" has to stay true
    property bool relayOffline: false
    property int dataRev: 0
    property bool handlingAuth: false
    property bool uncoupling: false
    property bool refreshing: false

    property bool eventsRunning: false
    property int eventFails: 0
    property bool eventsPlaced: false       // lastEventId is this relay's; from then on only polls move it
    property bool inFront: Qt.application.active
    property bool wasAway: false
    property int awayAfter: 10000
    property bool hasDownloader: typeof downloader !== "undefined" && downloader !== null
    property string appVersionText: typeof appVersion !== "undefined" ? appVersion : "0.1.0"

    // ---- colours and sizes: every page uses these as `ui`
    Theme { id: ui; light: Store.boolPref("lightTheme", false) }

    function setLight(value) {
        ui.light = value;
        Store.setBoolPref("lightTheme", value);
    }

    signal messageMarkedRead(string id)

    function reloadSettings() {
        baseUrl = Store.get("baseUrl", "");
        deviceToken = Store.get("deviceToken", "");
        configured = baseUrl !== "" && deviceToken !== "";
        openRelay = baseUrl !== "" && baseUrl === Config.relay;     // until the relay says so itself
        liteMode = Store.boolPref("liteMode", false);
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

    // A ListView jumps to the top when it gets a new model. fn gives it one; the reader stays where he was.
    function keepPlace(view, fn) {
        var y = view.contentY;
        fn();
        view.contentY = Math.max(0, Math.min(y, view.contentHeight - view.height));
    }

    // Lite mode skips the page slide.
    function openPage(file, props) { pageStack.push(Qt.resolvedUrl(file), props, liteMode); }
    function goBack() { pageStack.pop(undefined, liteMode); }

    // All of one lesson: the lists have room for the first line of its homework only.
    function openLesson(item) {
        openPage("DetailPage.qml", { heading: item.title || "", facts: Lists.lessonFacts(item), tags: Lists.lessonTags(item),
                                     plain: item.homework ? item.homework : (item.note ? item.note : "") });
    }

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
            if (picture)
                app.openPage("ImagePage.qml", { source: url, heading: path.substring(path.lastIndexOf("/") + 1) });
            else
                Qt.openUrlExternally(url);
        }
        onFailed: app.toast(Strings.downloadFailed + message)
    }

    // ---- in the background: there is nobody to show news to, so don't keep the radio on, nor the relay
    // asking Magister. Back in front everything is asked for again; missed news still gets its banner.
    Timer {
        interval: app.awayAfter
        running: !app.inFront && app.eventsRunning
        onTriggered: {
            app.wasAway = true;
            app.stopEvents();
        }
    }

    onInFrontChanged: {
        if (!inFront || !wasAway) return;
        wasAway = false;
        if (!configured) return;
        loadSession(function () {});
        if (sessionLoaded) dataRev++;
    }

    // ---- navigation
    function goSetup(notice, own) {
        stopEvents();
        pageStack.clear();
        var props = { notice: notice || "" };
        if (own) props.own = true;
        pageStack.push(Qt.resolvedUrl("SetupPage.qml"), props, true);
    }

    function goHome() {
        pageStack.clear();
        pageStack.push(Qt.resolvedUrl("HomePage.qml"), {}, true);
    }

    function leaveSetup() {
        if (!configured) {
            Qt.quit();
            return;
        }
        goHome();
        loadSession(function () {});
    }

    function finishPair(url, token) {
        stopEvents();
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
        refreshing = false;         // an answer for the phone as it was never comes back here
        lastEventId = 0;
        eventsPlaced = false;
        goHome();
        loadSession(function () {});
    }

    // Forget this phone's token and all cached school data (also on 401).
    function clearLocalSession() {
        stopEvents();
        Store.clearSession();
        reloadSettings();
        account = null;
        kids = [];
        capabilities = [];
        sessionLoaded = false;
        sessionError = "";
        lastEventId = 0;
        eventsPlaced = false;
        relayOffline = false;
        refreshing = false;
        dataRev++;
    }

    function handleUnpaired() {
        if (handlingAuth || uncoupling) return;
        handlingAuth = true;
        // An account nobody signed in with is removed after a day: just start again. A relay of your own stays that.
        var own = !openRelay, notice = own || account ? Strings.unpairedNotice : "";
        clearLocalSession();
        handlingAuth = false;
        if (pageStack.currentPage && pageStack.currentPage.objectName === "setup")
            pageStack.currentPage.notice = notice;
        else
            goSetup(notice, own);
    }

    function unpairDevice() {
        var url = Api.unpairUrl(baseUrl);
        var token = deviceToken;
        stopEvents();
        var wasOpen = openRelay;
        uncoupling = true;      // other answers still on their way get a 401 now
        send({ method: "POST", url: url, token: token, body: {} }, function (status) {
            uncoupling = false;
            clearLocalSession();
            goSetup(wasOpen && status !== 200 && status !== 401 ? Strings.unpairedOffline : Strings.unpairedByUser);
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
        return Api.request(opts, cb);
    }

    function apiCall(method, url, body, timeout, longpoll, cb) {
        var token = deviceToken;
        send({ method: method, url: url, token: token, body: body,
               timeout: timeout, longpoll: longpoll }, function (status, data, err) {
            if (token !== deviceToken) return;      // paired again since: not this relay's business any more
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
        if (!configured || refreshing) return;
        refreshing = true;
        postJson(Api.refreshUrl(baseUrl), {}, function (status, data, err) {
            refreshing = false;
            dataRev++;
            toast(status === 200 && data ? Strings.refreshed(data.failed) : Strings.error(err));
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
        openRelay = !!data.open;
        if (!eventsPlaced && data.last_event_id !== undefined && data.last_event_id !== null)
            lastEventId = data.last_event_id;
        if (!fromCache) eventsPlaced = true;
        nowFrom = { now: data.now || "", got: data.got || "" };
        moveClock();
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

    function now() {
        return nowFrom ? Format.clockAt(nowFrom, new Date().getTime()) || nowFrom.now : "";
    }

    function moveClock() {
        var at = now();
        if (Format.isoDate(at) !== Format.isoDate(nowIso)) nowIso = at;
    }

    Timer {
        interval: 60000
        repeat: true
        triggeredOnStart: true
        running: app.inFront && app.sessionLoaded
        onTriggered: app.moveClock()
    }

    function loadSession(done) {
        var hadCache = false;
        var cached = Store.getJson("cache:session", null);
        if (cached && !sessionLoaded) {
            applySession(cached, true);
            hadCache = true;
        }
        if (!sessionLoaded) sessionError = "";      // shows that it is being tried again
        var oldName = account && account.name ? account.name : "";
        var oldSchool = account && account.school ? account.school : "";
        getJson(Api.sessionUrl(baseUrl), function (status, data, err) {
            if (status === 200 && data) {
                var newName = data.account && data.account.name ? data.account.name : "";
                var newSchool = data.account && data.account.school ? data.account.school : "";
                if (oldName !== "" && (oldName !== newName || oldSchool !== newSchool))
                    Store.clearCache();
                applySession(Api.received(data), false);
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
        eventFails = 0;
        if (Poll.cancel) Poll.cancel();
        Poll.cancel = null;
    }

    function startEvents() {
        if (eventsRunning || !configured || wasAway) return;
        eventsRunning = true;
        eventFails = 0;
        eventTimer.interval = 100;
        eventTimer.restart();
    }

    function pollEvents() {
        if (!eventsRunning || !configured || Poll.cancel) return;
        var url = Api.eventsUrl(baseUrl, lastEventId, relayOffline ? 0 : Api.LONGPOLL_SERVER_SECONDS);
        Poll.cancel = send({ method: "GET", url: url, token: deviceToken,
                             timeout: Api.LONGPOLL_TIMEOUT_MS, longpoll: true }, function (status, data, err) {
            Poll.cancel = null;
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
                handleEvents(data.events || [], !!data.reset);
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

    // One banner and one round of requests for everything that came in together.
    function handleEvents(events, reset) {
        var reload = reset, session = false;
        for (var i = 0; i < events.length; i++) {
            var type = events[i].type || "";
            if (type === "auth.expired") account = copyAccount(account, "needs_login");
            if (type === "auth.expired" || type === "account.changed") session = true;
            if (type !== "auth.expired") reload = true;
        }
        var text = Format.newsText(events);
        if (text !== "") toast(text);
        if (session) loadSession(function () {});
        if (reload) dataRev++;
    }

    Timer {
        id: eventTimer
        interval: 100
        repeat: false
        onTriggered: app.pollEvents()
    }

    InfoBanner {
        id: banner
        platformInverted: ui.light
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
