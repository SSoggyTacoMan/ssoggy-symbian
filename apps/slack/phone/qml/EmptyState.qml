// A calm centred message for empty or failed views: optional glyph, a title, one line of
// help, and up to two actions. Never a dialog.
import QtQuick 1.1
import "js/theme.js" as T

Column {
    id: es
    property string icon: ""
    property string title: ""
    property string text: ""
    property string action: ""
    property string secondary: ""
    signal actionClicked
    signal secondaryClicked

    width: 300
    spacing: 10

    Image {
        visible: es.icon !== ""
        anchors.horizontalCenter: parent.horizontalCenter
        source: es.icon
        sourceSize.width: 64; sourceSize.height: 64
        asynchronous: true
        smooth: true
    }
    Item { width: 1; height: es.icon !== "" ? 4 : 0 }
    Text {
        width: parent.width
        horizontalAlignment: Text.AlignHCenter
        textFormat: Text.PlainText
        text: es.title
        wrapMode: Text.Wrap
        color: T.textBright
        font.pixelSize: T.fontNormal
        font.bold: true
    }
    Text {
        visible: es.text !== ""
        width: parent.width
        horizontalAlignment: Text.AlignHCenter
        textFormat: Text.PlainText
        text: es.text
        wrapMode: Text.Wrap
        color: T.text2
        font.pixelSize: T.fontSmall
    }
    Item { width: 1; height: es.action !== "" ? 6 : 0 }
    // The app's own buttons (green, then outlined), as on Sign-in and Setup.
    PrimaryButton {
        visible: es.action !== ""
        anchors.horizontalCenter: parent.horizontalCenter
        width: 240
        height: visible ? 48 : 0
        text: es.action
        onClicked: es.actionClicked()
    }
    PrimaryButton {
        visible: es.secondary !== ""
        anchors.horizontalCenter: parent.horizontalCenter
        width: 240
        height: visible ? 48 : 0
        subtle: true
        text: es.secondary
        onClicked: es.secondaryClicked()
    }
}
