import QtQuick 1.1
import "js/format.js" as Format
import "js/lists.js" as Lists
import "js/strings.js" as Strings

// One row of Api.scheduleRows: a lesson, or a break. `clock` dims what is over
// and lights up what is going on.
Item {
    id: root
    property variant row: null
    property string clock: ""
    property bool isBreak: !!row && row.rowType === "break"
    property variant item: row && row.rowType === "item" ? row.item : null
    property bool off: !!item && item.status === "cancelled"
    property bool over: !!item && !item.all_day && clock !== "" && !!item.end && item.end.substring(0, 19) <= clock
    property bool isNow: !!item && !item.all_day && !off && clock !== "" && !over && item.start.substring(0, 19) <= clock
    property variant tags: item ? Lists.lessonTags(item) : []
    property string note: item ? (item.homework ? item.homework : (item.note ? item.note : "")).replace(/\s+/g, " ") : ""
    width: parent ? parent.width : 360
    height: isBreak ? 50 : words.height + 22

    function subLine() {
        if (!item) return "";
        var when = item.all_day ? Strings.allDay : Format.formatTimeRange(item.start, item.end);
        return when + (item.teachers && item.teachers.length > 0 ? "  \u00b7  " + item.teachers.join(", ") : "");
    }

    // A break is a row of the same block, in the same columns, only quieter.
    Tile {
        visible: root.isBreak
        x: ui.margin
        width: parent.width - 2 * ui.margin
        height: parent.height
        first: !!root.row && !!root.row.first
        last: !!root.row && !!root.row.last
        line: false
        quiet: true

        Icon { x: 19; anchors.verticalCenter: parent.verticalCenter; opacity: 0.6; name: "cup" }
        Txt {
            x: 62
            width: parent.width - x - ui.pad - howLong.width - 8
            anchors.verticalCenter: parent.verticalCenter
            text: root.isBreak ? Strings.breakWord + "  \u00b7  " + Format.formatTimeRange(root.row.start, root.row.end) : ""
            color: ui.sub
        }
        Txt {
            id: howLong
            anchors { right: parent.right; rightMargin: ui.pad; verticalCenter: parent.verticalCenter }
            text: root.isBreak ? Format.duration(Format.minutesBetween(root.row.start, root.row.end)) : ""
            elide: Text.ElideNone
            color: ui.sub
        }
    }

    Tile {
        visible: !root.isBreak
        x: ui.margin
        width: parent.width - 2 * ui.margin
        height: parent.height
        first: !!root.row && !!root.row.first
        last: !!root.row && !!root.row.last
        line: !!root.row && !!root.row.line
        inset: 62
        down: area.pressed

        Item {
            anchors.fill: parent
            opacity: root.over || root.off ? 0.5 : 1

            Box {
                x: 11
                y: 12
                width: 40
                height: 40
                radius: 20
                color: root.isNow ? ui.solid : (root.item && root.item.kind === "test" && !root.off ? ui.badFill : ui.raised)
                Txt {
                    anchors.centerIn: parent
                    text: root.item && root.item.period_label ? root.item.period_label : "\u2013"
                    elide: Text.ElideNone
                    color: root.isNow ? ui.ink : (root.item && root.item.kind === "test" && !root.off ? ui.bad : ui.sub)
                    font.pixelSize: text.length > 2 ? ui.tiny : ui.strong
                    font.bold: true
                }
            }
            Column {
                id: words
                x: 62
                y: 11
                width: parent.width - 62 - ui.pad
                spacing: 2
                Item {
                    width: parent.width
                    height: 23
                    Txt {
                        width: parent.width - room.width - 8
                        text: root.item ? root.item.title || "" : ""
                        font.pixelSize: ui.strong
                        font.bold: true
                        font.strikeout: root.off
                    }
                    Txt {
                        id: room
                        anchors.right: parent.right
                        elide: Text.ElideNone
                        text: root.item ? Format.trimText(root.item.location || "", 14) : ""
                        color: root.item && root.item.status === "changed" ? ui.warn : ui.text
                        font.bold: !!root.item && root.item.status === "changed"
                    }
                }
                Txt { width: parent.width; text: root.subLine(); color: ui.sub; font.pixelSize: ui.small }
                Item {
                    width: parent.width
                    height: 30
                    visible: root.tags.length > 0 || root.note !== ""
                    Row {
                        id: tagRow
                        y: 5
                        spacing: 6
                        Repeater { model: root.tags; delegate: Tag { text: modelData.text; tone: modelData.tone } }
                    }
                    Txt {
                        x: tagRow.width > 0 ? tagRow.width + 8 : 0
                        y: 7
                        width: parent.width - x
                        text: root.note
                        color: ui.sub
                        font.pixelSize: ui.small
                    }
                }
            }
        }
    }
    MouseArea { id: area; anchors.fill: parent; enabled: !!root.item; onClicked: app.openLesson(root.item) }
}
