// Search: results update as you type, grouped into songs, artists, albums
// and playlists, each with a "See all" link. With the box empty, your last
// searches are listed: tap one to search it again, hold it to forget it.
import QtQuick 1.1
import com.nokia.symbian 1.1
import com.nokia.extras 1.1
import "../components"
import "../js/util.js" as Util
import "../js/relay.js" as Relay
import "../js/pending.js" as Pending
import "../js/haptic.js" as Haptic

Item {
    id: tab
    property Item store
    property string query: ""
    property bool loading: false
    property string error: ""
    property bool searched: false

    ListModel { id: results }

    // --- recent searches (kept in settings as one JSON list, newest first) ---
    property int maxRecent: 10
    ListModel { id: recent }

    function loadRecent() {
        recent.clear();
        var list = [];
        try {
            list = JSON.parse(settings.value("search/recent", "[]"));
        } catch (e) {
            list = [];
        }
        for (var i = 0; i < list.length && i < maxRecent; ++i) {
            if (typeof list[i] === "string" && list[i] !== "")
                recent.append({q: list[i]});
        }
    }

    function saveRecent() {
        var list = [];
        for (var i = 0; i < recent.count; ++i)
            list.push(recent.get(i).q);
        if (list.length)
            settings.setValue("search/recent", JSON.stringify(list));
        else
            settings.remove("search/recent");
    }

    // Remembered when you pick something from the results, not when they
    // arrive: results come as you type, so "radi" on the way to
    // "radiohead" would otherwise fill the list with half-words.
    function remember(q) {
        if (q === "")
            return;
        for (var i = recent.count - 1; i >= 0; --i) {
            if (recent.get(i).q.toLowerCase() === q.toLowerCase())
                recent.remove(i);
        }
        recent.insert(0, {q: q});
        while (recent.count > maxRecent)
            recent.remove(recent.count - 1);
        saveRecent();
    }

    function forget(index) {
        Haptic.play("toggleOff");
        recent.remove(index);
        saveRecent();
    }

    function searchAgain(q) {
        box.searchText = q;
        debounce.stop();   // the text change restarted it; search now instead
        search();
    }

    Component.onCompleted: loadRecent()

    // name in the list, the search type, and the relay's key for it
    property variant groups: [
        {title: "Songs", type: "track", key: "tracks", more: "See all songs"},
        {title: "Artists", type: "artist", key: "artists", more: "See all artists"},
        {title: "Albums", type: "album", key: "albums", more: "See all albums"},
        {title: "Playlists", type: "playlist", key: "playlists", more: "See all playlists"},
        {title: "Podcasts", type: "show", key: "shows", more: "See all podcasts"}
    ]

    function search() {
        var q = box.searchText.replace(/^\s+|\s+$/g, "");
        if (q === query && searched)
            return;
        query = q;
        Pending.abort();
        results.clear();
        error = "";
        searched = false;
        if (q === "") {
            loading = false;
            return;
        }
        loading = true;
        Pending.set(Relay.get("/v1/search?type=all&q=" + encodeURIComponent(q), function (err, body) {
            Pending.clear();
            loading = false;
            searched = true;
            if (err) {
                error = Util.errorText(err.code, err.message);
                return;
            }
            for (var g = 0; g < groups.length; ++g) {
                var group = groups[g];
                var page = body[group.key] || {};
                var items = page.items || [];
                // Songs show 5, the rest 3: the full lists are one tap away.
                var shown = Math.min(items.length, group.type === "track" ? 5 : 3);
                for (var i = 0; i < shown; ++i) {
                    var row = {};
                    for (var k in items[i])
                        row[k] = items[i][k];
                    row.section = group.title;
                    results.append(row);
                }
                if (items.length > shown || page.next !== null && page.next !== undefined)
                    results.append({kind: "more", name: group.more, section: group.title,
                                    type: group.type, uri: ""});
            }
        }));
    }

    function activate(index) {
        var row = results.get(index);
        remember(query);
        if (row.kind === "more") {
            tab.store.navigate("List", {
                title: "“" + query + "”",
                path: "/v1/search?type=" + row.type + "&q=" + encodeURIComponent(query),
                pageKey: row.type + "s"
            });
        } else if (row.kind === "track") {
            var uris = [];
            var start = 0;
            for (var i = 0; i < results.count; ++i) {
                var r = results.get(i);
                if (r.kind === "track") {
                    if (i === index)
                        start = uris.length;
                    uris.push(r.uri);
                }
            }
            tab.store.playTracks(uris, start);
        } else {
            tab.store.open(row);
        }
    }

    SearchBox {
        platformInverted: skin.light
        id: box
        anchors.top: parent.top
        width: parent.width
        placeHolderText: "Songs, artists, albums"
        onSearchTextChanged: debounce.restart()
        onClearClicked: tab.search()
    }

    Timer {
        id: debounce
        interval: 450
        onTriggered: tab.search()
    }

    ListView {
        id: list
        anchors.top: box.bottom
        anchors.bottom: parent.bottom
        width: parent.width
        clip: true
        model: results
        cacheBuffer: 400

        delegate: MediaRow {
            store: tab.store
            entry: model
            onClicked: tab.activate(index)
            onPressAndHold: {
                if (model.kind === "track") {
                    tab.remember(tab.query);
                    trackMenu.show(model);
                }
            }
        }

        section.property: "section"
        section.delegate: ListHeading {
            platformInverted: skin.light
            width: list.width
            ListItemText {
                platformInverted: skin.light
                anchors.fill: parent.paddingItem
                role: "Heading"
                text: section
            }
        }

        footer: Placeholder {
            width: list.width
            loading: tab.loading
            error: tab.error
            empty: tab.searched && results.count === 0
            emptyText: "Nothing found for “" + tab.query + "”."
            onRetry: { tab.searched = false; tab.search(); }
        }
    }

    ScrollDecorator {
        platformInverted: skin.light
        flickableItem: list
    }

    ListView {
        id: recentList
        anchors.top: box.bottom
        anchors.bottom: parent.bottom
        width: parent.width
        clip: true
        visible: tab.query === "" && !tab.loading && recent.count > 0
        model: recent

        header: ListHeading {
            platformInverted: skin.light
            width: recentList.width

            ListItemText {
                platformInverted: skin.light
                anchors.left: parent.paddingItem.left
                anchors.right: clearLink.left
                anchors.verticalCenter: parent.verticalCenter
                role: "Heading"
                text: "Recent searches"
            }

            Text {
                id: clearLink
                anchors.right: parent.paddingItem.right
                anchors.verticalCenter: parent.verticalCenter
                visible: recent.count > 1
                color: skin.accent
                font.family: platformStyle.fontFamilyRegular
                font.pixelSize: platformStyle.fontSizeSmall
                text: "Clear"

                MouseArea {
                    anchors.fill: parent
                    anchors.margins: -10
                    onClicked: {
                        Haptic.play("toggleOff");
                        recent.clear();
                        tab.saveRecent();
                    }
                }
            }
        }

        delegate: ListItem {
            platformInverted: skin.light
            height: 56

            Image {
                id: clock
                anchors.left: parent.paddingItem.left
                anchors.verticalCenter: parent.verticalCenter
                width: 24
                height: 24
                smooth: true
                source: skin.icon("recent")
            }

            ListItemText {
                platformInverted: skin.light
                anchors.left: clock.right
                anchors.leftMargin: platformStyle.paddingMedium
                anchors.right: parent.paddingItem.right
                anchors.verticalCenter: parent.verticalCenter
                role: "Title"
                elide: Text.ElideRight
                text: model.q
            }

            onClicked: tab.searchAgain(model.q)
            onPressAndHold: tab.forget(index)
        }
    }

    ScrollDecorator {
        platformInverted: skin.light
        flickableItem: recentList
        visible: recentList.visible
    }

    Column {
        anchors.centerIn: list
        width: parent.width - 4 * platformStyle.paddingLarge
        spacing: platformStyle.paddingMedium
        visible: tab.query === "" && !tab.loading && recent.count === 0

        Text {
            width: parent.width
            horizontalAlignment: Text.AlignHCenter
            color: skin.text
            font.family: platformStyle.fontFamilyRegular
            font.pixelSize: platformStyle.fontSizeLarge
            font.bold: true
            text: "Search Spotify"
        }

        Text {
            width: parent.width
            horizontalAlignment: Text.AlignHCenter
            wrapMode: Text.WordWrap
            color: skin.textDim
            font.family: platformStyle.fontFamilyRegular
            font.pixelSize: platformStyle.fontSizeSmall
            text: "Find songs, artists, albums and playlists. Hold a song for more options."
        }
    }

    TrackMenu {
        id: trackMenu
        store: tab.store
    }
}
