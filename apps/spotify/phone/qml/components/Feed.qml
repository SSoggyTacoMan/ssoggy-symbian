// A list that loads from the relay one page at a time.
//
//   Feed { id: feed; store: page.store; path: "/v1/liked" }
//   ListView { model: feed.model; onAtYEndChanged: if (atYEnd) feed.more() }
//
// `pageKey` names where the page sits in the response ("" = the body itself,
// "tracks" = body.tracks for search); a page is {items, next} or
// {items, after} (cursor paging, followed artists).
import QtQuick 1.1
import "../js/util.js" as Util
import "../js/relay.js" as Relay
import "../js/pending.js" as Pending
import "../js/snapshot.js" as Snapshot

Item {
    id: feed
    property Item store
    property string path: ""
    property string pageKey: ""
    property bool cursor: false     // page with ?after= instead of ?offset=
    property alias model: rows
    property bool loading: false
    property bool finished: false
    property string error: ""
    property int total: 0
    property variant nextPage: null
    property bool fresh: false      // next load bypasses the relay's cache
    // Keep the first page on the phone and show it when the relay can't be
    // reached (S5). Off for lists that change by the second (search, queue).
    property bool keepOffline: false
    // "Can't reach relay: showing what was saved at 14:02", or "" (S5).
    property string note: ""

    signal loaded(variant body, bool first)

    ListModel { id: rows }

    function reload() {
        Pending.abort();
        rows.clear();
        nextPage = null;
        finished = false;
        error = "";
        note = "";
        total = 0;
        load(true);
    }

    function refresh() {
        fresh = true;
        reload();
    }

    function more() {
        if (!loading && !finished && error === "" && rows.count > 0)
            load(false);
    }

    function load(first) {
        if (!path || !store)
            return;
        var url = path;
        var params = [];
        if (!first && nextPage !== null)
            params.push((cursor ? "after=" : "offset=") + encodeURIComponent(nextPage));
        if (fresh)
            params.push("fresh=1");
        if (params.length)
            url += (url.indexOf("?") < 0 ? "?" : "&") + params.join("&");
        fresh = false;
        loading = true;
        error = "";
        Pending.set(Relay.get(url, function (err, body) {
            Pending.clear();
            loading = false;
            if (err) {
                if (first && keepOffline && Snapshot.worthFallback(err.code) && showSaved(err.code))
                    return;
                error = Util.errorWithWait(err.code, err.message, err.retry);
                return;
            }
            if (first) {
                if (body.stale)
                    note = "Spotify is busy: showing what was saved at " + Util.savedAt(body.saved_ms);
                else if (keepOffline)
                    Snapshot.save(path, body);
            }
            fill(body, first);
        }));
    }

    // The copy saved on the phone, if any; true when one was shown.
    function showSaved(code) {
        var saved = Snapshot.load(path);
        if (!saved)
            return false;
        note = (code === "network" ? "Can't reach relay" : "Spotify is busy")
               + ": showing what was saved at " + Util.savedAt(saved.at);
        fill(saved.body, true);
        finished = true;    // no more pages offline
        return true;
    }

    function fill(body, first) {
        var page = pageKey ? (body[pageKey] || {}) : body;
        var items = page.items || [];
        for (var i = 0; i < items.length; ++i)
            rows.append(items[i]);
        // Cap the feed: paging "more" must not grow memory without bound on a small device.
        while (rows.count > 300)
            rows.remove(0);
        total = page.total !== undefined ? page.total : rows.count;
        nextPage = cursor ? (page.after || null) : (page.next !== undefined ? page.next : null);
        finished = nextPage === null || items.length === 0;
        loaded(body, first);
    }

    onPathChanged: if (path) reload()
    Component.onDestruction: Pending.abort()
}
