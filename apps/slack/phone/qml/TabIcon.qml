// One of Home's four tabs, hosted in the Belle toolbar: a white glyph when it is the open
// tab, grey otherwise, with an unread dot or mention count tucked into the corner.
import QtQuick 1.1
import com.nokia.symbian 1.1
import "js/theme.js" as T

ToolButton {
    platformInverted: T.isLight
    id: tb
    property string name: "home"
    property string current: ""
    property int mentions: 0
    property bool dot: false
    property bool on: current === name

    flat: true
    iconSource: Qt.resolvedUrl(T.icon("tab-" + name + (on ? "-on" : "")))

    // Slack's selected-tab mark, a short bar under the open tab.
    Rectangle {
        visible: tb.on
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.bottom: parent.bottom; anchors.bottomMargin: 2
        width: 22; height: 3; radius: 1
        color: T.textBright
    }
    Badge {
        x: parent.width / 2 + 6
        y: tb.mentions > 0 ? 4 : 9
        mentions: tb.mentions
        unread: tb.mentions === 0 && tb.dot && !tb.on
    }
}
