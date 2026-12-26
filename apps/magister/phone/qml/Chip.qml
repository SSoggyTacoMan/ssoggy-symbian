import QtQuick 1.1

// A choice out of a few: a year, a folder, a child.
Item {
    id: chip
    property string text: ""
    property bool selected: false
    property int limit: 220
    signal clicked
    width: Math.min(limit, measure.paintedWidth + 28)
    height: ui.touch
    Box {
        anchors.centerIn: parent
        width: parent.width
        height: 34
        radius: 17
        color: chip.selected ? ui.accentFill : (area.pressed ? ui.pressed : ui.card)
    }
    // How wide the words are; a text that elides can't say so itself.
    Txt { id: measure; visible: false; elide: Text.ElideNone; text: chip.text; font.pixelSize: ui.small; font.bold: true }
    Txt {
        x: 14
        width: parent.width - 28
        horizontalAlignment: Text.AlignHCenter
        anchors.verticalCenter: parent.verticalCenter
        text: chip.text
        color: chip.selected ? ui.accent : ui.sub
        font.pixelSize: ui.small
        font.bold: chip.selected
    }
    MouseArea { id: area; anchors.fill: parent; onClicked: chip.clicked() }
}
