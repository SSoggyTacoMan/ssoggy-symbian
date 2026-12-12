// Full-screen image viewer with pinch zoom and pan (photo attachments, GIF stills,
// sticker images). Back or tap closes. D5 of the quality plan; pattern from Symchat's
// ImageViewerPage (MIT) — idea only, this is written for QtQuick 1.1.
import QtQuick 1.1
import com.nokia.symbian 1.1
import "js/theme.js" as T

Page {
    id: page
    property variant client
    property variant app
    property string src: ""
    objectName: "imageviewer"
    orientationLock: PageOrientation.LockPortrait

    tools: ToolBarLayout {
        ToolButton { iconSource: "toolbar-back"; onClicked: pageStack.pop() }
    }

    Rectangle { anchors.fill: parent; color: "black" }

    Flickable {
        id: flick
        anchors.fill: parent
        contentWidth: img.width * img.scale
        contentHeight: img.height * img.scale
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        Image {
            id: img
            anchors.centerIn: parent
            width: page.width; height: page.height
            source: page.src
            fillMode: Image.PreserveAspectFit
            // Cap the decode: zoom is capped at 4x on a 360 px-wide screen, so anything
            // past 2048 px is memory the N8's heap cannot afford and never visible.
            sourceSize: Qt.size(2048, 2048)
            smooth: false
            asynchronous: true
            scale: 1
            transformOrigin: Item.Center
            onStatusChanged: if (status === Image.Ready) refit()
        }
        PinchArea {
            anchors.fill: parent
            onPinchUpdated: {
                var s = img.scale * pinch.scale;
                img.scale = Math.max(1, Math.min(4, s));
            }
            onPinchFinished: {
                if (img.scale < 1.01) refit();
            }
        }
        MouseArea {
            anchors.fill: parent
            onDoubleClicked: img.scale = img.scale > 1 ? 1 : 2
            onClicked: pageStack.pop()
        }
    }

    function refit() {
        img.scale = 1;
        flick.contentX = 0;
        flick.contentY = 0;
    }

    BusyIndicator {
        anchors.centerIn: parent
        visible: img.status === Image.Loading
        running: visible
    }
    Text {
        visible: img.status === Image.Error
        anchors.centerIn: parent
        text: "Couldn't load the image."
        color: "#949ba4"
        font.pixelSize: T.fontNormal
    }
}
