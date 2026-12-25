// One tab in the bottom toolbar: picture, name, and a number for unread.
import QtQuick 1.1
import "../js/format.js" as F
import "../js/theme.js" as T

Item {
    id: tab
    property string name: ""
    property string label: ""
    property bool current: false
    property int count: 0
    signal clicked

    width: 60                       // five of these fit Belle's toolbar
    height: 52
    Image {
        anchors { horizontalCenter: parent.horizontalCenter; top: parent.top; topMargin: 4 }
        width: 28; height: 28
        sourceSize.width: 28; sourceSize.height: 28
        source: "../images/tab-" + tab.name + (tab.current ? "-on.png" : ".png")
    }
    PlainText {
        anchors { horizontalCenter: parent.horizontalCenter; bottom: parent.bottom; bottomMargin: 2 }
        text: tab.label
        color: tab.current ? T.accent : T.text2
        font.pixelSize: 13
    }
    Rectangle {
        visible: tab.count > 0
        anchors { left: parent.horizontalCenter; leftMargin: 6; top: parent.top; topMargin: 2 }
        width: Math.max(18, number.width + 8); height: 18
        radius: 9
        color: T.accent
        PlainText { id: number; anchors.centerIn: parent; text: F.badge(tab.count); color: "#1A0E05"; font.pixelSize: 12; font.bold: true }
    }
    MouseArea { anchors.fill: parent; onClicked: tab.clicked() }
}
