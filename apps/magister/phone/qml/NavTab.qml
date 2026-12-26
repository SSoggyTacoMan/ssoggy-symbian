import QtQuick 1.1
import com.nokia.symbian 1.1

// One of the five tabs in Home's bottom toolbar. Width 60 x height 52 matches Belle's
// ToolButton, so five fit in 360 px and keep a 44 px+ tap target.
Item {
    id: tab
    property string label: ""
    property bool on: false
    property bool dot: false
    signal clicked
    implicitWidth: 60           // Belle's ToolBarLayout goes by these, not by width
    implicitHeight: 52
    width: 60
    height: 52

    Rectangle {
        anchors.fill: parent
        color: area.pressed ? "#1F3954" : "transparent"
    }
    Rectangle {
        visible: tab.on
        anchors { horizontalCenter: parent.horizontalCenter; bottom: parent.bottom; bottomMargin: 3 }
        width: 24
        height: 3
        radius: 1
        color: app.accentLight
    }
    Text {
        anchors.centerIn: parent
        width: parent.width + 6
        horizontalAlignment: Text.AlignHCenter
        elide: Text.ElideRight
        textFormat: Text.PlainText
        text: tab.label
        color: tab.on ? app.accentLight : app.subColor
        font.pixelSize: 11
        font.bold: tab.on
    }
    Rectangle {
        visible: tab.dot
        width: 7
        height: 7
        radius: 3.5
        color: app.accentLight
        anchors { top: parent.top; topMargin: 7; right: parent.right; rightMargin: 8 }
    }
    MouseArea {
        id: area
        anchors.fill: parent
        onClicked: tab.clicked()
    }
}
