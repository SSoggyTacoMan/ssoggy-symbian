// One article in a list. The most repeated item in the app, so it stays flat: no Loader, clip,
// timer, animation or picture from the network, and a fixed height.
import QtQuick 1.1
import "../js/theme.js" as T

Rectangle {
    id: row
    property bool showFeed: true
    signal opened(int entryId)
    signal starTapped(int entryId, bool on)

    width: ListView.view ? ListView.view.width : 360
    height: 116
    color: mouse.pressed ? T.pressed : T.bg

    Rectangle { visible: model.unread; x: 0; y: 10; width: 4; height: parent.height - 21; color: T.accent }

    PlainText {
        id: meta
        anchors { left: parent.left; leftMargin: T.pad; right: star.left; top: parent.top; topMargin: 8 }
        text: (row.showFeed ? model.feedTitle + "  ·  " : "") + model.time + (model.hasAudio ? "  ·  podcast" : "")
        color: model.unread ? T.accent : T.text3
        font.pixelSize: T.tiny
    }
    PlainText {
        id: title
        anchors { left: meta.left; right: star.left; top: meta.bottom; topMargin: 2 }
        text: model.title
        wrapMode: Text.WordWrap
        maximumLineCount: 2
        elide: Text.ElideRight
        color: model.unread ? T.text : T.text2
        font.pixelSize: T.normal - 1
        font.bold: model.unread
    }
    PlainText {
        anchors { left: meta.left; right: parent.right; rightMargin: T.pad; top: title.bottom; topMargin: 3 }
        text: model.summary
        wrapMode: Text.WordWrap
        maximumLineCount: title.lineCount > 1 ? 1 : 2
        elide: Text.ElideRight
        color: T.text3
        font.pixelSize: T.tiny + 1
    }
    Rectangle { anchors.bottom: parent.bottom; x: T.pad; width: parent.width - 2 * T.pad; height: 1; color: T.line }
    MouseArea { id: mouse; anchors.fill: parent; onClicked: row.opened(model.eid) }
    IconButton {
        id: star
        anchors { right: parent.right; rightMargin: 2; top: parent.top; topMargin: 2 }
        icon: model.starred ? "star-on.png" : "star.png"
        onClicked: row.starTapped(model.eid, !model.starred)
    }
}
