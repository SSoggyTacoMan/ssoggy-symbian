// The top of an album, playlist or artist page: the picture at the page's
// full width, its foot dissolving into the page colour, and the title riding
// up into that dissolve. From BitChord (GPL-3.0) `DetailScreen.kt` (the
// full-bleed sleeve, FULL_BLEED_TITLE_OVERLAP); see NOTICE.md.
//
// The dissolve is drawn into the picture by the relay (`/v1/header`, art.py),
// ending in the palette's `bg`; the page paints itself `bg` underneath, so
// there's no seam and the N8 draws one flat image, no gradient over it.
import QtQuick 1.1

Item {
    id: hero
    property Item store
    property string img: ""
    // Picture height over width (1 for a sleeve, a little more for a photo),
    // capped at maxArtHeight so the title stays on the first screen.
    property real ratio: 1
    property int maxArtHeight: 10000
    property string title: ""
    property string subtitle: ""
    property color subtitleColor: platformStyle.colorNormalMid
    // How far the title rides up into the dissolve (BitChord's 44 dp).
    property int overlap: 40

    // Rounded to 8 px so small layout changes don't ask for a new image.
    property int artWidth: Math.round(width / 8) * 8
    property int artHeight: Math.round(Math.min(width * ratio, maxArtHeight) / 8) * 8

    height: artHeight - overlap + texts.height

    Image {
        id: art
        width: hero.width
        height: hero.artHeight
        asynchronous: true
        fillMode: Image.Stretch
        // The relay sends it at this size; never decode a bigger one.
        sourceSize.width: hero.artWidth > 0 ? hero.artWidth : 1
        sourceSize.height: hero.artHeight > 0 ? hero.artHeight : 1
        source: hero.img !== "" && hero.artWidth > 0 && hero.store
                ? hero.store.header(hero.img, hero.artWidth, hero.artHeight) : ""
        opacity: status === Image.Ready ? 1 : 0
        Behavior on opacity { enabled: !hero.store.liteMode; NumberAnimation { duration: 300 } }
    }

    Column {
        id: texts
        x: platformStyle.paddingLarge
        y: hero.artHeight - hero.overlap
        width: hero.width - 2 * x
        spacing: 4

        Text {
            textFormat: Text.PlainText   // remote string: never auto-detect rich text
            width: parent.width
            horizontalAlignment: Text.AlignHCenter
            wrapMode: Text.WordWrap
            maximumLineCount: 2
            elide: Text.ElideRight
            color: "#ffffff"
            font.family: platformStyle.fontFamilyRegular
            font.pixelSize: 26
            font.bold: true
            text: hero.title
        }

        Text {
            textFormat: Text.PlainText   // remote string: never auto-detect rich text
            width: parent.width
            horizontalAlignment: Text.AlignHCenter
            elide: Text.ElideRight
            visible: text !== ""
            color: hero.subtitleColor
            font.family: platformStyle.fontFamilyRegular
            font.pixelSize: platformStyle.fontSizeSmall
            text: hero.subtitle
        }
    }
}
