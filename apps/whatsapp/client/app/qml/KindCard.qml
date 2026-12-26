import QtQuick 1.1
import com.nokia.symbian 1.1
import "js/Util.js" as Util

// The body of a message whose relay `kind` is video, gif, file, location, contact, poll or viewonce (W5).
// Older relays send none of these: then the bubble shows its text label as before.
Item {
    id: card
    property string msgId: ""
    property string kind: ""
    property variant ex: ({})       // the message's structured fields (video, file, location, contact, poll)
    property bool mine: false
    property real cardW: 230
    signal tapped
    signal held

    property color sub: mine ? "#CDE7E0" : platformStyle.colorNormalMid
    property color main: mine ? "white" : platformStyle.colorNormalLight
    property bool downloading: app.downloadId === msgId

    width: cardW
    height: loader.item ? loader.item.height : 0

    Loader {
        id: loader
        width: card.cardW
        sourceComponent: card.kind === "video" || card.kind === "gif" ? videoComp
                       : card.kind === "file" ? fileComp
                       : card.kind === "location" ? locationComp
                       : card.kind === "contact" ? contactComp
                       : card.kind === "poll" ? pollComp
                       : card.kind === "viewonce" ? viewOnceComp : null
    }

    MouseArea {
        anchors.fill: parent
        onClicked: card.tapped()
        onPressAndHold: card.held()
    }

    Component {
        id: videoComp
        Item {
            width: card.cardW
            height: Math.round(card.cardW * 9 / 16)
            Rectangle { anchors.fill: parent; color: Qt.rgba(0, 0, 0, 0.35) }
            Image {
                id: still
                anchors.fill: parent
                // decode at the card's display size, not at whatever the thumb's natural size is
                sourceSize.width: card.cardW
                sourceSize.height: Math.round(card.cardW * 9 / 16)
                asynchronous: true
                fillMode: Image.PreserveAspectCrop
                clip: true
                smooth: true
                source: config.relayUrl + "/media/" + encodeURIComponent(card.msgId) + "/thumb"
            }
            Rectangle {  // play button, or download progress while the clip comes down
                anchors.centerIn: parent
                width: 48
                height: 48
                radius: 24
                smooth: true
                color: Qt.rgba(0, 0, 0, 0.55)
                Image {
                    anchors.centerIn: parent
                    anchors.horizontalCenterOffset: 2
                    visible: !card.downloading
                    source: "../images/play.png"
                }
                Text {
                    anchors.centerIn: parent
                    visible: card.downloading
                    text: Math.round(app.downloadFraction * 100) + "%"
                    color: "white"
                    font.family: platformStyle.fontFamilyRegular
                    font.pixelSize: platformStyle.fontSizeSmall
                }
            }
            Rectangle {  // GIF badge, or length and size
                anchors { left: parent.left; bottom: parent.bottom; margins: 6 }
                width: label.paintedWidth + 10
                height: label.paintedHeight + 4
                radius: 4
                color: Qt.rgba(0, 0, 0, 0.6)
                visible: label.text !== ""
                Text {
                    id: label
                    anchors.centerIn: parent
                    text: card.kind === "gif" ? "GIF"
                        : Util.videoLabel(card.ex.video ? card.ex.video.secs || 0 : 0, card.ex.video ? card.ex.video.size || 0 : 0)
                    color: "white"
                    font.family: platformStyle.fontFamilyRegular
                    font.pixelSize: platformStyle.fontSizeSmall - 2
                    font.bold: card.kind === "gif"
                }
            }
        }
    }

    Component {
        id: fileComp
        Row {
            width: card.cardW
            height: Math.max(48, docText.height + 8)
            spacing: 8
            Image { anchors.verticalCenter: parent.verticalCenter; source: "../images/doc.png" }
            Column {
                id: docText
                anchors.verticalCenter: parent.verticalCenter
                width: card.cardW - 28 - 8 - 28 - 8
                Text {
        textFormat: Text.PlainText   // remote string: never let rich text auto-detect
                    width: parent.width
                    text: card.ex.file ? card.ex.file.name : ""
                    wrapMode: Text.WrapAtWordBoundaryOrAnywhere
                    maximumLineCount: 2
                    elide: Text.ElideRight
                    color: card.main
                    font.family: platformStyle.fontFamilyRegular
                    font.pixelSize: platformStyle.fontSizeMedium
                }
                Text {
                    width: parent.width
                    text: card.downloading ? "Downloading " + Math.round(app.downloadFraction * 100) + "%"
                        : Util.fileLabel(card.ex.file ? card.ex.file.size : 0, card.ex.file ? card.ex.file.name : "")
                    color: card.sub
                    font.family: platformStyle.fontFamilyRegular
                    font.pixelSize: platformStyle.fontSizeSmall
                }
            }
            Image {
                anchors.verticalCenter: parent.verticalCenter
                source: "../images/download.png"
                opacity: card.downloading ? 0.3 : 0.8
            }
        }
    }

    Component {
        id: locationComp
        Row {
            width: card.cardW
            height: Math.max(36, place.height)
            spacing: 8
            Image { anchors.verticalCenter: parent.verticalCenter; source: "../images/pin.png" }
            Column {
                id: place
                anchors.verticalCenter: parent.verticalCenter
                width: card.cardW - 36
                Text {
        textFormat: Text.PlainText   // remote string: never let rich text auto-detect
                    width: parent.width
                    text: card.ex.location && card.ex.location.label !== "" ? card.ex.location.label : "Location"
                    wrapMode: Text.Wrap
                    maximumLineCount: 2
                    elide: Text.ElideRight
                    color: card.main
                    font.family: platformStyle.fontFamilyRegular
                    font.pixelSize: platformStyle.fontSizeMedium
                }
                Text {
                    width: parent.width
                    wrapMode: Text.Wrap
                    text: card.ex.location ? card.ex.location.lat.toFixed(4) + ", " + card.ex.location.lon.toFixed(4) + "  ·  Tap for map" : ""
                    color: card.sub
                    font.family: platformStyle.fontFamilyRegular
                    font.pixelSize: platformStyle.fontSizeSmall
                }
            }
        }
    }

    Component {
        id: contactComp
        Row {
            width: card.cardW
            height: Math.max(36, who.height)
            spacing: 8
            Image { anchors.verticalCenter: parent.verticalCenter; source: "../images/contact.png" }
            Column {
                id: who
                anchors.verticalCenter: parent.verticalCenter
                width: card.cardW - 36
                Text {
        textFormat: Text.PlainText   // remote string: never let rich text auto-detect
                    width: parent.width
                    text: card.ex.contact && card.ex.contact.name !== "" ? card.ex.contact.name : "Contact"
                    elide: Text.ElideRight
                    color: card.main
                    font.family: platformStyle.fontFamilyRegular
                    font.pixelSize: platformStyle.fontSizeMedium
                    font.bold: true
                }
                Repeater {
                    model: card.ex.contact ? card.ex.contact.numbers : []
                    Text {
                        width: who.width
                        text: modelData
                        elide: Text.ElideRight
                        color: card.sub
                        font.family: platformStyle.fontFamilyRegular
                        font.pixelSize: platformStyle.fontSizeSmall
                    }
                }
            }
        }
    }

    Component {
        id: pollComp
        Column {
            width: card.cardW
            spacing: 4
            Row {
                spacing: 6
                Image { anchors.verticalCenter: parent.verticalCenter; source: "../images/poll.png" }
                Text {
                    textFormat: Text.PlainText   // remote string: never let rich text auto-detect
                    width: card.cardW - 26
                    text: card.ex.poll ? card.ex.poll.q : ""
                    wrapMode: Text.Wrap
                    color: card.main
                    font.family: platformStyle.fontFamilyRegular
                    font.pixelSize: platformStyle.fontSizeMedium
                    font.bold: true
                }
            }
            Repeater {
                model: card.ex.poll ? card.ex.poll.options : []
                Rectangle {
                    width: card.cardW
                    height: opt.paintedHeight + 10
                    radius: 6
                    color: Qt.rgba(1, 1, 1, card.mine ? 0.14 : 0.08)
                    Text {
                        id: opt
                        x: 8
                        anchors.verticalCenter: parent.verticalCenter
                        width: parent.width - 16
                        text: modelData
                        wrapMode: Text.Wrap
                        color: card.main
                        font.family: platformStyle.fontFamilyRegular
                        font.pixelSize: platformStyle.fontSizeSmall
                    }
                }
            }
            Text {
                text: (card.ex.poll && card.ex.poll.multi ? "Several answers allowed. " : "") + "Vote on your main phone."
                color: card.sub
                font.family: platformStyle.fontFamilyRegular
                font.pixelSize: platformStyle.fontSizeSmall - 2
                font.italic: true
            }
        }
    }

    Component {
        id: viewOnceComp
        Row {
            width: card.cardW
            height: 30
            spacing: 8
            Image { anchors.verticalCenter: parent.verticalCenter; source: "../images/viewonce.png" }
            Text {
                anchors.verticalCenter: parent.verticalCenter
                width: card.cardW - 32
                text: "View once: open it on your main phone"
                wrapMode: Text.Wrap
                color: card.sub
                font.family: platformStyle.fontFamilyRegular
                font.pixelSize: platformStyle.fontSizeSmall
                font.italic: true
            }
        }
    }
}
