import QtQuick 1.1
import com.nokia.symbian 1.1

// Pick one of the phone's recent photos, add an optional caption, send. The relay shrinks it to
// 1600 px and strips EXIF (location, phone model) before it goes anywhere.
Page {
    id: page
    orientationLock: PageOrientation.LockPortrait

    property string chatId: ""
    property string chatName: ""
    property string chosen: ""
    property bool scanning: true
    signal picked(string path, string caption)

    ListModel { id: photoModel }

    tools: ToolBarLayout {
        ToolButton {
            iconSource: "toolbar-back"
            onClicked: page.chosen !== "" ? page.chosen = "" : pageStack.pop()
        }
    }

    Connections {
        target: uploader
        onPhotosReady: {
            photoModel.clear();
            for (var i = 0; i < photos.length; i++)
                photoModel.append({ url: photos[i] });
            page.scanning = false;
        }
    }

    Component.onCompleted: uploader.recentPhotos(60)

    Rectangle {
        id: header
        anchors { left: parent.left; right: parent.right; top: parent.top }
        height: 56
        color: Qt.rgba(1, 1, 1, 0.06)
        Text {
        textFormat: Text.PlainText   // remote string: never let rich text auto-detect
            anchors { left: parent.left; leftMargin: platformStyle.paddingLarge; right: parent.right
                      rightMargin: platformStyle.paddingLarge; verticalCenter: parent.verticalCenter }
            text: page.chosen === "" ? "Send a photo" : "Send to " + page.chatName
            elide: Text.ElideRight
            color: platformStyle.colorNormalLight
            font.family: platformStyle.fontFamilyRegular
            font.pixelSize: platformStyle.fontSizeLarge
            font.bold: true
        }
        Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Qt.rgba(1, 1, 1, 0.12) }
    }

    GridView {
        id: grid
        visible: page.chosen === ""
        anchors { left: parent.left; right: parent.right; top: header.bottom; bottom: parent.bottom; margins: 2 }
        cellWidth: Math.floor(width / 3)
        cellHeight: cellWidth
        clip: true
        cacheBuffer: 240
        model: photoModel
        delegate: Item {
            width: grid.cellWidth
            height: grid.cellHeight
            Rectangle { anchors.fill: parent; anchors.margins: 2; color: Qt.rgba(1, 1, 1, 0.08) }
            Image {
                anchors.fill: parent
                anchors.margins: 2
                asynchronous: true
                fillMode: Image.PreserveAspectCrop
                clip: true
                // decode a thumbnail, never the full camera photo: keeps the grid fast and small
                sourceSize.width: 120
                sourceSize.height: 120
                source: model.url
            }
            MouseArea {
                anchors.fill: parent
                onClicked: page.chosen = model.url
            }
        }
    }
    ScrollDecorator { flickableItem: grid }

    BusyIndicator {
        anchors.centerIn: grid
        running: page.scanning
        visible: running
    }
    Label {
        anchors.centerIn: grid
        width: parent.width - 2 * platformStyle.paddingLarge
        horizontalAlignment: Text.AlignHCenter
        wrapMode: Text.Wrap
        visible: !page.scanning && photoModel.count === 0 && page.chosen === ""
        text: "No photos found in Images on the phone or memory card."
        color: platformStyle.colorNormalMid
    }

    Item {  // preview with caption
        visible: page.chosen !== ""
        anchors { left: parent.left; right: parent.right; top: header.bottom; bottom: parent.bottom }

        Image {
            anchors { left: parent.left; right: parent.right; top: parent.top; bottom: captionBar.top
                      margins: platformStyle.paddingMedium }
            fillMode: Image.PreserveAspectFit
            asynchronous: true
            smooth: true
            sourceSize.width: 640
            source: page.chosen
        }

        Rectangle {
            id: captionBar
            anchors { left: parent.left; right: parent.right; bottom: parent.bottom }
            height: 64
            color: Qt.rgba(0, 0, 0, 0.25)
            TextField {
                id: caption
                anchors { left: parent.left; leftMargin: platformStyle.paddingMedium; right: sendButton.left
                          rightMargin: platformStyle.paddingMedium; verticalCenter: parent.verticalCenter }
                placeholderText: "Add a caption"
                maximumLength: 1024
            }
            Rectangle {
                id: sendButton
                anchors { right: parent.right; rightMargin: platformStyle.paddingMedium; verticalCenter: parent.verticalCenter }
                width: 48
                height: 48
                radius: 24
                smooth: true
                color: app.green
                Image { anchors.centerIn: parent; anchors.horizontalCenterOffset: 2; source: "../images/send.png" }
                MouseArea {
                    anchors.fill: parent
                    anchors.margins: -6
                    onClicked: {
                        page.picked(page.chosen, caption.text);
                        pageStack.pop();
                    }
                }
            }
        }
    }
}
