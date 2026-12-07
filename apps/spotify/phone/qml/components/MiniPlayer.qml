// The bar above the toolbar on every page: what's playing, play/pause,
// a thin progress line. Tap opens Now Playing; swipe sideways to skip.
import QtQuick 1.1
import com.nokia.symbian 1.1
import "../js/haptic.js" as Haptic

Rectangle {
    id: bar
    property Item store
    signal clicked()

    height: 64
    // A hint of green while the music plays on this phone.
    color: store.phoneIsPlayer ? "#1c2621" : "#202020"

    property bool waiting: store.phoneIsPlayer && store.playing
                           && (store.audioStatus === "connecting" || store.audioStatus === "buffering")
    property bool elsewhere: store.device !== null && !store.phoneIsPlayer

    // Sideways movement of the song info while you swipe or skip.
    property real slide: 0
    property bool snapping: false
    property string skipFrom: ""
    Behavior on slide {
        enabled: !swipeArea.pressed && !bar.snapping
        NumberAnimation { duration: 200; easing.type: Easing.OutCubic }
    }

    Connections {
        target: bar.store
        // The new song: slide it in from the side the old one left by.
        onTrackUriChanged: {
            if (bar.slide !== 0 && !swipeArea.pressed) {
                bar.snapping = true;
                bar.slide = bar.slide < 0 ? 60 : -60;
                bar.snapping = false;
                bar.slide = 0;
            }
        }
        onSkipDirChanged: {
            if (bar.store.skipDir === 0 && !swipeArea.pressed && bar.store.trackUri === bar.skipFrom)
                bar.slide = 0;
        }
    }

    Rectangle {
        anchors.top: parent.top
        width: parent.width
        height: 1
        color: "#333333"
    }

    Rectangle {
        anchors.top: parent.top
        height: 2
        color: "#1db954"
        width: store.durationMs > 0 ? parent.width * Math.min(1, store.positionMs / store.durationMs) : 0
    }

    Item {
        id: content
        anchors.fill: parent
        anchors.leftMargin: 8 + bar.slide
        anchors.rightMargin: 4 - bar.slide
        opacity: 1 - Math.min(0.8, Math.abs(bar.slide) / 160)

        Cover {
            id: cover
            width: 48
            height: 48
            anchors.verticalCenter: parent.verticalCenter
            store: bar.store
            url: store.track ? store.track.img : ""
            size: 96
        }

        Column {
            anchors.left: cover.right
            anchors.leftMargin: 10
            anchors.right: button.left
            anchors.rightMargin: 4
            anchors.verticalCenter: parent.verticalCenter
            spacing: 2

            Text {
                width: parent.width
                elide: Text.ElideRight
                color: platformStyle.colorNormalLight
                font.family: platformStyle.fontFamilyRegular
                font.pixelSize: platformStyle.fontSizeMedium
                font.bold: true
                text: store.track ? store.track.name : ""
            }

            Row {
                width: parent.width
                spacing: 4

                ExplicitBadge {
                    id: miniBadge
                    anchors.verticalCenter: parent.verticalCenter
                    visible: !bar.elsewhere && store.track !== null && !!store.track.explicit
                    size: 15
                }

                Image {
                    id: phoneIcon
                    width: 18
                    height: 18
                    anchors.verticalCenter: parent.verticalCenter
                    smooth: true
                    visible: store.phoneIsPlayer
                    source: "../images/devices_on.png"
                }

                Text {
                    width: parent.width - (phoneIcon.visible ? phoneIcon.width + parent.spacing : 0)
                           - (miniBadge.visible ? miniBadge.width + parent.spacing : 0)
                    elide: Text.ElideRight
                    color: bar.elsewhere ? "#1db954" : platformStyle.colorNormalMid
                    font.family: platformStyle.fontFamilyRegular
                    font.pixelSize: platformStyle.fontSizeSmall
                    text: bar.elsewhere ? "Playing on " + store.device.name
                                        : (store.track ? store.track.artists : "")
                }
            }
        }

        IconButton {
            id: button
            anchors.right: parent.right
            anchors.verticalCenter: parent.verticalCenter
            visible: !bar.waiting
            source: store.playing ? "../images/pause.png" : "../images/play.png"
            haptic: store.playing ? "pause" : "resume"
            onClicked: store.togglePlay()
        }

        BusyIndicator {
            anchors.centerIn: button
            width: 32
            height: 32
            running: bar.waiting
            visible: bar.waiting
        }
    }

    // Tap: open Now Playing. Swipe left/right: next/previous song.
    MouseArea {
        id: swipeArea
        anchors.fill: parent
        anchors.rightMargin: button.width + 4
        property int startX: 0
        property bool swiped: false
        onPressed: { startX = mouse.x; swiped = false; }
        onPositionChanged: bar.slide = Math.max(-90, Math.min(90, (mouse.x - startX) / 1.5))
        onReleased: {
            var dx = mouse.x - startX;
            if (dx > 70 && bar.store.positionMs > 3000) {
                swiped = true;            // "previous" restarts this song
                bar.slide = 0;
                Haptic.play("skipPrev");
                bar.store.skip(-1);
            } else if (dx < -70 || dx > 70) {
                swiped = true;
                bar.skipFrom = bar.store.trackUri;
                bar.slide = dx < 0 ? -140 : 140;   // off it goes, faded
                Haptic.play(dx < 0 ? "skipNext" : "skipPrev");
                bar.store.skip(dx < 0 ? 1 : -1);
            } else {
                bar.slide = 0;
            }
        }
        onCanceled: bar.slide = 0
        onClicked: {
            if (!swiped) {
                Haptic.play("tap");
                bar.clicked();
            }
        }
    }
}
