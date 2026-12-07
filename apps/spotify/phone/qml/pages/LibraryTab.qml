// Library: Liked Songs, saved albums, followed artists, the music files on
// the phone itself, then your playlists.
import QtQuick 1.1
import com.nokia.symbian 1.1
import "../components"

Item {
    id: tab
    property Item store

    Feed {
        id: feed
        store: tab.store
        path: tab.store.paired ? "/v1/playlists" : ""
    }

    ListView {
        id: list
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

            MediaRow {
                store: tab.store
                entry: ({kind: "liked", name: "Liked Songs", sub: "Your saved songs"})
                icon: Qt.resolvedUrl("../images/heart_on.png")
                iconColor: "#2b2560"
                subItemIndicator: true
                onClicked: tab.store.open({kind: "liked"})
            }
            MediaRow {
                store: tab.store
                entry: ({kind: "link", name: "Albums", sub: "Albums you saved"})
                icon: Qt.resolvedUrl("../images/note.png")
                subItemIndicator: true
                onClicked: tab.store.navigate("List", {title: "Albums", path: "/v1/albums"})
            }
            MediaRow {
                store: tab.store
                entry: ({kind: "link", name: "Artists", sub: "Artists you follow"})
                icon: Qt.resolvedUrl("../images/devices.png")
                subItemIndicator: true
                onClicked: tab.store.navigate("List", {title: "Artists", path: "/v1/artists", cursor: true})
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

            ListHeading {
                width: parent.width
                ListItemText {
                    anchors.fill: parent.paddingItem
                    role: "Heading"
                    text: feed.total > 0 ? "Playlists (" + feed.total + ")" : "Playlists"
                }
            }
        }

        delegate: MediaRow {
            store: tab.store
            entry: model
            onClicked: tab.store.open(model)
        }

        footer: Placeholder {
            width: list.width
            loading: feed.loading
            error: feed.error
            empty: feed.finished && feed.model.count === 0
            emptyText: "No playlists yet."
            onRetry: feed.reload()
        }
    }

    ScrollDecorator {
        flickableItem: list
    }
}
