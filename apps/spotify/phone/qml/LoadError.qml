// Shown by the shell when the UI itself fails to load, instead of a blank
// screen. Plain QtQuick only, so it works even if the Belle components don't.
import QtQuick 1.1

Rectangle {
    color: "black"

    Flickable {
        anchors.fill: parent
        anchors.margins: 16
        contentHeight: column.height
        clip: true

        Column {
            id: column
            width: parent.width
            spacing: 12

            Text {
                width: parent.width
                color: "white"
                font.pixelSize: 26
                font.bold: true
                wrapMode: Text.WordWrap
                text: "Symspot couldn't start its screen"
            }
            Text {
                width: parent.width
                color: "#b3b3b3"
                font.pixelSize: 18
                wrapMode: Text.WordWrap
                text: devMode
                      ? "Developer mode loads the screens from " + loadSource
                        + ". Check that the relay is running, or delete E:\\Data\\Symspot\\dev.txt."
                      : "Please report this, with the text below."
            }
            Text {
                width: parent.width
                color: "#ff8a80"
                font.pixelSize: 16
                wrapMode: Text.WrapAnywhere
                text: loadErrors
            }
            Rectangle {
                width: 160; height: 56; radius: 28
                color: "#1db954"
                Text { anchors.centerIn: parent; text: "Close"; color: "white"; font.pixelSize: 20; font.bold: true }
                MouseArea { anchors.fill: parent; onClicked: Qt.quit() }
            }
        }
    }
}
