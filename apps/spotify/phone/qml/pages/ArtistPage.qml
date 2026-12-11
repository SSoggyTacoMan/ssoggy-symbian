// An artist: the photo dissolving into its colour with the name hung below
// it (BitChord's DetailScreen), Play/Shuffle, albums and singles.
import QtQuick 1.1
import com.nokia.symbian 1.1
import "../components"
import "../js/util.js" as Util
import "../js/relay.js" as Relay
import "../js/pending.js" as Pending

Page {
    id: page
    property Item store
    property bool showMiniPlayer: true
    property string uri: ""
    property string name: ""
    property string img: ""
    property string genres: ""
    property bool loading: false
    property string error: ""
    property bool playingHere: store.player.context_uri === uri && uri !== ""
    // Colours from the photo (relay art.py), for the page and its header.
    property variant pal: null
    // The page's colour, for the fade above the mini player (main.qml).
    // Cover tint in the dark theme; the plain page in light.
    property variant tint: skin.light ? null : pal
    property color pageColor: tint ? tint.bg : skin.bg

    onImgChanged: {
        var want = img;
        pal = null;   // the old cover's colours: fall back until the new ones load
        if (!want)
            return;
        Relay.get("/v1/palette?u=" + encodeURIComponent(want), function (err, body) {
            if (!err && body && page.img === want)
                page.pal = body;
        });
    }

    function playAll(shuffled) {
        Relay.command("shuffle", {"on": shuffled}, function () {
            page.store.play(page.uri, "");
        });
    }

    orientationLock: PageOrientation.LockPortrait

    // PageStack may set our properties just after creating us: start loading
    // on the next tick, once uri/path are in place.
    property bool ready: false
    Timer {
        interval: 1
        running: true
        onTriggered: page.ready = true
    }

    ListModel { id: rows }

    function load(fresh) {
        Pending.abort();
        loading = true;
        error = "";
        rows.clear();
        Pending.set(Relay.get("/v1/artist/" + Util.idFromUri(uri) + (fresh ? "?fresh=1" : ""), function (err, body) {
            Pending.clear();
            loading = false;
            if (err) {
                error = Util.errorText(err.code, err.message);
                return;
            }
            var a = body.artist || {};
            if (a.name) page.name = a.name;
            if (a.img) page.img = a.img;
            page.genres = a.genres || "";
            add(body.albums || [], "Albums");
            add(body.singles || [], "Singles and EPs");
        }));
    }

    function add(list, section) {
        for (var i = 0; i < list.length; ++i) {
            var row = {};
            for (var k in list[i])
                row[k] = list[i][k];
            row.section = section;
            rows.append(row);
        }
    }

    tools: ToolBarLayout {
        ToolButton {
            platformInverted: skin.light
            iconSource: "toolbar-back"
            onClicked: pageStack.pop()
        }
        ToolButton {
            platformInverted: skin.light
            iconSource: "toolbar-refresh"
            onClicked: page.load(true)
        }
    }

    // The page in the photo's colour, which the header's dissolve ends in.
    Rectangle {
        anchors.fill: parent
        color: page.pageColor
        Behavior on color { ColorAnimation { duration: 300 } }
    }

    ListView {
        id: list
        anchors.fill: parent
        anchors.bottomMargin: page.store.barSpace
        clip: true
        model: rows
        cacheBuffer: 600

        header: Column {
            width: list.width
            spacing: platformStyle.paddingMedium

            // A photo a little taller than wide (BitChord's ARTIST_PHOTO_RATIO
            // 0.95), and the name below its busy part, on the dissolved colour.
            HeroHeader {
                width: parent.width
                store: page.store
                img: page.img
                ratio: 1 / 0.95
                maxArtHeight: Math.round(page.height * 0.62)
                overlap: 24
                title: page.name
                subtitle: page.genres
                subtitleColor: page.tint ? page.tint.textDim : (skin.light ? skin.textDim : "#d0d0d0")
            }

            PlayActions {
                width: parent.width
                playing: page.playingHere && page.store.playing
                // Following an artist needs a permission Symspot doesn't ask for.
                showSave: false
                onPlayClicked: page.playingHere ? page.store.togglePlay() : page.playAll(false)
                onShuffleClicked: page.playAll(true)
            }

            Item { width: 1; height: platformStyle.paddingSmall }
        }

        delegate: MediaRow {
            store: page.store
            entry: model
            onClicked: page.store.open(model)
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
            loading: page.loading
            error: page.error
            empty: !page.loading && page.error === "" && rows.count === 0
            emptyText: "No albums to show."
            onRetry: page.load(false)
        }
    }

    ScrollDecorator {
        platformInverted: skin.light
        flickableItem: list
    }

    onReadyChanged: load(false)
    Component.onDestruction: Pending.abort()
}
