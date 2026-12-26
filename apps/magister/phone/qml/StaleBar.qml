import QtQuick 1.1
import com.nokia.symbian 1.1

// "offline — bijgewerkt om HH:MM" strip shown above content that is being served from cache.
Rectangle {
    id: bar
    property bool show: false
    property string text: ""
    width: parent ? parent.width : 360
    height: show && text !== "" ? label.height + 12 : 0
    visible: show && text !== ""
    color: "#3A2B10"

    Text {
        id: label
        anchors { left: parent.left; right: parent.right; top: parent.top; leftMargin: 10; rightMargin: 10; topMargin: 6 }
        textFormat: Text.PlainText
        wrapMode: Text.Wrap
        text: bar.text
        color: app.warnColor
        font.pixelSize: 12
    }
}
