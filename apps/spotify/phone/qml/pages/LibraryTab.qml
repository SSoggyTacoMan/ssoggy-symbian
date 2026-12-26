// Library: a sliding pill picks Playlists (with Liked Songs first), saved
// Albums, or followed Artists; the list below switches with it. The music
// files on the phone itself always have a row under the pill.
import QtQuick 1.1
import com.nokia.symbian 1.1
import "../components"

Item {
    id: tab
    property Item store

    // What each pill choice lists. Artists page with a cursor (?after=).
    property variant filters: [
        {label: "Playlists", path: "/v1/playlists", cursor: false, empty: "No playlists yet."},
        {label: "Albums", path: "/v1/albums", cursor: false, empty: "No saved albums yet."},
        {label: "Artists", path: "/v1/artists", cursor: true, empty: "You don't follow any artists yet."}
    ]
    property int filter: Math.max(0, Math.min(2, parseInt(settings.value("library/filter", "0"), 10) || 0))
    property variant current: filters[filter]

    // Set the feed's paging before its path: a new path reloads at once.
    function applyFilter() {
        if (!tab.store.paired) {
            feed.path = "";
            return;
        }
        feed.cursor = current.cursor;
        feed.path = current.path;
    }

    function setFilter(i) {
        filter = i;
        settings.setValue("library/filter", "" + i);
        applyFilter();
        list.positionViewAtBeginning();
    }

    Feed {
        id: feed
        store: tab.store
        keepOffline: true
    }

    Component.onCompleted: applyFilter()

    Connections {
        target: tab.store
        onPairedChanged: tab.applyFilter()
        // Back online after showing a saved copy or an error: load it fresh.
        onConnectedChanged: if (tab.store.connected && (feed.note !== "" || feed.error !== "")) feed.reload()
    }

    TopKeeper { id: keeper; view: list }

    ListView {
        id: list
        objectName: "libraryList"
        anchors.fill: parent
        clip: true
        model: feed.model
        cacheBuffer: 400

        property bool pulled: false
        onContentYChanged: if (moving && contentY < -80) pulled = true
        onMovementEnded: {
            if (pulled)
                feed.refresh();
            pulled = false;
        }
        onAtYEndChanged: if (atYEnd) feed.more()

        header: Column {
            width: list.width
            onHeightChanged: keeper.settle()

            Item {
                width: parent.width
                height: 64

                Text {
                    anchors.left: parent.left
                    anchors.leftMargin: platformStyle.paddingLarge
                    anchors.bottom: parent.bottom
                    anchors.bottomMargin: platformStyle.paddingMedium
                    color: platformStyle.colorNormalLight
                    font.family: platformStyle.fontFamilyRegular
                    font.pixelSize: 30
                    font.bold: true
                    text: "Your Library"
                }
            }

            Item {
                width: parent.width
                height: filterPill.height + 2 * platformStyle.paddingMedium

                PillSegmented {
                    id: filterPill
                    x: platformStyle.paddingLarge
                    width: parent.width - 2 * platformStyle.paddingLarge
                    anchors.verticalCenter: parent.verticalCenter
                    model: ["Playlists", "Albums", "Artists"]
                    currentIndex: tab.filter
                    onSelected: tab.setFilter(index)
                }
            }
            SavedNote {
                width: parent.width
                text: feed.note
            }


            MediaRow {
                visible: tab.filter === 0
                store: tab.store
                entry: ({kind: "liked", name: "Liked Songs", sub: "Your saved songs"})
                icon: Qt.resolvedUrl("../images/heart_on.png")
                iconColor: "#2b2560"
                subItemIndicator: true
                onClicked: tab.store.open({kind: "liked"})
            }

            // What you've listened to lately, newest first (BitChord's
            // HistoryScreen); tapping a song plays the rest after it.
            MediaRow {
                visible: tab.filter === 0
                store: tab.store
                entry: ({kind: "link", name: "Recently played", sub: "Songs you listened to lately"})
                icon: Qt.resolvedUrl("../images/recent.png")
                iconColor: "#1f3a2b"
                subItemIndicator: true
                onClicked: tab.store.navigate("List", {title: "Recently played", path: "/v1/history"})
            }
            // Podcasts you follow; each opens its episodes (S6).
            MediaRow {
                visible: tab.filter === 0
                store: tab.store
                entry: ({kind: "link", name: "Podcasts", sub: "Shows you follow"})
                icon: Qt.resolvedUrl("../images/podcast.png")
                iconColor: "#20304a"
                subItemIndicator: true
                onClicked: tab.store.navigate("List", {title: "Podcasts", path: "/v1/shows"})
            }
            MediaRow {
                store: tab.store
                entry: ({kind: "link", name: "On this phone",
                         sub: localLibrary.total > 0 ? localLibrary.total + " songs, no relay needed"
                                                     : "Music files on the N8"})
                icon: Qt.resolvedUrl("../images/devices_on.png")
                iconColor: "#1c3326"
                subItemIndicator: true
                onClicked: tab.store.navigate("Local", {})
            }

            // Minutes and top songs, artists and albums per week, month, year
            // or all time (BitChord's Replay; the relay keeps the log).
            MediaRow {
                visible: tab.filter === 0
                store: tab.store
                entry: ({kind: "link", name: "Replay", sub: "Your minutes and top songs"})
                icon: Qt.resolvedUrl("../images/replay.png")
                iconColor: "#4a2a12"
                subItemIndicator: true
                onClicked: tab.store.navigate("Replay", {})
            }

            ListHeading {
                width: parent.width
                ListItemText {
                    anchors.fill: parent.paddingItem
                    role: "Heading"
                    text: tab.current.label + (feed.total > 0 ? " (" + feed.total + ")" : "")
                }
            }
        }

        delegate: MediaRow {
            store: tab.store
            entry: model
            onClicked: tab.store.open(model)
        }

        footer: Placeholder {
 lite: tab.store.liteMode
            width: list.width
            loading: feed.loading
            error: feed.error
            empty: feed.finished && feed.model.count === 0
            emptyText: tab.current.empty
            onRetry: feed.reload()
        }
    }

    ScrollDecorator {
        flickableItem: list
    }
}
