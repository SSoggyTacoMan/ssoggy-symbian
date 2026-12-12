import QtQuick 1.1
import com.nokia.symbian 1.1

// Full-screen photo (640 px from the relay) with pinch-zoom and pan. Rotates with the phone.
Page {
    id: page
    property string msgId: ""
    property string localPath: ""  // our own photo, still on the phone: no need to download it back
    orientationLock: PageOrientation.Automatic

    tools: ToolBarLayout {
        ToolButton {
            iconSource: "toolbar-back"
            onClicked: pageStack.pop()
        }
    }

    Rectangle {
        anchors.fill: parent
        color: "black"
    }

    Flickable {
        id: flick
        anchors.fill: parent
        contentWidth: Math.max(width, img.width * img.scale)
        contentHeight: Math.max(height, img.height * img.scale)
        clip: true

        PinchArea {
            width: flick.contentWidth
            height: flick.contentHeight
            property real startScale: 1
            onPinchStarted: startScale = img.scale
            onPinchUpdated: img.scale = Math.max(1, Math.min(4, startScale * pinch.scale))
            onPinchFinished: flick.returnToBounds()

            Image {
                id: img
                anchors.centerIn: parent
                width: flick.width
                height: flick.height
                fillMode: Image.PreserveAspectFit
                asynchronous: true
                smooth: true
                // a camera photo is 8+ MP: decode only what the screen can show
                sourceSize.width: page.localPath !== "" ? 1024 : 0
                source: page.localPath !== "" ? page.localPath : app.mediaUrl(page.msgId, 640)
                transformOrigin: Item.Center
            }

            MouseArea {
                anchors.fill: parent
                onDoubleClicked: img.scale = img.scale > 1 ? 1 : 2
            }
        }
    }

    BusyIndicator {
        anchors.centerIn: parent
        running: img.status === Image.Loading
        visible: running
    }
    Label {
        anchors.centerIn: parent
        visible: img.status === Image.Error && !expired.visible
        text: "Couldn't load the photo"
    }
    ExpiredNote {
        id: expired
        anchors.centerIn: parent
        width: parent.width - 32
        msgId: page.msgId
        w: 640
        failed: img.status === Image.Error && page.localPath === ""
    }
}
