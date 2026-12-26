import QtQuick 1.1
import "js/format.js" as Format

Box {
    id: face
    property string name: ""
    property bool strong: false
    width: 40
    height: width
    radius: width / 2
    color: strong ? ui.accentFill : ui.raised
    Txt {
        anchors.centerIn: parent
        text: Format.initials(face.name)
        color: face.strong ? ui.accent : ui.sub
        font.pixelSize: Math.round(face.width * 0.4)
        font.bold: true
    }
}
