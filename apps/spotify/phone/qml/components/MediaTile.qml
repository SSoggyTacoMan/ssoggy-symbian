// A square cover with a caption, for the Home page's sideways rows.
import QtQuick 1.1

Item {
    id: tile
    property Item store
    property variant entry: null
    signal clicked()

    width: 136
    height: 136 + 48

    Cover {
        id: cover
        width: tile.width
        height: tile.width
        store: tile.store
        url: tile.entry && tile.entry.img ? tile.entry.img : ""
        size: 272
    }

    Text {
        textFormat: Text.PlainText   // remote string: never auto-detect rich text
        id: title
        anchors.top: cover.bottom
        anchors.topMargin: 6
        width: tile.width
        elide: Text.ElideRight
        color: platformStyle.colorNormalLight
        font.family: platformStyle.fontFamilyRegular
        font.pixelSize: platformStyle.fontSizeSmall + 1
        font.bold: true
        text: tile.entry ? (tile.entry.name || tile.entry.hint || "") : ""
    }

    Text {
        anchors.top: title.bottom
        anchors.topMargin: 2
        width: tile.width
        elide: Text.ElideRight
        color: platformStyle.colorNormalMid
        font.family: platformStyle.fontFamilyRegular
        font.pixelSize: platformStyle.fontSizeSmall
        text: {
            var e = tile.entry;
            if (!e) return "";
            if (e.kind === "artist") return "Artist";
            if (e.kind === "playlist") return e.owner ? "By " + e.owner : (e.artists || "Playlist");
            return e.artists || "";
        }
    }

    opacity: mouse.pressed ? 0.6 : 1

    MouseArea {
        id: mouse
        anchors.fill: parent
        onClicked: tile.clicked()
    }
}
