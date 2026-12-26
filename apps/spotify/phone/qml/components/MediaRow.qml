// One row in any list: a song, album, artist, playlist, or a "See all" link.
// `entry` is a flat object from the relay (or a ListModel row), or a music
// file on the phone (kind "local", from localLibrary).
//
// Song rows can be swiped to the right to add the song to the queue, as in
// Spotify's own app: a green strip with the queue icon follows your finger,
// and letting go past the line adds it.
import QtQuick 1.1
import com.nokia.symbian 1.1
import "../js/util.js" as Util
import "../js/relay.js" as Relay
import "../js/haptic.js" as Haptic

ListItem {
    id: row
    property Item store
    property variant entry: null
    property int number: 0          // > 0: show this number instead of the cover
    property bool hideShowName: false  // episodes on their podcast's page
    property url icon: ""           // shown instead of the cover (Library rows)
    property color iconColor: "#282828"

    property string kind: entry ? entry.kind : ""
    property bool isLocal: kind === "local"
    property bool isTrack: kind === "track" || kind === "episode" || isLocal
    property bool isMore: kind === "more"
    property bool current: isTrack && store && store.track ? store.track.uri === entry.uri : false
    property bool available: !isTrack || entry.playable !== false
    property bool swipeToQueue: isTrack && available && !!store

    // How far the row is dragged to the right, and whether letting go now adds it.
    property real slide: 0
    property bool armed: slide > Math.min(140, width * 0.38)
    onArmedChanged: if (armed) Haptic.play("tick")

    Behavior on slide {
        enabled: !swipeArea.dragging && !row.store.liteMode
        NumberAnimation { duration: 200; easing.type: Easing.OutCubic }
    }

    function addToQueue() {
        var name = entry.name;
        Haptic.play("select");
        if (isLocal) {
            if (store.localEnqueue(entry))
                store.notice("“" + name + "” added to the queue");
            return;
        }
        Relay.command("queue", {uri: entry.uri}, function (err) {
            if (!err && row.store)
                row.store.notice("“" + name + "” added to the queue");
        });
    }

    height: isMore ? 56 : 68
    subItemIndicator: !isTrack && !isMore
    opacity: available ? 1 : 0.45

    function subtitle() {
        var e = entry;
        if (!e)
            return "";
        var parts = [];
        switch (e.kind) {
        case "track":
            // Explicit songs get the badge in front of this line instead.
            parts.push(e.artists);
            break;
        case "episode":
            // On a podcast's own page the show name is the page title.
            var line = Util.episodeLine(e, new Date().getFullYear());
            if (!hideShowName && e.artists) parts.push(e.artists);
            if (line) parts.push(line);
            break;
        case "show":
            parts.push("Podcast");
            if (e.owner) parts.push(e.owner);
            break;
        case "local":
            parts.push(e.artists);
            if (e.album) parts.push(e.album);
            break;
        case "album":
            parts.push(e.type === "single" ? "Single" : e.type === "compilation" ? "Compilation" : "Album");
            if (e.artists) parts.push(e.artists);
            if (e.year) parts.push(e.year);
            break;
        case "artist":
            parts.push("Artist");
            if (e.genres) parts.push(e.genres);
            break;
        case "playlist":
            parts.push("Playlist");
            if (e.owner) parts.push(e.owner);
            break;
        default:
            if (e.sub) parts.push(e.sub);
        }
        return parts.join(" · ");
    }

    // Behind the row: revealed as you swipe it right.
    Rectangle {
        anchors.fill: parent
        visible: row.slide > 0
        color: row.armed ? "#1db954" : "#1c3326"
        Behavior on color { enabled: !row.store.liteMode; ColorAnimation { duration: 120 } }

        Row {
            anchors.left: parent.left
            anchors.leftMargin: platformStyle.paddingLarge
            anchors.verticalCenter: parent.verticalCenter
            spacing: platformStyle.paddingMedium
            opacity: Math.min(1, row.slide / 80)

            Image {
                anchors.verticalCenter: parent.verticalCenter
                source: "../images/queue.png"
                smooth: true
                scale: row.armed ? 1.15 : 1
                Behavior on scale { enabled: !row.store.liteMode; NumberAnimation { duration: 120 } }
            }
            Text {
                anchors.verticalCenter: parent.verticalCenter
                color: "#ffffff"
                font.family: platformStyle.fontFamilyRegular
                font.pixelSize: platformStyle.fontSizeSmall
                font.bold: row.armed
                text: "Add to queue"
            }
        }
    }

    // The row's own background, so the strip only shows beside it.
    Rectangle {
        x: row.slide
        width: parent.width
        height: parent.height
        visible: row.slide > 0
        color: "#000000"
    }

    // Belle's pressed highlight, for song rows (whose taps go through swipeArea).
    BorderImage {
        id: pressedFrame
        x: row.slide
        width: parent.width
        height: parent.height
        border { left: 20; top: 20; right: 20; bottom: 20 }
        visible: swipeArea.pressed && !swipeArea.dragging && status === BorderImage.Ready
        source: row.swipeToQueue && typeof privateStyle !== "undefined"
                ? privateStyle.imagePath("qtg_fr_list_pressed") : ""
    }
    Rectangle {
        x: row.slide
        width: parent.width
        height: parent.height
        visible: swipeArea.pressed && !swipeArea.dragging && pressedFrame.status !== BorderImage.Ready
        color: "#33ffffff"
    }

    Item {
        anchors.fill: row.paddingItem
        anchors.leftMargin: row.slide
        anchors.rightMargin: -row.slide

        Cover {
            id: cover
            width: 52
            height: 52
            anchors.verticalCenter: parent.verticalCenter
            visible: !row.isMore && row.number <= 0 && row.icon == ""
            store: row.store
            url: row.entry && row.entry.img ? row.entry.img : ""
            size: 104
        }

        Rectangle {
            id: iconBox
            width: 52
            height: 52
            anchors.verticalCenter: parent.verticalCenter
            visible: row.icon != ""
            color: row.iconColor

            Image {
                anchors.centerIn: parent
                source: row.icon
                smooth: true
            }
        }

        Text {
            id: num
            width: 34
            anchors.verticalCenter: parent.verticalCenter
            visible: row.number > 0
            horizontalAlignment: Text.AlignHCenter
            text: row.number
            color: row.current ? "#1db954" : platformStyle.colorNormalMid
            font.family: platformStyle.fontFamilyRegular
            font.pixelSize: platformStyle.fontSizeMedium
        }

        Column {
            x: row.isMore ? 0 : (row.number > 0 ? num.width : cover.width) + platformStyle.paddingLarge
            width: parent.width - x - (time.visible ? time.width + platformStyle.paddingMedium : 0)
            anchors.verticalCenter: parent.verticalCenter
            spacing: 2

            ListItemText { textFormat: Text.PlainText;  // remote string: never auto-detect rich text
                width: parent.width
                mode: row.mode
                role: "Title"
                elide: Text.ElideRight
                text: row.entry ? (row.entry.name || row.entry.hint || "") : ""
                color: row.current || row.isMore ? "#1db954" : platformStyle.colorNormalLight
            }

            Row {
                width: parent.width
                spacing: 5
                visible: subtitleText.text !== ""

                ExplicitBadge {
                    id: badge
                    anchors.verticalCenter: parent.verticalCenter
                    visible: row.isTrack && !!row.entry.explicit
                    size: 15
                }

                ListItemText { textFormat: Text.PlainText;  // remote string: never auto-detect rich text
                    id: subtitleText
                    width: parent.width - (badge.visible ? badge.width + parent.spacing : 0)
                    mode: row.mode
                    role: "SubTitle"
                    elide: Text.ElideRight
                    text: row.subtitle()
                }
            }
        }

        ListItemText {
            id: time
            anchors.right: parent.right
            anchors.verticalCenter: parent.verticalCenter
            mode: row.mode
            role: "SubTitle"
            visible: row.isTrack && row.entry.ms > 0
            text: row.isTrack ? Util.formatTime(row.entry.ms) : ""
        }
    }

    // Song rows: taps, long presses and the swipe. Other rows keep
    // ListItem's own handling (this area is disabled for them).
    MouseArea {
        id: swipeArea
        anchors.fill: parent
        enabled: row.swipeToQueue
        property real startX: 0
        property real startY: 0
        property bool dragging: false
        property bool held: false

        onPressed: {
            startX = mouse.x;
            startY = mouse.y;
            dragging = false;
            held = false;
            preventStealing = false;
        }
        onPositionChanged: {
            var dx = mouse.x - startX, dy = mouse.y - startY;
            if (!dragging && dx > 14 && Math.abs(dx) > 2 * Math.abs(dy)) {
                dragging = true;
                preventStealing = true;   // the list mustn't scroll now
            }
            if (dragging)
                row.slide = Math.max(0, dx - 14) * (dx > row.width * 0.5 ? 0.85 : 1);
        }
        onReleased: {
            if (dragging && row.armed)
                row.addToQueue();
            dragging = false;
            row.slide = 0;
        }
        onCanceled: {
            dragging = false;
            row.slide = 0;
        }
        onClicked: {
            if (!dragging && !held) {
                Haptic.play("tick");
                row.clicked();
            }
        }
        onPressAndHold: {
            if (!dragging) {
                held = true;
                Haptic.play("expand");
                row.pressAndHold();
            }
        }
    }
}
