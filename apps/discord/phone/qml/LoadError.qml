// Shown instead of a white screen when main.qml fails to load. Plain QtQuick 1.0 only, no
// app components: whatever broke main.qml must not break this page too. main.cpp also
// writes the same text to Data\Symbiscord\startup.log.
import QtQuick 1.0

Rectangle {
    id: page
    width: 360
    height: 640
    color: "#313338"

    Flickable {
        anchors.fill: parent
        anchors.margins: 12
        contentHeight: body.height
        clip: true

        Column {
            id: body
            width: parent.width
            spacing: 10

            Text {
                width: parent.width
                text: "Symbiscord couldn't start"
                color: "#ffffff"
                font.pixelSize: 24
                font.bold: true
                wrapMode: Text.WordWrap
            }
            Text {
                width: parent.width
                textFormat: Text.PlainText
                text: startupLogPath !== ""
                      ? "Please send the log at " + startupLogPath + "."
                      : "The startup log couldn't be saved. Please send the error details below."
                color: "#b5bac1"
                font.pixelSize: 16
                wrapMode: Text.WordWrap
            }
            Text {
                width: parent.width
                text: loadErrors
                color: "#f23f43"
                font.pixelSize: 14
                wrapMode: Text.WrapAnywhere
            }
            Rectangle {
                width: parent.width
                height: 56
                radius: 4
                color: "#5865f2"
                Text {
                    anchors.centerIn: parent
                    text: "Close"
                    color: "#ffffff"
                    font.pixelSize: 18
                }
                MouseArea {
                    anchors.fill: parent
                    onClicked: Qt.quit()
                }
            }
        }
    }
}
