import QtQuick 1.1
import com.nokia.symbian 1.1
import "js/Util.js" as Util

// One message bubble. Outgoing: WhatsApp-green bubble on the right with ticks.
// Incoming: theme-tinted bubble on the left; in groups the sender's name on top.
Item {
    id: row
    property bool showUnreadBar: false
    property int unreadCount: 0
    property bool isGroup: false
    signal longPressed
    signal openImage(string msgId)
    signal retry

    property bool mine: model.me
    property bool local: model.msgId.indexOf("local-") === 0  // ours, still uploading or failed
    property string type: model.type
    property bool sticker: type === "sticker"
    property bool hasText: (type === "text" || type === "other" || type === "image") && model.body !== ""
    property real maxW: width * 0.8
    property real pad: 9
    property real textW: Math.min(maxW - 2 * pad, measure.paintedWidth + 2)
    property real mediaW: type === "image" ? 220 : (sticker ? 140 : (type === "audio" ? 230 : 0))
    property bool inlineMeta: type === "text" && measure.paintedWidth + meta.width + 12 <= maxW - 2 * pad
    property real innerW: inlineMeta ? textW + 12 + meta.width
                                     : Math.max(hasText ? textW : 0, mediaW, meta.width,
                                                author.visible ? Math.min(maxW - 2 * pad, authorMeasure.paintedWidth + 2) : 0)

    width: ListView.view ? ListView.view.width : 360
    height: unreadBar.height + bubble.height + 6

    Rectangle {
        id: unreadBar
        visible: row.showUnreadBar
        width: parent.width
        height: visible ? 30 : 0
        color: Qt.rgba(0, 0, 0, 0.25)
        Text {
            anchors.centerIn: parent
            text: row.unreadCount === 1 ? "1 unread message" : row.unreadCount + " unread messages"
            color: platformStyle.colorNormalLight
            font.family: platformStyle.fontFamilyRegular
            font.pixelSize: platformStyle.fontSizeSmall
        }
    }

    Text {  // single-line width of the text, for shrink-wrapping the bubble
        id: measure
        visible: false
        text: model.body
        textFormat: Text.PlainText
        font: body.font
    }

    Text {  // single-line width of the sender's name (the visible one elides, so it can't measure itself)
        id: authorMeasure
        visible: false
        text: model.author
        font: author.font
    }

    Item {
        id: bubble
        x: row.mine ? row.width - width - 10 : 10
        y: unreadBar.height + 3
        width: row.innerW + 2 * row.pad
        height: col.height + 2 * 6
        transform: Translate { id: slide }

        Rectangle {
            anchors.fill: parent
            radius: 10
            smooth: true
            visible: !row.sticker
            color: row.mine ? app.outgoing : platformStyle.colorNormalLight
            opacity: row.mine ? 1 : 0.14
        }

        Column {
            id: col
            x: row.pad
            y: 6
            spacing: 3

            Text {
                id: author
                visible: row.isGroup && !row.mine && model.author !== ""
                width: Math.min(row.maxW - 2 * row.pad, authorMeasure.paintedWidth + 2)
                text: model.author
                elide: Text.ElideRight
                color: Util.avatarColor(model.author)
                font.family: platformStyle.fontFamilyRegular
                font.pixelSize: platformStyle.fontSizeSmall
                font.bold: true
            }

            Item {  // quoted reply
                visible: model.quoted !== ""
                width: row.innerW
                height: visible ? quotedText.paintedHeight + 8 : 0
                Rectangle { width: 3; height: parent.height; color: app.green }
                Text {
                    id: quotedText
                    x: 9
                    y: 4
                    width: parent.width - 12
                    text: model.quoted
                    maximumLineCount: 2
                    elide: Text.ElideRight
                    wrapMode: Text.Wrap
                    textFormat: Text.PlainText
                    color: row.mine ? "#CDE7E0" : platformStyle.colorNormalMid
                    font.family: platformStyle.fontFamilyRegular
                    font.pixelSize: platformStyle.fontSizeSmall
                }
            }

            Loader {
                id: mediaLoader
                visible: status === Loader.Ready
                sourceComponent: row.type === "image" ? imageComp
                               : row.sticker ? stickerComp
                               : row.type === "audio" ? voiceComp : null
            }

            Text {
                id: body
                visible: row.hasText
                width: row.textW
                text: model.body
                wrapMode: Text.WrapAtWordBoundaryOrAnywhere
                textFormat: Text.PlainText
                color: row.mine ? "white" : platformStyle.colorNormalLight
                font.family: platformStyle.fontFamilyRegular
                font.pixelSize: platformStyle.fontSizeMedium
                font.italic: row.type === "other"
            }

            Item {  // room for the time row when it doesn't fit beside the text
                visible: !row.inlineMeta
                width: row.innerW
                height: meta.height
            }
        }

        Row {
            id: meta
            spacing: 4
            x: bubble.width - width - row.pad + (row.sticker ? 4 : 0)
            y: bubble.height - height - 5

            Text {
                anchors.verticalCenter: parent.verticalCenter
                text: Util.hhmm(model.ts)
                color: row.mine ? "#CDE7E0" : platformStyle.colorNormalMid
                font.family: platformStyle.fontFamilyRegular
                font.pixelSize: platformStyle.fontSizeSmall - 2
            }
            Ticks {
                anchors.verticalCenter: parent.verticalCenter
                visible: row.mine
                ack: model.ack
            }
        }

        MouseArea {
            anchors.fill: parent
            z: -1
            onPressAndHold: row.longPressed()
            onClicked: if (row.mine && model.ack === "failed") row.retry()
        }
    }

    // A message that arrives or goes out while the chat is open slides in from its side and fades up.
    ParallelAnimation {
        id: arrive
        NumberAnimation { target: slide; property: "x"; from: row.mine ? 40 : -40; to: 0; duration: 240; easing.type: Easing.OutCubic }
        NumberAnimation { target: bubble; property: "opacity"; from: 0; to: 1; duration: 200 }
        NumberAnimation { target: bubble; property: "scale"; from: 0.92; to: 1; duration: 240; easing.type: Easing.OutBack }
        // once only: not again when the list recreates this bubble on scrolling back to it
        onRunningChanged: if (!running && row.ListView.view) row.ListView.view.model.setProperty(index, "fresh", false)
    }
    Component.onCompleted: if (model.fresh) arrive.start()

    Component {
        id: imageComp
        Item {
            width: 220
            // implicit size = the decoded image (sourceSize only echoes what we asked for when we set it)
            height: img.status === Image.Ready && img.implicitWidth > 0
                    ? Math.min(300, Math.round(220 * img.implicitHeight / img.implicitWidth)) : 160
            Rectangle {
                anchors.fill: parent
                color: Qt.rgba(0, 0, 0, 0.25)
                visible: img.status !== Image.Ready
                Image { anchors.centerIn: parent; source: "../images/photo.png"; visible: img.status !== Image.Loading }
                BusyIndicator { anchors.centerIn: parent; running: img.status === Image.Loading; visible: running }
            }
            Image {
                id: img
                anchors.fill: parent
                asynchronous: true
                fillMode: Image.PreserveAspectCrop
                clip: true
                smooth: true
                // our own photo shows from the phone at once (decoded small); others from the relay
                sourceSize.width: model.localPath !== "" ? 320 : 0
                source: model.localPath !== "" ? model.localPath : app.mediaUrl(model.msgId, 320)
            }
            Rectangle {  // upload progress
                visible: row.local && model.ack === "pending"
                anchors { left: parent.left; right: parent.right; bottom: parent.bottom }
                height: 4
                color: Qt.rgba(0, 0, 0, 0.4)
                Rectangle { height: parent.height; width: parent.width * model.progress; color: app.green }
            }
            MouseArea {
                anchors.fill: parent
                onClicked: row.mine && model.ack === "failed" ? row.retry() : row.openImage(model.msgId)
                onPressAndHold: row.longPressed()
            }
        }
    }

    Component {
        id: stickerComp
        Image {
            width: 140
            height: 140
            asynchronous: true
            smooth: true
            fillMode: Image.PreserveAspectFit
            source: app.mediaUrl(model.msgId, 160)
        }
    }

    Component {
        id: voiceComp
        VoiceNote {
            msgId: model.msgId
            mine: row.mine
            sending: row.local
            failed: model.ack === "failed"
            progress: model.progress
        }
    }
}
