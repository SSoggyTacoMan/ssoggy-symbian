import QtQuick 1.1
import com.nokia.symbian 1.1
import "js/format.js" as Format
import "js/strings.js" as Strings

// One row from Api.scheduleRows(): a lesson/test/homework/other item card, or a break
// line ("Pauze 10:10–10:30"). Used by Today and Rooster.
Item {
    id: root
    property variant row: null
    property bool isBreak: !!(row && row.rowType === "break")
    property variant item: row && row.rowType === "item" ? row.item : null
    width: parent ? parent.width : 360
    height: isBreak ? 32 : (card.height + 6)
    visible: !!row

    function meta(it) {
        if (!it) return "";
        var parts = [];
        if (it.kind === "test") parts.push(it.label ? it.label : Strings.testWord);
        else if (it.kind === "homework") parts.push(Strings.homework);
        if (it.status === "changed") parts.push(Strings.changed);
        if (it.status === "cancelled") parts.push(Strings.cancelled);
        if (it.done) parts.push(Strings.done);
        if (it.location) parts.push(it.location);
        if (it.teachers && it.teachers.length > 0) parts.push(it.teachers.join(", "));
        return parts.join(" · ");
    }

    function detail(it) {
        if (!it) return "";
        var t = it.homework ? it.homework : (it.note ? it.note : "");
        return t ? Format.trimText(t, 150) : "";
    }

    Text {
        visible: root.isBreak
        anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter; leftMargin: 14; rightMargin: 14 }
        horizontalAlignment: Text.AlignHCenter
        textFormat: Text.PlainText
        elide: Text.ElideRight
        text: root.isBreak ? Strings.breakWord + " " + Format.formatTimeRange(root.row.start, root.row.end) : ""
        color: app.subColor
        font.pixelSize: 11
        font.italic: true
    }

    Rectangle {
        id: card
        visible: !root.isBreak
        x: 8
        width: parent.width - 16
        height: body.height + 16
        color: root.item && root.item.status === "cancelled" ? "#182A3D" : app.cardColor
        radius: 6
        border.width: 1
        border.color: root.item && root.item.kind === "test" ? app.testColor
                      : (root.item && root.item.status === "changed" ? app.warnColor : app.borderColor)

        Rectangle {
            id: stripe
            anchors { left: parent.left; top: parent.top; bottom: parent.bottom }
            width: 4
            radius: 2
            color: root.item && root.item.kind === "test" ? app.testColor
                   : (root.item && root.item.status === "changed" ? app.warnColor
                      : (root.item && root.item.status === "cancelled" ? app.subColor : app.accent))
            visible: !!root.item && (root.item.kind === "test" || root.item.kind === "homework"
                                      || root.item.status !== "normal" || root.item.all_day)
        }

        Item {
            id: body
            anchors { left: parent.left; right: parent.right; top: parent.top; leftMargin: 12; rightMargin: 10; topMargin: 8 }
            height: col.height

            Column {
                id: col
                width: parent.width
                spacing: 3

                Item {
                    width: parent.width
                    height: Math.max(titleText.height, timeText.height)
                    Column {
                        id: timeText
                        width: 48
                        anchors { left: parent.left; top: parent.top }
                        Text {
                            textFormat: Text.PlainText
                            text: root.item ? (root.item.all_day ? Strings.allDay : Format.formatTime(root.item.start)) : ""
                            color: app.accentLight
                            font.pixelSize: 12
                            font.bold: true
                        }
                        Text {
                            visible: !!root.item && !root.item.all_day
                            textFormat: Text.PlainText
                            text: root.item ? Format.formatTime(root.item.end) : ""
                            color: app.subColor
                            font.pixelSize: 11
                        }
                    }
                    Text {
                        id: titleText
                        anchors { left: timeText.right; right: parent.right; top: parent.top }
                        textFormat: Text.PlainText
                        wrapMode: Text.Wrap
                        maximumLineCount: 2
                        elide: Text.ElideRight
                        text: root.item ? (root.item.title ? root.item.title : "") : ""
                        color: root.item && root.item.status === "cancelled" ? app.subColor : app.textColor
                        font.pixelSize: 14
                        font.bold: true
                        font.strikeout: !!(root.item && root.item.status === "cancelled")
                    }
                }

                Text {
                    width: parent.width
                    visible: text !== ""
                    textFormat: Text.PlainText
                    wrapMode: Text.Wrap
                    elide: Text.ElideRight
                    maximumLineCount: 2
                    text: root.meta(root.item)
                    color: root.item && root.item.kind === "test" ? app.testColor : app.subColor
                    font.pixelSize: 11
                }

                Text {
                    width: parent.width
                    visible: text !== ""
                    textFormat: Text.PlainText
                    wrapMode: Text.Wrap
                    maximumLineCount: 3
                    elide: Text.ElideRight
                    text: root.detail(root.item)
                    color: app.subColor
                    font.pixelSize: 11
                    font.italic: true
                }
            }
        }
    }
}
