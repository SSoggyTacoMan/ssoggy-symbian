// A playlist, an album, or Liked Songs: big cover, Play/Shuffle, songs.
import QtQuick 1.1
import com.nokia.symbian 1.1
import "../components"
import "../js/util.js" as Util
import "../js/relay.js" as Relay

Page {
    id: page
    property Item store
    property bool showMiniPlayer: true
    property string kind: "playlist"   // playlist | album | liked
    property string uri: ""
    property string name: ""
    property string img: ""

    property variant head: null
    property bool listable: true
    property bool isLiked: kind === "liked"
    property bool isAlbum: kind === "album"
    property bool playingHere: store.player.context_uri === uri && uri !== ""
    // Colours from the cover (relay art.py, from BitChord's ArtworkPalette).
    property variant pal: null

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
        if (isLiked)
            store.playTracks(trackUris(), index);
        else
            store.play(uri, feed.model.get(index).uri);
    }

    function playAll(shuffled) {
        // Shuffle is a player setting: set it first, then start.
        Relay.command("shuffle", {on: shuffled}, function () {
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
              : "/v1/playlist/" + Util.idFromUri(page.uri)
        onLoaded: {
            if (first) {
                page.head = body.playlist || body.album || null;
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
    }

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
            spacing: platformStyle.paddingMedium

            Item {
                width: parent.width
                height: platformStyle.paddingLarge

                // The cover's colour washing down into the page behind the
                // header (drawn under the rest of the header: siblings paint
                // on top).
                Rectangle {
                    width: parent.width
                    height: 420
                    opacity: page.pal ? 1 : 0
                    gradient: Gradient {
                        GradientStop { position: 0; color: page.pal ? page.pal.wash : "#000000" }
                        GradientStop { position: 1; color: "#00000000" }
                    }
                    Behavior on opacity { NumberAnimation { duration: 260 } }
                }
            }

            Item {
                width: parent.width
                height: 200

                Cover {
                    anchors.centerIn: parent
                    width: 200
                    height: 200
                    store: page.store
                    url: page.img
                    size: 300
                    visible: !page.isLiked
                }

                Rectangle {
                    anchors.centerIn: parent
                    width: 200
                    height: 200
                    visible: page.isLiked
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
                x: platformStyle.paddingLarge
                width: parent.width - 2 * x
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
                x: platformStyle.paddingLarge
                width: parent.width - 2 * x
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
                color: platformStyle.colorNormalMid
                font.family: platformStyle.fontFamilyRegular
                font.pixelSize: platformStyle.fontSizeSmall
                text: page.head && page.head.desc ? page.head.desc : ""
            }

            Row {
                anchors.horizontalCenter: parent.horizontalCenter
                spacing: platformStyle.paddingLarge * 2

                IconButton {
                    anchors.verticalCenter: parent.verticalCenter
                    source: page.store.shuffle ? "../images/shuffle_on.png" : "../images/shuffle.png"
                    onClicked: page.playAll(true)
                }

                // Big green play button
                Rectangle {
                    width: 64
                    height: 64
                    radius: 32
                    color: playMouse.pressed ? "#169c46" : "#1db954"

                    Image {
                        anchors.centerIn: parent
                        anchors.horizontalCenterOffset: page.playingHere && page.store.playing ? 0 : 2
                        source: page.playingHere && page.store.playing ? "../images/pause.png" : "../images/play.png"
                        smooth: true
                    }

                    MouseArea {
                        id: playMouse
                        anchors.fill: parent
                        onClicked: {
                            if (page.playingHere)
                                page.store.togglePlay();
                            else
                                page.playAll(false);
                        }
                    }
                }

                Item { width: 52; height: 52 }
            }

            Item { width: 1; height: platformStyle.paddingSmall }
        }

        delegate: MediaRow {
            store: page.store
            entry: model
            number: page.isAlbum ? index + 1 : 0
            onClicked: page.playAt(index)
            onPressAndHold: trackMenu.show(model)
        }

        footer: Column {
            width: list.width

            Placeholder {
                loading: feed.loading
                error: feed.error
                empty: feed.finished && feed.model.count === 0 && page.listable
                emptyText: page.isLiked ? "Songs you like will show up here." : "No songs here yet."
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
