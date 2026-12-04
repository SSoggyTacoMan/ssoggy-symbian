// The bar above the toolbar on every page: what's playing, play/pause,
// a thin progress line. Tap opens Now Playing; swipe sideways to skip.
import QtQuick 1.1
import com.nokia.symbian 1.1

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
        anchors.leftMargin: 8
        anchors.rightMargin: 4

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
        anchors.fill: parent
        anchors.rightMargin: button.width + 4
        property int startX: 0
        property bool swiped: false
        onPressed: { startX = mouse.x; swiped = false; }
        onPositionChanged: {
            var dx = mouse.x - startX;
            content.anchors.leftMargin = 8 + Math.max(-60, Math.min(60, dx / 2));
        }
        onReleased: {
            var dx = mouse.x - startX;
            content.anchors.leftMargin = 8;
            if (dx < -70) {
                swiped = true;
                store.command("next");
            } else if (dx > 70) {
                swiped = true;
                store.command("prev");
            }
        }
        onCanceled: content.anchors.leftMargin = 8
        onClicked: if (!swiped) bar.clicked()
    }
}
