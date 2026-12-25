// A row under Meer: a title, an optional explanation, and a switch when `toggle`.
import QtQuick 1.1
import com.nokia.symbian 1.1
import "../js/theme.js" as T

Rectangle {
    id: row
    property string title: ""
    property string detail: ""
    property bool toggle: false
    property bool checked: false
    property bool danger: false
    signal clicked

    width: parent ? parent.width : 360
    height: Math.max(T.touch + 6, words.height + 20)
    color: mouse.pressed ? T.pressed : "transparent"

    Column {
        id: words
        anchors { left: parent.left; leftMargin: T.pad; right: parent.right; rightMargin: row.toggle ? 96 : T.pad; verticalCenter: parent.verticalCenter }
        PlainText { width: parent.width; text: row.title; color: row.danger ? T.red : T.text; font.pixelSize: T.normal - 1 }
        PlainText {
            width: parent.width
            visible: text !== ""
            text: row.detail
            wrapMode: Text.Wrap
            elide: Text.ElideNone
            color: T.text2
            font.pixelSize: T.tiny
        }
    }
    Switch {
        visible: row.toggle
        anchors { right: parent.right; rightMargin: T.pad; verticalCenter: parent.verticalCenter }
        checked: row.checked
    }
    Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: T.line }
    MouseArea { id: mouse; anchors.fill: parent; onClicked: row.clicked() }     // over the switch: one way to change it
}
