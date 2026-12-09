// Title strip for pages without their own header (the photo picker). Belle style: black,
// left-aligned title in the platform's large font, the connection pill on the right,
// a hairline above the content.
import QtQuick 1.1
import com.nokia.symbian 1.1
import "js/theme.js" as T

Rectangle {
    id: header
    property alias title: titleText.text
    property variant client

    width: parent ? parent.width : 360
    height: T.touch
    color: T.bg
    z: 2

    Text {
        id: titleText
        textFormat: Text.PlainText  // remote strings: never auto-detect rich text
        anchors.left: parent.left; anchors.leftMargin: platformStyle.paddingLarge
        anchors.right: pill.left; anchors.rightMargin: platformStyle.paddingMedium
        anchors.verticalCenter: parent.verticalCenter
        elide: Text.ElideRight
        color: T.textBright  // follows the Light / Dark theme
        font.family: platformStyle.fontFamilyRegular
        font.pixelSize: platformStyle.fontSizeLarge + 2
    }
    StatusPill {
        id: pill
        client: header.client
        anchors.right: parent.right; anchors.rightMargin: platformStyle.paddingLarge
        anchors.verticalCenter: parent.verticalCenter
    }
    Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: T.line }
}
