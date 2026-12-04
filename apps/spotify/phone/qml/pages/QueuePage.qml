// What's playing now and what comes next.
import QtQuick 1.1
import com.nokia.symbian 1.1
import "../components"
import "../js/util.js" as Util
import "../js/relay.js" as Relay
import "../js/pending.js" as Pending

Page {
    id: page
    property Item store
    property bool showMiniPlayer: true
    property bool loading: false
    property string error: ""

    orientationLock: PageOrientation.LockPortrait

    ListModel { id: rows }

    function load() {
        Pending.abort();
        loading = true;
        error = "";
        Pending.set(Relay.get("/v1/queue", function (err, body) {
            Pending.clear();
            loading = false;
            rows.clear();
            if (err) {
                error = Util.errorText(err.code, err.message);
                return;
            }
            if (body.current)
                add(body.current, "Now playing");
            var items = body.items || [];
            for (var i = 0; i < items.length; ++i)
                add(items[i], "Next up");
        }));
    }

    function add(item, section) {
        var row = {};
        for (var k in item)
            row[k] = item[k];
        row.section = section;
        rows.append(row);
    }

    // Reload when the song changes, a moment later so Spotify has caught up.
    Timer {
        id: reloadSoon
        interval: 1200
        onTriggered: page.load()
    }
    Connections {
        target: page.store
        onTrackUriChanged: reloadSoon.restart()
    }

    tools: ToolBarLayout {
        ToolButton {
            iconSource: "toolbar-back"
            onClicked: pageStack.pop()
        }
        ToolButton {
            iconSource: "toolbar-refresh"
            onClicked: page.load()
        }
    }

    ListView {
        id: list
        anchors.fill: parent
        anchors.bottomMargin: page.store.barSpace
        clip: true
        model: rows

        header: Item {
            width: list.width
            height: 64

            Text {
                anchors.left: parent.left
                anchors.leftMargin: platformStyle.paddingLarge
                anchors.bottom: parent.bottom
                anchors.bottomMargin: platformStyle.paddingMedium
                color: platformStyle.colorNormalLight
                font.family: platformStyle.fontFamilyRegular
                font.pixelSize: 28
                font.bold: true
                text: "Queue"
            }
        }

        delegate: MediaRow {
            store: page.store
            entry: model
            enabled: false
        }

        section.property: "section"
        section.delegate: ListHeading {
            width: list.width
            ListItemText {
                anchors.fill: parent.paddingItem
                role: "Heading"
                text: section
            }
        }

        footer: Placeholder {
            width: list.width
            loading: page.loading
            error: page.error
            empty: !page.loading && page.error === "" && rows.count === 0
            emptyText: "The queue is empty. Hold a song and choose “Add to queue”."
            onRetry: page.load()
        }
    }

    ScrollDecorator {
        flickableItem: list
    }

    Component.onCompleted: load()
    Component.onDestruction: Pending.abort()
}
