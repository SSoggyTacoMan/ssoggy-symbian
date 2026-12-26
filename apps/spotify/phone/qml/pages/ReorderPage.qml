// Put the songs of your own playlist in another order: hold the three lines
// and drag. Each drop is one change at Spotify (relay op playlist_move).
// After BitChord's ReorderPlaylistPage.kt (GPL-3.0, see NOTICE.md).
import QtQuick 1.1
import com.nokia.symbian 1.1
import "../components"
import "../js/util.js" as Util
import "../js/relay.js" as Relay
import "../js/haptic.js" as Haptic

Page {
    id: page
    property Item store
    property bool showMiniPlayer: true
    property string playlistId: ""
    property string name: ""
    property int rowHeight: 64

    property int dragFrom: -1    // the row being dragged, where it was picked up
    property int dragAt: -1      // and where it is now
    property int saving: 0       // moves on their way to Spotify
    property bool changed: false

    signal reordered()

    orientationLock: PageOrientation.LockPortrait

    // The row under the finger, `y` being in the list's own coordinates.
    function rowAt(y) {
        return Math.max(0, Math.min(feed.model.count - 1, Math.floor((y + list.contentY) / rowHeight)));
    }

    function dragTo(y) {
        var to = rowAt(y);
        if (dragAt < 0 || to === dragAt)
            return;
        feed.model.move(dragAt, to, 1);
        dragAt = to;
        Haptic.play("tick");
    }

    function drop() {
        var from = dragFrom, to = dragAt;
        dragFrom = dragAt = -1;
        if (from < 0 || from === to)
            return;
        // Places at Spotify, which counts songs the phone never sees.
        var places = [];
        for (var i = 0; i < feed.model.count; ++i)
            places.push(feed.model.get(i).pos);
        var move = Util.placesAfterMove(places, from, to);
        for (var k = 0; k < move.places.length; ++k)
            feed.model.setProperty(k, "pos", move.places[k]);
        saving++;
        changed = true;
        Relay.command("playlist_move", {playlist: playlistId, from: move.from, to: move.to}, function (err) {
            page.saving--;
            if (err)
                feed.refresh();   // the toast said why; show the order that is true
        });
    }

    Feed {
        id: feed
        store: page.store
        path: page.playlistId !== "" ? "/v1/playlist/" + page.playlistId : ""
    }

    tools: ToolBarLayout {
        ToolButton {
            iconSource: "toolbar-back"
            onClicked: pageStack.pop()
        }
    }

    Text {
        id: title
        x: platformStyle.paddingLarge
        y: platformStyle.paddingLarge
        width: parent.width - 2 * x
        elide: Text.ElideRight
        color: platformStyle.colorNormalLight
        font.family: platformStyle.fontFamilyRegular
        font.pixelSize: 28
        font.bold: true
        textFormat: Text.PlainText   // remote string: never auto-detect rich text
        text: page.name
    }

    Text {
        id: hint
        anchors.top: title.bottom
        x: platformStyle.paddingLarge
        width: parent.width - 2 * x
        color: platformStyle.colorNormalMid
        font.family: platformStyle.fontFamilyRegular
        font.pixelSize: platformStyle.fontSizeSmall
        text: page.saving > 0 ? "Saving…" : page.changed ? "Saved" : "Hold the lines and drag"
    }

    ListView {
        id: list
        anchors.top: hint.bottom
        anchors.topMargin: platformStyle.paddingMedium
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        anchors.bottomMargin: page.store.barSpace
        clip: true
        interactive: page.dragFrom < 0
        model: feed.model
        onAtYEndChanged: if (atYEnd && page.dragFrom < 0) feed.more()

        delegate: Rectangle {
            id: row
            width: list.width
            height: page.rowHeight
            color: page.dragAt === index ? "#33ffffff" : "transparent"

            Column {
                anchors.left: parent.left
                anchors.leftMargin: platformStyle.paddingLarge
                anchors.right: handle.left
                anchors.verticalCenter: parent.verticalCenter

                Text {
                    textFormat: Text.PlainText   // remote string: never auto-detect rich text
                    width: parent.width
                    elide: Text.ElideRight
                    color: platformStyle.colorNormalLight
                    font.family: platformStyle.fontFamilyRegular
                    font.pixelSize: platformStyle.fontSizeMedium
                    text: model.name
                }
                Text {
                    textFormat: Text.PlainText   // remote string: never auto-detect rich text
                    width: parent.width
                    elide: Text.ElideRight
                    color: platformStyle.colorNormalMid
                    font.family: platformStyle.fontFamilyRegular
                    font.pixelSize: platformStyle.fontSizeSmall
                    text: model.artists
                }
            }

            Item {
                id: handle
                anchors.right: parent.right
                width: 60
                height: parent.height

                Image {
                    anchors.centerIn: parent
                    sourceSize.width: 24
                    sourceSize.height: 24
                    source: "../images/grip.png"
                }
            }
        }

        footer: Placeholder {
            lite: page.store.liteMode
            width: list.width
            loading: feed.loading
            error: feed.error
            empty: feed.finished && feed.model.count === 0
            emptyText: "No songs here yet."
            onRetry: feed.reload()
        }
    }

    // One area over all the handles, not one per row: moving a row destroys
    // nothing under the finger, so the drag never loses its grab.
    MouseArea {
        id: grab
        anchors.right: list.right
        anchors.top: list.top
        anchors.bottom: list.bottom
        width: 60
        property real at: 0

        onPressed: {
            if (list.contentHeight <= 0 || mouse.y + list.contentY >= feed.model.count * page.rowHeight) {
                mouse.accepted = false;
                return;
            }
            at = mouse.y;
            page.dragFrom = page.dragAt = page.rowAt(mouse.y);
            Haptic.play("expand");
        }
        onPositionChanged: {
            at = mouse.y;
            page.dragTo(mouse.y);
        }
        onReleased: page.drop()
        onCanceled: page.drop()
    }

    // Near an edge the list moves along, so a song can go further than one screen.
    Timer {
        interval: 100
        repeat: true
        running: page.dragFrom >= 0 && (grab.at < 50 || grab.at > list.height - 50)
        onTriggered: {
            var step = grab.at < 50 ? -page.rowHeight / 2 : page.rowHeight / 2;
            list.contentY = Math.max(0, Math.min(list.contentY + step, Math.max(0, feed.model.count * page.rowHeight - list.height)));
            page.dragTo(grab.at);
        }
    }

    onStatusChanged: if (status === PageStatus.Deactivating && changed) reordered()
}
