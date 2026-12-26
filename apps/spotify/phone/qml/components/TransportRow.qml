// Shuffle, previous, play/pause (a spinner while waiting), next and repeat.
// Split out of NowPlayingPage (S9).
import QtQuick 1.1
import com.nokia.symbian 1.1

Item {
    id: root
    property Item store
    property bool waiting: false
    signal repeatClicked()
    height: 76

    IconButton {
        anchors.left: parent.left
        anchors.verticalCenter: parent.verticalCenter
        source: root.store.shuffle ? "../images/shuffle_on.png" : "../images/shuffle.png"
        haptic: root.store.shuffle ? "toggleOff" : "toggleOn"
        onClicked: root.store.command("shuffle", {"on": !root.store.shuffle})
    }

    IconButton {
        anchors.right: playPause.left
        anchors.rightMargin: 14
        anchors.verticalCenter: parent.verticalCenter
        source: "../images/prev.png"
        haptic: "skipPrev"
        onClicked: root.store.skip(-1)
    }

    Item {
        id: playPause
        anchors.centerIn: parent
        width: 76
        height: 76
        scale: bigPlay.pressed ? 0.9 : 1
        Behavior on scale {
            enabled: !root.store.liteMode
            SpringAnimation { spring: 4; damping: 0.25; epsilon: 0.002 }
        }

        IconButton {
            id: bigPlay
            anchors.fill: parent
            pressScale: 1
            visible: !root.waiting
            source: root.store.playing ? "../images/big_pause.png" : "../images/big_play.png"
            haptic: root.store.playing ? "pause" : "resume"
            onClicked: root.store.togglePlay()
        }

        BusyIndicator {
            anchors.centerIn: parent
            width: 56
            height: 56
            running: root.waiting
            visible: root.waiting
        }

        MouseArea {
            anchors.fill: parent
            enabled: root.waiting
            onClicked: root.store.togglePlay()
        }
    }

    IconButton {
        anchors.left: playPause.right
        anchors.leftMargin: 14
        anchors.verticalCenter: parent.verticalCenter
        source: "../images/next.png"
        haptic: "skipNext"
        onClicked: root.store.skip(1)
    }

    IconButton {
        anchors.right: parent.right
        anchors.verticalCenter: parent.verticalCenter
        source: root.store.repeat === "track" ? "../images/repeat_one.png"
                : root.store.repeat === "context" ? "../images/repeat_on.png"
                : "../images/repeat.png"
        // Off → all → one → off: only the last step turns it off.
        haptic: root.store.repeat === "track" ? "toggleOff" : "toggleOn"
        onClicked: root.repeatClicked()
    }
}
