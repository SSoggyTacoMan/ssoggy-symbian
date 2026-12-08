// A small grey caps-free heading between groups of rows (Slack's style, not shouty).
import QtQuick 1.1
import "js/theme.js" as T

Item {
    property alias text: label.text
    width: parent ? parent.width : 360
    height: 40
    Text {
        id: label
        x: T.pad + 2
        anchors.bottom: parent.bottom; anchors.bottomMargin: 6
        textFormat: Text.PlainText
        color: T.text2
        font.pixelSize: T.fontTiny
        font.bold: true
    }
}
