import QtQuick 1.1
import com.nokia.symbian 1.1
import "js/Util.js" as Util

// The bar at the bottom of a chat: attach, the text box, the recording row and the send/mic button.
// It owns no chat state: the page reads and writes field.text and answers the signals.
Rectangle {
    id: bar

    property alias field: area          // the TextArea (ChatPage keeps calling it "composer")
    property bool recording: false      // recorder.recording
    property int recordedMs: 0          // recorder.duration
    property bool canRecord: true       // the account is ready
    property bool hasText: area.text.replace(/\s+/g, "") !== ""
    // Empty box: the button records a voice note. While recording: it stops and sends.
    property string mode: recording ? "stop" : (hasText ? "send" : "mic")

    signal attachClicked()
    signal sendClicked()
    signal micClicked()
    signal stopClicked()
    signal cancelClicked()
    signal edited()

    height: Math.max(60, area.height + 2 * platformStyle.paddingMedium)
    color: Qt.rgba(0, 0, 0, 0.25)

    Item {  // attach a photo
        id: attachButton
        anchors { left: parent.left; verticalCenter: parent.verticalCenter }
        width: 46
        height: 48
        visible: !bar.recording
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
        visible: !bar.recording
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
            Image { anchors.centerIn: parent; source: "../images/close.png" }
            MouseArea { anchors.fill: parent; onClicked: bar.cancelClicked() }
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
                running: bar.recording
                loops: Animation.Infinite
                NumberAnimation { to: 0.2; duration: 600 }
                NumberAnimation { to: 1; duration: 600 }
            }
        }
        Text {
            anchors { left: recDot.right; leftMargin: platformStyle.paddingMedium; verticalCenter: parent.verticalCenter }
            text: Util.duration(bar.recordedMs) + "   Recording"
            color: platformStyle.colorNormalLight
            font.family: platformStyle.fontFamilyRegular
            font.pixelSize: platformStyle.fontSizeMedium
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
        Behavior on color { ColorAnimation { duration: 150 } }
        scale: sendMouse.pressed ? 0.88 : 1
        Behavior on scale { NumberAnimation { duration: 90; easing.type: Easing.OutQuad } }
        Image {  // mic and send cross-fade and turn as the box fills or empties
            anchors.centerIn: parent
            source: "../images/mic.png"
            opacity: bar.mode === "mic" ? 1 : 0
            rotation: bar.mode === "mic" ? 0 : -90
            Behavior on opacity { NumberAnimation { duration: 150 } }
            Behavior on rotation { NumberAnimation { duration: 180 } }
        }
        Image {
            anchors.centerIn: parent
            anchors.horizontalCenterOffset: 2
            source: "../images/send.png"
            opacity: bar.mode === "mic" ? 0 : 1
            rotation: bar.mode === "mic" ? 90 : 0
            Behavior on opacity { NumberAnimation { duration: 150 } }
            Behavior on rotation { NumberAnimation { duration: 180 } }
        }
        MouseArea {
            id: sendMouse
            anchors.fill: parent
            anchors.margins: -6
            enabled: bar.canRecord || bar.mode === "send"
            onClicked: {
                if (bar.mode === "send")
                    bar.sendClicked();
                else if (bar.mode === "stop")
                    bar.stopClicked();
                else
                    bar.micClicked();
            }
        }
    }
}
