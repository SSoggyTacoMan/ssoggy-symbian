// A plain list from one relay path: saved albums, followed artists,
// or every result of one kind for a search.
import QtQuick 1.1
import com.nokia.symbian 1.1
import "../components"

Page {
    id: page
    property Item store
    property bool showMiniPlayer: true
    property string title: ""
    property string path: ""
    property string pageKey: ""
    property bool cursor: false

    orientationLock: PageOrientation.LockPortrait

    // PageStack may set our properties just after creating us: start loading
    // on the next tick, once uri/path are in place.
    property bool ready: false
    Timer {
        interval: 1
        running: true
        onTriggered: page.ready = true
    }

    function activate(index) {
        var row = feed.model.get(index);
        if (row.kind !== "track") {
            store.open(row);
            return;
        }
        var uris = [];
        var start = 0;
        for (var i = 0; i < feed.model.count; ++i) {
            if (i === index)
                start = uris.length;
            uris.push(feed.model.get(i).uri);
        }
        store.playTracks(uris, start);
    }

    Feed {
        id: feed
        store: page.store
        pageKey: page.pageKey
        cursor: page.cursor
        path: page.ready ? page.path : ""
        // Your own library lists are worth keeping offline; search results are not.
        keepOffline: page.path === "/v1/liked" || page.path === "/v1/history" || page.path === "/v1/shows"
    }

    tools: ToolBarLayout {
        ToolButton {
            iconSource: "toolbar-back"
            onClicked: pageStack.pop()
        }
        ToolButton {
            iconSource: "toolbar-refresh"
            onClicked: feed.refresh()
        }
    }

    ListView {
        id: list
        anchors.fill: parent
        anchors.bottomMargin: page.store.barSpace
        clip: true
        model: feed.model
        cacheBuffer: 600
        onAtYEndChanged: if (atYEnd) feed.more()

        header: Column {
            width: list.width

            Item {
                width: list.width
                height: 64

                Text {
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.margins: platformStyle.paddingLarge
                    anchors.bottom: parent.bottom
                    anchors.bottomMargin: platformStyle.paddingMedium
                    elide: Text.ElideRight
                    color: platformStyle.colorNormalLight
                    font.family: platformStyle.fontFamilyRegular
                    font.pixelSize: 28
                    font.bold: true
                    textFormat: Text.PlainText   // remote string: never auto-detect rich text
                    text: page.title
                }
            }

            SavedNote {
                width: list.width
                text: feed.note
            }
        }

        delegate: MediaRow {
            store: page.store
            entry: model
            onClicked: page.activate(index)
            onPressAndHold: if (model.kind === "track") trackMenu.show(model)
        }

        footer: Placeholder {
 lite: page.store.liteMode
            width: list.width
            loading: feed.loading
            error: feed.error
            empty: feed.finished && feed.model.count === 0
            emptyText: "Nothing here yet."
            onRetry: feed.reload()
        }
    }

    ScrollDecorator {
        flickableItem: list
    }

    TrackMenu {
        id: trackMenu
        store: page.store
    }
}
