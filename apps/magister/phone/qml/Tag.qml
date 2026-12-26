import QtQuick 1.1

// A word that has to stand out: Proefwerk, Gewijzigd, Ingeleverd.
Box {
    id: tag
    property string text: ""
    property string tone: ""
    visible: text !== ""
    width: visible ? label.paintedWidth + 16 : 0
    height: 24
    radius: 7
    color: ui.fill(tone)
    Txt {
        id: label
        anchors.centerIn: parent
        text: tag.text
        elide: Text.ElideNone
        color: ui.tone(tag.tone)
        font.pixelSize: ui.tiny
        font.bold: true
    }
}
