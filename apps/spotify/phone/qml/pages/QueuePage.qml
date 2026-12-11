// What's playing now and what comes next. Tap a song to jump to it; hold
// one for its menu (playlist, like, album, artist). Spotify lets apps add
// to the queue but not remove from it or reorder it.
// While music files on the phone play, this shows their queue instead.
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
        if (store.localMode) {
            loadLocal();
            return;
        }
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
                add(body.current, "Now playing", -1);
            var items = body.items || [];
            for (var i = 0; i < items.length; ++i)
                add(items[i], "Next up", i);
        }));
    }

    function loadLocal() {
        loading = false;
        error = "";
        rows.clear();
        var list = store.localUpcoming(100);
        for (var i = 0; i < list.length; ++i)
            add(list[i].song, list[i].position < 0 ? "Now playing" : "Next up", list[i].position);
    }

    function add(item, section, position) {
        var row = {};
        for (var k in item)
            row[k] = item[k];
        row.section = section;
        row.position = position;   // place in "Next up", -1 for the current song
        rows.append(row);
    }

    // Skip ahead to a queued song. The relay finds it again, in case the
    // queue moved on since this list loaded.
    function jumpTo(row) {
        if (row.position < 0) {
            store.navigate("NowPlaying", {});
            return;
        }
        var name = row.name;
        if (store.localMode) {
            if (!store.localJump(row.position, row.uri))
                page.load();   // it played or left the queue: show it as it is now
            return;
        }
        Relay.command("skip_to", {uri: row.uri, index: row.position}, function (err) {
            if (err)
                page.load();   // relay.js said why; show the queue as it is now
            else
                page.store.toast("Playing “" + name + "”");
        });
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
            platformInverted: skin.light
            iconSource: "toolbar-back"
            onClicked: pageStack.pop()
        }
        ToolButton {
            platformInverted: skin.light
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
                color: skin.text
                font.family: platformStyle.fontFamilyRegular
                font.pixelSize: 28
                font.bold: true
                text: "Queue"
            }
        }

        delegate: MediaRow {
            store: page.store
            entry: model
            onClicked: page.jumpTo(model)
            onPressAndHold: if (model.kind !== "local") trackMenu.show(model)
        }

        section.property: "section"
        section.delegate: ListHeading {
            platformInverted: skin.light
            width: list.width
            ListItemText {
                platformInverted: skin.light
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
        platformInverted: skin.light
        flickableItem: list
    }

    TrackMenu {
        id: trackMenu
        store: page.store
    }

    Component.onCompleted: load()
    Component.onDestruction: Pending.abort()
}
