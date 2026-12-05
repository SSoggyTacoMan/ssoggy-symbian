import QtQuick 1.1
import com.nokia.symbian 1.1
import "js/Util.js" as Util

// Voice note bubble content: play/pause, progress bar, time. First tap downloads (cached afterwards).
Item {
    id: root
    property string msgId: ""
    property bool mine: false
    property bool current: app.voiceId === msgId
    property bool loading: app.voiceLoadingId === msgId
    property bool sending: false   // ours, not on the relay yet: nothing to play from there
    property bool failed: false
    property real progress: 0

    width: 230
    height: 48

    Rectangle {
        id: button
        width: 40
        height: 40
        radius: 20
        smooth: true
        anchors { left: parent.left; verticalCenter: parent.verticalCenter }
        color: root.mine ? "#0A8A6E" : app.green
        opacity: root.sending ? 0.5 : 1

        Image {
            anchors.centerIn: parent
            visible: !root.loading
            source: root.current && app.voicePlaying ? "../images/pause.png" : "../images/play.png"
        }
        BusyIndicator {
            anchors.centerIn: parent
            width: 26
            height: 26
            running: root.loading
            visible: root.loading
        }
        MouseArea {
            anchors.fill: parent
            anchors.margins: -6
            enabled: !root.sending
            onClicked: app.toggleVoice(root.msgId)
        }
    }

    Rectangle {
        id: track
        anchors {
            left: button.right; leftMargin: platformStyle.paddingMedium
            right: parent.right; rightMargin: platformStyle.paddingSmall
            verticalCenter: parent.verticalCenter; verticalCenterOffset: -6
        }
        height: 4
        radius: 2
        color: Qt.rgba(1, 1, 1, 0.25)

        Rectangle {
            height: parent.height
            radius: 2
            color: root.mine ? "white" : app.green
            width: root.sending ? parent.width * root.progress
                 : root.current && app.voiceDuration > 0
                   ? parent.width * Math.min(1, app.voicePosition / app.voiceDuration) : 0
        }
    }

    Text {
        anchors { left: track.left; top: track.bottom; topMargin: 6 }
        text: root.failed ? "Not sent - tap to retry"
            : root.sending ? "Sending..."
            : root.current ? Util.duration(app.voicePosition) + " / " + Util.duration(app.voiceDuration)
            : (root.loading ? "Loading..." : "Voice message")
        color: root.mine ? "#DDEFEA" : platformStyle.colorNormalMid
        font.family: platformStyle.fontFamilyRegular
        font.pixelSize: platformStyle.fontSizeSmall
    }
}
