import QtQuick 1.1

// An icon with what it stands for: a time, a room, a teacher.
Item {
    id: fact
    property string icon: ""
    property string text: ""
    property bool wrap: false
    width: parent ? parent.width : 300
    height: Math.max(26, words.height)
    visible: text !== ""
    Icon { width: 20; height: 20; y: 2; smooth: true; opacity: 0.7; name: fact.icon }
    Par { id: words; x: 30; width: parent.width - 30; lines: fact.wrap ? 0 : 1; text: fact.text; font.pixelSize: ui.body }
}
