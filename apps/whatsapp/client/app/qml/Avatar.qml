import QtQuick 1.1
import com.nokia.symbian 1.1
import "js/Util.js" as Util

// Round initials avatar, colour derived from the chat id so it stays stable.
Rectangle {
    id: root
    property string chatId: ""
    property string initials: "#"
    property int size: 48

    width: size
    height: size
    radius: size / 2
    smooth: true
    color: Util.avatarColor(chatId)

    Text {
        anchors.centerIn: parent
        text: root.initials
        color: "white"
        font.family: platformStyle.fontFamilyRegular
        font.pixelSize: Math.round(root.size * 0.4)
        font.bold: true
    }
}
