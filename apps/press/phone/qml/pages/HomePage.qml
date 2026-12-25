// The four tabs. All of them exist from the start; only the open one is visible.
import QtQuick 1.1
import com.nokia.symbian 1.1
import "../components"
import "../js/strings.js" as S
import "../js/theme.js" as T

Page {
    id: page
    property variant client
    property variant app
    property string tab: "today"
    objectName: "home"

    // Tapping the open tab goes to its top.
    function openTab(name) {
        if (tab === name) {
            if (name === "today") today.toTop();
            else if (name === "feeds") feeds.toTop();
            else if (name === "starred") starred.toTop();
            return;
        }
        tab = name;
        if (name === "feeds") client.loadFeeds();
        else if (name === "starred") client.loadStarred();
    }

    Rectangle { anchors.fill: parent; color: T.bg }
    TodayTab { id: today; anchors.fill: parent; client: page.client; app: page.app; visible: page.tab === "today" }
    FeedsTab { id: feeds; anchors.fill: parent; client: page.client; app: page.app; visible: page.tab === "feeds" }
    StarredTab { id: starred; anchors.fill: parent; client: page.client; app: page.app; visible: page.tab === "starred" }
    MoreTab { anchors.fill: parent; client: page.client; app: page.app; visible: page.tab === "more" }

    tools: ToolBarLayout {
        ToolButton { iconSource: "toolbar-back"; onClicked: Qt.quit() }
        TabIcon { name: "today"; label: S.tabToday; current: page.tab === name; count: page.client ? page.client.unread : 0; onClicked: page.openTab(name) }
        TabIcon { name: "feeds"; label: S.tabFeeds; current: page.tab === name; onClicked: page.openTab(name) }
        TabIcon { name: "starred"; label: S.tabStarred; current: page.tab === name; onClicked: page.openTab(name) }
        TabIcon { name: "more"; label: S.tabMore; current: page.tab === name; onClicked: page.openTab(name) }
    }
}
