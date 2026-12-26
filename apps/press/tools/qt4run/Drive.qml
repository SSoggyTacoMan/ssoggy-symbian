// Walks through the app on Qt 4.8. Each step does something, then waits until it shows.
// `app` is main.qml's window; `client` its Client.qml (added by run.sh); `harness` is runner.cpp.
import QtQuick 1.1

QtObject {
    id: drive
    property variant client: app.testClient
    property int step: -1
    property int waited: 0
    property variant memo: 0

    function page() { return app.pageStack.currentPage; }
    function onPage(name) { return page() !== null && page().objectName === name; }
    function idle() { return !client.loading; }
    // Does the relay say `test` about an entry? Asks again every half second: the phone sends its changes a bit later.
    function relaySays(id, test) {
        if (memo && memo.id === id && test(memo))
            return true;
        if (waited % 500 === 0)
            client.send("GET", "/entries/" + id, null, function (r) { drive.memo = r.ok ? r.data : 0; });
        return false;
    }
    function feedId(title) {
        for (var i = 0; i < client.feedModel.count; i++)
            if (client.feedModel.get(i).title === title)
                return client.feedModel.get(i).fid;
        return 0;
    }
    function check(what, ok) { if (!ok) harness.fail(what); }

    // Qt 4 cuts a wrapped text that may elide to one line. Only texts with a line limit may be cut.
    function cutOff(item, found) {
        if (item.visible === false)
            return found;
        if (item.truncated === true && item.wrapMode !== Text.NoWrap && !(item.maximumLineCount < 10))
            found.push(item.text);
        for (var i = 0; i < item.children.length; i++)
            cutOff(item.children[i], found);
        return found;
    }
    // A screenshot once the page has settled.
    function shot(name) {
        return ["screenshot " + name, function () {}, function () {
            if (waited < 1000)
                return false;
            var cut = cutOff(page(), []);
            check(name + ": cut off: " + cut.join(" | "), cut.length === 0);
            harness.shot(name);
            return true;
        }];
    }

    // [name, action, condition]
    function steps(n) {
        var list = [
            ["setup page", function () {}, function () { return onPage("setup"); }],
            shot("00-setup"),
            ["a wrong code is refused", function () {
                memo = "";
                client.pair(relayAddress, "000000", "Qt 4", function (ok, message) { drive.memo = ok ? "paired" : message; });
            }, function () { return memo === "Deze code klopt niet."; }],
            ["pairing", function () {
                client.pair(relayAddress, "123456", "Qt 4", function (ok) { if (ok) app.goHome(); });
            }, function () { return onPage("home") && client.viewModel.count > 20 && idle(); }],
            ["counts and rows", function () {
                check("unread " + client.unread, client.unread > 20);
                var row = client.viewModel.get(0);
                check("row has a title and a day", row.title !== "" && row.day === "Vandaag" && row.eid > 0);
                check("a time is shown", /^\d\d:\d\d$/.test(row.time));
                check("device name", client.deviceName === "Qt 4");
            }, function () { return true; }],
            shot("01-today"),
            ["today view", function () { client.setView("today"); }, function () { return client.viewModel.count > 0 && idle(); }],
            ["unread view", function () { client.setView("unread"); }, function () { return client.viewModel.count > 20 && idle(); }],
            ["article", function () {
                memo = client.unread;
                app.openEntry(1, "unread");
            }, function () { return onPage("reader") && !!page().detail && !page().loading; }],
            ["article content", function () {
                check("title", page().title.indexOf("Kamer") === 0);
                check("marked read " + memo + " -> " + client.unread, client.unread === memo - 1);
                check("whole article", page().detail.partial === false && page().detail.markup.indexOf("<b>") === 0);
                page().openLink("javascript:alert(1)");
                page().openLink("https://blog.example/achtergrond");
                page().openOriginal();
            }, function () { return harness.opened.length === 2; }],
            ["only web links", function () { check(String(harness.opened), harness.opened[0] === "https://blog.example/achtergrond"); }, function () { return true; }],
            shot("02-reader"),
            ["star", function () { memo = client.starred; client.setStarred(1, true); }, function () { return client.starred === memo + 1; }],
            ["star reached the relay", function () {}, function () {
                return relaySays(1, function (e) { return e.starred === true && e.read === true; });
            }],
            ["next unread", function () { page().next(); }, function () { return page().entryId !== 1 && !!page().detail && !page().loading; }],
            ["summary only", function () { page().load(10); }, function () { return !!page().detail && !page().loading && page().detail.partial; }],
            ["larger text", function () { client.setTextStep(4); }, function () { return page().size === 27; }],
            shot("03-summary"),
            ["back", function () { client.setTextStep(2); app.pop(); }, function () { return onPage("home"); }],
            ["feeds", function () { app.openTab("feeds"); }, function () { return client.feedModel.count === 5; }],
            shot("04-feeds"),
            ["the Dutch bundle", function () { client.installPreset(client.presets[0].id); },
                function () { return client.feedModel.count === 12 && client.presetAll === 0 && idle(); }],
            ["rename a feed", function () { client.renameFeed(feedId("AD"), "Mijn krant"); }, function () { return feedId("Mijn krant") > 0; }],
            ["remove a feed", function () { client.removeFeed(feedId("Mijn krant")); }, function () { return client.feedModel.count === 11 && client.feedCount === 11; }],
            ["not a feed", function () {
                memo = "";
                client.addFeed("geen-feed.example", function (ok, message) { drive.memo = ok ? "added" : message; });
            }, function () { return memo === "Op dit adres staat geen RSS- of Atom-feed."; }],
            ["add a feed", function () { client.addFeed("voorbeeld.example/feed", function () {}); }, function () { return client.feedModel.count === 12; }],
            ["one feed", function () { app.openFeed(feedId("NOS Nieuws"), "NOS Nieuws"); },
                function () { return onPage("entries") && client.entriesModel.count > 5 && !client.feedLoading; }],
            shot("05-feed"),
            ["mark the feed read", function () { memo = client.unread; client.markAll("feed"); },
                function () { return client.unread < memo && client.entriesModel.get(0).unread === false; }],
            ["back again", function () { app.pop(); app.openTab("starred"); }, function () { return onPage("home") && client.starredModel.count > 0; }],
            shot("06-starred"),
            ["search", function () { app.openSearch(); client.search("schaats"); },
                function () { return onPage("search") && client.searchModel.count > 0 && !client.searching; }],
            shot("07-search"),
            ["offline", function () {
                app.pop();
                memo = client.viewModel.get(0).eid;
                client.article(memo, function () {});
            }, function () { return onPage("home"); }],
            ["no connection", function () { client.base = "http://127.0.0.1:1"; client.sync(false); }, function () { return client.offline && !client.loading; }],
            ["a saved article opens offline", function () {
                app.openTab("today");
                app.openEntry(1, "unread");
            }, function () { return onPage("reader") && !!page().detail && !page().loading; }],
            ["reading offline is kept", function () { client.setRead(1, false); }, function () { return client.unread > 0; }],
            ["the relay hears it later", function () { app.pop(); client.base = "http://" + relayAddress; client.sync(false); },
                function () { return !client.offline && !client.loading; }],
            ["read mark arrived", function () { memo = 0; },
                function () { return relaySays(1, function (e) { return e.read === false; }); }],
            ["mark all read", function () { client.markAll("unread"); }, function () { return client.unread === 0 && client.viewModel.count === 0; }],
            ["a new start keeps it all", function () {
                client.load();
                check("still paired", client.token !== "" && client.deviceName === "Qt 4");
                check("saved counts", client.feedCount === 12 && client.unread === 0);
            }, function () { return true; }],
            shot("08-all-read"),
            ["more", function () { app.openTab("more"); }, function () { return onPage("home"); }],
            shot("09-more"),
            ["disconnect", function () { client.unpair(); }, function () { return onPage("setup") && client.token === "" && client.feedModel.count === 0; }]
        ];
        return list;
    }

    function tick() {
        var list = steps();
        if (step >= list.length) {
            return;
        }
        if (step >= 0 && !list[step][2]()) {
            waited += 100;
            if (waited < 12000)
                return;
            harness.fail("timed out: " + list[step][0] + " (page " + (page() ? page().objectName : page()) + ", " + app.pageStack.depth + ", app " + app + ", memo " + JSON.stringify(memo) + ", unread " + client.unread + ", rows " + client.viewModel.count + ", offline " + client.offline + ")");
            harness.shot("failed");
            step = list.length;
            harness.done();
            return;
        }
        step++;
        waited = 0;
        if (step >= list.length) {
            harness.log(list.length + " steps done");
            harness.done();
            return;
        }
        harness.log("- " + list[step][0]);
        list[step][1]();
    }

    property Timer timer: Timer { interval: 100; repeat: true; running: true; onTriggered: drive.tick() }
}
