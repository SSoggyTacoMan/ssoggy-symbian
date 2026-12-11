// The small "E" box shown for explicit songs, in place of a plain "E" in
// the text. Idea from BitChord (GPL-3.0) `SongText.kt`; see NOTICE.md.
//
// A filled box with the letter cut out in the page's dark colour, the way
// Spotify draws it. Its size follows the text it sits beside.
import QtQuick 1.1

Rectangle {
    id: badge
    // The secondary text colour of whatever it sits next to.
    property color tint: skin.textDim
    property color letter: skin.light ? "#ffffff" : "#000000"
    property int size: 16

    width: size
    height: size
    radius: 3
    color: tint

    Text {
        anchors.centerIn: parent
        color: badge.letter
        font.family: platformStyle.fontFamilyRegular
        font.pixelSize: badge.size - 5
        font.bold: true
        text: "E"
    }
}
