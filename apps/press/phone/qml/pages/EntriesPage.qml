// The articles of one feed.
import QtQuick 1.1
import com.nokia.symbian 1.1
import "../components"
import "../js/strings.js" as S
import "../js/theme.js" as T

Page {
    id: page
    property variant client
    property variant app
    property string feedTitle: ""
    objectName: "entries"

    Rectangle { anchors.fill: parent; color: T.bg }
    Header { id: header; title: page.feedTitle; detail: page.client && page.client.offline ? S.offline : ""; onClicked: list.positionViewAtBeginning() }
    EntryList {
        id: list
        anchors { left: parent.left; right: parent.right; top: header.bottom; bottom: parent.bottom }
        client: page.client
        app: page.app
        name: "feed"
        showFeed: false
        model: page.client ? page.client.entriesModel : null
    }
    EmptyState {
        anchors.centerIn: list
        visible: page.client ? page.client.entriesModel.count === 0 : false
        title: page.client && page.client.feedLoading ? S.loading : (page.client && page.client.offline ? S.offlineEmpty : S.noEntries)
    }

    tools: ToolBarLayout {
        ToolButton { iconSource: "toolbar-back"; onClicked: page.app.pop() }
        ToolButton { iconSource: "toolbar-refresh"; onClicked: { page.client.refreshFeed(page.client.feedId); refetch.restart(); } }
        ToolButton {
            iconSource: Qt.resolvedUrl("../images/all-read.png")
            onClicked: page.app.confirm(S.allRead, S.allReadAsk, S.yes, function () { page.client.markAll("feed"); })
        }
    }
    Timer { id: refetch; interval: 3000; onTriggered: page.client.openFeed(page.client.feedId) }
}
