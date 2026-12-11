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
            platformInverted: skin.light
            iconSource: "toolbar-back"
            onClicked: page.backRequested()
        }
        ButtonRow {
            TabButton {
                platformInverted: skin.light
                iconSource: "toolbar-home"
                tab: homeTab
            }
            TabButton {
                platformInverted: skin.light
                iconSource: "toolbar-search"
                tab: searchTab
            }
            TabButton {
                platformInverted: skin.light
                iconSource: "toolbar-list"
                tab: libraryTab
            }
        }
        ToolButton {
            platformInverted: skin.light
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
        platformInverted: skin.light
        id: menu
        content: MenuLayout {
            MenuItem {
                platformInverted: skin.light
                text: "Devices"
                onClicked: page.store.navigate("Devices", {})
            }
            MenuItem {
                platformInverted: skin.light
                text: "Queue"
                onClicked: page.store.navigate("Queue", {})
            }
            MenuItem {
                platformInverted: skin.light
                text: "Settings"
                onClicked: page.store.navigate("Settings", {})
            }
            MenuItem {
                platformInverted: skin.light
                text: "Exit"
                onClicked: page.exitRequested()
            }
        }
    }
}
