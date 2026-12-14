// Client: all networking, state and models. Pages bind to its properties and
// call its functions; nothing in here ever blocks the UI thread (XHR is async).
//
// It speaks docs/PROTOCOL.md (v2) to the relay. Slack ids are strings (C…, D…, G…, U…);
// a message id is its ts ("1700000000.000100") and stays a string everywhere.
import QtQuick 1.1
import "js/util.js" as U
import "js/state.js" as S
import "js/pending.js" as Pending
import "js/emojipics.js" as EmojiPics

Item {
    id: client
    visible: false

    // ---- configuration (persisted) ------------------------------------------
    property string mode: "relay"          // relay | direct (docs/DIRECT-MODE.md)
    property bool direct: mode === "direct"
    property variant backend: null         // direct mode: DirectBackend, the relay inside the app
    property string relayUrl: ""
    property string relayKey: ""        // typed (RELAY_KEY relay), or this phone's own secret
    property string mediaKey: ""        // non-empty = per-phone sign-in: the key picture URLs carry
    property bool renewing: false
    property bool renewed: false        // one new secret per outage, not a loop
    property int connectionId: 0           // changes with relay settings or sign-out
    property bool configured: direct || relayUrl !== ""
    property bool canUploadPhotos: !direct // direct mode has no photo upload yet

    // ---- connection --------------------------------------------------------
    property string connState: "idle"      // idle | connecting | online | offline | auth
    property string connDetail: ""
    property bool everOnline: false
    property bool ready: true              // relay <-> Slack up
    property string stopped: ""
    property bool directBroken: false
    property string epoch: ""
    property int seq: 0
    property bool bootstrapped: false
    property bool signedIn: true           // the relay holds a Slack session

    // ---- you and your workspace ----------------------------------------------
    property string meId: ""
    property string meName: ""
    property int sidebarRev: 0          // bumps on every sidebar rebuild: bind to it to re-read isMuted()
    property string meAvatar: ""
    property string presence: "active"     // active | away (what Slack shows others)
    property string teamName: ""
    property string teamDomain: ""
    property bool dndActive: false         // notifications paused (snooze or schedule)
    property string dndUntil: ""           // unix seconds as a string, "" = no end
    property variant customEmoji: []      // the workspace's own emoji names, for the picker
    property bool customEmojiLoaded: false
    property variant topEmoji: ["+1", "joy", "heart", "eyes", "fire", "pray", "white_check_mark", "raised_hands"]

    // Unread totals for the tab badges.
    property int homeMentions: 0
    property bool homeHasUnread: false
    property int dmMentions: 0
    property int dmUnread: 0
    property int activityUnread: 0

    // ---- the open conversation -------------------------------------------------
    property string currentGuild: ""
    property string currentChannel: ""
    property string currentChannelName: ""
    property string currentChannelPrefix: "#"   // "#" channel, "@" DM, "" group DM
    property string currentKind: "text"         // text | private | dm | group
    property string currentTopic: ""
    property int currentMembers: 0
    property string currentPresence: ""         // a DM: the other person's
    property string currentIcon: ""             // a DM: their avatar path
    property string currentUser: ""             // a DM: their user id
    property bool loadingMessages: false
    property bool messagesFailed: false
    property bool loadingOlder: false
    property bool moreBefore: false
    property string typingText: ""
    property string rateNote: ""
    property bool viewerAtBottom: true    // set by ChatPage
    property string focusMid: ""          // a message to show when the channel loads (search, activity)
    property bool chatVisible: false      // ChatPage is the active page
    property bool appActive: Qt.application.active
    property string lastRead: ""          // where "New" goes when a channel opens

    // ---- the open thread ---------------------------------------------------------
    property string threadChannel: ""
    property string threadTs: ""
    property string threadWhere: ""
    property bool threadLoading: false
    property bool threadFailed: false
    property bool threadFollowing: false
    property bool threadVisible: false

    property alias homeModel: homeModel
    property alias dmModel: dmModel
    property alias messageModel: messageModel
    property alias threadModel: threadModel
    property alias activityModel: activityModel
    property alias threadsModel: threadsModel
    property alias searchModel: searchModel
    property alias pinModel: pinModel
    property alias galleryModel: galleryModel

    // Fetched on demand, never cached.
    property bool activityLoading: false
    property bool activityFailed: false
    property bool activityLoaded: false
    property bool activityMore: false
    property string activityNext: ""
    property string activityView: "all"
    property int activityGen: 0
    property bool threadsLoading: false
    property bool threadsFailed: false
    property bool threadsLoaded: false
    property int threadsGen: 0
    property bool searchLoading: false
    property bool searchFailed: false
    property string searchQuery: ""
    property int searchGen: 0
    property string pinsChannel: ""
    property bool pinsLoading: false
    property bool pinsFailed: false
    property int pinsGen: 0
    property bool galleryScanning: false

    // A new relay or account: what was fetched for the old one doesn't apply.
    onConnectionIdChanged: {
        activityModel.clear();
        activityLoaded = false;
        activityMore = false;
        activityNext = "";
        threadsModel.clear();
        threadsLoaded = false;
        searchModel.clear();
        searchQuery = "";
        pinModel.clear();
        pinsChannel = "";
    }

    signal appended(int count, bool mine)
    signal prepended(int count)
    signal reloaded()
    signal channelOpened(string cid)
    signal channelGone()
    signal threadAppended(int count, bool mine)
    signal threadReloaded()
    signal ping(string author, string text, string channelName, string channelId, string kind)
    signal notice(string text)
    signal signInNeeded()

    ListModel { id: homeModel }      // Home tab rows, see rebuildHomeModel()
    ListModel { id: dmModel }        // DMs tab: cid, name, icon, kind, preview, previewTs, presence, unread, mentions, hasUnread
    ListModel { id: messageModel }   // U.toItem()
    ListModel { id: threadModel }    // U.toItem(): the root first, then replies
    ListModel { id: activityModel }  // see loadActivity()
    ListModel { id: threadsModel }   // see loadThreads()
    ListModel { id: searchModel }    // see search()
    ListModel { id: pinModel }       // U.toItem()
    ListModel { id: galleryModel }   // path: the phone's pictures, newest first

    function scanGallery() {
        galleryScanning = true;
        nativeApi.galleryScan(240);
    }

    // ======================================================================
    // Settings (QML offline storage = SQLite on the phone)
    // ======================================================================
    function db() {
        return openDatabaseSync("symbslack", "1.0", "Symbslack settings", 100000);
    }
    function setting(k, dflt) {
        var v = dflt;
        db().transaction(function (tx) {
            tx.executeSql("CREATE TABLE IF NOT EXISTS kv(k TEXT UNIQUE, v TEXT)");
            var r = tx.executeSql("SELECT v FROM kv WHERE k=?", [k]);
            if (r.rows.length > 0) v = r.rows.item(0).v;
        });
        return v;
    }
    function setSetting(k, v) {
        db().transaction(function (tx) {
            tx.executeSql("CREATE TABLE IF NOT EXISTS kv(k TEXT UNIQUE, v TEXT)");
            tx.executeSql("INSERT OR REPLACE INTO kv VALUES(?, ?)", [k, String(v)]);
        });
    }

    // Alerts and appearance (You tab). Defaults: owner decisions in SYMBSLACK-PLAN.md §10.
    property bool alertMentions: true
    property bool alertDms: true
    property bool alertThreads: true
    property bool alertAll: false
    property bool alertTone: true
    property bool alertVibrate: true
    property bool liteMode: true      // "Reduce animation" (You tab); on until the N8 frame numbers say otherwise
    property bool unreadsSection: true
    property bool emojiInText: true        // emoji as pictures in message text (RichText rows)
    property int fontStep: 0                // -1 small, 0 normal, +1 large

    function loadSettings() {
        mode = setting("mode", "relay") === "direct" ? "direct" : "relay";
        relayUrl = setting("relayUrl", "");
        relayKey = setting("relayKey", "");
        mediaKey = setting("mediaKey", "");
        nativeApi.setRelayUrl(relayUrl);   // the only host whose certificate may be pinned
        var d = setting("drafts", "");
        try { S.drafts = d ? (JSON.parse(d) || {}) : {}; } catch (e) { S.drafts = {}; }
        var c = setting("collapsed", "");
        try { S.collapsed = c ? (JSON.parse(c) || {}) : {}; } catch (e2) { S.collapsed = {}; }
        alertMentions = setting("alertMentions", "1") === "1";
        alertDms = setting("alertDms", "1") === "1";
        alertThreads = setting("alertThreads", "1") === "1";
        alertAll = setting("alertAll", "0") === "1";
        alertTone = setting("alertTone", "1") === "1";
        alertVibrate = setting("alertVibrate", "1") === "1";
        liteMode = setting("liteMode", "1") === "1";
        unreadsSection = setting("unreadsSection", "1") === "1";
        emojiInText = setting("emojiInText", "1") === "1";
        fontStep = parseInt(setting("fontStep", "0"), 10) || 0;
        if (direct) startBackend();
    }

    // ---- direct mode: the relay's protocol answered inside the app (js/direct.js)
    Component { id: directComponent; DirectBackend {} }
    function startBackend() {
        if (backend) return;
        backend = directComponent.createObject(client, { active: appActive });
    }
    function stopBackend() {
        if (!backend) return;
        backend.shutdown();
        backend.destroy();
        backend = null;
    }
    // Relay <-> direct. Like a relay change: a different connection, maybe a different account.
    function setMode(m) {
        m = m === "direct" ? "direct" : "relay";
        if (m === mode) return;
        connectionId++;
        loadingMessages = false;
        loadingOlder = false;
        S.drafts = {};
        setSetting("drafts", "");
        outboxGen++;
        for (var i = 0; i < S.outbox.length; i++) {
            S.outbox[i].state = "failed";
            setSendState(S.outbox[i].nonce, "failed", "Not sent: connection changed. Tap to retry.");
        }
        stopBackend();
        mode = m;
        setSetting("mode", m);
        if (direct) startBackend();
    }
    function setFlag(name, on) {
        client[name] = on;
        setSetting(name, on ? "1" : "0");
        if (name === "unreadsSection") rebuildHomeModel();
    }
    function setFontStep(n) {
        fontStep = n;
        setSetting("fontStep", n);
    }

    function setMediaKey(media) {
        mediaKey = media ? String(media) : "";
        setSetting("mediaKey", mediaKey);
    }
    function saveRelay(url, key, media) {
        url = U.trim(url);
        if (url.indexOf("://") < 0) url = "https://" + url;
        url = url.replace(/\/+$/, "");
        key = U.trim(key);
        if (url !== relayUrl || key !== relayKey) {
            connectionId++;
            loadingMessages = false;
            loadingOlder = false;
            // A different relay can be a different Slack account: its drafts aren't yours.
            if (url !== relayUrl) {
                S.drafts = {};
                setSetting("drafts", "");
            }
            // Sends in flight belonged to the old relay. Never flush them through a possibly
            // different account; leave them for the user to retry or discard.
            outboxGen++;
            for (var i = 0; i < S.outbox.length; i++) {
                S.outbox[i].state = "failed";
                setSendState(S.outbox[i].nonce, "failed", "Not sent: connection changed. Tap to retry.");
            }
        }
        relayUrl = url;
        relayKey = key;
        setSetting("relayUrl", relayUrl);
        setSetting("relayKey", relayKey);
        setMediaKey(media);
        nativeApi.setRelayUrl(relayUrl);
    }

    function lastChannel() {
        return { channel: setting("lastChannel", ""), channelName: setting("lastChannelName", ""),
                 channelPrefix: setting("lastChannelPrefix", "#") };
    }

    // Show the last channel immediately (name from settings, skeleton rows) and load it for
    // real as soon as /bootstrap lands.
    property string pendingChannel: ""
    function resume(last) {
        currentChannelName = last.channelName;
        currentChannelPrefix = last.channelPrefix !== undefined ? last.channelPrefix : "#";
        loadingMessages = true;
        messagesFailed = false;
        pendingChannel = last.channel;
    }

    // ======================================================================
    // HTTP
    // ======================================================================
    Component { id: timerComponent; Timer { repeat: false } }

    function later(ms, fn) {
        var t = timerComponent.createObject(client, { interval: ms });
        t.triggered.connect(function () { t.destroy(); fn(); });
        t.start();
        return t;
    }

    // cb(status, json). status 0 = network error / timeout. Returns the xhr.
    function request(method, path, body, cb, timeoutMs, baseOverride, keyOverride) {
        // Direct mode: the same paths and JSON, answered in process. (baseOverride is the
        // Setup page testing a relay address: always a real relay.)
        if (direct && backend && !baseOverride) return backend.request(method, path, body, cb, timeoutMs);
        var xhr = new XMLHttpRequest();
        var finished = false;
        var timer = timerComponent.createObject(client, { interval: timeoutMs || 15000 });
        timer.triggered.connect(function () {
            if (!finished) {
                finished = true;
                xhr.abort();
                cb(0, null);
            }
            timer.destroy();
        });
        xhr.onreadystatechange = function () {
            if (xhr.readyState !== 4 || finished) return;
            finished = true;
            timer.stop();
            timer.destroy();
            var data = null;
            try { data = JSON.parse(xhr.responseText); } catch (e) { data = null; }
            cb(xhr.status, data);
        };
        xhr.open(method, (baseOverride || relayUrl) + path);
        xhr.setRequestHeader("X-Relay-Key", keyOverride !== undefined ? keyOverride : relayKey);
        timer.start();
        if (body) {
            xhr.setRequestHeader("Content-Type", "application/json");
            xhr.send(JSON.stringify(body));
        } else {
            xhr.send();
        }
        return xhr;
    }

    // Absolute URL for a relay-relative media path (Image can't send headers: key goes in the query).
    function mediaUrl(path) {
        if (!path) return "";
        path = String(path);
        if (path.indexOf("file:") === 0 || path.indexOf("images/") === 0) return path;
        var local = bundledEmoji(path);
        if (local) return local;
        if (direct && backend) return backend.imageUrl(path);
        return relayUrl + path + (path.indexOf("?") >= 0 ? "&" : "?") + "key=" + encodeURIComponent(mediaKey !== "" ? mediaKey : relayKey);
    }
    // Common emoji ship inside the app (qml/emoji, made by phone/tools/gen_emoji_pics.py):
    // instant, offline and the same in both modes. Big emoji and the rest still load remotely.
    function bundledEmoji(path) {
        if (path.indexOf("/emoji?") !== 0) return "";
        var n = /[?&]name=([^&]*)/.exec(path), s = /[?&]s=([0-9]+)/.exec(path);
        if (!n || (s && parseInt(s[1], 10) > EmojiPics.SIZE)) return "";
        var name = decodeURIComponent(n[1]).replace(/^:+|:+$/g, "").split("::")[0];
        var code = EmojiPics.code(name);
        return code ? Qt.resolvedUrl("emoji/" + code + ".png") : "";
    }
    // Message html with each greyed :shortcode: swapped for its picture, or "" when there is
    // none (the row then stays StyledText, which is lighter than RichText). Bundled pictures
    // come from the app; the workspace's own emoji (`custom`: the message's customEmoji role,
    // " a b ") from the relay, which RichText fetches once per row and Qt then caches.
    function inlineEmoji(html, px, custom) {
        if (!emojiInText || !html || html.indexOf("</font>") < 0) return "";
        var n = 0;
        var out = html.replace(/<font color="#[0-9a-fA-F]{6}">:([a-z0-9_+'\-]{1,64})(?:::skin-tone-[2-6])?:<\/font>/g,
                               function (m, name) {
            var code = EmojiPics.code(name), src;
            if (code) src = Qt.resolvedUrl("emoji/" + code + ".png");
            else if (custom && custom.indexOf(" " + name + " ") >= 0) src = emojiUrl(name, px).replace(/&/g, "&amp;");
            else return m;
            n++;
            return '<img src="' + src + '" width="' + px + '" height="' + px + '" align="middle">';
        });
        return n > 0 ? out : "";
    }
    function avatarUrl(path, size) { return mediaUrl(U.sized(path, size)); }
    function userAvatar(uid, size) {
        return mediaUrl("/avatar?s=" + size + "&id=" + encodeURIComponent(uid) + "&name=" + encodeURIComponent(S.userNames[uid] || "?"));
    }
    // Custom emoji, fetched once, the first time the picker opens (a big workspace has
    // thousands; names only, capped, drawn by the relay on demand).
    function loadCustomEmoji() {
        if (customEmojiLoaded || !signedIn) return;
        customEmojiLoaded = true;
        request("GET", "/emoji/list", null, function (status, d) {
            if (status !== 200 || !d || !d.emoji) { customEmojiLoaded = false; return; }
            var out = [];
            for (var i = 0; i < d.emoji.length && out.length < 400; i++) {
                var e = d.emoji[i];
                if (e.custom && !e.alias_for) out.push(String(e.name));
            }
            customEmoji = out;
        }, 20000);
    }

    // Slack's own message link, which opens in the official app or browser.
    function permalink(cid, ts) {
        return "https://" + teamDomain + ".slack.com/archives/" + cid + "/p" + String(ts).replace(".", "");
    }
    function userName(uid) { return S.userNames[uid] || ""; }
    function emojiUrl(name, size) {
        return mediaUrl("/emoji?name=" + encodeURIComponent(name) + "&s=" + (size || 20));
    }

    // Direct mode needs TLS 1.2 to slack.com (stock Belle firmware lacks it). api.test
    // answers anyone with {"ok":true}. cb(ok)
    function probeDirect(cb) {
        var xhr = new XMLHttpRequest();
        var finished = false;
        var t = later(15000, function () {
            if (finished) return;
            finished = true;
            xhr.abort();
            cb(false);
        });
        xhr.onreadystatechange = function () {
            if (xhr.readyState !== 4 || finished) return;
            finished = true;
            t.stop();
            t.destroy();
            var ok = false;
            try { ok = xhr.status === 200 && JSON.parse(xhr.responseText).ok === true; } catch (e) { ok = false; }
            cb(ok);
        };
        xhr.open("GET", "https://slack.com/api/api.test");
        xhr.send();
    }

    // Onboarding check. cb(ok, message, key, mediaKey, needsKey): save `key` and `mediaKey`
    // when ok. A relay with per-phone sign-in gives this phone its secret here, so nothing is
    // typed; one locked with RELAY_KEY answers needsKey until the right one is passed in.
    function testRelay(url, key, cb) {
        url = U.trim(url);
        if (url.indexOf("://") < 0) url = "https://" + url;
        url = url.replace(/\/+$/, "");
        key = U.trim(key);
        // The saved secret goes back only to the relay it came from.
        if (key === "" && url === relayUrl) key = relayKey;
        var previous = relayUrl;
        nativeApi.setRelayUrl(url);        // its certificate is remembered on this first contact
        function done(ok, msg, k, media, needsKey) {
            nativeApi.setRelayUrl(previous);
            cb(ok, msg, k || "", media || "", !!needsKey);
        }
        request("GET", "/health", null, function (status, d) {
            if (status === 0) done(false, "Can't reach " + url + ". Same Wi-Fi? Is the relay running?");
            else if (!d || d.app !== "slackrelay") done(false, "Something answered, but it isn't a Symbslack relay.");
            else if (d.authed) done(true, d.demo ? "Connected to a demo relay." : "Connected.", key, d.media_key);
            else if (d.mode === "users") {
                request("POST", "/session", {}, function (st, s) {
                    if (st === 200 && s && s.key) done(true, "Connected.", s.key, s.media_key);
                    else done(false, "The relay refused this phone (" + st + "). Try again.");
                }, 8000, url, "");
            } else done(false, key === "" ? "This relay needs its key." : "Wrong relay key.", "", "", true);
        }, 8000, url, key);
    }

    // The relay no longer knows this phone's secret (signed out for long, or it restarted
    // before sign-in finished): get a new one and carry on to the sign-in page.
    function renewSession(cb) {
        if (direct || mediaKey === "" || renewing || renewed) return false;
        renewing = true;
        var url = relayUrl, conn = connectionId, wasMode = mode;
        request("POST", "/session", {}, function (st, s) {
            renewing = false;
            // The settings changed meanwhile: this answer belongs to the old connection.
            if (conn !== connectionId || wasMode !== mode) return;
            if (st !== 200 || !s || !s.key) {
                failConnection(st);   // retries with backoff; the next 401 asks again
                return;
            }
            renewed = true;
            saveRelay(url, s.key, s.media_key);
            cb();
        }, 8000, url, "");
        return true;
    }

    // ======================================================================
    // Slack sign-in: the relay runs it and keeps the session; the phone only drives it.
    // cb(status, data) with data = { signed_in, login: { step, team, error, … } }
    // ======================================================================
    function loginStatus(cb) { request("GET", "/login", null, cb, 10000); }
    function loginStep(path, body, cb) { request("POST", "/login/" + path, body || {}, cb, 30000); }

    function signOut(cb) {
        var originalConnection = connectionId;
        request("POST", "/logout", { confirm: "yes" }, function (st, d) {
            if (connectionId !== originalConnection) return;
            if (st === 200) {
                connectionId++;
                connGen++;          // a bootstrap from before the logout must not win
                pollGen++;
                if (S.pollXhr) {
                    try { S.pollXhr.abort(); } catch (e) {}
                    S.pollXhr = null;
                }
                reconnectTimer.stop();
                backoffStep = 0;
                ready = false;
                everOnline = false;
                signedIn = false;
                S.outbox = [];
                S.drafts = {};
                setSetting("drafts", "");
                outboxGen++;
                signInNeeded();
                bootstrap(null);
            }
            if (cb) cb(st === 200);
        }, 15000);
    }

    // ======================================================================
    // Startup / bootstrap
    // ======================================================================
    function start() {
        connGen++;              // a newer connection attempt supersedes older replies
        pollGen++;              // and stops the old long-poll from delivering stale events
        if (S.pollXhr) {
            try { S.pollXhr.abort(); } catch (e) {}
            S.pollXhr = null;
        }
        connState = "connecting";
        bootstrap(function (ok) {
            if (ok) restartPoll();
        });
    }

    function bootstrap(done) {
        var gen = connGen;
        request("GET", "/bootstrap", null, function (status, d) {
            if (gen !== connGen) return;
            if (status === 200 && d) {
                applyBootstrap(d);
                setOnline();
                if (done) done(true);
            } else {
                failConnection(status);
                if (done) done(false);
            }
        }, 20000);
    }

    function forgetAccount() {
        customEmoji = [];
        customEmojiLoaded = false;
        S.guilds = [];
        S.channels = {};
        S.order = {};
        S.unread = {};
        S.cache = {};
        S.cacheOrder = [];
        S.typing = {};
        S.drafts = {};
        S.outbox = [];
        S.sections = [];
        S.userNames = {};
        S.lastTypingSent = 0;
        setSetting("drafts", "");
        outboxGen++;
        S.homeIndex = {};
        homeModel.clear();
        dmModel.clear();
        messageModel.clear();
        threadModel.clear();
        activityModel.clear();
        threadsModel.clear();
        searchModel.clear();
        pinModel.clear();
        activityLoaded = false;
        threadsLoaded = false;
        homeMentions = 0;
        homeHasUnread = false;
        dmMentions = 0;
        dmUnread = 0;
        activityUnread = 0;
        currentChannel = "";
        currentChannelName = "";
        currentChannelPrefix = "#";
        currentTopic = "";
        threadChannel = "";
        threadTs = "";
        typingText = "";
        rateNote = "";
        loadingMessages = false;
        messagesFailed = false;
        loadingOlder = false;
        moreBefore = false;
        pendingChannel = "";
        ready = false;
        everOnline = false;
        setSetting("lastChannel", "");
    }

    function applyBootstrap(d) {
        if (d.media_key && !direct) setMediaKey(d.media_key);
        epoch = d.epoch;
        seq = d.seq;
        ready = d.ready;
        stopped = d.stopped || "";
        signedIn = d.signed_in !== false;
        if (!signedIn) {
            forgetAccount();
            bootstrapped = true;
            signInNeeded();
            return;
        }
        meId = d.me ? String(d.me.id || "") : "";
        meName = d.me ? d.me.name : "";
        meAvatar = d.me && d.me.avatar ? d.me.avatar : "";
        presence = d.presence === "away" ? "away" : "active";
        if (d.team) {
            teamName = d.team.name || "";
            teamDomain = d.team.domain || "";
        }
        applyDnd(d.dnd);
        if (d.top_emoji && d.top_emoji.length) topEmoji = d.top_emoji;
        if (d.dm_guild !== undefined) dmGuild = String(d.dm_guild);
        S.userNames = {};
        if (meId !== "") S.userNames[meId] = meName;
        S.guilds = d.guilds;
        S.channels = {};
        S.order = {};
        S.unread = {};
        for (var i = 0; i < d.guilds.length; i++) {
            var g = d.guilds[i];
            S.order[g.id] = [];
            for (var j = 0; j < g.channels.length; j++) {
                var c = g.channels[j];
                S.channels[c.id] = { id: c.id, name: c.name, guild: g.id, kind: c.kind || "text",
                                     topic: c.topic || c.purpose || "", icon: c.icon || "", muted: !!c.muted,
                                     section: c.section || "", members: c.member_count | 0,
                                     preview: c.preview || "", previewTs: c.preview_ts || "",
                                     presence: c.presence || "", user: c.user || "",
                                     latest: c.latest || c.preview_ts || "" };
                if (c.user) S.userNames[c.user] = c.name;
                S.unread[c.id] = { unread: c.unread | 0, mentions: c.mentions | 0, has_unread: !!c.has_unread };
                S.order[g.id].push(c.id);
            }
        }
        S.sections = d.sections || [];
        rebuildHomeModel();
        rebuildDmModel();
        var currentGone = currentChannel !== "" && !S.channels[currentChannel];
        if (currentGone) {
            currentChannel = "";
            currentChannelName = "";
            currentChannelPrefix = "#";
            currentTopic = "";
            messageModel.clear();
            loadingMessages = false;
            messagesFailed = false;
            loadingOlder = false;
            moreBefore = false;
        } else if (currentChannel !== "") {
            setCurrentInfo(S.channels[currentChannel]);
        }
        bootstrapped = true;
        if (currentGone) channelGone();
        if (pendingChannel !== "") {           // app launch: resume the last channel
            var p = pendingChannel;
            pendingChannel = "";
            if (S.channels[p]) openChannel(p);
            else {
                loadingMessages = false;
                messagesFailed = false;
                channelGone();
            }
        }
    }

    property string dmGuild: "0"          // DMs and group DMs: one pseudo-workspace (PROTOCOL.md)

    function prefixFor(kind) { return kind === "dm" ? "@" : kind === "group" ? "" : "#"; }
    function isDm(cid) { var c = S.channels[cid]; return !!c && (c.kind === "dm" || c.kind === "group"); }
    function channelName(cid) { var c = S.channels[cid]; return c ? c.name : ""; }
    function where(cid) {
        var c = S.channels[cid];
        if (!c) return "";
        return c.kind === "dm" ? c.name : c.kind === "group" ? c.name : "#" + c.name;
    }

    // ---- Home tab rows --------------------------------------------------------
    // One flat ListModel (cheap to scroll): `row` is "heading" or "channel".
    //   heading: sid, title, collapsed, count (unread conversations, shown when collapsed)
    //   channel: sid, cid, name, kind, muted, icon, presence, unread, mentions, hasUnread
    // Order: Threads shortcut, then Unreads (optional), Slack's sidebar sections, DMs last.
    function homeRow(sid, cid) {
        var c = S.channels[cid];
        var u = S.unread[cid] || { unread: 0, mentions: 0, has_unread: false };
        return { row: "channel", sid: sid, title: "", collapsed: false, count: 0,
                 cid: cid, name: c.name, kind: c.kind, muted: c.muted, icon: c.icon || "",
                 presence: c.presence || "", unread: u.unread, mentions: u.mentions, hasUnread: u.has_unread };
    }
    function headingRow(sid, title, collapsed, count) {
        return { row: "heading", sid: sid, title: title, collapsed: collapsed, count: count,
                 cid: "", name: "", kind: "", muted: false, icon: "", presence: "",
                 unread: 0, mentions: 0, hasUnread: false };
    }
    function hasActivity(cid) {
        var u = S.unread[cid];
        var c = S.channels[cid];
        return !!u && !!c && (u.mentions > 0 || (u.has_unread && !c.muted));
    }

    // Adds a channel row and remembers where it is, so an unread event patches it by index
    // instead of reading every row back (ListModel.get() builds an object per row).
    function appendHomeRow(sid, cid) {
        (S.homeIndex[cid] = S.homeIndex[cid] || []).push(homeModel.count);
        homeModel.append(homeRow(sid, cid));
    }
    // Section moves rebuild the whole Home model, which is O(channels); a busy workspace
    // sends unread events in bursts, so coalesce them into one rebuild per 200 ms.
    Timer { id: homeRebuildTimer; interval: 200; onTriggered: client.rebuildHomeModel() }
    function scheduleHomeRebuild() { homeRebuildTimer.restart(); }

    function rebuildHomeModel() {
        homeModel.clear();
        S.homeOrder = [];
        S.homeIndex = {};
        var seen = {}, i, j, cid;
        var unreads = [];
        if (unreadsSection) {
            for (i = 0; i < S.sections.length; i++) {
                var ids = S.sections[i].channels || [];
                for (j = 0; j < ids.length; j++)
                    if (S.channels[ids[j]] && hasActivity(ids[j]) && !seen[ids[j]]) { unreads.push(ids[j]); seen[ids[j]] = true; }
            }
            if (unreads.length) {
                var uc = !!S.collapsed.unreads;
                homeModel.append(headingRow("unreads", "Unreads", uc, unreads.length));
                for (j = 0; j < unreads.length; j++) {
                    S.homeOrder.push(unreads[j]);
                    if (!uc) appendHomeRow("unreads", unreads[j]);
                }
            }
        }
        for (i = 0; i < S.sections.length; i++) {
            var s = S.sections[i];
            if (s.hidden) continue;
            var rows = [], n = 0;
            for (j = 0; j < (s.channels || []).length; j++) {
                cid = s.channels[j];
                if (!S.channels[cid] || seen[cid]) continue;
                rows.push(cid);
                if (S.unread[cid] && S.unread[cid].has_unread && !S.channels[cid].muted) n++;
            }
            if (rows.length === 0) continue;
            var collapsed = !!S.collapsed[s.id];
            homeModel.append(headingRow(s.id, s.title, collapsed, n));
            for (j = 0; j < rows.length; j++) {
                S.homeOrder.push(rows[j]);
                // A collapsed section still shows what has mentions, like Slack.
                if (!collapsed || (S.unread[rows[j]] && S.unread[rows[j]].mentions > 0))
                    appendHomeRow(s.id, rows[j]);
            }
        }
        homeTotals();
        sidebarRev++;
    }
    function isMuted(cid) { return !!S.channels[cid] && !!S.channels[cid].muted; }

    function toggleSection(sid) {
        if (S.collapsed[sid]) delete S.collapsed[sid];
        else S.collapsed[sid] = true;
        setSetting("collapsed", JSON.stringify(S.collapsed));
        rebuildHomeModel();
    }

    function homeTotals() {
        var m = 0, has = false;
        for (var cid in S.unread) {
            var c = S.channels[cid];
            if (!c || c.guild === dmGuild) continue;
            m += S.unread[cid].mentions;
            if (S.unread[cid].has_unread && !c.muted) has = true;
        }
        homeMentions = m;
        homeHasUnread = has;
    }

    // ---- DMs tab ---------------------------------------------------------------
    function dmRow(cid) {
        var c = S.channels[cid];
        var u = S.unread[cid] || { unread: 0, mentions: 0, has_unread: false };
        return { cid: cid, name: c.name, icon: c.icon || "", kind: c.kind, preview: c.preview || "",
                 previewTs: c.previewTs || "", presence: c.presence || "", user: c.user || "",
                 unread: u.unread, mentions: u.mentions, hasUnread: u.has_unread };
    }
    function rebuildDmModel() {
        dmModel.clear();
        var ids = (S.order[dmGuild] || []).slice(0);
        ids.sort(function (a, b) { return U.tsCmp(S.channels[b].previewTs, S.channels[a].previewTs); });
        S.order[dmGuild] = ids;
        for (var i = 0; i < ids.length; i++) dmModel.append(dmRow(ids[i]));
        dmTotals();
    }
    function dmTotals() {
        var m = 0, n = 0;
        var ids = S.order[dmGuild] || [];
        for (var i = 0; i < ids.length; i++) {
            var u = S.unread[ids[i]];
            if (!u) continue;
            m += u.mentions;
            if (u.has_unread) n++;
        }
        dmMentions = m;
        dmUnread = n;
    }
    // A DM with new activity moves to the top, like Slack's DM list.
    function touchDm(cid, preview, ts) {
        var c = S.channels[cid];
        if (!c) return;
        if (preview !== undefined) { c.preview = preview; c.previewTs = ts; }
        // dmModel's rows are in S.order[dmGuild]'s order (rebuildDmModel, and the move below).
        var ids = S.order[dmGuild] || [];
        var i = ids.indexOf(cid);
        if (i >= 0 && i < dmModel.count) {
            dmModel.set(i, dmRow(cid));
            if (i > 0 && preview !== undefined) {
                dmModel.move(i, 0, 1);
                ids.splice(i, 1);
                ids.unshift(cid);
            }
        }
        dmTotals();
    }

    // ======================================================================
    // Connection state + long-poll
    // ======================================================================
    property int pollGen: 0
    property int connGen: 0
    property int outboxGen: 0
    property int backoffStep: 0

    function setOnline() {
        var wasDown = connState !== "online";
        connState = "online";
        connDetail = "";
        everOnline = true;
        backoffStep = 0;
        renewed = false;
        if (wasDown) {
            flushOutbox();
            scheduleRead();     // a read that failed while offline goes through now
            if (currentChannel !== "" && messageModel.count === 0 && !loadingMessages)
                openChannel(currentChannel, true);
        }
    }

    function failConnection(status) {
        if (status === 401) {
            if (renewSession(function () { client.bootstrapped = false; client.start(); })) return;
            connState = "auth";
            connDetail = "The relay rejected the key.";
            return;
        }
        connState = everOnline ? "connecting" : "offline";
        connDetail = status === 0 ? "Relay unreachable" : "Relay error " + status;
        var delays = [1000, 2000, 4000, 8000, 15000];
        reconnectTimer.interval = delays[Math.min(backoffStep, delays.length - 1)];
        backoffStep++;
        reconnectTimer.restart();
    }

    Timer {
        id: reconnectTimer
        onTriggered: {
            if (!client.bootstrapped || client.epoch === "") client.start();
            else client.restartPoll();
        }
    }

    function restartPoll() {
        pollGen++;
        if (S.pollXhr) {
            try { S.pollXhr.abort(); } catch (e) {}
        }
        poll(pollGen);
    }

    function poll(gen) {
        var path = "/events?since=" + seq + "&epoch=" + epoch + "&timeout=25" +
                   (currentChannel !== "" ? "&channel=" + currentChannel : "") +
                   (threadVisible && threadTs !== "" ? "&thread=" + threadTs : "");
        S.pollXhr = request("GET", path, null, function (status, d) {
            if (gen !== client.pollGen) return;           // superseded (channel switch)
            if (status === 200 && d) {
                var catchUp = client.connState !== "online" && client.everOnline;
                client.setOnline();
                if (d.reset) {                             // relay restarted or we fell too far behind
                    client.resync();
                    return;
                }
                client.seq = d.seq;
                client.handleEvents(d.events);
                if (catchUp && client.currentChannel !== "") client.fetchNewer();
                client.poll(gen);
            } else {
                client.failConnection(status);
            }
        }, 32000);
    }

    function resync() {
        bootstrap(function (ok) {
            if (!ok) return;
            if (currentChannel !== "") openChannel(currentChannel, true);
            if (threadVisible && threadTs !== "") openThread(threadChannel, threadTs);
            restartPoll();
        });
    }

    // ======================================================================
    // Events
    // ======================================================================
    function handleEvents(events) {
        for (var i = 0; i < events.length; i++) {
            var e = events[i];
            if (e.type === "msg") {
                var m = e.message;
                if (isDm(e.channel)) touchDm(e.channel, m.text || "", String(m.ts));
                if (e.channel === currentChannel) {
                    delete S.typing[m.author.name];
                    updateTyping();
                    addToCache(e.channel, [m]);
                    appendMessages([m]);
                }
            } else if (e.type === "thread") {
                applyThreadEvent(e);
            } else if (e.type === "edit") {
                updateCached(e.channel, e.message);
                if (e.channel === currentChannel) applyEdit(messageModel, e.message);
                if (e.channel === threadChannel) applyEdit(threadModel, e.message);
            } else if (e.type === "del") {
                removeCached(e.channel, e.id);
                if (e.channel === currentChannel) removeMessage(messageModel, e.id);
                if (e.channel === threadChannel) removeMessage(threadModel, e.id);
            } else if (e.type === "typing") {
                if (e.channel === currentChannel) {
                    S.typing[e.user] = new Date().getTime();
                    updateTyping();
                }
            } else if (e.type === "unread") {
                applyUnread(e);
            } else if (e.type === "status") {
                ready = e.ready;
                stopped = e.stopped || "";
            } else if (e.type === "presence") {
                if (e.status) presence = e.status === "away" ? "away" : "active";
                else if (e.user) applyUserPresence(String(e.user), String(e.presence || ""));
            } else if (e.type === "dnd") {
                applyDnd(e);
            } else if (e.type === "tree" || e.type === "sections") {
                bootstrap(null);
            }
        }
    }

    function applyDnd(d) {
        if (!d) return;
        dndActive = !!d.active;
        dndUntil = d.until ? String(d.until) : "";
    }

    function applyUserPresence(uid, p) {
        if (p !== "active" && p !== "away") return;
        for (var cid in S.channels) {
            var c = S.channels[cid];
            if (c.user !== uid) continue;
            c.presence = p;
            if (cid === currentChannel) currentPresence = p;
            touchDm(cid);
        }
    }

    function applyUnread(e) {
        var before = S.unread[e.channel];
        S.unread[e.channel] = { unread: e.unread | 0, mentions: e.mentions | 0, has_unread: !!e.has_unread };
        var ch = S.channels[e.channel];
        // Unreads moves conversations between sections: rebuild. Else just patch the row.
        // A busy workspace sends these all the time, so the common case touches one row.
        var moved = unreadsSection && ch && (!before || hasActivity(e.channel) !== (before.mentions > 0 || (before.has_unread && !ch.muted)));
        // A collapsed section shows only rows with mentions, so a row that gains or loses its first
        // mention appears or goes (it has no entry to patch). Rare, so a rebuild is fine.
        var mentionFlip = ch && ((before && before.mentions > 0) ? true : false) !== ((e.mentions | 0) > 0);
        if (moved || mentionFlip) scheduleHomeRebuild();
        else {
            var at = S.homeIndex[e.channel] || [];
            for (var i = 0; i < at.length; i++) {
                homeModel.setProperty(at[i], "unread", e.unread | 0);
                homeModel.setProperty(at[i], "mentions", e.mentions | 0);
                homeModel.setProperty(at[i], "hasUnread", !!e.has_unread);
            }
            homeTotals();
        }
        if (ch && ch.guild === dmGuild) touchDm(e.channel);
        if (e.ping && shouldAlert(e)) {
            var pname = String(e.ping.channel_name || "");
            if (ch && (ch.kind === "dm" || ch.kind === "group")) ping(e.ping.author, e.ping.text, pname, e.channel, e.ping.kind || "dm");
            else ping(e.ping.author, e.ping.text, "#" + pname, e.channel, e.ping.kind || "channel");
        }
    }

    // Alerts settings (You tab): which pings make a sound. The relay already holds back
    // everything while Slack's Do Not Disturb is on.
    function shouldAlert(e) {
        if (dndActive) return false;
        var k = e.ping.kind || "";
        if (k === "mention") return alertMentions;
        if (k === "dm") return alertDms;
        if (k === "thread") return alertThreads;
        return alertAll;
    }

    function updateTyping() {
        var now = new Date().getTime();
        var names = [];
        for (var n in S.typing) {
            if (now - S.typing[n] < 9000) names.push(n);
            else delete S.typing[n];
        }
        if (names.length === 0) typingText = "";
        else if (names.length === 1) typingText = names[0] + " is typing…";
        else if (names.length === 2) typingText = names[0] + " and " + names[1] + " are typing…";
        else typingText = "Several people are typing…";
    }
    Timer { interval: 1000; repeat: true; running: client.typingText !== ""; onTriggered: client.updateTyping() }

    // ======================================================================
    // Messages (a model is messageModel or threadModel: same rows, same helpers)
    // ======================================================================
    function addToCache(cid, msgs) {
        var arr = S.cache[cid] || [];
        for (var i = 0; i < msgs.length; i++) {
            if (msgs[i].thread_ts && msgs[i].thread_ts !== msgs[i].ts && !msgs[i].broadcast) continue;  // replies live in threads
            var replaced = false;
            for (var j = arr.length - 1; j >= 0; j--)
                if (String(arr[j].id) === String(msgs[i].id)) { arr[j] = msgs[i]; replaced = true; break; }
            if (!replaced) arr.push(msgs[i]);
        }
        if (arr.length > 60) arr = arr.slice(arr.length - 60);
        S.cache[cid] = arr;
        var idx = S.cacheOrder.indexOf(cid);
        if (idx >= 0) S.cacheOrder.splice(idx, 1);
        S.cacheOrder.push(cid);
        while (S.cacheOrder.length > 4) delete S.cache[S.cacheOrder.shift()];
    }
    function updateCached(cid, m) {
        var arr = S.cache[cid];
        if (!arr) return;
        for (var i = 0; i < arr.length; i++)
            if (String(arr[i].id) === String(m.id)) { arr[i] = m; return; }
    }
    function removeCached(cid, id) {
        var arr = S.cache[cid];
        if (!arr) return;
        for (var i = 0; i < arr.length; i++)
            if (String(arr[i].id) === String(id)) { arr.splice(i, 1); return; }
    }

    function decorate(item, prev) {
        item.grouped = U.grouped(prev, item);
        item.day = U.dayBreak(prev, item);
        if (item.authorId !== "" && !item.isSystem) S.userNames[item.authorId] = item.author;
        return item;
    }
    function lastOf(model) { return model.count > 0 ? model.get(model.count - 1) : null; }
    // Position of a message in a model, or -1. Every model.get() builds a JS wrapper, which is
    // slow on the phone, so the scan stops as soon as it is past where the message could be:
    // rows are in time order (unsent ones, which carry a sendState, are the exception), so a
    // sent row older than `mid` means it is not here. A new message is found absent after one
    // or two reads instead of a pass over ~100 rows.
    function indexIn(model, mid) {
        var ordered = /^\d+(\.\d+)?$/.test(mid);
        for (var i = model.count - 1; i >= 0; i--) {
            var it = model.get(i);
            if (it.mid === mid) return i;
            if (ordered && it.sendState === "" && U.tsCmp(it.ts, mid) < 0) return -1;
        }
        return -1;
    }
    function indexOfMid(mid) { return indexIn(messageModel, mid); }
    function indexOfNonce(model, nonce) {
        if (!nonce) return -1;
        for (var i = model.count - 1; i >= 0; i--) {
            var it = model.get(i);
            if (it.nonce === nonce && it.sendState !== "") return i;
        }
        return -1;
    }

    // Append server messages (oldest first), de-duplicating and resolving pending sends.
    function appendTo(model, msgs) {
        var added = 0, mine = false;
        for (var i = 0; i < msgs.length; i++) {
            var m = msgs[i];
            if (indexIn(model, String(m.id)) >= 0) continue;
            var item = U.toItem(m);
            var p = indexOfNonce(model, item.nonce);
            if (p >= 0) {
                // Our optimistic message came back from Slack: swap in the real thing in place.
                decorate(item, p > 0 ? model.get(p - 1) : null);
                model.set(p, item);
                dropFromOutbox(item.nonce);
                continue;
            }
            model.append(decorate(item, lastOf(model)));
            added++;
            mine = mine || item.mine;
        }
        return { added: added, mine: mine };
    }

    function appendMessages(msgs) {
        var top = [];
        for (var i = 0; i < msgs.length; i++) {
            var m = msgs[i];
            if (m.thread_ts && m.thread_ts !== m.ts && !m.broadcast) continue;
            top.push(m);
        }
        var r = appendTo(messageModel, top);
        if (r.added > 0) {
            trimModel();
            appended(r.added, r.mine);
            scheduleRead();
        }
    }

    // Keep ~100 messages in memory while the user sits at the bottom.
    function trimModel() {
        // Hard cap first: while scrolled up the soft trim below is paused, so a long busy
        // session would otherwise grow the model without bound (the phone has little RAM).
        if (messageModel.count > 400) {
            while (messageModel.count > 400) messageModel.remove(0);
            if (messageModel.count > 0) {
                messageModel.setProperty(0, "grouped", false);
                messageModel.setProperty(0, "day", U.dayLabel(messageModel.get(0).ts));
            }
            moreBefore = true;
        }
        if (!viewerAtBottom || messageModel.count <= 150) return;
        while (messageModel.count > 100) messageModel.remove(0);
        if (messageModel.count > 0) {
            messageModel.setProperty(0, "grouped", false);
            messageModel.setProperty(0, "day", U.dayLabel(messageModel.get(0).ts));
        }
        moreBefore = true;
    }

    // An "edit" event is a new copy of the message: text, edited flag, reactions, thread.
    function applyEdit(model, m) {
        var i = indexIn(model, String(m.id));
        if (i < 0) return;
        var item = U.toItem(m);
        var keep = ["body", "bodyHtml", "edited", "raw", "reactions", "threadReplies", "threadLatest",
                    "threadUnread", "threadFollowing", "threadUsers", "quoteAuthor", "quoteText", "quoteWhere", "quoteAvatar"];
        // Each setProperty rebinds the delegate, so only the roles that really changed are set
        // (a reaction changes one of these fourteen, not all of them).
        var cur = model.get(i);
        for (var k = 0; k < keep.length; k++)
            if (cur[keep[k]] !== item[keep[k]]) model.setProperty(i, keep[k], item[keep[k]]);
    }

    function removeMessage(model, mid) {
        var i = indexIn(model, String(mid));
        if (i < 0) return;
        model.remove(i);
        if (i < model.count) {
            var prev = i > 0 ? model.get(i - 1) : null;
            var cur = model.get(i);
            model.setProperty(i, "grouped", U.grouped(prev, cur));
            model.setProperty(i, "day", U.dayBreak(prev, cur));
        }
    }

    function fillModel(msgs) {
        messageModel.clear();
        var prev = null, marked = false;
        for (var i = 0; i < msgs.length; i++) {
            var item = decorate(U.toItem(msgs[i]), prev);
            // The red "New" line above the first message you haven't read.
            if (!marked && lastRead !== "" && !item.mine && U.tsCmp(item.ts, lastRead) > 0 && i > 0) {
                item.newLine = true;
                item.grouped = false;
                marked = true;
            }
            messageModel.append(item);
            prev = item;
        }
        for (var j = 0; j < S.outbox.length; j++)
            if (S.outbox[j].channel === currentChannel && S.outbox[j].threadTs === "")
                appendPending(S.outbox[j], S.outbox[j].state || "queued", S.outbox[j].sendNote || "");
        reloaded();
        scheduleRead();
    }

    function setCurrentInfo(c) {
        currentChannelName = c.name;
        currentChannelPrefix = prefixFor(c.kind);
        currentKind = c.kind;
        currentTopic = c.topic;
        currentMembers = c.members;
        currentPresence = c.presence || "";
        currentIcon = c.icon || "";
        currentUser = c.user || "";
        currentGuild = c.guild;
    }

    function openChannel(cid, force) {
        if (cid === currentChannel && !force) return;
        var c = S.channels[cid];
        if (!c) return;
        var switching = cid !== currentChannel;
        currentChannel = cid;
        setCurrentInfo(c);
        S.typing = {};
        typingText = "";
        rateNote = "";
        setSetting("lastChannel", cid);
        setSetting("lastChannelName", c.name);
        setSetting("lastChannelPrefix", currentChannelPrefix);
        channelOpened(cid);

        var cached = S.cache[cid];
        if (cached && cached.length && !force) {
            loadingMessages = false;
            messagesFailed = false;
            loadingOlder = false;
            if (switching) lastRead = "";
            fillModel(cached);                 // instant: show what we had...
            moreBefore = true;
            fetchNewer();                      // ...then catch up quietly
        } else {
            messageModel.clear();
            moreBefore = false;
            loadingOlder = false;
            loadingMessages = true;
            messagesFailed = false;
            var gen = cid;
            var conn = connectionId;
            request("GET", "/messages?channel=" + cid + "&limit=50", null, function (status, d) {
                if (client.currentChannel !== gen || client.connectionId !== conn) return;
                client.loadingMessages = false;
                if (status === 200 && d) {
                    client.messagesFailed = false;
                    client.lastRead = d.last_read ? String(d.last_read) : "";
                    S.cache[cid] = [];
                    client.addToCache(cid, d.messages);
                    client.moreBefore = !!d.more_before;
                    client.fillModel(d.messages);
                } else {
                    client.messagesFailed = true;
                    client.notice(status === 0 ? "Couldn't load messages, will retry when online"
                                               : "Couldn't load messages (" + status + ")");
                }
            }, 20000);
        }
        restartPoll();                          // long-poll now filtered to this channel
    }

    // After a reconnect or a cached open: fetch anything newer than what we show.
    function fetchNewer() {
        var last = null;
        for (var i = messageModel.count - 1; i >= 0; i--) {
            if (messageModel.get(i).sendState === "") { last = messageModel.get(i); break; }
        }
        if (!last) return;
        var cid = currentChannel;
        var conn = connectionId;
        request("GET", "/messages?channel=" + cid + "&after=" + last.mid + "&limit=100", null, function (status, d) {
            if (status !== 200 || !d || client.currentChannel !== cid || client.connectionId !== conn) return;
            if (d.gap) {
                S.cache[cid] = [];
                client.addToCache(cid, d.messages);
                client.moreBefore = true;
                client.fillModel(d.messages);
            } else if (d.messages.length) {
                client.addToCache(cid, d.messages);
                client.appendMessages(d.messages);
            }
        }, 20000);
    }

    function loadOlder() {
        if (loadingOlder || !moreBefore || messageModel.count === 0) return;
        var first = messageModel.get(0);
        if (first.sendState !== "") return;
        loadingOlder = true;
        var cid = currentChannel;
        var conn = connectionId;
        request("GET", "/messages?channel=" + cid + "&before=" + first.mid + "&limit=40", null, function (status, d) {
            if (client.currentChannel !== cid || client.connectionId !== conn) return;
            client.loadingOlder = false;
            if (status !== 200 || !d) return;
            client.moreBefore = !!d.more_before;
            var msgs = d.messages;
            if (!msgs.length) return;
            var prev = null;
            for (var i = 0; i < msgs.length; i++) {
                var item = client.decorate(U.toItem(msgs[i]), prev);
                messageModel.insert(i, item);
                prev = item;
            }
            var n = msgs.length;
            if (n < messageModel.count) {
                messageModel.setProperty(n, "grouped", U.grouped(messageModel.get(n - 1), messageModel.get(n)));
                messageModel.setProperty(n, "day", U.dayBreak(messageModel.get(n - 1), messageModel.get(n)));
            }
            client.prepended(n);
        }, 20000);
    }

    // Swipe and ‹ › support: the neighbouring conversation in the Home tab's order.
    function neighbor(delta) {
        var ids = S.homeOrder || [];
        var i = ids.indexOf(currentChannel);
        if (i < 0 || ids.length < 2) return "";
        return ids[(i + delta + ids.length) % ids.length];
    }

    // ======================================================================
    // Threads
    // ======================================================================
    function openThread(cid, ts) {
        var switching = cid !== threadChannel || ts !== threadTs;
        threadChannel = cid;
        threadTs = ts;
        threadWhere = where(cid);
        threadVisible = true;
        if (switching) threadModel.clear();
        threadLoading = true;
        threadFailed = false;
        var conn = connectionId;
        request("GET", "/thread?channel=" + cid + "&ts=" + ts, null, function (status, d) {
            if (client.threadChannel !== cid || client.threadTs !== ts || client.connectionId !== conn) return;
            client.threadLoading = false;
            if (status !== 200 || !d || !d.root) {
                client.threadFailed = true;
                return;
            }
            if (d.where) client.threadWhere = d.where;
            client.threadFollowing = d.root.thread ? !!d.root.thread.following : false;
            threadModel.clear();
            var prev = null;
            var all = [d.root].concat(d.messages || []);
            for (var i = 0; i < all.length; i++) {
                if (i > 0 && String(all[i].id) === String(d.root.id)) continue;   // the root again
                var item = client.decorate(U.toItem(all[i]), prev);
                if (i === 0) { item.grouped = false; item.day = ""; }
                if (i === 1) item.grouped = false;
                threadModel.append(item);
                prev = item;
            }
            for (var j = 0; j < S.outbox.length; j++)
                if (S.outbox[j].channel === cid && S.outbox[j].threadTs === ts)
                    client.appendPending(S.outbox[j], S.outbox[j].state || "queued", S.outbox[j].sendNote || "");
            client.threadReloaded();
            client.markThreadRead();
        }, 20000);
        restartPoll();
    }

    function closeThread() {
        threadVisible = false;
        restartPoll();
    }

    function applyThreadEvent(e) {
        // A reply: bump the parent's "N replies" row wherever it shows.
        if (e.message && !e.edit) {
            var m = e.message;
            if (e.channel === currentChannel) {
                var pi = indexOfMid(String(e.ts));
                if (pi >= 0) {
                    var p = messageModel.get(pi);
                    if (indexIn(threadModel, String(m.id)) < 0 || e.channel !== threadChannel) {
                        messageModel.setProperty(pi, "threadReplies", p.threadReplies + 1);
                        messageModel.setProperty(pi, "threadLatest", String(m.ts));
                    }
                }
                if (m.broadcast) appendMessages([m]);
            }
            if (e.channel === threadChannel && String(e.ts) === threadTs) {
                var r = appendTo(threadModel, [m]);
                if (r.added > 0) {
                    // Cap live thread growth; index 0 is the root, keep it.
                    while (threadModel.count > 300 && threadModel.count > 1) threadModel.remove(1);
                    threadAppended(r.added, r.mine);
                    if (threadVisible) markThreadRead();
                }
            }
        } else if (e.message && e.edit) {
            if (e.channel === threadChannel) applyEdit(threadModel, e.message);
        } else if (e.deleted) {
            if (e.channel === threadChannel) removeMessage(threadModel, e.deleted);
        }
    }

    function markThreadRead() {
        if (!threadVisible || threadTs === "" || threadModel.count === 0) return;
        var last = threadModel.get(threadModel.count - 1);
        if (last.sendState !== "") return;
        request("POST", "/threads/read", { channel: threadChannel, thread_ts: threadTs, ts: last.ts }, function () {}, 10000);
        for (var i = 0; i < threadsModel.count; i++)
            if (threadsModel.get(i).ts === threadTs) threadsModel.setProperty(i, "unread", false);
        var pi = indexOfMid(threadTs);
        if (pi >= 0) messageModel.setProperty(pi, "threadUnread", false);
    }

    function followThread(on) {
        var cid = threadChannel, ts = threadTs;
        threadFollowing = on;
        messageAction(on ? "/threads/follow" : "/threads/unfollow", { channel: cid, thread_ts: ts, "on": on }, function (ok, why) {
            if (ok) return;
            if (client.threadTs === ts) client.threadFollowing = !on;
            client.notice("Couldn't change that: " + why + ".");
        });
    }

    // ======================================================================
    // Read markers
    // ======================================================================
    Timer { id: readTimer; interval: 1500; onTriggered: client.markRead() }
    function scheduleRead() {
        if (appActive && chatVisible && viewerAtBottom && currentChannel !== "") readTimer.restart();
    }
    onViewerAtBottomChanged: scheduleRead()
    onAppActiveChanged: {
        if (backend) backend.active = appActive;
        scheduleRead();
    }
    onChatVisibleChanged: scheduleRead()
    function markRead() {
        if (currentChannel === "") return;
        var u = S.unread[currentChannel];
        if (u && !u.has_unread && u.unread === 0) return;
        var last = null;
        for (var i = messageModel.count - 1; i >= 0; i--)
            if (messageModel.get(i).sendState === "") { last = messageModel.get(i); break; }
        var body = { channel: currentChannel };
        if (last) body.ts = last.ts;
        request("POST", "/read", body, function () {}, 10000);
    }
    function markUnreadFrom(ts) {
        var cid = currentChannel;
        messageAction("/unread-from", { channel: cid, ts: ts }, function (ok, why) {
            if (!ok) client.notice("Couldn't mark unread: " + why + ".");
        });
    }
    // ---- long-press on a conversation row (Home and DMs)
    function conversation(cid) { return S.channels[cid] || null; }
    function unreadOf(cid) { return S.unread[cid] || { unread: 0, mentions: 0, has_unread: false }; }
    function conversationLink(cid) { return "https://" + teamDomain + ".slack.com/archives/" + cid; }
    function markConversationRead(cid) {
        request("POST", "/read", { channel: cid }, function (status) {
            if (status !== 200) client.notice("Couldn't mark it as read.");
        }, 10000);
    }
    function markConversationUnread(cid) {
        var c = S.channels[cid];
        var ts = c ? (c.latest || c.previewTs) : "";
        if (!ts) { client.notice("Nothing to mark unread yet."); return; }
        messageAction("/unread-from", { channel: cid, ts: ts }, function (ok, why) {
            if (!ok) client.notice("Couldn't mark unread: " + why + ".");
        });
    }
    // Shown at once; the relay's tree event brings the rest of the sidebar in line.
    function setConversationMuted(cid, on) {
        var c = S.channels[cid];
        if (!c) return;
        var was = c.muted;
        c.muted = on;
        rebuildHomeModel();
        messageAction("/mute", { channel: cid, "on": on }, function (ok, why) {
            if (ok) { client.notice(on ? "Muted. It won't show as unread." : "Unmuted"); return; }
            c.muted = was;
            rebuildHomeModel();
            client.notice("Couldn't change that: " + why + ".");
        });
    }
    function closeConversation(cid) {
        messageAction("/close", { channel: cid }, function (ok, why) {
            client.notice(ok ? "Closed. It comes back with the next message." : "Couldn't close it: " + why + ".");
        });
    }
    function markAllRead() {
        for (var cid in S.unread) {
            var u = S.unread[cid];
            if (u.has_unread || u.unread > 0) request("POST", "/read", { channel: cid }, function () {}, 10000);
        }
    }

    // ======================================================================
    // Sending: optimistic row -> outbox -> POST with nonce (safe to retry)
    // ======================================================================
    function nowTs() {
        var ms = new Date().getTime();
        var frac = String(ms % 1000);
        while (frac.length < 3) frac = "0" + frac;
        return Math.floor(ms / 1000) + "." + frac + "000";
    }

    function appendPending(entry, state, note) {
        var model = entry.threadTs !== "" ? threadModel : messageModel;
        var item = U.toItem({
            id: "local-" + entry.nonce, ts: entry.ts, nonce: entry.nonce,
            author: { id: meId, name: meName || "You", avatar: meAvatar },
            text: entry.content, html: U.escapeHtml(entry.content), mine: true,
            files: entry.photo ? [{ name: "photo.jpg", size: 0, image: true, w: 0, h: 0, thumb: U.fileUrl(entry.photo) }] : []
        });
        item.sendState = state;
        item.sendNote = note;
        model.append(decorate(item, lastOf(model)));
        if (model === threadModel) threadAppended(1, true);
        else appended(1, true);
    }

    function setSendState(nonce, state, note) {
        var models = [messageModel, threadModel];
        for (var k = 0; k < models.length; k++) {
            var i = indexOfNonce(models[k], nonce);
            if (i >= 0) {
                models[k].setProperty(i, "sendState", state);
                models[k].setProperty(i, "sendNote", note);
            }
        }
        for (var j = 0; j < S.outbox.length; j++)
            if (S.outbox[j].nonce === nonce) { S.outbox[j].state = state; S.outbox[j].sendNote = note; }
    }

    function dropFromOutbox(nonce) {
        for (var j = 0; j < S.outbox.length; j++) {
            if (S.outbox[j].nonce === nonce) { S.outbox.splice(j, 1); return; }
        }
    }

    // A reply in a thread that isn't open (Quick reply from the message menu): sent straight
    // away rather than through the outbox, so the sheet can say if it failed and keep the text.
    function quickReply(cid, rootTs, text, cb) {
        text = U.trim(text);
        if (text === "" || cid === "" || rootTs === "") return false;
        if (cid === threadChannel && rootTs === threadTs) {
            var ok = send(text, rootTs);
            if (ok) cb(true, "");
            return ok;
        }
        request("POST", "/messages", { channel: cid, content: text, nonce: U.nonce(), thread_ts: rootTs },
                function (status, d) {
                    if (status === 200 && d && d.message) { cb(true, ""); return; }
                    cb(false, status === 0 ? "No connection" : (d && d.detail ? d.detail : (d && d.error ? d.error : "error " + status)));
                }, 20000);
        return true;
    }

    // threadTs: reply in that thread ("" = the channel). broadcast: also send to the channel.
    // photo: a picture file's path (PhotoPickerPage), sent with `text` as its caption.
    function send(text, threadTs_, photo, broadcast) {
        text = U.trim(text);
        photo = photo || "";
        threadTs_ = threadTs_ || "";
        var cid = threadTs_ !== "" ? threadChannel : currentChannel;
        if ((text === "" && photo === "") || cid === "") return false;
        var entry = { nonce: U.nonce(), channel: cid, content: text, threadTs: threadTs_, broadcast: !!broadcast,
                      photo: photo, state: "sending", ts: nowTs() };
        S.outbox.push(entry);
        appendPending(entry, "sending", "");
        if (connState === "online") deliver(entry);
        else setSendState(entry.nonce, "queued", "Waiting for connection");
        return true;
    }

    function deliver(entry) {
        var gen = outboxGen;
        setSendState(entry.nonce, "sending", "");
        var body = { channel: entry.channel, content: entry.content, nonce: entry.nonce };
        if (entry.threadTs) body.thread_ts = entry.threadTs;
        if (entry.broadcast) body.broadcast = true;
        var answer = function (status, d) {
            if (gen !== client.outboxGen) return;    // the relay changed: this send is gone
            if (entry.photo) client.uploadPct = -1;
            if (d && d.error === "bad_photo") {
                client.setSendState(entry.nonce, "failed", "Not sent: " + (d.detail || "can't send that picture") + ".");
                return;
            }
            if (status === 200 && d && d.message) {
                if (entry.threadTs !== "") {
                    if (entry.channel === client.threadChannel && entry.threadTs === client.threadTs) {
                        var r = client.appendTo(threadModel, [d.message]);
                        if (r.added) client.threadAppended(r.added, true);
                    }
                    if (entry.broadcast && entry.channel === client.currentChannel) client.appendMessages([d.message]);
                } else if (entry.channel === client.currentChannel) {
                    client.appendMessages([d.message]);
                }
                if (client.isDm(entry.channel)) client.touchDm(entry.channel, d.message.text || entry.content, String(d.message.ts));
                client.dropFromOutbox(entry.nonce);
                client.rateNote = "";
            } else if (status === 429) {
                var wait = d && d.retry_after ? d.retry_after : 2;
                client.rateNote = "Slow down: sending again in " + Math.ceil(wait) + " s";
                client.setSendState(entry.nonce, "waiting", "Slow down, retrying…");
                client.later(Math.ceil(wait * 1000) + 100, function () {
                    if (gen !== client.outboxGen) return;
                    client.rateNote = "";
                    client.deliver(entry);
                });
            } else if (status === 0) {
                // Unknown fate. Retrying with the same nonce is safe: the relay de-duplicates.
                client.setSendState(entry.nonce, "queued", "Waiting for connection");
            } else {
                var why = d && d.detail ? d.detail : (d && d.error ? d.error : "error " + status);
                client.setSendState(entry.nonce, "failed", "Not sent: " + why + ". Tap to retry.");
            }
        };
        if (!entry.photo) request("POST", "/messages", body, answer, 20000);
        else relayUpload(body, entry.photo, answer);
    }

    // ---- photos: native multipart POST to the relay's /upload (XHR can't send binary).
    property int uploadPct: -1           // the photo being sent, -1 = none
    function relayUpload(fields, path, cb) {
        var f = {};
        for (var k in fields) if (fields.hasOwnProperty(k)) f[k] = String(fields[k]);
        var id = nativeApi.uploadPhoto(relayUrl + "/upload", { "X-Relay-Key": relayKey }, f, "file", path);
        if (!id) {
            later(0, function () { cb(0, { error: "bad_photo", detail: "sending photos needs the relay's https address" }); });
            return;
        }
        var entry = { cb: cb };
        entry.guard = later(130000, function () {
            if (Pending.uploads[id] !== entry) return;
            delete Pending.uploads[id];
            nativeApi.httpAbort(id);
            cb(0, null);
        });
        Pending.uploads[id] = entry;
    }

    Connections {
        target: nativeApi
        onHttpDone: {
            var entry = Pending.uploads[id];
            if (!entry) return;
            delete Pending.uploads[id];
            entry.guard.stop();
            entry.guard.destroy();
            var data = null;
            try { data = JSON.parse(body); } catch (e) { data = null; }
            entry.cb(status, data);
        }
        onUploadProgress: if (total > 0) client.uploadPct = Math.floor(sent * 100 / total)
        onGalleryReady: {
            client.galleryScanning = false;
            galleryModel.clear();
            for (var i = 0; i < paths.length; i++) galleryModel.append({ path: String(paths[i]) });
        }
    }

    // ---- your own messages and reactions. done(ok, why) runs only if nothing changed
    // connection meanwhile; Slack's echo (an edit/del event) updates every view.
    function messageAction(path, body, done) {
        var conn = connectionId;
        request("POST", path, body, function (status, d) {
            if (conn !== client.connectionId) return;
            if (status === 200) return done(true, d);
            var why = status === 0 ? "Can't reach the relay"
                    : status === 429 ? "Too fast: wait a moment"
                    : d && d.detail ? d.detail : (d && d.error ? d.error : "error " + status);
            done(false, why);
        }, 20000);
    }

    // Toggle a reaction at once (Slack feels instant); put it back if Slack says no.
    function react(cid, mid, key, on) {
        var models = [messageModel, threadModel];
        for (var k = 0; k < models.length; k++) {
            var i = indexIn(models[k], mid);
            if (i >= 0) models[k].setProperty(i, "reactions", toggledReactions(models[k].get(i).reactions, key, on));
        }
        bumpEmoji(key);
        messageAction("/react", { channel: cid, message: mid, emoji: key, "on": on }, function (ok, why) {
            if (ok) return;
            for (var k2 = 0; k2 < models.length; k2++) {
                var j = client.indexIn(models[k2], mid);
                if (j >= 0) models[k2].setProperty(j, "reactions", client.toggledReactions(models[k2].get(j).reactions, key, !on));
            }
            client.notice("Couldn't react: " + why + ".");
        });
    }
    function toggledReactions(json, key, on) {
        var rs = U.parseReactions(json), found = false;
        for (var i = 0; i < rs.length; i++) {
            if (rs[i].key !== key) continue;
            found = true;
            if (on && !rs[i].me) { rs[i].n++; rs[i].me = true; }
            else if (!on && rs[i].me) { rs[i].n--; rs[i].me = false; }
            if (rs[i].n <= 0) { rs.splice(i, 1); }
            break;
        }
        if (!found && on) rs.push({ key: key, label: ":" + key + ":", n: 1, me: true, img: "/emoji?name=" + encodeURIComponent(key) + "&s=16" });
        return rs.length ? JSON.stringify(rs) : "";
    }
    // "Most used" in the reaction picker: Slack's top list, then what you use here.
    function bumpEmoji(key) {
        var t = topEmoji.slice(0), i = t.indexOf(key);
        if (i === 0) return;
        if (i > 0) t.splice(i, 1);
        t.unshift(key);
        topEmoji = t.slice(0, 16);
    }

    function editMessage(cid, mid, text, done) {
        messageAction("/edit", { channel: cid, message: mid, content: text }, function (ok, d) {
            if (ok && d && d.message) {
                client.updateCached(cid, d.message);
                client.applyEdit(messageModel, d.message);
                client.applyEdit(threadModel, d.message);
            } else if (!ok) client.notice("Not edited: " + d + ".");
            if (done) done(ok);
        });
    }

    function deleteMessage(cid, mid) {
        messageAction("/delete", { channel: cid, message: mid }, function (ok, why) {
            if (!ok) return client.notice("Not deleted: " + why + ".");
            client.removeCached(cid, mid);
            if (cid === client.currentChannel) client.removeMessage(messageModel, mid);
            if (cid === client.threadChannel) client.removeMessage(threadModel, mid);
        });
    }

    // ---- presence, Do Not Disturb ----------------------------------------------------
    function setPresence(p) {
        if (p === presence) return;
        var old = presence;
        presence = p;                         // at once; put back if Slack says no
        messageAction("/status", { status: p }, function (ok, why) {
            if (ok) return;
            if (client.presence === p) client.presence = old;
            client.notice("Status not changed: " + why + ".");
        });
    }
    // minutes > 0 snoozes notifications; 0 ends the snooze.
    function setDnd(minutes) {
        messageAction("/dnd", { minutes: minutes > 0 ? minutes : 0 }, function (ok, d) {
            if (ok) client.applyDnd(d);
            else client.notice("Do Not Disturb not changed: " + d + ".");
        });
    }

    // ---- Activity -----------------------------------------------------------------------
    // Rows: key, type, kind (mention|thread|reaction|dm|other), title, where, text, ts,
    // unread, avatar, reaction (emoji name), cid, messageTs, threadTs, day
    function loadActivity(more, view) {
        if (view !== undefined && view !== activityView) { activityView = view; more = false; }
        if (more && (activityLoading || !activityMore)) return;
        var gen = ++activityGen, conn = connectionId;
        activityLoading = true;
        activityFailed = false;
        var q = "/activity?view=" + encodeURIComponent(activityView) + (more ? "&cursor=" + encodeURIComponent(activityNext) : "");
        request("GET", q, null, function (status, d) {
            if (gen !== client.activityGen || conn !== client.connectionId) return;
            client.activityLoading = false;
            if (status !== 200 || !d || !d.items) {
                client.activityFailed = true;
                return;
            }
            if (!more) activityModel.clear();
            var lastDay = activityModel.count ? activityModel.get(activityModel.count - 1).dayLabel : "";
            for (var i = 0; i < d.items.length; i++) {
                var it = d.items[i];
                var day = U.dayLabel(it.feed_ts);
                activityModel.append({
                    key: String(it.key || it.id), type: String(it.type || ""), kind: String(it.kind || "other"),
                    title: String(it.title || ""), where: String(it.where || ""), text: String(it.text || ""),
                    ts: String(it.feed_ts || ""), unread: !!it.unread, count: it.count | 0,
                    avatar: it.author ? String(it.author.avatar || "") : "",
                    reaction: String(it.reaction || ""), cid: String(it.channel || ""),
                    messageTs: String(it.message_ts || ""), threadTs: String(it.thread_ts || ""),
                    dayLabel: day, day: day !== lastDay ? day : ""
                });
                lastDay = day;
            }
            client.activityNext = d.next ? String(d.next) : "";
            // Cap the feed: paging "load more" must not grow memory without bound.
            while (activityModel.count > 200) activityModel.remove(0);
            if (activityModel.count > 0)
                activityModel.setProperty(0, "day", activityModel.get(0).dayLabel);
            client.activityMore = !!d.more && client.activityNext !== "";
            client.activityLoaded = true;
            client.countActivity();
        }, 20000);
    }
    function countActivity() {
        var n = 0;
        for (var i = 0; i < activityModel.count; i++) if (activityModel.get(i).unread) n++;
        activityUnread = n;
    }
    function markActivity(i, read) {
        var it = activityModel.get(i);
        activityModel.setProperty(i, "unread", !read);
        countActivity();
        request("POST", read ? "/activity/read" : "/activity/unread",
                { entries: [{ key: it.key, ts: it.ts }] }, function () {}, 10000);
    }

    // ---- Threads inbox -------------------------------------------------------------------
    function loadThreads() {
        var gen = ++threadsGen, conn = connectionId;
        threadsLoading = true;
        threadsFailed = false;
        request("GET", "/threads", null, function (status, d) {
            if (gen !== client.threadsGen || conn !== client.connectionId) return;
            client.threadsLoading = false;
            if (status !== 200 || !d || !d.items) {
                client.threadsFailed = true;
                return;
            }
            threadsModel.clear();
            for (var i = 0; i < d.items.length; i++) {
                var it = d.items[i];
                var root = U.toItem(it.root);
                var reps = it.replies || [];
                var last = reps.length ? U.toItem(reps[reps.length - 1]) : null;
                threadsModel.append({
                    cid: String(it.channel), ts: String(it.ts), where: client.where(String(it.channel)),
                    rootAuthor: root.author, rootAvatar: root.avatar, rootHtml: root.bodyHtml,
                    replies: root.threadReplies, unread: !!it.unread,
                    lastAuthor: last ? last.author : "", lastAvatar: last ? last.avatar : "",
                    lastHtml: last ? last.bodyHtml : "", lastTs: last ? last.ts : root.ts
                });
            }
            client.threadsLoaded = true;
        }, 20000);
    }

    // "Jump to": conversations whose name matches, best first (no network).
    function jumpList(q, max) {
        var items = [];
        for (var cid in S.channels) {
            var c = S.channels[cid];
            items.push({ id: cid, name: c.name, kind: c.kind, icon: c.icon || "", presence: c.presence || "",
                         unread: S.unread[cid] ? !!S.unread[cid].has_unread : false });
        }
        // Ties go to conversations with something unread, then DMs by recency.
        var first = [];
        for (var i = 0; i < items.length; i++) if (items[i].unread) first.push(items[i].id);
        first = first.concat(S.order[dmGuild] || []);     // dmModel's order, without reading rows back
        var ranked = U.rank(items, q, first);
        return ranked.slice(0, max || 8);
    }

    // ---- Search -------------------------------------------------------------------------
    function search(q, module) {
        q = U.trim(q);
        searchQuery = q;
        var gen = ++searchGen, conn = connectionId;
        searchModel.clear();
        if (q === "") { searchLoading = false; return; }
        searchLoading = true;
        searchFailed = false;
        request("GET", "/search?q=" + encodeURIComponent(q) + "&module=" + (module || "messages"), null, function (status, d) {
            if (gen !== client.searchGen || conn !== client.connectionId) return;
            client.searchLoading = false;
            if (status !== 200 || !d || !d.items) {
                client.searchFailed = true;
                return;
            }
            for (var i = 0; i < d.items.length; i++) {
                var it = d.items[i];
                // People open their DM; files have nowhere to go yet (cid "").
                searchModel.append({ kind: String(it.kind || "message"),
                                     cid: String(it.channel || it.dm || ""),
                                     ts: String(it.ts || ""), threadTs: String(it.thread_ts || ""),
                                     where: String(it.where || ""), name: String(it.name || ""),
                                     author: String(it.author || ""), avatar: String(it.avatar || ""),
                                     user: String(it.user || ""), size: it.size ? U.humanSize(it.size) : "",
                                     text: String(it.text || it.title || "") });
            }
        }, 20000);
    }

    // ---- Pins ---------------------------------------------------------------------------
    function loadPins(cid) {
        var gen = ++pinsGen, conn = connectionId;
        if (cid !== pinsChannel) pinModel.clear();
        pinsChannel = cid;
        pinsLoading = true;
        pinsFailed = false;
        request("GET", "/pins?channel=" + cid, null, function (status, d) {
            if (gen !== client.pinsGen || conn !== client.connectionId) return;
            client.pinsLoading = false;
            if (status !== 200 || !d || !d.messages) {
                client.pinsFailed = true;
                return;
            }
            pinModel.clear();
            var lastDay = "";
            for (var i = 0; i < d.messages.length; i++) {
                var it = U.toItem(d.messages[i]);
                var day = U.dayLabel(it.ts);
                it.day = day !== lastDay ? day : "";
                lastDay = day;
                pinModel.append(it);
            }
        }, 20000);
    }

    function retry(nonce) {
        for (var j = 0; j < S.outbox.length; j++)
            if (S.outbox[j].nonce === nonce) { deliver(S.outbox[j]); return; }
    }

    function discard(nonce) {
        dropFromOutbox(nonce);
        var models = [messageModel, threadModel];
        for (var k = 0; k < models.length; k++) {
            var i = indexOfNonce(models[k], nonce);
            if (i >= 0) models[k].remove(i);
        }
    }

    function flushOutbox() {
        for (var j = 0; j < S.outbox.length; j++)
            if (S.outbox[j].state === "queued") deliver(S.outbox[j]);
    }

    // Typing indicator for others: at most one POST per 8 s while composing.
    // (Timestamps stay in JS: qreal is a 32-bit float on Symbian/ARM and would mangle ms values.)
    function composing() {
        var now = new Date().getTime();
        if (now - S.lastTypingSent < 8000 || currentChannel === "" || connState !== "online") return;
        S.lastTypingSent = now;
        request("POST", "/typing", { channel: currentChannel }, function () {}, 10000);
    }

    // People and channels for the composer's @ and # suggestions.
    function people() {
        var out = [], seen = {};
        for (var uid in S.userNames) {
            if (uid === meId || seen[uid]) continue;
            seen[uid] = true;
            out.push({ id: uid, name: S.userNames[uid] });
        }
        // Recent speakers in the open channel know names the DM list doesn't.
        for (var i = messageModel.count - 1; i >= 0 && i > messageModel.count - 60; i--) {
            var m = messageModel.get(i);
            if (m.mine || m.app || seen[m.authorId]) continue;
            seen[m.authorId] = true;
            out.push({ id: m.authorId, name: m.author });
        }
        return out;
    }
    function channelsForMention() {
        var out = [];
        for (var cid in S.channels) {
            var c = S.channels[cid];
            if (c.kind === "text" || c.kind === "private") out.push({ id: cid, name: c.name });
        }
        return out;
    }

    function draft(cid) { return S.drafts[cid] || ""; }
    function setDraft(cid, text) {
        if (cid === "") return;
        text = String(text);
        if (text.length > 4000) text = text.substring(0, 4000);
        delete S.drafts[cid];
        S.drafts[cid] = text;
        saveDrafts();
    }
    // Keep the most recent 30 non-empty drafts; the settings DB is small and shared.
    function saveDrafts() {
        var out = {}, keys = [];
        for (var k in S.drafts) {
            if (S.drafts[k]) keys.push(k);
        }
        for (var i = Math.max(0, keys.length - 30); i < keys.length; i++)
            out[keys[i]] = S.drafts[keys[i]];
        setSetting("drafts", JSON.stringify(out));
    }
}
