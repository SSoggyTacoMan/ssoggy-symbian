// A playlist, an album, a podcast, or Liked Songs: the cover across the page dissolving
// into its colour (BitChord's DetailScreen), Play/Shuffle/Save, songs.
import QtQuick 1.1
import com.nokia.symbian 1.1
import "../components"
import "../js/util.js" as Util
import "../js/relay.js" as Relay

Page {
    id: page
    property Item store
    property bool showMiniPlayer: true
    property string kind: "playlist"   // playlist | album | show | liked
    property string uri: ""
    property string name: ""
    property string img: ""

    property variant head: null
    property bool listable: true
    property bool isLiked: kind === "liked"
    property bool isAlbum: kind === "album"
    property bool isShow: kind === "show"
    property bool playingHere: store.player.context_uri === uri && uri !== ""
    // Colours from the cover (relay art.py, from BitChord's ArtworkPalette).
    property variant pal: null
    // The page's colour, for the fade above the mini player (main.qml).
    property color pageColor: pal ? pal.bg : "#000000"
    // In your library (an album you saved, a playlist you follow)?
    property bool saved: false
    property bool canSave: !isLiked && uri !== "" && !(head && head.mine)

    function checkSaved() {
        if (!canSave)
            return;
        var want = uri;
        Relay.get("/v1/saved?uris=" + encodeURIComponent(want), function (err, body) {
            if (!err && body && body.saved && page.uri === want)
                page.saved = !!body.saved[want];
        });
    }

    function toggleSaved() {
        var on = !saved;
        saved = on;   // at once; undone if Spotify refuses
        Relay.command("save", {uri: uri, "on": on}, function (err) {
            if (err)
                page.saved = !on;
            else
                page.store.notice(on ? "Added to your library" : "Removed from your library");
        });
    }

    onReadyChanged: if (ready) checkSaved()

    onImgChanged: {
        var want = img;
        pal = null;   // the old cover's colours: fall back until the new ones load
        if (!want || isLiked)
            return;
        Relay.get("/v1/palette?u=" + encodeURIComponent(want), function (err, body) {
            if (!err && body && page.img === want)
                page.pal = body;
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

    function subtitle() {
        var h = head || {};
        var parts = [];
        if (isLiked) {
            parts.push(Util.plural(feed.total, "song", "songs"));
        } else if (isShow) {
            if (h.owner) parts.push(h.owner);
            if (h.count) parts.push(Util.plural(h.count, "episode", "episodes"));
        } else if (isAlbum) {
            if (h.artists) parts.push(h.artists);
            if (h.year) parts.push(h.year);
            if (h.count) parts.push(Util.plural(h.count, "song", "songs"));
        } else {
            if (h.owner) parts.push("By " + h.owner);
            if (h.count !== undefined) parts.push(Util.plural(h.count, "song", "songs"));
        }
        return parts.join(" · ");
    }

    function trackUris() {
        var uris = [];
        for (var i = 0; i < feed.model.count; ++i)
            uris.push(feed.model.get(i).uri);
        return uris;
    }

    function playAt(index) {
        if (isShow)
            store.playEpisode(uri, feed.model.get(index));
        else if (isLiked)
            store.playTracks(trackUris(), index);
        else
            store.play(uri, feed.model.get(index).uri);
    }

    function playAll(shuffled) {
        if (isShow) {
            // The newest episode, from where you stopped in it.
            if (feed.model.count)
                store.playEpisode(uri, feed.model.get(0));
            else
                store.play(uri, "");
            return;
        }
        // Shuffle is a player setting: set it first, then start.
        Relay.command("shuffle", {"on": shuffled}, function () {
            if (page.isLiked) {
                var uris = page.trackUris();
                if (uris.length)
                    page.store.playTracks(uris, shuffled ? Math.floor(Math.random() * uris.length) : 0);
            } else {
                page.store.play(page.uri, "");
            }
        });
    }

    Feed {
        id: feed
        store: page.store
        path: !page.ready ? ""
              : page.isLiked ? "/v1/liked"
              : page.isAlbum ? "/v1/album/" + Util.idFromUri(page.uri)
              : page.isShow ? "/v1/show/" + Util.idFromUri(page.uri)
              : "/v1/playlist/" + Util.idFromUri(page.uri)
        onLoaded: {
            if (first) {
                page.head = body.playlist || body.album || body.show || null;
                page.listable = body.listable !== false;
                if (page.head && page.head.name)
                    page.name = page.head.name;
                if (page.head && page.head.img)
                    page.img = page.head.img;
            }
        }
    }

    tools: ToolBarLayout {
        ToolButton {
            iconSource: "toolbar-back"
            onClicked: pageStack.pop()
        }
        ToolButton {
            iconSource: "toolbar-refresh"
            onClicked: feed.refresh()
        }
        ToolButton {
            iconSource: Qt.resolvedUrl("../images/grip.png")
            visible: page.kind === "playlist" && !!page.head && !!page.head.mine && page.listable && feed.model.count > 1
            onClicked: {
                var next = pageStack.push(Qt.resolvedUrl("ReorderPage.qml"),
                                          {store: page.store, playlistId: Util.idFromUri(page.uri), name: page.name});
                if (next)
                    next.reordered.connect(feed.refresh);
            }
        }
    }

    // The page in the cover's own colour: the header image's dissolve ends
    // in exactly this, so the two meet without a seam.
    Rectangle {
        anchors.fill: parent
        color: page.pal ? page.pal.bg : "#000000"
        Behavior on color { enabled: !page.store.liteMode; ColorAnimation { duration: 300 } }
    }

    TopKeeper { id: keeper; view: list }

    ListView {
        id: list
        anchors.fill: parent
        anchors.bottomMargin: page.store.barSpace
        clip: true
        model: feed.model
        cacheBuffer: 600
        onAtYEndChanged: if (atYEnd) feed.more()

        header: Column {
            width: list.width
            onHeightChanged: keeper.settle()
            spacing: platformStyle.paddingMedium

            HeroHeader {
                width: parent.width
                visible: !page.isLiked
                store: page.store
                img: page.img
                maxArtHeight: Math.round(page.height * 0.62)
                title: page.name
                subtitle: page.subtitle()
                subtitleColor: page.pal ? page.pal.textDim : platformStyle.colorNormalMid
            }

            // Liked Songs has no cover: its own tile, as before.
            Item {
                width: parent.width
                height: platformStyle.paddingLarge
                visible: page.isLiked
            }

            Item {
                width: parent.width
                height: 200
                visible: page.isLiked

                Rectangle {
                    anchors.centerIn: parent
                    width: 200
                    height: 200
                    gradient: Gradient {
                        GradientStop { position: 0; color: "#4a3ccf" }
                        GradientStop { position: 1; color: "#8fb8c9" }
                    }
                    Image {
                        anchors.centerIn: parent
                        source: "../images/heart.png"
                        scale: 2.2
                        smooth: true
                    }
                }
            }

            Text {
                textFormat: Text.PlainText   // remote string: never auto-detect rich text
                x: platformStyle.paddingLarge
                width: parent.width - 2 * x
                visible: page.isLiked
                horizontalAlignment: Text.AlignHCenter
                wrapMode: Text.WordWrap
                maximumLineCount: 2
                elide: Text.ElideRight
                color: platformStyle.colorNormalLight
                font.family: platformStyle.fontFamilyRegular
                font.pixelSize: 26
                font.bold: true
                text: page.name
            }

            Text {
                textFormat: Text.PlainText   // remote string: never auto-detect rich text
                x: platformStyle.paddingLarge
                width: parent.width - 2 * x
                visible: page.isLiked
                horizontalAlignment: Text.AlignHCenter
                elide: Text.ElideRight
                color: page.pal ? page.pal.textDim : platformStyle.colorNormalMid
                font.family: platformStyle.fontFamilyRegular
                font.pixelSize: platformStyle.fontSizeSmall
                text: page.subtitle()
            }

            Text {
                x: platformStyle.paddingLarge
                width: parent.width - 2 * x
                horizontalAlignment: Text.AlignHCenter
                wrapMode: Text.WordWrap
                maximumLineCount: 3
                elide: Text.ElideRight
                visible: text !== ""
                color: page.pal ? page.pal.textDim : platformStyle.colorNormalMid
                font.family: platformStyle.fontFamilyRegular
                font.pixelSize: platformStyle.fontSizeSmall
                text: page.head && page.head.desc ? page.head.desc : ""
            }

            PlayActions {
                width: parent.width
                playing: page.playingHere && page.store.playing
                showSave: page.canSave
                saved: page.saved
                onPlayClicked: {
                    if (page.playingHere)
                        page.store.togglePlay();
                    else
                        page.playAll(false);
                }
                showShuffle: !page.isShow   // podcasts play newest first
                onShuffleClicked: page.playAll(true)
                onSaveClicked: page.toggleSaved()
            }

            Item { width: 1; height: platformStyle.paddingSmall }
        }

        delegate: MediaRow {
            store: page.store
            entry: model
            number: page.isAlbum ? index + 1 : 0
            hideShowName: page.isShow
            onClicked: page.playAt(index)
            onPressAndHold: trackMenu.show(model)
        }

        footer: Column {
            width: list.width

            Placeholder {
            lite: page.store.liteMode
                loading: feed.loading
                error: feed.error
                empty: feed.finished && feed.model.count === 0 && page.listable
                emptyText: page.isLiked ? "Songs you like will show up here."
                           : page.isShow ? "No episodes yet." : "No songs here yet."
                onRetry: feed.reload()
            }

            Text {
                x: platformStyle.paddingLarge
                width: parent.width - 2 * x
                visible: !page.listable && !feed.loading
                horizontalAlignment: Text.AlignHCenter
                wrapMode: Text.WordWrap
                color: platformStyle.colorNormalMid
                font.family: platformStyle.fontFamilyRegular
                font.pixelSize: platformStyle.fontSizeSmall
                text: "Spotify only lets apps like Symspot list the songs of playlists you made or collaborate on. You can still play this one."
            }

            Item { width: 1; height: platformStyle.paddingLarge }
        }
    }

    ScrollDecorator {
        flickableItem: list
    }

    TrackMenu {
        id: trackMenu
        store: page.store
        // Your own playlists can lose songs from here.
        playlistId: page.kind === "playlist" && page.head && page.head.mine ? Util.idFromUri(page.uri) : ""
        playlistName: page.name
        onRemoved: feed.refresh()
        onPlaylistChanged: {
            if (page.kind === "playlist" && changedId === Util.idFromUri(page.uri))
                feed.refresh();
        }
    }
}
