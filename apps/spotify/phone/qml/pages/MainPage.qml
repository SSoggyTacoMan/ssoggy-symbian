// The root page: Home, Search and Library tabs.
import QtQuick 1.1
import com.nokia.symbian 1.1
import "../components"

Page {
    id: page
    property Item store
    property bool showMiniPlayer: true
    signal exitRequested()
    // Back on the root page: main.qml decides between background and exit.
    signal backRequested()

    orientationLock: PageOrientation.LockPortrait

    tools: ToolBarLayout {
        ToolButton {
            iconSource: "toolbar-back"
            onClicked: page.backRequested()
        }
        ButtonRow {
            TabButton {
                iconSource: "toolbar-home"
                tab: homeTab
            }
            TabButton {
                iconSource: "toolbar-search"
                tab: searchTab
            }
            TabButton {
                iconSource: "toolbar-list"
                tab: libraryTab
            }
        }
        ToolButton {
            iconSource: "toolbar-menu"
            onClicked: menu.open()
        }
    }

    TabGroup {
        id: tabs
        anchors.fill: parent
        anchors.bottomMargin: page.store.barSpace
        currentTab: homeTab

        HomeTab {
            id: homeTab
            store: page.store
        }
        SearchTab {
            id: searchTab
            store: page.store
        }
        LibraryTab {
            id: libraryTab
            store: page.store
        }
    }

    Menu {
        id: menu
        content: MenuLayout {
            MenuItem {
                text: "Devices"
                onClicked: page.store.navigate("Devices", {})
            }
            MenuItem {
                text: "Queue"
                onClicked: page.store.navigate("Queue", {})
            }
            MenuItem {
                text: "Settings"
                onClicked: page.store.navigate("Settings", {})
            }
            MenuItem {
                text: "Exit"
                onClicked: page.exitRequested()
            }
        }
    }
}
