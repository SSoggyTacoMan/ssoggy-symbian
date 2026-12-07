// Now Playing: big cover (swipe it to skip), like, position bar, controls,
// and where the music is playing.
import QtQuick 1.1
import com.nokia.symbian 1.1
import "../components"
import "../js/util.js" as Util
import "../js/relay.js" as Relay
import "../js/haptic.js" as Haptic

Page {
    id: page
    property Item store
    property bool showMiniPlayer: false
    property variant track: store.track
    // A music file on the phone: no like, no Spotify menu.
    property bool local: page.store.localMode
    property bool saved: false
    property string savedFor: ""

    orientationLock: PageOrientation.LockPortrait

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
        Relay.command("save", {uri: track.uri, on: on}, function (err) {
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

    // The cover's colours behind everything: the same (cached) cover decoded
    // at 6 x 6 pixels and stretched smoothly, which reads as a soft blur
    // without any effects QML 1.1 doesn't have.
    Image {
        anchors.fill: parent
        asynchronous: true
        smooth: true
        fillMode: Image.Stretch
        sourceSize.width: 6
        sourceSize.height: 6
        source: page.track && page.track.img ? page.store.cover(page.track.img, 300) : ""
        opacity: status === Image.Ready ? 1 : 0
        Behavior on opacity { NumberAnimation { duration: 400 } }
    }

    // Dark towards the bottom, so the white text and controls stay readable.
    Rectangle {
        anchors.fill: parent
        gradient: Gradient {
            GradientStop { position: 0; color: "#66000000" }
            GradientStop { position: 0.45; color: "#b3000000" }
            GradientStop { position: 1; color: "#f2000000" }
        }
    }

    Column {
        id: column
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.margins: 24
        anchors.verticalCenter: parent.verticalCenter
        spacing: 12
        visible: page.track !== null

        // Where it plays
        Text {
            width: parent.width
            horizontalAlignment: Text.AlignHCenter
            elide: Text.ElideRight
            color: page.store.onPhone ? "#1db954" : platformStyle.colorNormalMid
            font.family: platformStyle.fontFamilyRegular
            font.pixelSize: platformStyle.fontSizeSmall
            text: page.local ? "Playing from this phone"
                  : !page.store.device ? "Not playing on any device"
                  : page.store.phoneIsPlayer ? "Playing on this phone"
                  : "Playing on " + page.store.device.name
        }

        // Cover carousel: swipe left for the next song, right for the one
        // before. The neighbouring covers slide in with your finger; once
        // you let go past the line the new cover settles in the middle and
        // stays there until the relay reports the new song.
        Item {
            id: artBox
            width: parent.width
            // What's left after the text, bar, controls and volume.
            height: Math.max(150, Math.min(width, 290, page.height - 310))

            property real step: height + 28        // centre to centre
            property real offset: 0
            property bool snapping: false
            property string skipFrom: ""
            // Spotify restarts the song if "previous" comes more than 3 s in.
            property bool restarts: page.store.positionMs > 3000
            property variant prevTrack: restarts ? null : page.store.lastTrack
            property variant nextTrack: page.store.upNext

            Behavior on offset {
                enabled: !swipe.pressed && !artBox.snapping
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
                x: (artBox.width - width) / 2 + artBox.offset
                // Shrinks a little as it leaves, like Belle's photo viewer.
                scale: 1 - Math.min(0.08, Math.abs(artBox.offset) / artBox.step * 0.08)
                store: page.store
                url: page.track ? page.track.img : ""
                size: 300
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
                    if (dx < -70 || dx > 70)
                        Haptic.play("confirm");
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

        // Title, artists, like
        Item {
            width: parent.width
            height: 56

            Column {
                anchors.left: parent.left
                anchors.right: heart.left
                anchors.rightMargin: 8
                anchors.verticalCenter: parent.verticalCenter
                spacing: 2

                Text {
                    width: parent.width
                    elide: Text.ElideRight
                    color: "#ffffff"
                    font.family: platformStyle.fontFamilyRegular
                    font.pixelSize: 24
                    font.bold: true
                    text: page.track ? page.track.name : ""
                }

                Text {
                    width: parent.width
                    elide: Text.ElideRight
                    color: platformStyle.colorNormalMid
                    font.family: platformStyle.fontFamilyRegular
                    font.pixelSize: platformStyle.fontSizeMedium
                    text: page.track ? (page.local && page.track.album ? page.track.artists + " · " + page.track.album
                                                                       : page.track.artists) : ""

                    MouseArea {
                        anchors.fill: parent
                        enabled: page.track && page.track.artist_id !== ""
                        onClicked: page.store.open({kind: "artist", uri: "spotify:artist:" + page.track.artist_id,
                                                    name: page.track.artists, img: ""})
                    }
                }
            }

            IconButton {
                id: heart
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                source: page.saved ? "../images/heart_on.png" : "../images/heart.png"
                visible: !page.local
                enabled: page.track && page.track.kind === "track"
                onClicked: page.toggleSaved()
            }
        }

        // Position
        Column {
            width: parent.width
            spacing: 0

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
                    color: platformStyle.colorNormalMid
                    font.family: platformStyle.fontFamilyRegular
                    font.pixelSize: platformStyle.fontSizeSmall - 2
                    text: Util.formatTime(scrubber.shown)
                }

                Text {
                    anchors.right: parent.right
                    color: platformStyle.colorNormalMid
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

            IconButton {
                anchors.left: parent.left
                anchors.verticalCenter: parent.verticalCenter
                source: page.store.shuffle ? "../images/shuffle_on.png" : "../images/shuffle.png"
                onClicked: page.store.command("shuffle", {on: !page.store.shuffle})
            }

            IconButton {
                anchors.right: playPause.left
                anchors.rightMargin: 14
                anchors.verticalCenter: parent.verticalCenter
                source: "../images/prev.png"
                onClicked: page.store.skip(-1)
            }

            Item {
                id: playPause
                anchors.centerIn: parent
                width: 76
                height: 76

                IconButton {
                    anchors.fill: parent
                    visible: !page.waiting
                    source: page.store.playing ? "../images/big_pause.png" : "../images/big_play.png"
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
                onClicked: page.store.skip(1)
            }

            IconButton {
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                source: page.store.repeat === "track" ? "../images/repeat_one.png"
                        : page.store.repeat === "context" ? "../images/repeat_on.png"
                        : "../images/repeat.png"
                onClicked: page.cycleRepeat()
            }
        }

        // Volume of whatever device is playing; the side keys do the same.
        Item {
            width: parent.width
            height: 36
            visible: (page.store.device !== null || page.local) && page.store.volume >= 0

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
