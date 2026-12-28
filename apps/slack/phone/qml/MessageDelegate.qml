// One Slack message. Performance rules (680 MHz ARM11, Qt 4 raster/OpenVG):
//  * Shallow tree, no clip, no per-item timers or animations.
//  * What most messages don't have (dividers, cards, photo, reactions, replies) is in a Loader
//    that stays empty. A Loader has no size of its own here: Qt 4 would stretch its item to it.
//  * Images asynchronous at a fixed sourceSize, smooth off: the relay sends JPEGs at the
//    exact display size with round avatar corners pre-baked, so nothing scales or masks.
//  * Text.StyledText (cheap tag subset) instead of RichText.
//  * Grouped follow-ups skip the avatar and the name line entirely.
// Used by the channel (inThread false) and by the thread page (inThread true).
import QtQuick 1.1
import "js/theme.js" as T
import "js/util.js" as U

Item {
    id: row
    property variant client
    property bool inThread: false
    property bool isRoot: false            // the thread page's first message
    property int fs: client ? client.fontStep * 2 : 0
    signal longPressed()
    signal threadClicked()
    signal reactionClicked(string key, bool on)
    signal addReactionClicked()
    signal imageClicked()
    signal linkClicked(string url)

    width: ListView.view ? ListView.view.width : 360
    height: body.y + body.height + (grouped && !isRoot ? 4 : 10)

    // ---- day divider: a hairline with the day in a pill, as in Slack ----------------
    Loader {
        id: dayHeader
        height: day !== "" ? 44 : 0
        sourceComponent: day !== "" ? dayComp : undefined
    }
    Component {
        id: dayComp
        Item {
            height: 44
            width: row.width
            Rectangle { anchors.verticalCenter: parent.verticalCenter; width: parent.width; height: 1; color: T.line }
            Rectangle {
                anchors.centerIn: parent
                width: dayText.paintedWidth + 24; height: 26; radius: 13
                smooth: true
                color: T.bg
                border.width: 1
                border.color: T.lineStrong
                Text { id: dayText; anchors.centerIn: parent; textFormat: Text.PlainText; text: day
                       color: T.text; font.pixelSize: T.fontTiny - 1; font.bold: true }
            }
        }
    }

    // ---- "New" divider: red line, label on the right ----------------------------------
    Loader {
        id: newHeader
        y: dayHeader.height
        height: newLine ? 26 : 0
        sourceComponent: newLine ? newComp : undefined
    }
    Component {
        id: newComp
        Item {
            height: 26
            width: row.width
            Rectangle { anchors.verticalCenter: parent.verticalCenter; width: parent.width - newLabel.width - T.pad - 6; height: 1; color: T.red }
            Text { id: newLabel; anchors.right: parent.right; anchors.rightMargin: T.pad; anchors.verticalCenter: parent.verticalCenter
                   textFormat: Text.PlainText; text: "New"; color: T.red; font.pixelSize: T.fontTiny - 1; font.bold: true }
        }
    }

    // ---- backgrounds: press feedback, a mention of you, the thread's root -------------
    Rectangle {
        y: body.y - (grouped && !isRoot ? 2 : 8)
        width: parent.width
        height: row.height - y
        color: mouse.pressed ? T.pressed : (hl ? T.bgMention : (isRoot ? T.raised : "transparent"))
        Rectangle { visible: hl; width: 3; height: parent.height; color: T.amber }
    }
    MouseArea {
        id: mouse
        y: body.y - (grouped && !isRoot ? 2 : 8)
        width: parent.width
        height: row.height - y
        onPressAndHold: row.longPressed()
        onClicked: if (sendState === "failed") row.longPressed()
    }

    Avatar {
        id: av
        visible: !grouped || isRoot
        x: T.pad
        y: body.y + 2
        size: T.avatar
        square: app || bot
        corners: hl ? "mention" : (isRoot ? "raised" : "")
        name: author
        uid: authorId
        source: (grouped && !isRoot) || !row.client || avatar === "" ? "" : row.client.avatarUrl(avatar, T.avatar)
    }
    // Grouped follow-ups: the time shows in the gutter while pressed.
    Text {
        visible: grouped && !isRoot && mouse.pressed
        x: 4; width: T.pad + T.avatar - 4
        y: body.y + 3
        horizontalAlignment: Text.AlignHCenter
        textFormat: Text.PlainText
        text: U.clock(ts)
        color: T.text3
        font.pixelSize: 12
    }

    Column {
        id: body
        x: T.pad + T.avatar + 10
        y: dayHeader.height + newHeader.height + (grouped && !isRoot ? 2 : 10)
        width: row.width - x - T.pad
        spacing: 4

        // name · APP · time
        Item {
            visible: !grouped || isRoot
            width: parent.width
            height: visible ? nameText.height : 0
            Text {
                id: nameText
                width: Math.min(implicitWidth, parent.width - 60 - (appTag.visible ? appTag.width + 6 : 0))
                textFormat: Text.PlainText
                text: author
                elide: Text.ElideRight
                color: isSystem ? T.text2 : T.textBright
                font.pixelSize: T.fontSmall + row.fs
                font.bold: true
            }
            Rectangle {
                id: appTag
                visible: app || bot
                anchors.left: nameText.right; anchors.leftMargin: 6
                anchors.verticalCenter: nameText.verticalCenter
                width: appText.paintedWidth + 8; height: 16; radius: 3
                color: T.elevated
                Text { id: appText; anchors.centerIn: parent; textFormat: Text.PlainText; text: "APP"
                       color: T.text2; font.pixelSize: 11; font.bold: true }
            }
            Text {
                anchors.left: appTag.visible ? appTag.right : nameText.right; anchors.leftMargin: 8
                anchors.baseline: nameText.baseline
                textFormat: Text.PlainText
                text: sendState === "" ? U.clock(ts) : ""
                color: T.text3
                font.pixelSize: T.fontTiny - 2 + row.fs
            }
        }

        // A reply that was also sent to the channel.
        Text {
            visible: broadcast && !row.inThread
            textFormat: Text.PlainText
            text: "replied to a thread"
            color: T.text3
            font.pixelSize: T.fontTiny - 1 + row.fs
        }

        // An emoji-only message (at most 3) is drawn big, like Slack's jumbomoji. The relay
        // decides and sends the image paths; one shared pool with the reaction chips.
        Loader {
            id: jumbo_
            visible: jumbo !== "" && sendState === ""
            sourceComponent: (jumbo !== "" && sendState === "") ? jumboComp : undefined
        }
        Component {
            id: jumboComp
            Row {
                height: 44
                spacing: 4
                Repeater {
                    model: jumbo.split("\n")
                    delegate: Image {
                        width: 40; height: 40
                        anchors.verticalCenter: parent.verticalCenter
                        sourceSize.width: 40; sourceSize.height: 40
                        source: row.client ? row.client.mediaUrl(modelData) : ""
                        asynchronous: true
                    }
                }
                Text {
                    visible: edited
                    anchors.bottom: parent.bottom
                    textFormat: Text.PlainText
                    text: "(edited)"
                    color: T.text3
                    font.pixelSize: T.fontSmall + row.fs
                }
            }
        }

        Text {
            // With You > Emoji in messages on (the default), rows holding an emoji use RichText for <img>.
            property string html: T.html(bodyHtml)
            property string richBody: row.client && row.client.emojiInText && html !== "" ? row.client.inlineEmoji(html, font.pixelSize + 3, customEmoji) : ""
            visible: text !== "" && (jumbo === "" || sendState !== "")
            width: parent.width
            textFormat: richBody !== "" ? Text.RichText : Text.StyledText
            text: (richBody !== "" ? richBody : html !== "" ? html : U.escapeHtml(body))
                  + (edited ? " <font color=\"" + T.text3 + "\">(edited)</font>" : "")
            wrapMode: Text.Wrap
            color: isSystem ? T.text2 : (sendState === "" || sendState === "failed" ? T.text : T.text2)
            font.italic: isSystem
            font.pixelSize: T.fontSmall + 1 + row.fs
            onLinkActivated: row.linkClicked(link)
        }

        // A permalink to another message: a card with a grey bar.
        Loader {
            id: quoteCard
            visible: quoteText !== "" || quoteAuthor !== ""
            sourceComponent: (quoteText !== "" || quoteAuthor !== "") ? quoteComp : undefined
        }
        Component {
            id: quoteComp
            Item {
                width: body.width
                height: quoteCol.height + 4
                Rectangle { width: 4; height: parent.height; radius: 2; color: T.lineStrong }
                Column {
                    id: quoteCol
                    x: 14; width: parent.width - 14
                    spacing: 2
                    Row {
                        spacing: 6
                        Avatar { size: 18; name: quoteAuthor; anchors.verticalCenter: parent.verticalCenter
                                 source: quoteAvatar !== "" && row.client ? row.client.avatarUrl(quoteAvatar, 18) : "" }
                        Text { textFormat: Text.PlainText; text: quoteAuthor; color: T.textBright
                               font.pixelSize: T.fontTiny + row.fs; font.bold: true; anchors.verticalCenter: parent.verticalCenter }
                    }
                    Text { width: parent.width; textFormat: Text.PlainText; text: quoteText; wrapMode: Text.Wrap
                           maximumLineCount: 4; elide: Text.ElideRight; color: T.text; font.pixelSize: T.fontTiny + 1 + row.fs }
                    Text { visible: quoteWhere !== ""; textFormat: Text.PlainText; text: "Posted in " + quoteWhere
                           color: T.text3; font.pixelSize: T.fontTiny - 2 + row.fs }
                }
            }
        }

        // An attachment or unfurl: coloured bar, title, text.
        Loader {
            id: embedCard
            visible: embedTitle !== "" || embedText !== ""
            sourceComponent: (embedTitle !== "" || embedText !== "") ? embedComp : undefined
        }
        Component {
            id: embedComp
            Item {
                width: body.width
                height: embCol.height + 4
                Rectangle { width: 4; height: parent.height; radius: 2; color: embedColor !== "" ? embedColor : T.lineStrong }
                Column {
                    id: embCol
                    x: 14; width: parent.width - 14
                    spacing: 2
                    Text { visible: embedTitle !== ""; width: parent.width; textFormat: Text.PlainText; text: embedTitle
                           wrapMode: Text.Wrap; color: T.link; font.pixelSize: T.fontSmall + row.fs; font.bold: true }
                    Text { visible: embedText !== ""; width: parent.width; textFormat: Text.PlainText; text: embedText
                           wrapMode: Text.Wrap; maximumLineCount: 5; elide: Text.ElideRight; color: T.text; font.pixelSize: T.fontTiny + 1 + row.fs }
                }
            }
        }

        // A picture: the relay's thumbnail at its real size (at most 240 wide).
        Loader {
            id: photo
            visible: thumb !== ""
            sourceComponent: (thumb !== "") ? photoComp : undefined
        }
        Component {
            id: photoComp
            Image {
                id: thumbImg
                property int w: thumbW > 0 ? Math.min(thumbW, body.width, 240) : 200
                width: w
                height: (thumbW > 0 && thumbH > 0 ? Math.round(w * thumbH / thumbW) : 150)
                sourceSize.width: width; sourceSize.height: height
                source: thumb !== "" && row.client ? row.client.mediaUrl(thumb) : ""
                asynchronous: true
                smooth: false
                Rectangle { anchors.fill: parent; color: T.skeleton; radius: 6; visible: thumbImg.status !== Image.Ready }
                MouseArea { anchors.fill: parent; onClicked: row.imageClicked(); onPressAndHold: row.longPressed() }
            }
        }

        // A file that isn't a picture: a rounded card with type, name and size.
        Loader {
            id: fileCard
            visible: fileName !== ""
            sourceComponent: (fileName !== "") ? fileComp : undefined
        }
        Component {
            id: fileComp
            Rectangle {
                width: Math.min(body.width, Math.max(fileTitle.paintedWidth, fileMeta.paintedWidth) + 68)
                height: 54
                radius: 8
                smooth: true
                color: T.raised
                border.width: 1
                border.color: T.lineStrong
                Rectangle {
                    x: 10; anchors.verticalCenter: parent.verticalCenter
                    width: 34; height: 34; radius: 6
                    color: T.blue
                    Text { anchors.centerIn: parent; textFormat: Text.PlainText
                           text: fileName.lastIndexOf(".") > 0 ? fileName.substring(fileName.lastIndexOf(".") + 1).substring(0, 4).toUpperCase() : "FILE"
                           color: "white"; font.pixelSize: 10; font.bold: true }
                }
                Column {
                    x: 54; anchors.verticalCenter: parent.verticalCenter
                    width: parent.width - 62
                    Text { id: fileTitle; width: parent.width; textFormat: Text.PlainText; text: fileName; elide: Text.ElideMiddle
                           color: T.textBright; font.pixelSize: T.fontTiny + row.fs; font.bold: true }
                    Text { id: fileMeta; textFormat: Text.PlainText; text: fileSize + (moreFiles > 0 ? " · +" + moreFiles + " more" : "")
                           color: T.text2; font.pixelSize: T.fontTiny - 2 + row.fs }
                }
            }
        }

        // Reactions: rounded chips, yours outlined in blue, then the add-reaction chip.
        Loader {
            id: reactionRow
            visible: reactions !== "" && sendState === ""
            sourceComponent: (reactions !== "" && sendState === "") ? reactionComp : undefined
        }
        Component {
            id: reactionComp
            Flow {
                id: reactFlow
                property variant items: U.parseReactions(reactions)
                width: body.width
                spacing: 18
                Repeater {
                    model: reactFlow.items
                    delegate: Rectangle {
                        width: chipRow.width + 18
                        height: 30
                        radius: 15
                        smooth: true
                        color: chipMouse.pressed ? T.pressed : (modelData.me ? T.blueTint : T.elevated)
                        border.width: 1
                        border.color: modelData.me ? T.blue : T.elevated
                        Row {
                            id: chipRow
                            anchors.centerIn: parent
                            spacing: 5
                            Image {
                                anchors.verticalCenter: parent.verticalCenter
                                width: 18; height: 18
                                sourceSize.width: 18; sourceSize.height: 18
                                source: row.client ? (modelData.img ? row.client.mediaUrl(modelData.img) : row.client.emojiUrl(modelData.key, 18)) : ""
                                asynchronous: true
                            }
                            Text {
                                anchors.verticalCenter: parent.verticalCenter
                                textFormat: Text.PlainText
                                text: modelData.n
                                color: modelData.me ? T.blue : T.text
                                font.pixelSize: T.fontTiny
                                font.bold: modelData.me
                            }
                        }
                        MouseArea { id: chipMouse; anchors.fill: parent
                                    anchors.leftMargin: -3; anchors.rightMargin: -3
                                    anchors.topMargin: -9; anchors.bottomMargin: -9
                                    onClicked: row.reactionClicked(modelData.key, !modelData.me)
                                    onPressAndHold: row.longPressed() }
                    }
                }
                Rectangle {
                    width: 44; height: 30; radius: 15
                    smooth: true
                    color: addMouse.pressed ? T.pressed : T.elevated
                    Image { anchors.centerIn: parent; width: 20; height: 20; sourceSize.width: 20; sourceSize.height: 20
                            source: "images/react-add.png"; asynchronous: true; smooth: true }
                    MouseArea { id: addMouse; anchors.fill: parent
                                anchors.leftMargin: -3; anchors.rightMargin: -3
                                anchors.topMargin: -9; anchors.bottomMargin: -9
                                onClicked: row.addReactionClicked() }
                }
            }
        }

        // "N replies  Last reply 2h ago" with the repliers' faces.
        Loader {
            id: replies
            visible: threadReplies > 0 && !row.inThread
            sourceComponent: (threadReplies > 0 && !row.inThread) ? repliesComp : undefined
        }
        Component {
            id: repliesComp
            Item {
                width: body.width
                height: 34
                Rectangle {
                    anchors.fill: parent; anchors.leftMargin: -6; anchors.rightMargin: -2
                    radius: 6
                    smooth: true
                    color: threadMouse.pressed ? T.pressed : "transparent"
                }
                Row {
                    id: faces
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: 3
                    Repeater {
                        model: threadUsers !== "" ? threadUsers.split(",") : []
                        delegate: Avatar { size: 22; uid: modelData; name: row.client ? row.client.userName(modelData) : ""
                                           source: row.client ? row.client.userAvatar(modelData, 22) : "" }
                    }
                }
                Text {
                    id: repliesText
                    anchors.left: faces.right; anchors.leftMargin: faces.width > 0 ? 8 : 0
                    anchors.verticalCenter: parent.verticalCenter
                    textFormat: Text.PlainText
                    text: threadReplies + (threadReplies === 1 ? " reply" : " replies")
                    color: T.link
                    font.pixelSize: T.fontTiny + 1 + row.fs
                    font.bold: true
                }
                Text {
                    anchors.left: repliesText.right; anchors.leftMargin: 8
                    anchors.right: parent.right
                    anchors.verticalCenter: parent.verticalCenter
                    textFormat: Text.PlainText
                    text: threadUnread ? "New replies" : (threadLatest !== "" ? "Last reply " + U.ago(threadLatest) : "")
                    elide: Text.ElideRight
                    color: threadUnread ? T.textBright : T.text3
                    font.pixelSize: T.fontTiny - 1 + row.fs
                    font.bold: threadUnread
                }
                MouseArea { id: threadMouse; anchors.fill: parent; anchors.topMargin: -4; anchors.bottomMargin: -10
                            onClicked: row.threadClicked() }
            }
        }

        // Your message on its way, or not delivered.
        Loader {
            id: sendRow
            visible: sendState !== ""
            sourceComponent: (sendState !== "") ? sendComp : undefined
        }
        Component {
            id: sendComp
            Row {
                spacing: 6
                Image {
                    anchors.verticalCenter: parent.verticalCenter
                    width: 14; height: 14
                    sourceSize.width: 14; sourceSize.height: 14
                    source: sendState === "failed" ? "images/failed.png" : "images/pending.png"
                    asynchronous: true
                    smooth: true
                }
                Text {
                    textFormat: Text.PlainText
                    text: sendNote !== "" ? sendNote : (sendState === "failed" ? "Not sent. Tap to retry." : "Sending…")
                    color: sendState === "failed" ? T.red : T.text3
                    font.pixelSize: T.fontTiny - 1
                }
            }
        }
    }
}
