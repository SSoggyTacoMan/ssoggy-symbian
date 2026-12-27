import QtQuick 1.1
import "js/format.js" as Format
import "js/strings.js" as Strings

// The top of every page: a title, one line below it, and icon buttons on the right. While the data on
// screen is old, that line says so.
Item {
    id: bar
    property string title: ""
    property string sub: ""
    property bool stale: false
    property string updatedAt: ""
    property int titleSize: ui.large
    default property alias actions: row.data
    width: parent ? parent.width : 360
    height: line.text !== "" ? 70 : 58

    Txt {
        x: ui.margin
        y: line.text !== "" ? 7 : 0
        width: parent.width - ui.margin - row.width - 8
        height: line.text !== "" ? 34 : 54
        verticalAlignment: Text.AlignVCenter
        text: bar.title
        font.pixelSize: bar.titleSize
        font.bold: true
    }
    Txt {
        id: line
        x: ui.margin
        y: 40
        width: parent.width - ui.margin * 2
        text: app.refreshing && (bar.stale || bar.sub !== "") ? Strings.refreshing : (bar.stale ? Format.staleLabel(bar.updatedAt, app.nowIso) : bar.sub)
        color: bar.stale ? ui.warn : ui.sub
        font.pixelSize: ui.small
    }
    Row {
        id: row
        anchors { right: parent.right; rightMargin: 2 }
        y: 3
    }
}
