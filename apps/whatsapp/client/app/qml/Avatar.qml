import QtQuick 1.1
import com.nokia.symbian 1.1
import "js/Util.js" as Util

// Round avatar: the profile picture when there is one (the relay sends it already cut round),
// otherwise initials on a colour derived from the chat id so it stays stable.
Rectangle {
    id: root
    property string chatId: ""
    property string initials: "#"
    property int size: 48
    property string colorKey: chatId   // members of a group have no chat: colour them by name

    width: size
    height: size
    radius: size / 2
    smooth: true
    color: picture.status === Image.Ready ? "transparent" : Util.avatarColor(colorKey)

    Text {
        anchors.centerIn: parent
        text: root.initials
        color: "white"
        font.family: platformStyle.fontFamilyRegular
        font.pixelSize: Math.round(root.size * 0.4)
        font.bold: true
        visible: picture.status !== Image.Ready
    }

    Image {
        id: picture
        anchors.fill: parent
        asynchronous: true
        smooth: true
        cache: true
        sourceSize.width: root.size <= 48 ? 48 : 96
        sourceSize.height: root.size <= 48 ? 48 : 96
        // only once linked: before that the relay has no pictures, and 404s would be cached as nothing
        source: root.chatId !== "" && app.accountState === "ready" ? app.avatarUrl(root.chatId, root.size) : ""
        visible: status === Image.Ready
    }
}
