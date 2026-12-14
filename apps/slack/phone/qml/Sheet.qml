// A bottom sheet over the page (Slack's long-press and picker surfaces): dims what is
// behind it, slides up from the bottom, closes on a tap outside. Content goes inside.
import QtQuick 1.1
import com.nokia.symbian 1.1
import "js/theme.js" as T

Item {
    id: sheet
    default property alias content: holder.children
    property bool shown: false
    property string title: ""
    property int lift: 0                    // the split-screen keyboard's height: sit above it
    property bool lite: false               // lite mode: no slide/fade (set from client.liteMode)
    // The most height the panel may take. Content taller than this scrolls inside the sheet
    // (a 360x360 screen, or the keyboard up); content can size itself to it (ReactionPicker).
    property int room: sheet.height - 40 - sheet.lift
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
        Behavior on opacity { enabled: !sheet.lite; NumberAnimation { duration: 150 } }
        MouseArea { anchors.fill: parent; enabled: sheet.shown; onClicked: sheet.close() }
    }

    Rectangle {
        id: panel
        width: parent.width
        height: Math.min(sheet.room, col.height + 8)
        y: sheet.shown ? sheet.height - height + 12 - sheet.lift : sheet.height
        Behavior on y { enabled: !sheet.lite; NumberAnimation { duration: 170; easing.type: Easing.OutQuad } }
        radius: 12
        smooth: true
        color: T.container
        MouseArea { anchors.fill: parent }       // taps on the panel don't close it

        // Scrolls only when the content doesn't fit. Not a list delegate: clip is fine.
        Flickable {
            id: body
            width: parent.width
            height: parent.height - 8           // the panel is col + 8 when everything fits
            contentWidth: width
            contentHeight: col.height
            flickableDirection: Flickable.VerticalFlick
            interactive: col.height > height
            clip: interactive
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
        ScrollDecorator { platformInverted: T.isLight; flickableItem: body; visible: body.interactive }
    }
}
