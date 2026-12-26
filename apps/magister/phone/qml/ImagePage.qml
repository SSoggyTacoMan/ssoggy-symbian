import QtQuick 1.1
import com.nokia.symbian 1.1

// A downloaded picture from the memory card, decoded no wider than the screen needs.
Page {
    id: page
    objectName: "image"
    property string source: ""
    property string heading: ""

    tools: BackTools {}

    Rectangle { anchors.fill: parent; color: ui.page; z: -1 }

    PageHeader { id: header; title: page.heading; titleSize: ui.strong }

    Flickable {
        id: view
        anchors { top: header.bottom; left: parent.left; right: parent.right; bottom: parent.bottom }
        contentWidth: width
        contentHeight: Math.max(view.height, picture.height)
        clip: true

        Image {
            id: picture
            objectName: "picture"
            width: parent.width
            height: status === Image.Ready ? width * implicitHeight / Math.max(1, implicitWidth) : view.height
            source: page.source
            sourceSize.width: 720
            asynchronous: true
            fillMode: Image.PreserveAspectFit
        }
    }
}
