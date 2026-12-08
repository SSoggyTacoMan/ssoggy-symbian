// A picture on its own: black, fitted to the screen, pinch or double-tap to zoom. The relay
// sends at most 360 px, so zoom stops at 3x; the point is to see the picture, not a pixel.
import QtQuick 1.1
import com.nokia.symbian 1.1
import "js/theme.js" as T

Page {
    id: page
    property variant client
    property variant app
    property string path: ""
    property string title: ""
    property int imgW: 0
    property int imgH: 0
    property bool chrome: true              // the header; a single tap hides it

    tools: ToolBarLayout {
        ToolButton { platformInverted: T.isLight; iconSource: "toolbar-back"; onClicked: page.pageStack.pop() }
        ToolButton { platformInverted: T.isLight; iconSource: "toolbar-refresh"; visible: img.status === Image.Error
                     onClicked: { img.source = ""; img.source = page.client.mediaUrl(page.path); } }
    }

    Rectangle { anchors.fill: parent; color: "black" }

    Flickable {
        id: flick
        anchors.fill: parent
        contentWidth: Math.max(width, img.width * img.scale)
        contentHeight: Math.max(height, img.height * img.scale)
        boundsBehavior: Flickable.StopAtBounds
        interactive: img.scale > 1.01

        // Fitted size: the whole picture on screen, centred.
        property real fit: img.sourceSize.width > 0 && img.sourceSize.height > 0
                           ? Math.min(width / img.sourceSize.width, height / img.sourceSize.height) : 1

        Image {
            id: img
            width: Math.round(sourceSize.width * flick.fit)
            height: Math.round(sourceSize.height * flick.fit)
            x: (flick.contentWidth - width * scale) / 2
            y: (flick.contentHeight - height * scale) / 2
            transformOrigin: Item.TopLeft
            source: page.client && page.path !== "" ? page.client.mediaUrl(page.path) : ""
            asynchronous: true
            smooth: true
            fillMode: Image.PreserveAspectFit
        }

        PinchArea {
            anchors.fill: parent
            property real start: 1
            onPinchStarted: start = img.scale
            onPinchUpdated: page.zoomTo(start * pinch.scale, pinch.center.x - flick.contentX, pinch.center.y - flick.contentY)
            MouseArea {
                anchors.fill: parent
                onClicked: page.chrome = !page.chrome
                onDoubleClicked: page.zoomTo(img.scale > 1.01 ? 1 : 2.5, mouse.x - flick.contentX, mouse.y - flick.contentY)
            }
        }
    }

    // Zoom about a point on screen, keeping that point still.
    function zoomTo(s, px, py) {
        s = Math.max(1, Math.min(3, s));
        var old = img.scale;
        var cx = (flick.contentX + px) / old, cy = (flick.contentY + py) / old;
        img.scale = s;
        flick.contentX = Math.max(0, Math.min(flick.contentWidth - flick.width, cx * s - px));
        flick.contentY = Math.max(0, Math.min(flick.contentHeight - flick.height, cy * s - py));
    }

    BusyIndicator {
        platformInverted: T.isLight
        anchors.centerIn: parent
        visible: img.status === Image.Loading
        running: visible
        width: 48; height: 48
    }
    Column {
        anchors.centerIn: parent
        visible: img.status === Image.Error
        spacing: 6
        Text { anchors.horizontalCenter: parent.horizontalCenter; textFormat: Text.PlainText
               text: "Couldn’t load the picture"; color: T.textBright; font.pixelSize: T.fontSmall; font.bold: true }
        Text { anchors.horizontalCenter: parent.horizontalCenter; textFormat: Text.PlainText
               text: "Tap Refresh to try again"; color: T.text2; font.pixelSize: T.fontTiny }
    }

    // Header over the picture: who sent it, and the zoom.
    Rectangle {
        width: parent.width
        height: 56
        visible: page.chrome
        color: "#CC000000"
        Text {
            x: T.pad; y: 9
            width: parent.width - 2 * T.pad
            textFormat: Text.PlainText
            text: page.title !== "" ? page.title : "Picture"
            elide: Text.ElideRight
            color: T.textBright
            font.pixelSize: T.fontSmall
            font.bold: true
        }
        Text {
            x: T.pad; y: 31
            textFormat: Text.PlainText
            text: img.scale > 1.01 ? Math.round(img.scale * 100) + "%" : "Pinch or double-tap to zoom"
            color: T.text2
            font.pixelSize: T.fontTiny
        }
    }
}
