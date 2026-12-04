// Search: results update as you type, grouped into songs, artists, albums
// and playlists, each with a "See all" link.
import QtQuick 1.1
import com.nokia.symbian 1.1
import com.nokia.extras 1.1
import "../components"
import "../js/util.js" as Util
import "../js/relay.js" as Relay
import "../js/pending.js" as Pending

Item {
    id: tab
    property Item store
    property string query: ""
    property bool loading: false
    property string error: ""
    property bool searched: false

    ListModel { id: results }

    // name in the list, the search type, and the relay's key for it
    property variant groups: [
        {title: "Songs", type: "track", key: "tracks", more: "See all songs"},
        {title: "Artists", type: "artist", key: "artists", more: "See all artists"},
        {title: "Albums", type: "album", key: "albums", more: "See all albums"},
        {title: "Playlists", type: "playlist", key: "playlists", more: "See all playlists"}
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
            onPressAndHold: if (model.kind === "track") trackMenu.show(model)
        }

        section.property: "section"
        section.delegate: ListHeading {
            width: list.width
            ListItemText {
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
        flickableItem: list
    }

    Column {
        anchors.centerIn: list
        width: parent.width - 4 * platformStyle.paddingLarge
        spacing: platformStyle.paddingMedium
        visible: tab.query === "" && !tab.loading

        Text {
            width: parent.width
            horizontalAlignment: Text.AlignHCenter
            color: platformStyle.colorNormalLight
            font.family: platformStyle.fontFamilyRegular
            font.pixelSize: platformStyle.fontSizeLarge
            font.bold: true
            text: "Search Spotify"
        }

        Text {
            width: parent.width
            horizontalAlignment: Text.AlignHCenter
            wrapMode: Text.WordWrap
            color: platformStyle.colorNormalMid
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
