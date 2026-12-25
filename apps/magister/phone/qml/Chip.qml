import QtQuick 1.1
import com.nokia.symbian 1.1

// A touch-friendly pill button used for years, folders, children and small actions.
Rectangle {
    id: chip
    property string text: ""
    property bool selected: false
    property bool strong: false
    property bool danger: false
    property real preferredWidth: 0
    signal clicked
    width: preferredWidth > 0 ? preferredWidth : Math.max(60, Math.min(160, text.length * 8 + 28))
    height: 44
    radius: 6
    color: danger ? (area.pressed ? "#8A3540" : "#5E242B")
           : (selected || strong ? app.accent : (area.pressed ? "#234563" : app.cardColor))
    border.width: 1
    border.color: danger ? app.testColor : (selected || strong ? app.accent : app.borderColor)

    Text {
        anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter; leftMargin: 10; rightMargin: 10 }
        horizontalAlignment: Text.AlignHCenter
        elide: Text.ElideRight
        textFormat: Text.PlainText
        text: chip.text
        color: chip.selected || chip.strong ? "#FFFFFF" : app.textColor
        font.pixelSize: 13
        font.bold: chip.selected || chip.strong
    }
    MouseArea {
        id: area
        anchors.fill: parent
        onClicked: chip.clicked()
    }
}
