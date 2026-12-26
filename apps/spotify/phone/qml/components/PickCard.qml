// A tall "Top picks" card on Home: the cover, and why it is there on its own
// blurred colours. The relay draws the picture (/v1/pick, after BitChord's
// TopPicksShelf.kt), so this is one flat image and three lines.
import QtQuick 1.1

Item {
    id: card
    property Item store
    property variant entry: null
    signal clicked()

    width: 200
    height: 268
    opacity: mouse.pressed ? 0.6 : 1

    Image {
        anchors.fill: parent
        smooth: true
        sourceSize.width: 128
        sourceSize.height: 128
        source: "../images/cover_empty.png"
        visible: picture.status !== Image.Ready
    }

    Image {
        id: picture
        anchors.fill: parent
        asynchronous: true
        sourceSize.width: 200
        sourceSize.height: 268
        source: card.store && card.entry && card.entry.img ? card.store.pick(card.entry.img, 200, 268) : ""
    }

    Column {
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        anchors.margins: 10
        spacing: 1

        Text {
            width: parent.width
            elide: Text.ElideRight
            color: "#c8ffffff"
            font.family: platformStyle.fontFamilyRegular
            font.pixelSize: platformStyle.fontSizeSmall - 2
            textFormat: Text.PlainText
            text: card.entry ? card.entry.why : ""
        }
        Text {
            textFormat: Text.PlainText   // remote string: never auto-detect rich text
            width: parent.width
            elide: Text.ElideRight
            color: "#ffffff"
            font.family: platformStyle.fontFamilyRegular
            font.pixelSize: platformStyle.fontSizeMedium
            font.bold: true
            text: card.entry ? (card.entry.name || card.entry.hint || "") : ""
        }
        Text {
            textFormat: Text.PlainText   // remote string: never auto-detect rich text
            width: parent.width
            elide: Text.ElideRight
            visible: text !== ""
            color: "#c8ffffff"
            font.family: platformStyle.fontFamilyRegular
            font.pixelSize: platformStyle.fontSizeSmall
            text: card.entry && card.entry.kind !== "artist" ? (card.entry.artists || "") : ""
        }
    }

    MouseArea {
        id: mouse
        anchors.fill: parent
        onClicked: card.clicked()
    }
}
