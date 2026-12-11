// Now Playing: big cover (swipe it to skip, tap it for lyrics), like,
// position bar, controls, and where the music is playing.
import QtQuick 1.1
import com.nokia.symbian 1.1
import "../components"
import "../js/util.js" as Util
import "../js/relay.js" as Relay
import "../js/haptic.js" as Haptic
import "../js/nowplayinglayout.js" as Layout

Page {
    id: page
    property Item store
    property bool showMiniPlayer: false
    property variant track: store.track
    // A music file on the phone: no like, no Spotify menu.
    property bool local: page.store.localMode
    property bool saved: false
    // Secondary text over the backdrop: white at 0.73 (BitChord's
    // CHROME_FULL_ALPHA), so the cover's colour shows through it.
    property color chromeDim: "#baffffff"
    property string savedFor: ""
    // Lyrics in place of the cover (remembered between songs and runs).
    property bool lyricsMode: settings.value("lyrics/show", "false") === "true"

    function setLyricsMode(on) {
        lyricsMode = on;
        settings.setValue("lyrics/show", on ? "true" : "false");
        showControls();
    }

    // Lyrics full screen (BitChord's LyricsControlsGesture): while the
    // lyrics show and the music plays, the controls fade away after a few
    // seconds without a touch and the lyrics take their room. Tap the band
    // at the bottom to bring them back.
    property bool controlsAway: false
    // The controls have finished fading: the lyrics may grow into their room.
    property bool chromeGone: controlsAway && titleRow.opacity === 0

    function showControls() {
        controlsAway = false;
        idle.restart();
    }

    Timer {
        id: idle
        interval: 4000
        running: page.lyricsMode && page.store.playing && !page.controlsAway
                 && page.status === PageStatus.Active && Qt.application.active
        onTriggered: {
            // Not while a finger is on the scrubber or the volume.
            if (scrubber.dragging || volSlider.pressed)
                restart();
            else
                page.controlsAway = true;
        }
    }

    // Anything that shows a control was just used starts the wait again.
    Connections {
        target: page.store
        onPlayingChanged: {
            // Paused: the controls come back and stay.
            if (!page.store.playing)
                page.controlsAway = false;
            else
                idle.restart();
        }
        onTrackUriChanged: idle.restart()
        onShuffleChanged: idle.restart()
        onRepeatChanged: idle.restart()
        onShownVolumeChanged: idle.restart()
    }

    // The one page that turns: sideways it lays out like Belle's Music
    // player, cover on the left and the song and controls on the right.
    orientationLock: PageOrientation.Automatic
    // Where the cover and the column go: js/nowplayinglayout.js.
    property bool landscape: Layout.isLandscape(width, height)

    property bool waiting: store.onPhone && store.playing
                           && (store.audioStatus === "connecting" || store.audioStatus === "buffering")

    function checkSaved() {
        if (!track || track.uri === savedFor || track.kind === "local")
            return;
        var uri = track.uri;
        savedFor = uri;
        saved = false;
        Relay.get("/v1/saved?uris=" + encodeURIComponent(uri), function (err, body) {
            if (!err && body && body.saved && page.track && page.track.uri === uri)
                page.saved = !!body.saved[uri];
        });
    }

    function toggleSaved() {
        if (!track)
            return;
        var on = !saved;
        saved = on;   // show it at once; undo if Spotify refuses
        Relay.command("save", {uri: track.uri, "on": on}, function (err) {
            if (err)
                page.saved = !on;
        });
    }

    function cycleRepeat() {
        var next = store.repeat === "off" ? "context" : store.repeat === "context" ? "track" : "off";
        store.command("repeat", {mode: next});
    }

    onTrackChanged: checkSaved()
    Component.onCompleted: checkSaved()

    tools: ToolBarLayout {
        ToolButton {
            iconSource: "toolbar-back"
            onClicked: pageStack.pop()
        }
        ToolButton {
            iconSource: page.store.onPhone ? Qt.resolvedUrl("../images/devices_on.png")
                                                 : Qt.resolvedUrl("../images/devices.png")
            onClicked: page.store.navigate("Devices", {})
        }
        ToolButton {
            iconSource: Qt.resolvedUrl("../images/queue.png")
            onClicked: page.store.navigate("Queue", {})
        }
        ToolButton {
            iconSource: page.lyricsMode ? Qt.resolvedUrl("../images/lyrics_on.png")
                                        : Qt.resolvedUrl("../images/lyrics.png")
            onClicked: page.setLyricsMode(!page.lyricsMode)
        }
        // This song: add to a playlist, queue, album, artist.
        ToolButton {
            iconSource: "toolbar-menu"
            enabled: page.track !== null && !page.local
            onClicked: trackMenu.show(page.track)
        }
    }

    TrackMenu {
        id: trackMenu
        store: page.store
        showSleep: true
        onSleepRequested: sleepPicker.open()
        showLyrics: lyricsModel.status === "ready"
        onLyricsRequested: pageStack.push(Qt.resolvedUrl("LyricsCardPage.qml"),
                                          {store: page.store, trackId: lyricsModel.trackId, lines: lyricsModel.lines})
    }

    SleepPicker {
        id: sleepPicker
        store: page.store
    }

    SongInfo {
        id: songInfo
        store: page.store
        lyrics: lyricsModel
    }

    // "Sleeps in 12 min": the relay holds the deadline; the phone only
    // works out what's left, every 30 s and only while this page shows.
    property variant nowMs: new Date().getTime()   // ms; variant, qreal is float32 on ARM

    function sleepText() {
        var s = store.sleep;
        if (!s)
            return "";
        if (s.mode === "track")
            return "Sleeps after this song";
        // ends_at_ms is relay time; clockOffset is local minus relay.
        var left = s.ends_at_ms - (nowMs - store.clockOffset);
        if (left < 60000)
            return "Sleeps in under a minute";
        return "Sleeps in " + sleepPicker.label(Math.ceil(left / 60000));
    }

    Timer {
        interval: 30000
        repeat: true
        triggeredOnStart: true
        running: page.store.sleep !== null && page.status === PageStatus.Active && Qt.application.active
        onTriggered: page.nowMs = new Date().getTime()
    }

    Connections {
        target: page.store
        onSleepChanged: page.nowMs = new Date().getTime()
    }

    // Fetched and timed only while this page is showing.
    Lyrics {
        id: lyricsModel
        store: page.store
        active: page.status === PageStatus.Active
    }

    // Soft dark backdrop
    Rectangle {
        anchors.fill: parent
        gradient: Gradient {
            GradientStop { position: 0; color: "#2e2e2e" }
            GradientStop { position: 0.6; color: "#121212" }
            GradientStop { position: 1; color: "#000000" }
        }
    }

    // The cover's colours behind everything: a mesh the relay averages out of
    // the cover (BitChord's ArtworkMeshBackdrop), made at this page's size so
    // the N8 doesn't have to scale it. A new song's mesh fades in over the
    // last one rather than cutting through black.
    Item {
        id: backdrop
        anchors.fill: parent
        // Rounded so small layout changes don't fetch a new image.
        property int w: page.width > 0 ? Math.round(page.width / 8) * 8 : 360
        property int h: page.height > 0 ? Math.round(page.height / 8) * 8 : 640
        property string want: page.track && page.track.img ? page.store.mesh(page.track.img, w, h) : ""
        property bool aOnTop: true
        property int fadeMs: page.store.liteMode ? 0 : 900   // MESH_FADE_MS; Lite mode cuts

        function arrived(img) {
            if (img.wanted !== want || img.status !== Image.Ready)
                return;
            aOnTop = img === meshA;
        }

        onWantChanged: {
            if (want === "")
                return;
            var next = aOnTop ? meshB : meshA;
            next.wanted = want;
            next.source = want;
            arrived(next);   // already cached: no status change will come
        }

        Image {
            id: meshA
            property string wanted: ""
            anchors.fill: parent
            asynchronous: true
            fillMode: Image.Stretch
            opacity: backdrop.aOnTop && status === Image.Ready ? 1 : 0
            onStatusChanged: backdrop.arrived(meshA)
            Behavior on opacity { enabled: !page.store.liteMode; NumberAnimation { duration: backdrop.fadeMs } }
        }

        Image {
            id: meshB
            property string wanted: ""
            anchors.fill: parent
            asynchronous: true
            fillMode: Image.Stretch
            opacity: !backdrop.aOnTop && status === Image.Ready ? 1 : 0
            onStatusChanged: backdrop.arrived(meshB)
            Behavior on opacity { enabled: !page.store.liteMode; NumberAnimation { duration: backdrop.fadeMs } }
        }
    }

    // The shade over it, deepening towards the controls (BitChord's
    // FullArtworkScrim, a little darker at the foot for white text).
    Rectangle {
        anchors.fill: parent
        gradient: Gradient {
            GradientStop { position: 0; color: "#57000000" }
            GradientStop { position: 0.55; color: "#7a000000" }
            GradientStop { position: 1; color: "#b8000000" }
        }
    }

    Column {
        id: column
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.margins: 24
        // Landscape: the column takes the room right of the cover.
        anchors.leftMargin: Layout.columnLeftMargin(page.width, page.height)
        anchors.verticalCenter: parent.verticalCenter
        spacing: Layout.columnSpacing(page.width, page.height)
        visible: page.track !== null

        // Where it plays, and the sleep timer if one runs. Hold for the
        // song info; tap the sleep line to change the timer.
        Column {
            width: parent.width
            spacing: 2
            // In landscape the lyrics grow over it once the controls go.
            opacity: page.landscape && page.controlsAway ? 0 : 1
            visible: opacity > 0
            enabled: opacity === 1
            Behavior on opacity { enabled: !page.store.liteMode; NumberAnimation { duration: 250 } }

            Text {
                width: parent.width
                horizontalAlignment: Text.AlignHCenter
                elide: Text.ElideRight
                color: page.store.onPhone ? "#1db954" : page.chromeDim
                font.family: platformStyle.fontFamilyRegular
                font.pixelSize: platformStyle.fontSizeSmall
                textFormat: Text.PlainText   // remote device name
                text: page.local ? "Playing from this phone"
                      : !page.store.device ? "Not playing on any device"
                      : page.store.phoneIsPlayer ? "Playing on this phone"
                      : "Playing on " + page.store.device.name

                MouseArea {
                    anchors.fill: parent
                    anchors.margins: -8
                    onPressAndHold: songInfo.open()
                }
            }

            Text {
                width: parent.width
                horizontalAlignment: Text.AlignHCenter
                elide: Text.ElideRight
                visible: text !== ""
                color: "#e8a33d"
                font.family: platformStyle.fontFamilyRegular
                font.pixelSize: platformStyle.fontSizeSmall - 2
                textFormat: Text.PlainText
                text: page.local ? "" : page.store.streamHint
            }

            Text {
                width: parent.width
                horizontalAlignment: Text.AlignHCenter
                elide: Text.ElideRight
                visible: page.store.sleep !== null
                color: page.chromeDim
                font.family: platformStyle.fontFamilyRegular
                font.pixelSize: platformStyle.fontSizeSmall - 2
                text: page.sleepText()

                MouseArea {
                    anchors.fill: parent
                    anchors.margins: -6
                    onClicked: sleepPicker.open()
                }
            }
        }

        // The cover's place in portrait: the cover itself (artBox, below)
        // sits over this slot, so it can move to the left in landscape.
        Item {
            id: artSlot
            width: parent.width
            height: artBox.height
            visible: !page.landscape
        }

        // Title, artists, like
        Item {
            id: titleRow
            width: parent.width
            height: 56

            opacity: page.controlsAway ? 0 : 1
            visible: opacity > 0
            enabled: !page.controlsAway
            Behavior on opacity { enabled: !page.store.liteMode; NumberAnimation { duration: 250 } }

            Column {
                id: titleBlock
                anchors.left: parent.left
                anchors.right: heart.left
                anchors.rightMargin: 8
                anchors.verticalCenter: parent.verticalCenter
                spacing: 2
                // Carried along with the cover swipe at half the distance and
                // fading as it goes (BitChord's SongInfoTransition); the new
                // song's text fades in when it arrives.
                property real arrive: 1
                transform: Translate { x: artBox.offset / 2 }
                opacity: arrive * Math.max(0, 1 - Math.abs(artBox.offset) / (artBox.step * 0.6))

                NumberAnimation {
                    id: arriveAnim
                    target: titleBlock
                    property: "arrive"
                    from: 0
                    to: 1
                    duration: page.store.liteMode ? 0 : 220
                }

                Connections {
                    target: page.store
                    onTrackUriChanged: arriveAnim.restart()
                }

                // A long title scrolls to show its end instead of "…"
                // (BitChord's SongText.kt): wait 1.5 s, glide left at about
                // 40 px/s, wait, slide back, again. Only the clipped title
                // repaints, and only while someone can see it.
                Item {
                    id: titleClip
                    width: parent.width
                    height: titleText.paintedHeight
                    clip: true
                    property bool overflows: titleText.paintedWidth > width + 1
                    property bool run: overflows && !page.store.liteMode && page.status === PageStatus.Active
                                       && Qt.application.active && artBox.offset === 0
                    onRunChanged: if (!run) titleText.x = 0

                    Text {
                        textFormat: Text.PlainText   // remote string: never auto-detect rich text
                        id: titleText
                        color: "#ffffff"
                        font.family: platformStyle.fontFamilyRegular
                        font.pixelSize: 24
                        font.bold: true
                        text: page.track ? page.track.name : ""
                        // A new song starts from its first letter.
                        onTextChanged: {
                            x = 0;
                            if (titleClip.run)
                                marquee.restart();
                        }
                    }

                    SequentialAnimation {
                        id: marquee
                        running: titleClip.run && !page.store.liteMode
                        loops: Animation.Infinite
                        PauseAnimation { duration: 1500 }
                        NumberAnimation {
                            target: titleText
                            property: "x"
                            from: 0
                            to: titleClip.width - titleText.paintedWidth
                            duration: Math.max(1, (titleText.paintedWidth - titleClip.width) * 25)   // 40 px/s
                        }
                        PauseAnimation { duration: 1500 }
                        NumberAnimation {
                            target: titleText
                            property: "x"
                            to: 0
                            duration: 400
                            easing.type: Easing.OutCubic
                        }
                    }
                }

                Row {
                    width: parent.width
                    spacing: 6

                    ExplicitBadge {
                        id: npBadge
                        anchors.verticalCenter: parent.verticalCenter
                        visible: page.track !== null && !!page.track.explicit
                        tint: page.chromeDim
                        size: 17
                    }

                    Text {
                        textFormat: Text.PlainText   // remote string: never auto-detect rich text
                        width: parent.width - (npBadge.visible ? npBadge.width + parent.spacing : 0)
                        elide: Text.ElideRight
                        color: page.chromeDim
                        font.family: platformStyle.fontFamilyRegular
                        font.pixelSize: platformStyle.fontSizeMedium
                        text: page.track ? (page.local && page.track.album ? page.track.artists + " · " + page.track.album
                                                                           : page.track.artists) : ""

                        MouseArea {
                            anchors.fill: parent
                            enabled: page.track && !page.local && !!page.track.artist_id
                            onClicked: page.store.open({kind: "artist", uri: "spotify:artist:" + page.track.artist_id,
                                                        name: page.track.artists, img: ""})
                        }
                    }
                }
            }

            IconButton {
                id: heart
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                source: page.saved ? "../images/heart_on.png" : "../images/heart.png"
                visible: !page.local
                haptic: page.saved ? "toggleOff" : "toggleOn"
                enabled: page.track && page.track.kind === "track"
                onClicked: page.toggleSaved()
            }
        }

        // Position
        Column {
            width: parent.width
            spacing: 0

            opacity: page.controlsAway ? 0 : 1
            visible: opacity > 0
            enabled: !page.controlsAway
            Behavior on opacity { enabled: !page.store.liteMode; NumberAnimation { duration: 250 } }

            Scrubber {
                id: scrubber
                width: parent.width
                value: page.store.positionMs
                maximum: page.store.durationMs
                onSeek: page.store.command("seek", {ms: ms})
            }

            Item {
                width: parent.width
                height: 18

                Text {
                    anchors.left: parent.left
                    color: page.chromeDim
                    font.family: platformStyle.fontFamilyRegular
                    font.pixelSize: platformStyle.fontSizeSmall - 2
                    text: Util.formatTime(scrubber.shown)
                }

                Text {
                    textFormat: Text.PlainText   // remote string: never auto-detect rich text
                    anchors.right: parent.right
                    color: page.chromeDim
                    font.family: platformStyle.fontFamilyRegular
                    font.pixelSize: platformStyle.fontSizeSmall - 2
                    text: Util.formatTime(page.store.durationMs)
                }
            }
        }

        // Controls
        Item {
            width: parent.width
            height: 76

            opacity: page.controlsAway ? 0 : 1
            visible: opacity > 0
            enabled: !page.controlsAway
            Behavior on opacity { enabled: !page.store.liteMode; NumberAnimation { duration: 250 } }

            IconButton {
                anchors.left: parent.left
                anchors.verticalCenter: parent.verticalCenter
                source: page.store.shuffle ? "../images/shuffle_on.png" : "../images/shuffle.png"
                haptic: page.store.shuffle ? "toggleOff" : "toggleOn"
                onClicked: page.store.command("shuffle", {"on": !page.store.shuffle})
            }

            IconButton {
                anchors.right: playPause.left
                anchors.rightMargin: 14
                anchors.verticalCenter: parent.verticalCenter
                source: "../images/prev.png"
                haptic: "skipPrev"
                onClicked: page.store.skip(-1)
            }

            Item {
                id: playPause
                anchors.centerIn: parent
                width: 76
                height: 76
                scale: bigPlay.pressed ? 0.9 : 1
                Behavior on scale {
                    enabled: !page.store.liteMode
                    SpringAnimation { spring: 4; damping: 0.25; epsilon: 0.002 }
                }

                IconButton {
                    id: bigPlay
                    anchors.fill: parent
                    pressScale: 1
                    visible: !page.waiting
                    source: page.store.playing ? "../images/big_pause.png" : "../images/big_play.png"
                    haptic: page.store.playing ? "pause" : "resume"
                    onClicked: page.store.togglePlay()
                }

                BusyIndicator {
                    anchors.centerIn: parent
                    width: 56
                    height: 56
                    running: page.waiting
                    visible: page.waiting
                }

                MouseArea {
                    anchors.fill: parent
                    enabled: page.waiting
                    onClicked: page.store.togglePlay()
                }
            }

            IconButton {
                anchors.left: playPause.right
                anchors.leftMargin: 14
                anchors.verticalCenter: parent.verticalCenter
                source: "../images/next.png"
                haptic: "skipNext"
                onClicked: page.store.skip(1)
            }

            IconButton {
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                source: page.store.repeat === "track" ? "../images/repeat_one.png"
                        : page.store.repeat === "context" ? "../images/repeat_on.png"
                        : "../images/repeat.png"
                // Off → all → one → off: only the last step turns it off.
                haptic: page.store.repeat === "track" ? "toggleOff" : "toggleOn"
                onClicked: page.cycleRepeat()
            }
        }

        // Volume of whatever device is playing; the side keys do the same.
        // Not in landscape: no room, and Belle's Music leaves it to the keys.
        Item {
            width: parent.width
            height: 36
            opacity: page.controlsAway ? 0 : 1
            visible: opacity > 0 && !page.landscape
                     && (page.store.device !== null || page.local) && page.store.volume >= 0
            enabled: !page.controlsAway
            Behavior on opacity { enabled: !page.store.liteMode; NumberAnimation { duration: 250 } }

            Image {
                id: volLow
                anchors.left: parent.left
                anchors.verticalCenter: parent.verticalCenter
                source: "../images/volume_low.png"
                MouseArea {
                    anchors.fill: parent
                    anchors.margins: -10
                    onClicked: page.store.stepVolume(-10)
                }
            }

            Slider {
                id: volSlider
                anchors.left: volLow.right
                anchors.right: volHigh.left
                anchors.verticalCenter: parent.verticalCenter
                minimumValue: 0
                maximumValue: 100
                stepSize: 1
                valueIndicatorVisible: true
                valueIndicatorText: Math.round(value) + "%"
                onPressedChanged: {
                    if (!pressed)
                        page.store.setVolume(value);
                }
                Component.onCompleted: value = Math.max(0, page.store.shownVolume)
            }

            Image {
                id: volHigh
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                source: "../images/volume_high.png"
                MouseArea {
                    anchors.fill: parent
                    anchors.margins: -10
                    onClicked: page.store.stepVolume(10)
                }
            }

            // Follow the relay and the side keys, except while you drag.
            Connections {
                target: page.store
                onShownVolumeChanged: {
                    if (!volSlider.pressed)
                        volSlider.value = Math.max(0, page.store.shownVolume);
                }
            }
        }

        // Sound status on this phone, when something is wrong or slow
        Text {
            width: parent.width
            horizontalAlignment: Text.AlignHCenter
            wrapMode: Text.WordWrap
            color: page.store.audioStatus === "error" ? "#e57373" : platformStyle.colorNormalMid
            font.family: platformStyle.fontFamilyRegular
            font.pixelSize: platformStyle.fontSizeSmall
            visible: text !== ""
            text: {
                if (!page.store.onPhone)
                    return "";
                if (page.store.audioStatus === "error" && page.local)
                    return "This file can't be played.";
                if (page.store.audioStatus === "error")
                    return pcm.errorString !== "" ? pcm.errorString : "Sound stopped. Retrying…";
                if (page.waiting)
                    return "Buffering…";
                return "";
            }
        }
    }

    // Cover carousel: swipe left for the next song, right for the one
    // before. The neighbouring covers slide in with your finger; once
    // you let go past the line the new cover settles in the middle and
    // stays there until the relay reports the new song.
    Item {
        id: artBox
        visible: page.track !== null
        // Portrait: over its slot in the column. Landscape (Belle Music's
        // layout): a square on the left, the rest of the page to its right;
        // the lyrics take the whole width once the controls have gone.
        x: Layout.artX(page.width, page.height, column.x)
        y: Layout.artY(page.width, page.height, page.chromeGone, column.y, artSlot.y, height)
        width: Layout.artWidth(page.width, page.height, page.chromeGone, column.width)
        // What's left after the text, bar, controls and volume; with the
        // controls away, nearly the whole page (the tap band stays free).
        height: Layout.artHeight(page.width, page.height, page.chromeGone, width)
        // In landscape the neighbouring covers would slide in over the
        // title and controls: keep them inside the square.
        clip: page.landscape

        property real step: height + 28        // centre to centre
        property real offset: 0
        property bool snapping: false
        property string skipFrom: ""
        // Spotify restarts the song if "previous" comes more than 3 s in.
        property bool restarts: page.store.positionMs > 3000
        property variant prevTrack: restarts ? null : page.store.lastTrack
        property variant nextTrack: page.store.upNext
        // The sleeve shrinks back while paused (BitChord's artScale: 0.86
        // on a low-bouncy spring).
        property real breathe: page.store.liteMode || page.store.playing || page.waiting ? 1 : 0.86
        Behavior on breathe {
            enabled: !page.store.liteMode
            SpringAnimation { spring: 2.2; damping: 0.2; epsilon: 0.002 }
        }

        Behavior on offset {
            enabled: !swipe.pressed && !artBox.snapping && !page.store.liteMode
            NumberAnimation { duration: 240; easing.type: Easing.OutCubic }
        }

        function settle() {
            snapping = true;
            offset = 0;
            snapping = false;
        }

        Cover {
            width: parent.height
            height: parent.height
            x: (artBox.width - width) / 2 + artBox.offset - artBox.step
            visible: artBox.offset > 0 && artBox.prevTrack !== null
            store: page.store
            url: artBox.prevTrack ? artBox.prevTrack.img : ""
            size: 300
        }

        Cover {
            id: art
            width: parent.height
            height: parent.height
            opacity: page.lyricsMode ? 0 : 1
            visible: opacity > 0
            Behavior on opacity { enabled: !page.store.liteMode; NumberAnimation { duration: 250 } }
            x: (artBox.width - width) / 2 + artBox.offset
            // Shrinks a little as it leaves, like Belle's photo viewer.
            scale: artBox.breathe * (1 - Math.min(0.08, Math.abs(artBox.offset) / artBox.step * 0.08))
            store: page.store
            url: page.track ? page.track.img : ""
            size: 300

            // The line being sung, like a subtitle on the cover
            // (BitChord's CurrentLyricStrip). Tap the cover for all of them.
            Item {
                id: strip
                property string line: lyricsModel.synced && lyricsModel.status === "ready" ? lyricsModel.currentText : ""
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.bottom: parent.bottom
                height: shown.paintedHeight + 28
                visible: shown.text !== "" && artBox.offset === 0
                opacity: shown.opacity

                onLineChanged: swap.restart()

                Rectangle {
                    anchors.fill: parent
                    gradient: Gradient {
                        GradientStop { position: 0; color: "#00000000" }
                        GradientStop { position: 1; color: "#cc000000" }
                    }
                }

                Text {
                    id: shown
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.bottom: parent.bottom
                    anchors.margins: 10
                    horizontalAlignment: Text.AlignHCenter
                    wrapMode: Text.WordWrap
                    maximumLineCount: 2
                    elide: Text.ElideRight
                    color: "#ffffff"
                    font.family: platformStyle.fontFamilyRegular
                    font.pixelSize: 18
                    font.bold: true
                }

                SequentialAnimation {
                    id: swap
                    NumberAnimation { target: shown; property: "opacity"; to: 0; duration: page.store.liteMode ? 0 : 120 }
                    ScriptAction { script: shown.text = strip.line }
                    NumberAnimation { target: shown; property: "opacity"; to: 1; duration: page.store.liteMode ? 0 : 200 }
                }
            }
        }

        Cover {
            width: parent.height
            height: parent.height
            x: (artBox.width - width) / 2 + artBox.offset + artBox.step
            visible: artBox.offset < 0
            store: page.store
            url: artBox.nextTrack ? artBox.nextTrack.img : ""
            size: 300
        }

        MouseArea {
            id: swipe
            anchors.fill: parent
            enabled: !page.lyricsMode
            property int startX: 0
            onPressed: startX = mouse.x
            onPositionChanged: {
                var dx = mouse.x - startX;
                // Resist towards a side with nothing to show.
                if (dx > 0 && artBox.prevTrack === null)
                    dx = dx / 3;
                artBox.offset = dx;
            }
            onReleased: {
                var dx = mouse.x - startX;
                // A tap, not a swipe: show the lyrics.
                if (dx > -10 && dx < 10) {
                    artBox.offset = 0;
                    page.setLyricsMode(true);
                    return;
                }
                if (dx < -70)
                    Haptic.play("skipNext");
                else if (dx > 70)
                    Haptic.play("skipPrev");
                if (dx < -70) {
                    artBox.skipFrom = page.store.trackUri;
                    artBox.offset = -artBox.step;
                    page.store.skip(1);
                } else if (dx > 70) {
                    if (artBox.prevTrack !== null) {
                        artBox.skipFrom = page.store.trackUri;
                        artBox.offset = artBox.step;
                    } else {
                        artBox.offset = 0;   // a restart: the same cover
                    }
                    page.store.skip(-1);
                } else {
                    artBox.offset = 0;
                }
            }
            onCanceled: artBox.offset = 0
        }

        LyricsView {
            anchors.fill: parent
            lyrics: lyricsModel
            store: page.store
            opacity: page.lyricsMode ? 1 : 0
            visible: opacity > 0
            Behavior on opacity { enabled: !page.store.liteMode; NumberAnimation { duration: 250 } }
            onBackgroundClicked: page.setLyricsMode(false)
        }

        Connections {
            target: page.store
            // The new song arrived: it is the cover now in the middle.
            onTrackUriChanged: if (artBox.offset !== 0 && !swipe.pressed) artBox.settle()
            // The skip didn't happen (refused, or timed out): slide back.
            onSkipDirChanged: {
                if (page.store.skipDir === 0 && !swipe.pressed && page.store.trackUri === artBox.skipFrom)
                    artBox.offset = 0;
            }
        }
    }

    // With the controls away: the bottom band brings them back, with a
    // hairline of the song's progress so there's still a sense of where it is.
    Item {
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        height: Layout.bandHeight(page.width, page.height)
        visible: page.chromeGone

        Rectangle {
            anchors.left: parent.left
            anchors.leftMargin: 24
            anchors.bottom: parent.bottom
            anchors.bottomMargin: Layout.hairlineMargin(page.width, page.height)
            width: page.store.durationMs > 0
                   ? (parent.width - 48) * Math.min(1, page.store.positionMs / page.store.durationMs) : 0
            height: 2
            color: "#ffffff"
        }
        Rectangle {
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.margins: 24
            anchors.bottom: parent.bottom
            anchors.bottomMargin: Layout.hairlineMargin(page.width, page.height)
            height: 2
            color: "#33ffffff"
        }

        MouseArea {
            anchors.fill: parent
            onClicked: {
                Haptic.play("tap");
                page.showControls();
            }
        }
    }

    Column {
        anchors.centerIn: parent
        width: parent.width - 48
        spacing: platformStyle.paddingLarge
        visible: page.track === null

        Text {
            width: parent.width
            horizontalAlignment: Text.AlignHCenter
            color: platformStyle.colorNormalLight
            font.family: platformStyle.fontFamilyRegular
            font.pixelSize: platformStyle.fontSizeLarge
            font.bold: true
            text: "Nothing playing"
        }

        Text {
            width: parent.width
            horizontalAlignment: Text.AlignHCenter
            wrapMode: Text.WordWrap
            color: platformStyle.colorNormalMid
            font.family: platformStyle.fontFamilyRegular
            font.pixelSize: platformStyle.fontSizeSmall
            text: "Pick a song, album or playlist to start."
        }
    }
}
