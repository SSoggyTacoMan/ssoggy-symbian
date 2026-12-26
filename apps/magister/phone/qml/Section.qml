import QtQuick 1.1

// The heading above a group, with a tappable word on the right when there is more to see.
Item {
    id: section
    property string text: ""
    property string action: ""
    signal clicked
    width: parent ? parent.width : 360
    height: 46
    Txt {
        x: ui.margin
        anchors { bottom: parent.bottom; bottomMargin: 9 }
        width: parent.width - 2 * ui.margin - more.width
        text: section.text
        font.pixelSize: ui.strong
        font.bold: true
    }
    Item {
        id: more
        visible: section.action !== ""
        anchors.right: parent.right
        width: visible ? word.paintedWidth + 2 * ui.margin : 0
        height: parent.height
        Txt {
            id: word
            anchors { right: parent.right; rightMargin: ui.margin; bottom: parent.bottom; bottomMargin: 10 }
            text: section.action
            elide: Text.ElideNone
            color: ui.accent
            opacity: area.pressed ? 0.6 : 1
            font.pixelSize: ui.small
        }
        MouseArea { id: area; anchors.fill: parent; onClicked: section.clicked() }
    }
}
