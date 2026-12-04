// One row in any list: a song, album, artist, playlist, or a "See all" link.
// `entry` is a flat object from the relay (or a ListModel row).
import QtQuick 1.1
import com.nokia.symbian 1.1
import "../js/util.js" as Util

ListItem {
    id: row
    property Item store
    property variant entry: null
    property int number: 0          // > 0: show this number instead of the cover
    property url icon: ""           // shown instead of the cover (Library rows)
    property color iconColor: "#282828"

    property string kind: entry ? entry.kind : ""
    property bool isTrack: kind === "track" || kind === "episode"
    property bool isMore: kind === "more"
    property bool current: isTrack && store && store.track ? store.track.uri === entry.uri : false
    property bool available: !isTrack || entry.playable !== false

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
            if (e.explicit)
                parts.push("E");
            parts.push(e.artists);
            break;
        case "episode":
            parts.push(e.artists);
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

    Item {
        anchors.fill: row.paddingItem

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

            ListItemText {
                width: parent.width
                mode: row.mode
                role: "Title"
                elide: Text.ElideRight
                text: row.entry ? (row.entry.name || row.entry.hint || "") : ""
                color: row.current || row.isMore ? "#1db954" : platformStyle.colorNormalLight
            }

            ListItemText {
                width: parent.width
                mode: row.mode
                role: "SubTitle"
                elide: Text.ElideRight
                text: row.subtitle()
                visible: text !== ""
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
}
