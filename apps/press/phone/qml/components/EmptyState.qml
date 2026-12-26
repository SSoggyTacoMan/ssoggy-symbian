// What an empty list says, with at most two buttons.
import QtQuick 1.1
import "../js/theme.js" as T

Column {
    id: e
    property string title: ""
    property string text: ""
    property string action: ""
    property string secondary: ""
    signal clicked
    signal secondaryClicked

    width: 290
    spacing: 10
    PlainText {
        width: parent.width
        horizontalAlignment: Text.AlignHCenter
        wrapMode: Text.WordWrap
        text: e.title
        font.bold: true
    }
    PlainText {
        width: parent.width
        horizontalAlignment: Text.AlignHCenter
        wrapMode: Text.WordWrap
        visible: text !== ""
        text: e.text
        color: T.text2
        font.pixelSize: T.small
    }
    PushButton {
        visible: e.action !== ""
        anchors.horizontalCenter: parent.horizontalCenter
        width: parent.width
        text: e.action
        onClicked: e.clicked()
    }
    PushButton {
        visible: e.secondary !== ""
        anchors.horizontalCenter: parent.horizontalCenter
        width: parent.width
        quiet: true
        text: e.secondary
        onClicked: e.secondaryClicked()
    }
}
