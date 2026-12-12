// Album/playlist/artist art, fetched through the relay at the size shown,
// with a grey note placeholder until it arrives.
import QtQuick 1.1

Item {
    id: root
    property Item store
    property string url: ""   // the Spotify image URL
    property int size: 200    // pixels to ask the relay for

    width: 64
    height: 64

    Rectangle {
        anchors.fill: parent
        color: "#282828"
        visible: img.status !== Image.Ready

        Image {
            anchors.centerIn: parent
            width: Math.min(48, Math.round(parent.width * 0.45))
            height: width
            smooth: true
            source: "../images/note.png"
        }
    }

    Image {
        id: img
        anchors.fill: parent
        asynchronous: true
        smooth: true
        clip: true
        fillMode: Image.PreserveAspectCrop
        sourceSize.width: root.size
        sourceSize.height: root.size
        source: root.store && root.url ? root.store.cover(root.url, root.size) : ""
        opacity: status === Image.Ready ? 1 : 0

        Behavior on opacity { enabled: !store.liteMode; NumberAnimation { duration: 180 } }
    }
}
