// The strip on top of a page: a title, an optional second line, and room for a button on the right.
import QtQuick 1.1
import "../js/theme.js" as T

Rectangle {
    id: bar
    property string title: ""
    property string detail: ""
    property int room: 0            // width kept free on the right
    signal clicked

    width: parent ? parent.width : 360
    height: T.header
    color: T.bar
    z: 5

    Column {
        anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter; leftMargin: T.pad; rightMargin: T.pad + bar.room }
        PlainText { width: parent.width; text: bar.title; font.pixelSize: T.large - 2; font.bold: true }
        PlainText { width: parent.width; visible: text !== ""; text: bar.detail; color: T.text2; font.pixelSize: T.tiny }
    }
    Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 2; color: T.accent }
    MouseArea { anchors.fill: parent; anchors.rightMargin: bar.room; onClicked: bar.clicked() }
}
