// Album/playlist/artist art, fetched through the relay at the size shown,
// with a note on a soft gradient until it arrives (make_icons.py cover_empty,
// after BitChord's CoverPlaceholder.kt).
import QtQuick 1.1

Item {
    id: root
    property Item store
    property string url: ""   // the Spotify image URL
    property int size: 200    // pixels to ask the relay for

    width: 64
    height: 64

    Image {
        anchors.fill: parent
        smooth: true
        sourceSize.width: 128
        sourceSize.height: 128
        source: "../images/cover_empty.png"
        visible: img.status !== Image.Ready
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
