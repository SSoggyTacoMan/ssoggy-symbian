// Slack's green call-to-action, full width, 52 px. `subtle` gives the outlined variant.
import QtQuick 1.1
import "js/theme.js" as T

Rectangle {
    id: b
    property string text: ""
    property bool subtle: false
    property bool busy: false
    signal clicked

    width: parent ? parent.width : 300
    height: 52
    radius: 8
    smooth: true
    color: b.subtle ? (mouse.pressed ? T.pressed : "transparent")
                    : !b.enabled ? T.elevated : (mouse.pressed ? T.greenDeep : "#148567")
    border.width: b.subtle ? 1 : 0
    border.color: T.lineStrong
    opacity: b.enabled || b.subtle ? 1 : 0.8

    Text {
        anchors.centerIn: parent
        textFormat: Text.PlainText
        text: b.text
        color: b.subtle ? T.textBright : (b.enabled ? "white" : T.text3)
        font.pixelSize: T.fontSmall + 1
        font.bold: true
    }
    MouseArea { id: mouse; anchors.fill: parent; enabled: b.enabled && !b.busy; onClicked: b.clicked() }
}
