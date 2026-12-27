// All of the app's data and everything it says to the relay. The pages only show what is here.
import QtQuick 1.1
import "../js/api.js" as Api
import "../js/cache.js" as Cache
import "../js/config.js" as Config
import "../js/format.js" as F
import "../js/state.js" as State
import "../js/strings.js" as S
import "../js/util.js" as U

Item {
    id: client

    // ---- connection
    property string base: ""
    property string token: ""
    property string relayName: ""
    property string deviceName: ""
    property bool demo: false
    property bool open: false            // the public relay: no codes, our data is ours alone
    property bool configured: token !== ""
    property bool offline: false
    property bool active: Qt.application.active
    property bool started: false

    // ---- numbers
    property int unread: 0
    property int starred: 0
    property int feedCount: 0
    property int newCount: 0            // articles behind the "N nieuwe artikelen" banner
    property variant updatedAt: 0       // milliseconds; a real would be a 32-bit float on the phone

    // ---- lists
    property string view: "unread"      // the Vandaag tab: "unread" or "today"
    property bool listAtTop: true       // set by that tab
    property bool loading: false
    property bool refreshing: false
    property bool feedLoading: false
    property bool searching: false
    property bool starredLoaded: false
    property bool feedsLoaded: false
    property bool fetching: false       // feeds are there, their first articles are not yet
    property int feedId: 0
    property variant presets: []
    property int presetDone: 0
    property int presetAll: 0

    // ---- settings
    property bool showPictures: true
    property bool refreshOnOpen: true
    property bool prefetchOn: true
    property bool liteMode: true
    property bool showMeter: false
    property int textStep: 2

    property alias viewModel: viewModel
    property alias starredModel: starredModel
    property alias feedModel: feedModel
    property alias entriesModel: entriesModel
    property alias searchModel: searchModel

    signal notice(string text)
    signal unpaired(string text, bool standard)    // standard: it was the built-in relay
    signal wipeFailed(string account)             // the relay didn't hear "erase my data" for this token
    signal entryChanged(int entryId, bool isUnread, bool isStarred)

    ListModel { id: viewModel }
    ListModel { id: starredModel }
    ListModel { id: feedModel }
    ListModel { id: entriesModel }
    ListModel { id: searchModel }
    Component { id: timerComponent; Timer { repeat: false } }
    Timer { id: newsTimer; interval: 1500; onTriggered: client.takeNews() }
    Timer { id: flushTimer; interval: 300; onTriggered: client.flushQueue() }
    Timer { id: refreshGuard; interval: 20000; onTriggered: client.refreshing = false }
    // A feed that answers with nothing new sends no event: ask while we wait for the first articles.
    Timer { interval: 3000; repeat: true; running: client.fetching && client.active && !client.offline; onTriggered: client.loadFeeds() }

    function now() { return new Date().getTime(); }

    function later(ms, fn) {
        var t = timerComponent.createObject(client, { interval: ms });
        t.triggered.connect(function () { t.destroy(); fn(); });
        t.start();
        return { cancel: function () {
            if (t && typeof t.stop === "function") {    // gone when the app is closing
                t.stop();
                t.destroy();
            }
        } };
    }

    function send(method, path, body, cb, timeout) {
        var used = token;
        return Api.send({ base: base, token: token, method: method, path: path, body: body, timeout: timeout,
                          later: later, texts: S }, function (r) {
            if (!client)
                return;                 // the app is closing
            if (r.status === 401 && used !== "" && used === client.token) {
                // The built-in relay dropped an idle account: sign up again by itself. But not over and over,
                // when something between us and the relay refuses every token.
                var standard = client.base === Config.relay && client.now() - State.rejoinedAt > 60000;
                if (standard)
                    State.rejoinedAt = client.now();
                client.forget();
                client.unpaired(S.unpairedByRelay, standard);
                return;
            }
            if (cb && used === client.token)    // else the phone was disconnected meanwhile
                cb(r);
        });
    }

    // ======================================================================
    // Start, pairing, stop
    // ======================================================================
    function load() {
        base = Cache.get("base", "");
        token = Cache.get("token", "");
        relayName = Cache.get("relayName", "");
        deviceName = Cache.get("device", S.deviceDefault);
        demo = Cache.get("demo", "") === "1";
        open = Cache.get("open", "") === "1";
        showPictures = Cache.flag("pictures", true);
        refreshOnOpen = Cache.flag("onOpen", true);
        prefetchOn = Cache.flag("prefetch", true);
        liteMode = Cache.flag("lite", true);
        showMeter = Cache.flag("meter", false);
        textStep = Cache.number("textStep", 2);
        State.queue = Cache.getJson("queue", []);
        State.lastEvent = 0;
        showSaved();
    }

    // The lists as they were last time, before anything is asked of the relay.
    function showSaved() {
        var names = ["unread", "today", "starred"];
        for (var i = 0; i < names.length; i++) {
            var saved = Cache.list(names[i]);
            if (saved)
                fill(names[i], saved.entries);
        }
        var feeds = Cache.list("feeds");
        if (feeds)
            fillFeeds(feeds.feeds);
        var counts = Cache.getJson("counts", null);
        if (counts)
            setCounts(counts);
        updatedAt = (Cache.list(view) || { at: 0 }).at;
    }

    function start() {
        if (!configured)
            return;
        started = true;
        sync(refreshOnOpen);
    }

    function pair(typed, code, name, cb) { connectTo(U.relayUrl(typed), code, name, cb); }

    // The built-in relay: nothing to type.
    function join(cb) { connectTo(Config.relay, "", deviceName || S.deviceDefault, cb); }

    function connectTo(url, code, name, cb) {
        var device = String(name).replace(/^\s+|\s+$/g, "") || S.deviceDefault;
        Api.send({ base: url, method: "GET", path: "/health", later: later, texts: S }, function (r) {
            if (!r.ok || !r.data || r.data.demo === undefined) {
                cb(false, r.status ? S.notSympress : r.message);
                return;
            }
            var isDemo = r.data.demo, isOpen = !!r.data.open;
            Api.send({ base: url, method: "POST", path: isOpen ? "/register" : "/pair",
                       body: isOpen ? { name: device } : { code: U.cleanCode(code), name: device },
                       later: later, texts: S }, function (p) {
                if (!p.ok) {
                    cb(false, p.message);
                    return;
                }
                forget();
                Cache.set("base", url);
                Cache.set("token", p.data.device_token);
                Cache.set("relayName", p.data.relay_name);
                Cache.set("device", device);
                Cache.set("demo", isDemo ? "1" : "0");
                Cache.set("open", isOpen ? "1" : "0");
                load();
                // A full or broken storage keeps nothing: the account then lasts as long as the app runs.
                base = url;
                token = p.data.device_token;
                relayName = p.data.relay_name;
                deviceName = device;
                demo = isDemo;
                open = isOpen;
                start();
                cb(true, isOpen ? "" : S.paired + p.data.relay_name + ".");
            });
        });
    }

    // A podcast's address, for the media player.
    function mediaUrl(path) { return (base === Config.relay && Config.audio !== "" ? Config.audio : base) + path; }

    // On the public relay this erases the account there: the phone lets go of it only once that happened.
    function unpair() {
        if (!open) {
            send("POST", "/unpair", {}, null);
            forget();
            unpaired("", false);
            return;
        }
        var account = token;
        send("POST", "/unpair", {}, function (r) {
            if (!r.ok) {
                wipeFailed(account);
                return;
            }
            forgetHere(account);
        });
    }

    // Also the way out when the relay can't be reached any more: asked for after wipeFailed.
    // Only the account that was meant: by the time of the "yes" the phone may have a new one.
    function forgetHere(account) {
        if (account !== token)
            return;
        if (!forget())
            notice(S.eraseFailed);
        unpaired("", false);
    }

    // Everything of this relay goes; how the app looks stays.
    function forget() {
        stopPoll();
        var erased = Cache.forget();
        token = "";
        relayName = deviceName = "";
        open = false;
        started = offline = loading = refreshing = false;
        starredLoaded = feedsLoaded = false;
        State.queue = [];
        State.prefetch = [];
        State.failures = 0;
        // Answers of requests still under way are dropped, so nothing else would clear these.
        State.flushing = State.prefetching = feedLoading = searching = false;
        for (var name in State.lists) {
            State.loads[name]++;
            fill(name, []);
        }
        feedModel.clear();
        fetching = false;
        presets = [];
        presetAll = newCount = 0;
        updatedAt = 0;
        setCounts({ unread: 0, starred: 0, feeds: 0 });
        return erased;
    }

    function setSetting(name, on) {
        Cache.setFlag(name, on);
        if (name === "pictures") showPictures = on;
        else if (name === "onOpen") refreshOnOpen = on;
        else if (name === "lite") liteMode = on;
        else if (name === "meter") showMeter = on;
        else if (name === "prefetch") {
            prefetchOn = on;
            if (on) prefetchArticles();
        }
    }
    function setTextStep(step) {
        textStep = Math.max(0, Math.min(U.TEXT_SIZES.length - 1, step));
        Cache.set("set:textStep", textStep);
    }

    // ======================================================================
    // Lists
    // ======================================================================
    function modelOf(name) {
        return { starred: starredModel, feed: entriesModel, search: searchModel }[name] || (name === view ? viewModel : null);
    }

    function fill(name, entries) {
        State.lists[name] = U.withQueue(entries, State.queue);
        var model = modelOf(name), t = now();
        if (!model)
            return;
        model.clear();
        for (var i = 0; i < entries.length; i++) {
            var ms = F.parseIso(entries[i].published_at);
            model.append(U.row(entries[i], ms, F.dayLabel(ms, t, S.today, S.yesterday), F.clock(ms)));
        }
    }

    function setCounts(c) {
        unread = c.unread;
        starred = c.starred;
        feedCount = c.feeds;
    }
    function keepCounts(c) {
        setCounts(c);
        Cache.setJson("counts", c);
    }

    function setView(name) {
        if (view === name)
            return;
        view = name;
        fill(name, State.lists[name]);
        updatedAt = (Cache.list(name) || { at: 0 }).at;
        loadView();
    }

    // One list from the relay. An answer that a newer request has overtaken is dropped.
    function loadList(name, params, cb) {
        var turn = ++State.loads[name];
        params.limit = U.LIST_LIMIT;
        send("GET", "/entries" + Api.query(params), null, function (r) {
            if (turn !== State.loads[name])
                return;
            if (r.ok) {
                fill(name, r.data.entries);
                keepCounts(r.data.counts);
                if (name !== "feed")
                    Cache.setList(name, { at: now(), entries: r.data.entries });
            }
            if (cb)
                cb(r);
        });
    }

    function loadView(cb) {
        var name = view;
        loading = true;
        newCount = 0;
        loadList(name, { view: name }, function (r) {
            loading = false;
            offline = !r.ok && r.status === 0;
            if (r.ok && name === view)
                updatedAt = now();
            if (r.ok && name === "unread")
                prefetchArticles();
            if (cb)
                cb(r);
        });
    }

    function loadStarred() {
        loadList("starred", { view: "starred" }, function (r) {
            starredLoaded = true;
            if (r.ok)
                prefetchArticles();
        });
    }

    // One feed. Offline it shows that feed's part of the lists on the phone.
    function openFeed(id) {
        if (feedId !== id) {
            var known = [], from = State.lists.unread.concat(State.lists.today, State.lists.starred);
            for (var i = 0; i < from.length; i++)
                if (from[i].feed_id === id && U.indexOfEntry(known, from[i].id) < 0)
                    known.push(from[i]);
            known.sort(function (a, b) { return a.published_at < b.published_at ? 1 : -1; });
            fill("feed", known);
        }
        feedId = id;
        feedLoading = true;
        loadList("feed", { view: "feed", feed: id }, function () { feedLoading = false; });
    }

    function search(words) {
        var turn = ++State.loads.search;
        searching = true;
        send("GET", "/search" + Api.query({ q: words }), null, function (r) {
            if (turn !== State.loads.search)
                return;
            searching = false;
            fill("search", r.ok ? r.data.entries : []);
            if (!r.ok)
                notice(r.status ? r.message : S.searchOffline);
        });
    }
    function clearSearch() {
        State.loads.search++;
        searching = false;
        fill("search", []);
    }

    // ======================================================================
    // Refreshing and events
    // ======================================================================
    // Read marks go out first, so the lists that come back already know them.
    function sync(fetchFeeds) {
        if (!configured)
            return;
        loading = true;
        if (fetchFeeds) {
            refreshing = true;
            refreshGuard.restart();
            State.autoUntil = now() + 60000;
        }
        flushQueue(function () {
            send("GET", "/session", null, function (r) {
                if (!r.ok) {
                    loading = refreshing = false;
                    offline = r.status === 0;
                    pollAgain();
                    return;
                }
                offline = false;
                State.failures = 0;
                relayName = r.data.relay_name;
                demo = r.data.demo;
                presets = r.data.presets;
                keepCounts(r.data.counts);
                State.lastEvent = r.data.last_event_id;
                loadView();
                loadFeeds();
                loadStarred();
                poll();
                if (fetchFeeds)
                    send("POST", "/feeds/refresh", {}, function (f) {
                        if (!f.ok || f.data.started === 0)
                            refreshing = false;
                    });
            });
        });
    }

    function stopPoll() {
        if (State.poll)
            State.poll.abort();
        if (State.pollWait)
            State.pollWait.cancel();
        State.poll = State.pollWait = null;
    }

    // The long-poll only runs while the app is in front: behind other apps it would only cost battery.
    onActiveChanged: {
        if (!started)
            return;
        if (active)
            sync(false);
        else
            stopPoll();
    }

    function poll() {
        if (State.poll || !configured || !active)
            return;
        if (State.pollWait) {
            State.pollWait.cancel();
            State.pollWait = null;
        }
        State.poll = send("GET", "/events" + Api.query({ since: State.lastEvent, timeout: 25 }), null, function (r) {
            State.poll = null;
            if (r.status === 204 || r.ok) {
                var wasOffline = client.offline;
                State.failures = 0;
                client.offline = false;
                if (r.data && r.data.reset) {
                    client.sync(false);
                    return;
                }
                if (r.data)
                    client.takeEvents(r.data);
                if (wasOffline)
                    client.sync(false);
                else
                    client.poll();
                return;
            }
            State.failures++;
            if (State.failures >= 3)
                client.offline = true;
            client.pollAgain();
        }, Api.TIMEOUT_POLL);
    }

    function pollAgain() {
        if (State.pollWait || State.poll || !configured || !active)
            return;
        State.failures = Math.max(1, State.failures);
        State.pollWait = later(U.backoff(State.failures), function () {
            State.pollWait = null;
            client.poll();
        });
    }

    function takeEvents(data) {
        State.lastEvent = data.last_id;
        for (var i = 0; i < data.events.length; i++) {
            var e = data.events[i];
            if (e.type === "entries.new")
                newCount += e.count;
            else if (e.type === "counts.changed")
                keepCounts(e.counts);
        }
        newsTimer.restart();
    }

    // A moment after the last event: eleven feeds that come in together give one reload.
    function takeNews() {
        refreshing = false;
        loadFeeds();
        if (newCount > 0 && listAtTop && (State.autoUntil > now() || viewModel.count === 0))
            loadView();
    }

    // ======================================================================
    // Read and starred
    // ======================================================================
    function find(id) {
        for (var name in State.lists) {
            var i = U.indexOfEntry(State.lists[name], id);
            if (i >= 0)
                return State.lists[name][i];
        }
        return null;
    }

    function change(id, kind, on) {
        var changed = false, seen = null;
        for (var name in State.lists) {
            var i = U.indexOfEntry(State.lists[name], id), model = modelOf(name);
            if (i < 0)
                continue;
            seen = State.lists[name][i];
            var value = kind === "read" ? !on : on, key = kind === "read" ? "unread" : "starred";
            if (seen[key] !== value) {
                seen[key] = value;
                changed = true;
            }
            if (model && i < model.count)
                model.setProperty(i, key, value);
        }
        State.queue = U.queueAdd(State.queue, id, kind, on);
        Cache.setJson("queue", State.queue);
        flushTimer.restart();
        if (changed && kind === "read")
            unread = Math.max(0, unread + (on ? -1 : 1));
        else if (changed)
            starred = Math.max(0, starred + (on ? 1 : -1));
        entryChanged(id, seen ? seen.unread : !on, seen ? seen.starred : on);
        return seen;
    }

    function setRead(id, on) { change(id, "read", on); }

    function setStarred(id, on) {
        var entry = change(id, "star", on);
        Cache.starArticle(id, on);
        if (!on)
            return;             // the row stays in Sterren until the next visit, so a slip can be undone
        if (entry && U.indexOfEntry(State.lists.starred, id) < 0) {
            var all = State.lists.starred.concat([entry]);
            all.sort(function (a, b) { return a.published_at < b.published_at ? 1 : -1; });
            fill("starred", all);
            Cache.setList("starred", { at: now(), entries: all });
        }
        if (!Cache.hasArticle(id))
            prefetchArticles([id]);
    }

    // Send what the relay hasn't heard yet. What can't be sent waits on the phone.
    function flushQueue(cb) {
        if (State.flushing) {
            if (cb)
                later(500, cb);
            return;
        }
        var next = configured ? U.queueNext(State.queue) : null;
        if (!next) {
            if (cb)
                cb();
            return;
        }
        State.flushing = true;
        send("POST", next.path, next.body, function (r) {
            State.flushing = false;
            if (r.ok || (r.status >= 400 && r.status < 500)) {      // a refusal won't get better by trying again
                State.queue = U.queueDone(State.queue, next.items);
                Cache.setJson("queue", State.queue);
                if (r.ok && !State.queue.length)
                    keepCounts(r.data.counts);
                flushQueue(cb);
                return;
            }
            if (cb)
                cb();
        });
    }

    function markAll(name) {
        var entries = State.lists[name], ids = [], i;
        var body = { view: name === "feed" ? "feed" : name, before: U.newest(entries), read: true };
        if (name === "feed")
            body.feed = feedId;
        for (i = 0; i < entries.length; i++)
            if (entries[i].unread)
                ids.push(entries[i].id);
        send("POST", "/entries/read", body, function (r) {
            if (r.ok) {
                keepCounts(r.data.counts);
                for (i = 0; i < ids.length; i++)
                    showRead(ids[i]);
                notice(S.allReadDone);
                loadView();
                loadFeeds();
            } else if (r.status === 0) {
                for (i = 0; i < ids.length; i++)
                    change(ids[i], "read", true);
                notice(S.savedForLater);
            } else {
                notice(r.message);
            }
        });
    }

    function showRead(id) {
        for (var name in State.lists) {
            var i = U.indexOfEntry(State.lists[name], id), model = modelOf(name);
            if (i >= 0) {
                State.lists[name][i].unread = false;
                if (model && i < model.count)
                    model.setProperty(i, "unread", false);
            }
        }
    }

    function nextUnread(id, name) {
        return U.nextUnread(State.lists[name] || State.lists.unread, id) || U.nextUnread(State.lists.unread, id);
    }

    // ======================================================================
    // Articles
    // ======================================================================
    // cb(detail, message): from the phone when it has the text, else from the relay.
    function article(id, cb) {
        var saved = Cache.article(id, now());
        if (U.articleIsFinal(saved)) {
            cb(saved, "");
            return;
        }
        send("GET", "/entries/" + id, null, function (r) {
            if (r.ok) {
                if (!r.data.pending)
                    Cache.setArticle(id, r.data, now());
                cb(r.data, "");
            } else {
                cb(saved, r.message);
            }
        });
    }

    // Put the newest unread and all starred articles on the phone, one at a time.
    function prefetchArticles(ids) {
        if (!ids) {
            if (!prefetchOn)
                return;
            ids = [];
            var i, unreadOnes = State.lists.unread, starredOnes = State.lists.starred;
            for (i = 0; i < starredOnes.length && i < 25; i++)
                ids.push(starredOnes[i].id);
            for (i = 0; i < unreadOnes.length && i < 20; i++)
                ids.push(unreadOnes[i].id);
        }
        State.prefetch = ids;
        if (!State.prefetching)
            prefetchNext();
    }

    function prefetchNext() {
        while (State.prefetch.length && Cache.hasArticle(State.prefetch[0]))
            State.prefetch.shift();
        State.prefetching = State.prefetch.length > 0 && configured && active && !offline;
        if (!State.prefetching)
            return;
        var id = State.prefetch.shift();
        send("GET", "/entries/" + id, null, function (r) {
            if (r.ok && !r.data.pending)
                Cache.setArticle(id, r.data, now());
            if (r.status === 0)
                State.prefetch = [];
            later(400, client.prefetchNext);    // leave the phone room to scroll
        });
    }

    function clearArticles() {
        Cache.clearArticles();
        notice(S.cacheCleared);
    }

    // ======================================================================
    // Feeds
    // ======================================================================
    function fillFeeds(feeds) {
        fetching = U.stillFetching(feeds);
        feedModel.clear();
        for (var i = 0; i < feeds.length; i++) {
            var f = feeds[i];
            feedModel.append({ fid: f.id, title: f.title || "", unread: f.unread, icon: f.icon_url || "",
                               problem: f.last_error || "", letter: U.letter(f.title) });
        }
    }

    function loadFeeds() {
        send("GET", "/feeds", null, function (r) {
            feedsLoaded = true;
            if (!r.ok)
                return;
            fillFeeds(r.data);
            Cache.setList("feeds", { at: now(), feeds: r.data });
            countPreset(r.data);
        });
    }

    // "4 van 11 opgehaald": how many of the bundle's feeds have been tried.
    function countPreset(feeds) {
        if (presetAll === 0)
            return;
        var done = 0;
        for (var i = 0; i < feeds.length; i++)
            for (var k = 0; k < State.presetIds.length; k++)
                if (feeds[i].id === State.presetIds[k] && (feeds[i].last_ok_at || feeds[i].last_error))
                    done++;
        presetDone = done;
        if (done >= presetAll || now() > State.presetUntil) {
            presetAll = 0;
            loadView();
        } else {
            newsTimer.restart();
        }
    }

    function installPreset(id) {
        send("POST", "/presets/" + id + "/install", {}, function (r) {
            if (!r.ok) {
                notice(r.message);
                return;
            }
            var left = [];
            for (var i = 0; i < presets.length; i++)
                if (presets[i].id !== id)
                    left.push(presets[i]);
            presets = left;
            State.presetIds = r.data.ids;
            State.presetUntil = now() + 60000;
            State.autoUntil = now() + 60000;
            presetDone = 0;
            presetAll = r.data.added;
            notice(S.presetAdded(r.data.added));
            loadFeeds();
        });
    }

    function addFeed(url, cb) {
        send("POST", "/feeds", { url: url }, function (r) {
            if (r.ok) {
                loadFeeds();
                loadView();
            }
            cb(r.ok, r.ok ? (r.data.added ? S.feedAdded + r.data.feed.title : S.feedKnown) : r.message);
        }, Api.TIMEOUT_ADD);
    }

    function renameFeed(id, title) {
        send("POST", "/feeds/" + id, { custom_title: title }, function (r) {
            if (!r.ok)
                notice(r.message);
            loadFeeds();
        });
    }

    function refreshFeed(id) {
        State.autoUntil = now() + 60000;
        send("POST", "/feeds/refresh", { ids: [id] }, function (r) { notice(r.ok ? S.refreshing : r.message); });
    }

    function removeFeed(id) {
        send("DELETE", "/feeds/" + id, null, function (r) {
            notice(r.ok ? S.removed : r.message);
            if (!r.ok)
                return;
            keepCounts(r.data.counts);
            loadFeeds();
            loadView();
            loadStarred();
        });
    }
}
