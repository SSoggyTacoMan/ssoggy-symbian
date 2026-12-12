import QtQuick 1.1
import com.nokia.symbian 1.1
import "js/Util.js" as Util
import "js/Store.js" as Store

// The bar at the bottom of a chat: attach, the text box, the recording row and the send/mic button.
// It owns no chat state: the page reads and writes field.text and answers the signals.
//
// Voice notes (W7): hold the mic to record and let go to send; while holding, slide left to cancel or
// up to lock the recording on. A short tap starts a locked recording (tap again to send), as before.
// With "Preview voice notes" on in Settings, a finished note waits in a preview row: play, discard, send.
Rectangle {
    id: bar

    property alias field: area          // the TextArea (ChatPage keeps calling it "composer")
    property bool recording: false      // recorder.recording
    property int recordedMs: 0          // recorder.duration
    property bool canRecord: true       // the account is ready
    property bool hasText: area.text.replace(/\s+/g, "") !== ""
    property bool holding: false        // the finger is on the mic and recording
    property bool locked: true          // recording carries on without the finger
    property real slide: 0              // how far left the held finger is (<= 0), for the cancel hint
    property bool previewing: false     // a finished note waits to be played back or sent
    property int previewMs: 0
    property bool previewPlaying: false
    // Empty box: the button records a voice note. While recording: it stops and sends.
    property string mode: previewing ? "preview" : (recording ? "stop" : (hasText ? "send" : "mic"))

    signal attachClicked()
    signal sendClicked()
    signal micClicked()
    signal stopClicked()
    signal cancelClicked()
    signal edited()
    signal previewPlayClicked()
    signal previewDiscardClicked()
    signal previewSendClicked()

    onRecordingChanged: if (!recording) { holding = false; slide = 0; }

    height: Math.max(60, area.height + 2 * platformStyle.paddingMedium)
    color: Qt.rgba(0, 0, 0, 0.25)

    Item {  // attach a photo
        id: attachButton
        anchors { left: parent.left; verticalCenter: parent.verticalCenter }
        width: 46
        height: 48
        visible: !bar.recording && !bar.previewing
        Image { anchors.centerIn: parent; source: "../images/attach.png" }
        MouseArea { anchors.fill: parent; onClicked: bar.attachClicked() }
    }

    TextArea {
        id: area
        anchors {
            left: attachButton.right
            right: sendButton.left; rightMargin: platformStyle.paddingMedium
            verticalCenter: parent.verticalCenter
        }
        height: Math.min(Math.max(implicitHeight, 46), 130)
        placeholderText: "Message"
        visible: !bar.recording && !bar.previewing
        onTextChanged: bar.edited()
    }

    Item {  // recording: cancel, red dot, running time
        id: recordingRow
        anchors { left: parent.left; right: sendButton.left; top: parent.top; bottom: parent.bottom }
        visible: bar.recording

        Item {
            id: cancelRec
            anchors { left: parent.left; verticalCenter: parent.verticalCenter }
            width: 52
            height: 48
            opacity: bar.holding ? 0 : 1
            Image { anchors.centerIn: parent; source: "../images/close.png" }
            MouseArea { anchors.fill: parent; enabled: !bar.holding; onClicked: bar.cancelClicked() }
        }
        Rectangle {
            id: recDot
            anchors { left: cancelRec.right; leftMargin: platformStyle.paddingMedium; verticalCenter: parent.verticalCenter }
            width: 12
            height: 12
            radius: 6
            smooth: true
            color: "#E54848"
            SequentialAnimation on opacity {
                running: bar.recording && !Store.liteMode()
                loops: Animation.Infinite
                NumberAnimation { to: 0.2; duration: 600 }
                NumberAnimation { to: 1; duration: 600 }
            }
        }
        Text {
            id: recTime
            anchors { left: recDot.right; leftMargin: platformStyle.paddingMedium; verticalCenter: parent.verticalCenter }
            text: Util.duration(bar.recordedMs) + (bar.holding ? "" : "   Recording")
            color: platformStyle.colorNormalLight
            font.family: platformStyle.fontFamilyRegular
            font.pixelSize: platformStyle.fontSizeMedium
        }
        Text {  // held: the way out, following the finger
            anchors { right: parent.right; rightMargin: platformStyle.paddingMedium - bar.slide * 0.5; verticalCenter: parent.verticalCenter }
            visible: bar.holding
            text: "\u25C0 Slide to cancel"
            color: platformStyle.colorNormalMid
            opacity: Math.max(0.3, 1 + bar.slide / 140)
            font.family: platformStyle.fontFamilyRegular
            font.pixelSize: platformStyle.fontSizeSmall
        }
    }

    Item {  // a finished note waiting to be played back (preview), discarded or sent
        id: previewRow
        anchors { left: parent.left; right: sendButton.left; top: parent.top; bottom: parent.bottom }
        visible: bar.previewing

        Item {
            id: discardButton
            anchors { left: parent.left; verticalCenter: parent.verticalCenter }
            width: 52
            height: 48
            Image { anchors.centerIn: parent; source: "../images/close.png" }
            MouseArea { anchors.fill: parent; onClicked: bar.previewDiscardClicked() }
        }
        Rectangle {
            id: playButton
            anchors { left: discardButton.right; verticalCenter: parent.verticalCenter }
            width: 40
            height: 40
            radius: 20
            smooth: true
            color: Qt.rgba(1, 1, 1, 0.12)
            Image { anchors.centerIn: parent; source: bar.previewPlaying ? "../images/pause.png" : "../images/play.png" }
            MouseArea { anchors.fill: parent; anchors.margins: -4; onClicked: bar.previewPlayClicked() }
        }
        Text {
            anchors { left: playButton.right; leftMargin: platformStyle.paddingMedium; verticalCenter: parent.verticalCenter }
            text: "Voice note " + Util.duration(bar.previewMs)
            color: platformStyle.colorNormalLight
            font.family: platformStyle.fontFamilyRegular
            font.pixelSize: platformStyle.fontSizeMedium
        }
    }

    Rectangle {  // held: slide up to here to keep recording without the finger
        id: lockHint
        anchors { horizontalCenter: sendButton.horizontalCenter; bottom: sendButton.top; bottomMargin: 10 }
        visible: bar.holding
        width: 40
        height: 64
        radius: 20
        smooth: true
        color: Qt.rgba(0, 0, 0, 0.6)
        Text {
            anchors.centerIn: parent
            text: "\u25B2\nLock"
            horizontalAlignment: Text.AlignHCenter
            color: "white"
            font.family: platformStyle.fontFamilyRegular
            font.pixelSize: platformStyle.fontSizeSmall - 2
        }
    }

    Rectangle {
        id: sendButton
        anchors { right: parent.right; rightMargin: platformStyle.paddingMedium; verticalCenter: parent.verticalCenter }
        width: 48
        height: 48
        radius: 24
        smooth: true
        color: bar.recording ? "#E54848" : app.green
        Behavior on color { enabled: !Store.liteMode();  ColorAnimation { duration: 150 } }
        scale: sendMouse.pressed ? 0.88 : 1
        Behavior on scale { enabled: !Store.liteMode();  NumberAnimation { duration: 90; easing.type: Easing.OutQuad } }
        Image {  // mic and send cross-fade and turn as the box fills or empties
            anchors.centerIn: parent
            source: "../images/mic.png"
            opacity: bar.mode === "mic" ? 1 : 0
            rotation: bar.mode === "mic" ? 0 : -90
            Behavior on opacity { enabled: !Store.liteMode();  NumberAnimation { duration: 150 } }
            Behavior on rotation { enabled: !Store.liteMode();  NumberAnimation { duration: 180 } }
        }
        Image {
            anchors.centerIn: parent
            anchors.horizontalCenterOffset: 2
            source: "../images/send.png"
            opacity: bar.mode === "mic" ? 0 : 1
            rotation: bar.mode === "mic" ? 90 : 0
            Behavior on opacity { enabled: !Store.liteMode();  NumberAnimation { duration: 150 } }
            Behavior on rotation { enabled: !Store.liteMode();  NumberAnimation { duration: 180 } }
        }
        MouseArea {
            id: sendMouse
            property real px: 0
            property real py: 0
            property bool held: false        // this press started the recording and still owns it
            property bool consumed: false    // the press was a hold: its click does nothing more
            anchors.fill: parent
            anchors.margins: -6
            enabled: bar.canRecord || bar.mode === "send" || bar.mode === "preview" || bar.mode === "stop"
            preventStealing: true           // the chat list must not take a held finger for a scroll
            onPressed: {
                px = mouse.x;
                py = mouse.y;
                held = false;
                consumed = false;
                if (bar.mode === "mic" && bar.canRecord)
                    holdTimer.restart();
            }
            onPositionChanged: {
                if (!held)
                    return;
                bar.slide = Math.min(0, mouse.x - px);
                var g = Util.holdGesture(mouse.x - px, mouse.y - py, 110, 80);
                if (g === "cancel") {
                    sendMouse.endHold();
                    bar.cancelClicked();
                } else if (g === "lock") {
                    sendMouse.endHold();
                    bar.locked = true;
                }
            }
            onReleased: {
                holdTimer.stop();
                if (held) {
                    endHold();
                    bar.stopClicked();   // let go: the note goes (or into the preview)
                }
            }
            onCanceled: {                // the system took the touch: keep the recording, locked
                holdTimer.stop();
                if (held) {
                    endHold();
                    bar.locked = true;
                }
            }
            onClicked: {
                if (consumed) {
                    consumed = false;
                    return;
                }
                if (bar.mode === "send")
                    bar.sendClicked();
                else if (bar.mode === "preview")
                    bar.previewSendClicked();
                else if (bar.mode === "stop")
                    bar.stopClicked();
                else {
                    bar.locked = true;   // a tap: record until the next tap
                    bar.micClicked();
                }
            }
            function endHold() {
                held = false;
                consumed = true;
                bar.holding = false;
                bar.slide = 0;
            }
        }
        Timer {  // held long enough to mean "record while I hold"
            id: holdTimer
            interval: 300
            onTriggered: {
                if (!sendMouse.pressed || bar.mode !== "mic" || !bar.canRecord)
                    return;
                sendMouse.held = true;
                sendMouse.consumed = true;
                bar.locked = false;
                bar.holding = true;
                bar.micClicked();
            }
        }
    }
}
