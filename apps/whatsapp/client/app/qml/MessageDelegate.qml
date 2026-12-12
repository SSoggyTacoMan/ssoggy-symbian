import QtQuick 1.1
import com.nokia.symbian 1.1
import "js/Util.js" as Util
import "js/Emoji.js" as Emoji
import "js/Store.js" as Store

// One message bubble. Outgoing: WhatsApp-green bubble on the right with ticks.
// Incoming: theme-tinted bubble on the left; in groups the sender's name on top.
// Swipe a bubble to the right to reply to it; reactions hang off its bottom edge.
Item {
    id: row
    property bool showUnreadBar: false
    property int unreadCount: 0
    property bool isGroup: false
    signal longPressed
    signal openImage(string msgId)
    signal retry
    signal reply            // swiped far enough to the right
    signal reactionsTapped
    signal linksTapped(variant links)   // the bubble's web addresses, e-mail addresses and phone numbers (Util.findLinks)
    signal kindTapped(string kind, string name)   // a video, document, location or contact card (W5)

    property real swipe: 0  // how far the bubble is pulled right
    property real swipeAt: 60
    property string kind: model.kind
    property variant ex: model.extra !== "" ? JSON.parse(model.extra) : ({})
    property bool hasCard: kind !== "" && type === "other"    // W5 card replaces the text label
    property variant linkInfo: model.preview !== "" ? JSON.parse(model.preview) : ({})
    property bool hasPreview: type === "text" && model.preview !== ""
    property bool canReply: !local && (type !== "other" || (hasCard && kind !== "viewonce"))
    property variant reactionList: model.reactions ? JSON.parse(model.reactions) : []

    property bool mine: model.me
    property bool local: (model.msgId.indexOf("local-") === 0 || model.msgId.indexOf("fwd-") === 0)  // ours, still uploading or failed
    property string type: model.type
    property bool sticker: type === "sticker"
    property bool hasText: (type === "text" || type === "other" || type === "image") && model.body !== "" && !hasCard
    // Rich text only when the body has links to colour; "" keeps the cheap plain-text path.
    // The links aren't anchors: a tap anywhere on the bubble opens them, so hold and swipe still work.
    property string richBody: hasText && type !== "other"
                              ? Util.linkify(model.body, "" + (mine ? "#9DE1FE" : platformStyle.colorNormalLink)) : ""
    property real maxW: width * 0.8
    property real pad: 9
    // While the bubble is being created `measure` has no width yet. Taking that as 0 wraps the text one
    // letter per line: a bubble over a thousand pixels tall for a moment, which the ListView takes at its
    // word and can then relayout forever. Until it is measured, assume the full width.
    property real textW: measure.paintedWidth > 0 ? Math.min(maxW - 2 * pad, measure.paintedWidth + 2)
                                                  : maxW - 2 * pad
    property real cardW: Math.min(230, maxW - 2 * pad)
    property real mediaW: type === "image" ? 220 : (sticker ? 140 : (type === "audio" || hasCard || hasPreview ? cardW : 0))
    property bool inlineMeta: type === "text" && !hasPreview && measure.paintedWidth + meta.width + 12 <= maxW - 2 * pad
    property real innerW: inlineMeta ? textW + 12 + meta.width
                                     : Math.max(hasText ? textW : 0, mediaW, meta.width,
                                                author.visible ? Math.min(maxW - 2 * pad, authorMeasure.paintedWidth + 2) : 0)

    width: ListView.view ? ListView.view.width : 360
    height: unreadBar.height + bubble.height + 6 + (reactionPill.visible ? 18 : 0)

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

    Text {
        // Remote string: never let rich text auto-detect. Also the single-line width
        // measure of the sender's name (the visible one elides, so it can't measure itself).
        textFormat: Text.PlainText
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
        transform: [Translate { id: slide }, Translate { x: row.swipe }]

        Rectangle {
            anchors.fill: parent
            radius: 10
            smooth: true
            visible: !row.sticker
            color: row.mine ? app.outgoing : platformStyle.colorNormalLight
            opacity: row.mine ? 1 : 0.14
        }
        Rectangle {  // someone @-mentioned you: a green edge on their bubble
            visible: model.mentionsMe && !row.mine
            width: 3
            height: parent.height - 12
            y: 6
            radius: 1
            color: app.green
        }

        Column {
            id: col
            x: row.pad
            y: 6
            spacing: 3

            Text {
                id: author
                textFormat: Text.PlainText   // remote string: never let rich text auto-detect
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
                               : row.type === "audio" ? voiceComp
                               : row.hasCard ? kindComp : null
            }

            Text {
                id: body
                visible: row.hasText
                width: row.textW
                text: row.richBody !== "" ? row.richBody : model.body
                wrapMode: Text.WrapAtWordBoundaryOrAnywhere
                textFormat: row.richBody !== "" ? Text.RichText : Text.PlainText
                color: row.mine ? "white" : platformStyle.colorNormalLight
                font.family: platformStyle.fontFamilyRegular
                font.pixelSize: platformStyle.fontSizeMedium + app.textBoost
                font.italic: row.type === "other"
            }

            Loader {  // link preview under the text
                visible: status === Loader.Ready
                sourceComponent: row.hasPreview ? previewComp : null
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

            Image {  // starred on this phone (W6)
                anchors.verticalCenter: parent.verticalCenter
                visible: model.starred === true
                source: "../images/star.png"
            }
            Image {  // disappearing messages are on in this chat
                anchors.verticalCenter: parent.verticalCenter
                visible: row.ex.ephemeral > 0
                source: "../images/timer.png"
            }
            Text {
                anchors.verticalCenter: parent.verticalCenter
                visible: model.edited
                text: "Edited"
                color: row.mine ? "#CDE7E0" : platformStyle.colorNormalMid
                font.family: platformStyle.fontFamilyRegular
                font.pixelSize: platformStyle.fontSizeSmall - 2
                font.italic: true
            }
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

        MouseArea {  // tap (retry, or open the links), hold for the menu, or drag right to reply
            id: touch
            anchors.fill: parent
            z: -1
            property real startX: 0
            property real startY: 0
            property bool swiping: false
            property bool swiped: false   // this press became a swipe: no click, no menu
            property bool armed: false    // past the point where letting go replies
            onPressed: {
                var p = mapToItem(row, mouse.x, mouse.y);
                startX = p.x;
                startY = p.y;
                swiping = swiped = armed = false;
                back.stop();
            }
            onPositionChanged: {
                var p = mapToItem(row, mouse.x, mouse.y);
                var dx = p.x - startX, dy = p.y - startY;
                if (!swiping && row.canReply && dx > 6 && dx > 1.5 * Math.abs(dy)) {  // before the list's drag threshold
                    swiping = swiped = true;
                    preventStealing = true;  // the list must not take this drag for a scroll
                }
                if (!swiping)
                    return;
                // follows the finger, then stiffens past the reply point
                var pull = Math.max(0, dx - 6);
                row.swipe = pull < row.swipeAt ? pull : row.swipeAt + (pull - row.swipeAt) * 0.3;
                if (!armed && row.swipe >= row.swipeAt) {
                    armed = true;
                    if (config.vibrate)
                        platform.vibrate(20);
                } else if (armed && row.swipe < row.swipeAt) {
                    armed = false;
                }
            }
            onReleased: {
                if (swiping && armed)
                    row.reply();
                resetSwipe();
            }
            onCanceled: resetSwipe()
            onPressAndHold: if (!swiped) row.longPressed()
            onClicked: {
                if (swiped)
                    return;
                if (row.mine && model.ack === "failed")
                    row.retry();
                else if (row.richBody !== "")
                    row.linksTapped(Util.findLinks(model.body));
            }
            function resetSwipe() {
                swiping = armed = false;
                preventStealing = false;
                back.start();
            }
        }
    }

    NumberAnimation { id: back; target: row; property: "swipe"; to: 0; duration: 200; easing.type: Easing.OutQuad }

    Rectangle {  // the reply arrow that shows up behind a bubble while it's swiped
        x: 14
        y: bubble.y + bubble.height / 2 - height / 2
        width: 34
        height: 34
        radius: 17
        smooth: true
        color: Qt.rgba(1, 1, 1, 0.12)
        opacity: Math.min(1, row.swipe / row.swipeAt)
        visible: row.swipe > 0
        scale: row.swipe >= row.swipeAt ? 1 : 0.6 + 0.4 * row.swipe / row.swipeAt
        Behavior on scale { enabled: !Store.liteMode();  NumberAnimation { duration: 90 } }
        Image { anchors.centerIn: parent; source: "../images/reply.png" }
    }

    Rectangle {  // reactions: one pill per message, emoji with counts, on the bubble's bottom edge
        id: reactionPill
        visible: row.reactionList.length > 0
        property int slots: Math.max(0, Math.floor((row.width - 24) / 52))
        property int shown: row.reactionList.length <= slots ? row.reactionList.length : Math.max(0, slots - 1)
        x: Math.max(0, Math.min(row.width - width,
                               (row.mine ? bubble.x + bubble.width - width - 8 : bubble.x + 8) + row.swipe))
        y: bubble.y + bubble.height - 4
        width: Math.min(row.width, reactionRow.width + 12)
        clip: true
        height: 24
        radius: 12
        smooth: true
        color: "#2A3942"
        border.color: "#111B21"
        border.width: 2
        Row {
            id: reactionRow
            anchors.centerIn: parent
            spacing: 4
            Repeater {
                model: row.reactionList.slice(0, reactionPill.shown)
                Row {
                    width: 48
                    height: 16
                    spacing: 1
                    Image {  // ours, or drawn by the relay for the rarer ones
                        id: reactionImg
                        anchors.verticalCenter: parent.verticalCenter
                        visible: status !== Image.Error
                        source: Emoji.image(modelData.e, config.relayUrl)
                        width: 16
                        height: 16
                        sourceSize.width: 16; sourceSize.height: 16
                        asynchronous: true
                        smooth: true
                    }
                    Text {  // not even the relay has a picture: the emoji as text
                        anchors.verticalCenter: parent.verticalCenter
                        visible: reactionImg.status === Image.Error
                        width: 16
                        elide: Text.ElideRight
                        text: modelData.e
                        color: "white"
                        font.pixelSize: 14
                    }
                    Text {
                        anchors.verticalCenter: parent.verticalCenter
                        visible: modelData.n > 1
                        width: 30
                        elide: Text.ElideRight
                        text: modelData.n
                        color: platformStyle.colorNormalMid
                        font.family: platformStyle.fontFamilyRegular
                        font.pixelSize: 12
                    }
                }
            }
            Text {
                anchors.verticalCenter: parent.verticalCenter
                visible: row.reactionList.length > reactionPill.shown
                width: visible ? Math.min(48, Math.max(0, row.width - 12)) : 0
                elide: Text.ElideRight
                text: "+" + (row.reactionList.length - reactionPill.shown)
                color: platformStyle.colorNormalMid
                font.pixelSize: 12
            }
        }
        MouseArea { anchors.fill: parent; anchors.margins: -4; onClicked: if (!row.local) row.reactionsTapped() }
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
            ExpiredNote {
                anchors { left: parent.left; right: parent.right; bottom: parent.bottom; margins: 8 }
                msgId: model.msgId
                failed: img.status === Image.Error && model.localPath === ""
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
        id: kindComp
        KindCard {
            msgId: model.msgId
            kind: row.kind
            ex: row.ex
            mine: row.mine
            cardW: row.cardW
            onTapped: row.kindTapped(row.kind, row.ex.file ? row.ex.file.name : "")
            onHeld: row.longPressed()
        }
    }

    Component {
        id: previewComp
        LinkCard {
            msgId: model.msgId
            info: row.linkInfo
            mine: row.mine
            cardW: row.cardW
        }
    }

    Component {
        id: stickerComp
        Item {
            width: 140
            height: 140
            Image {
                id: stickerImg
                anchors.fill: parent
                sourceSize: Qt.size(140, 140)   // displayed at 140x140; the relay's 160 px still decodes smaller
                asynchronous: true
                smooth: true
                fillMode: Image.PreserveAspectFit
                source: app.mediaUrl(model.msgId, 160)
            }
            ExpiredNote {
                anchors.centerIn: parent
                width: parent.width
                msgId: model.msgId
                w: 160
                failed: stickerImg.status === Image.Error
            }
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
