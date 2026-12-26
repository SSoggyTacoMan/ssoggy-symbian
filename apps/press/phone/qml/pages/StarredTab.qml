// Sterren: kept articles, readable without a connection.
import QtQuick 1.1
import "../components"
import "../js/strings.js" as S

Item {
    id: tab
    property variant client
    property variant app

    function toTop() { list.positionViewAtBeginning(); }

    Header { id: header; title: S.tabStarred; detail: tab.client && tab.client.offline ? S.offline : ""; onClicked: tab.toTop() }
    EntryList {
        id: list
        anchors { left: parent.left; right: parent.right; top: header.bottom; bottom: parent.bottom }
        client: tab.client
        app: tab.app
        name: "starred"
        showDays: false
        model: tab.client ? tab.client.starredModel : null
    }
    EmptyState {
        anchors.centerIn: list
        visible: tab.client ? tab.client.starredModel.count === 0 : false
        title: S.noStarred
        text: S.noStarredText
    }
}
