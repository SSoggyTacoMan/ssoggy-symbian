// A compact shortcut on the Home tab: small cover and title side by side.
import QtQuick 1.1

Rectangle {
    id: tile
    property Item store
    property variant entry: null
    signal clicked()

    height: 52
    radius: 4
    color: mouse.pressed ? "#3a3a3a" : "#262626"
    clip: true

    property bool liked: entry !== null && entry.kind === "liked"

    Cover {
        id: cover
        width: tile.height
        height: tile.height
        visible: !tile.liked
        store: tile.store
        url: tile.entry && tile.entry.img ? tile.entry.img : ""
        size: 104
    }

    // Liked Songs has no cover of its own.
    Rectangle {
        anchors.fill: cover
        visible: tile.liked
        gradient: Gradient {
            GradientStop { position: 0; color: "#4527a0" }
            GradientStop { position: 1; color: "#8e7cc3" }
        }

        Image {
            anchors.centerIn: parent
            width: 28
            height: 28
            smooth: true
            source: "../images/heart.png"
        }
    }

    Text {
        textFormat: Text.PlainText   // remote string: never auto-detect rich text
        anchors.left: cover.right
        anchors.leftMargin: platformStyle.paddingMedium
        anchors.right: parent.right
        anchors.rightMargin: platformStyle.paddingMedium
        anchors.verticalCenter: parent.verticalCenter
        elide: Text.ElideRight
        maximumLineCount: 2
        wrapMode: Text.WordWrap
        color: platformStyle.colorNormalLight
        font.family: platformStyle.fontFamilyRegular
        font.pixelSize: platformStyle.fontSizeSmall
        font.bold: true
        text: tile.entry ? (tile.entry.name || tile.entry.hint || "") : ""
    }

    MouseArea {
        id: mouse
        anchors.fill: parent
        onClicked: tile.clicked()
    }
}
