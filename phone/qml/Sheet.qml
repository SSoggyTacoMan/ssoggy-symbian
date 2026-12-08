// A bottom sheet over the page (Slack's long-press and picker surfaces): dims what is
// behind it, slides up from the bottom, closes on a tap outside. Content goes inside.
import QtQuick 1.1
import "js/theme.js" as T

Item {
    id: sheet
    default property alias content: holder.children
    property bool shown: false
    property string title: ""
    property int lift: 0                    // the split-screen keyboard's height: sit above it
    signal closed

    anchors.fill: parent
    z: 50
    visible: shown || panel.y < sheet.height

    function open() { shown = true; }
    function close() { if (shown) { shown = false; closed(); } }

    Rectangle {
        anchors.fill: parent
        color: "#000000"
        opacity: sheet.shown ? 0.6 : 0
        Behavior on opacity { NumberAnimation { duration: 150 } }
        MouseArea { anchors.fill: parent; enabled: sheet.shown; onClicked: sheet.close() }
    }

    Rectangle {
        id: panel
        width: parent.width
        height: Math.min(sheet.height - 40 - sheet.lift, col.height + 8)
        y: sheet.shown ? sheet.height - height + 12 - sheet.lift : sheet.height
        Behavior on y { NumberAnimation { duration: 170; easing.type: Easing.OutQuad } }
        radius: 12
        smooth: true
        color: T.container
        MouseArea { anchors.fill: parent }       // taps on the panel don't close it

        Column {
            id: col
            width: parent.width
            Item {
                width: parent.width
                height: sheet.title !== "" ? 50 : 18
                Rectangle { anchors.horizontalCenter: parent.horizontalCenter; y: 7; width: 36; height: 4; radius: 2; color: T.lineStrong }
                Text {
                    visible: sheet.title !== ""
                    x: T.pad + 4; y: 20
                    textFormat: Text.PlainText
                    text: sheet.title
                    color: T.textBright
                    font.pixelSize: T.fontNormal - 1
                    font.bold: true
                }
            }
            Column { id: holder; width: parent.width }
            Item { width: 1; height: 12 }
        }
    }
}
