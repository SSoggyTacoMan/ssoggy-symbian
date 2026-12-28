import QtQuick 1.1

// Something a few people need: a line of text to tap, not a button.
Item {
    id: link
    property string text: ""
    signal clicked
    width: words.width + 2 * ui.pad
    height: ui.touch
    Txt {
        id: words
        anchors.centerIn: parent
        text: link.text
        elide: Text.ElideNone
        color: ui.sub
        font.pixelSize: ui.small
        font.underline: true
        opacity: area.pressed ? 0.5 : 1
    }
    MouseArea { id: area; anchors.fill: parent; onClicked: link.clicked() }
}
