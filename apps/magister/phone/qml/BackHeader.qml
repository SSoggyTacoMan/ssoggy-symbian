import QtQuick 1.1
import com.nokia.symbian 1.1

// The title bar of a pushed page; the back button itself is in the page's toolbar.
Rectangle {
    id: bar
    property string text: ""
    width: parent ? parent.width : 360
    height: 50
    color: app.headerColor

    Text {
        anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter; leftMargin: 12; rightMargin: 12 }
        textFormat: Text.PlainText
        elide: Text.ElideRight
        text: bar.text
        color: app.textColor
        font.pixelSize: 18
        font.bold: true
    }
}
