// The pill above the toolbar on every page: what's playing, play/pause,
// a thin progress line. Tap opens Now Playing; swipe sideways to skip.
//
// It floats: a rounded pill (radius half its height) with a gap at the sides
// and below, the page showing around it (BitChord's MiniPlayer.kt and
// FloatingBottomBar.kt, flat colour rather than glass).
import QtQuick 1.1
import com.nokia.symbian 1.1
import "../js/haptic.js" as Haptic

Item {
    id: bar
    property Item store
    signal clicked()

    // The pill plus its gap: what pages leave free at the bottom.
    height: 72
    property int gap: 8

    Rectangle {
        id: pill
        anchors.fill: parent
        anchors.leftMargin: bar.gap
        anchors.rightMargin: bar.gap
        anchors.topMargin: 4
        anchors.bottomMargin: bar.gap
        radius: height / 2
        // A hint of green while the music plays on this phone.
        color: store.onPhone ? "#1f2b24" : "#262626"
        border.width: 1
        border.color: "#14ffffff"
    }

    property bool waiting: store.onPhone && store.playing
                           && (store.audioStatus === "connecting" || store.audioStatus === "buffering")
    property bool elsewhere: !store.localMode && store.device !== null && !store.phoneIsPlayer

    // Sideways movement of the song info while you swipe or skip.
    property real slide: 0
    property bool snapping: false
    property string skipFrom: ""
    Behavior on slide {
        enabled: !swipeArea.pressed && !bar.snapping && !bar.store.liteMode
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

    // Progress: a hairline along the pill's foot, kept off its round ends
    // (QML 1.1 can't clip to a rounded shape).
    Rectangle {
        x: pill.x + pill.radius
        y: pill.y + pill.height - 3
        height: 2
        radius: 1
        color: "#1db954"
        property real run: pill.width - 2 * pill.radius
        width: store.durationMs > 0 ? run * Math.min(1, store.positionMs / store.durationMs) : 0
    }

    Item {
        id: content
        anchors.fill: pill
        // Wider at the ends than top and bottom: a pill's round end curves
        // away from the cover's corner (BitChord's MiniPlayer padding note).
        anchors.leftMargin: 10 + bar.slide
        anchors.rightMargin: 8 - bar.slide
        opacity: 1 - Math.min(0.8, Math.abs(bar.slide) / 160)

        Cover {
            id: cover
            width: 44
            height: 44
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
                textFormat: Text.PlainText   // remote string: never auto-detect rich text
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
                    visible: store.onPhone
                    source: "../images/devices_on.png"
                }

                Text {
                    textFormat: Text.PlainText   // remote string: never auto-detect rich text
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
