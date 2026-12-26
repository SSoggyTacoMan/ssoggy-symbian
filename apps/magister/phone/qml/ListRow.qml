import QtQuick 1.1

// A row in a group: icon, title, a line below it, a value or tag on the right, and an arrow when it opens a page.
Item {
    id: row
    property string icon: ""
    property string title: ""
    property string sub: ""
    property string extra: ""
    property string value: ""
    property string valueTone: ""
    property string tag: ""
    property string tagTone: ""
    property string tone: ""
    property bool chevron: false
    property bool tappable: true
    property bool first: true
    property bool last: true
    property int titleLines: 1
    default property alias trailing: slot.data
    signal clicked

    property int before: ui.pad + (icon !== "" ? 36 : 0)
    property int behind: (chevron ? 30 : ui.pad) + slot.childrenRect.width
                        + (value !== "" ? valueText.width + 10 : 0)
    width: parent ? parent.width : 360
    height: Math.max(54, words.height + 22)

    Tile {
        x: ui.margin
        width: parent.width - 2 * ui.margin
        height: parent.height
        first: row.first
        last: row.last
        inset: row.before
        down: area.pressed

        Icon { x: ui.pad; anchors.verticalCenter: parent.verticalCenter; name: row.icon }
        Column {
            id: words
            x: row.before
            anchors.verticalCenter: parent.verticalCenter
            width: parent.width - row.before - row.behind
            spacing: 2
            Par {
                width: parent.width - (row.tag !== "" ? tagBox.width + 8 : 0)       // the lines below may run on under the tag
                lines: row.titleLines
                text: row.title
                color: row.tone !== "" ? ui.tone(row.tone) : ui.text
            }
            Txt { width: parent.width; visible: text !== ""; text: row.sub; color: ui.sub; font.pixelSize: ui.small }
            Txt { width: parent.width; visible: text !== ""; text: row.extra; color: ui.sub; font.pixelSize: ui.small }
        }
        Txt {
            id: valueText
            visible: text !== ""
            anchors { right: parent.right; rightMargin: row.chevron ? 34 : ui.pad; verticalCenter: parent.verticalCenter }
            text: row.value
            elide: Text.ElideNone
            color: row.valueTone !== "" ? ui.tone(row.valueTone) : ui.text
            font.pixelSize: ui.title
            font.bold: true
        }
        Tag {
            id: tagBox
            anchors { right: parent.right; rightMargin: row.chevron ? 32 : ui.pad }
            y: row.sub === "" ? (parent.height - height) / 2 : 10
            text: row.tag
            tone: row.tagTone
        }
        Icon {
            visible: row.chevron
            opacity: 0.45
            anchors { right: parent.right; rightMargin: 6; verticalCenter: parent.verticalCenter }
            name: "chevron"
        }
    }
    MouseArea { id: area; anchors.fill: parent; enabled: row.tappable; onClicked: row.clicked() }
    Item {
        id: slot
        anchors { right: parent.right; rightMargin: ui.margin + ui.pad; verticalCenter: parent.verticalCenter }
        width: childrenRect.width
        height: childrenRect.height
    }
}
