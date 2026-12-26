// A list of articles with a heading per day. Used by Vandaag, Sterren, one feed, and search.
import QtQuick 1.1
import com.nokia.symbian 1.1
import "../js/theme.js" as T

ListView {
    id: list
    property variant client
    property variant app
    property string name: "unread"      // which list of Client.qml this is, for "Volgende ongelezen"
    property bool showFeed: true
    property bool showDays: true

    clip: true
    cacheBuffer: 232                    // two rows: more keeps text layouts the phone has no memory for
    section.property: list.showDays ? "day" : ""
    section.criteria: ViewSection.FullString
    section.delegate: Rectangle {
        width: list.width
        height: 30
        color: T.card
        PlainText {
            anchors { left: parent.left; leftMargin: T.pad; verticalCenter: parent.verticalCenter }
            text: section
            color: T.text2
            font.pixelSize: T.tiny
            font.bold: true
        }
    }
    delegate: EntryRow {
        showFeed: list.showFeed
        onOpened: list.app.openEntry(entryId, list.name)
        onStarTapped: list.client.setStarred(entryId, on)
    }
    ScrollDecorator { flickableItem: list }
}
