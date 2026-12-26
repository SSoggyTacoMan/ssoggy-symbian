// Replay as full-screen cards you tap through: right for the next one, left
// for the one before. After BitChord's ReplayStories.kt (GPL-3.0, see
// NOTICE.md), without its clock and motion: a card stays until you tap.
import QtQuick 1.1
import com.nokia.symbian 1.1
import "../components"
import "../js/util.js" as Util
import "../js/haptic.js" as Haptic

Page {
    id: page
    property Item store
    property bool showMiniPlayer: false
    property variant summary: null
    property variant cards: summary ? Util.storyCards(summary) : []
    property int at: 0
    property variant card: at < cards.length ? cards[at] : ({kicker: "", title: "", sub: "", img: "", rows: []})

    orientationLock: PageOrientation.LockPortrait

    function step(by) {
        if (at + by >= cards.length)
            pageStack.pop();
        else if (at + by >= 0)
            at += by;
        Haptic.play("tick");
    }

    tools: ToolBarLayout {
        ToolButton {
            iconSource: "toolbar-back"
            onClicked: pageStack.pop()
        }
    }

    Rectangle {
        anchors.fill: parent
        color: "#121212"
    }

    Image {
        anchors.fill: parent
        asynchronous: true
        fillMode: Image.Stretch
        property int w: page.width > 0 ? Math.round(page.width / 8) * 8 : 360
        property int h: page.height > 0 ? Math.round(page.height / 8) * 8 : 640
        sourceSize.width: w
        sourceSize.height: h
        source: page.card.img ? page.store.mesh(page.card.img, w, h) : ""
    }

    Rectangle {
        anchors.fill: parent
        color: "#66000000"
    }

    // How far along: one short bar per card.
    Row {
        id: bars
        x: platformStyle.paddingLarge
        y: platformStyle.paddingLarge
        spacing: 4

        Repeater {
            model: page.cards.length
            Rectangle {
                width: (page.width - 2 * platformStyle.paddingLarge - 4 * (page.cards.length - 1)) / Math.max(1, page.cards.length)
                height: 3
                color: index <= page.at ? "#ffffff" : "#4dffffff"
            }
        }
    }

    Column {
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.verticalCenter: parent.verticalCenter
        anchors.margins: 2 * platformStyle.paddingLarge
        spacing: platformStyle.paddingMedium

        Cover {
            width: 200
            height: 200
            visible: page.card.img !== "" && page.card.rows.length === 0
            store: page.store
            url: page.card.img
            size: 200
        }

        Text {
            width: parent.width
            wrapMode: Text.WordWrap
            color: "#ccffffff"
            font.family: platformStyle.fontFamilyRegular
            font.pixelSize: platformStyle.fontSizeMedium
            textFormat: Text.PlainText
            text: page.card.kicker
        }
        Text {
            width: parent.width
            wrapMode: Text.WordWrap
            maximumLineCount: 3
            elide: Text.ElideRight
            visible: text !== ""
            color: "#ffffff"
            font.family: platformStyle.fontFamilyRegular
            font.pixelSize: page.card.title.length > 12 ? 34 : 54
            font.bold: true
            textFormat: Text.PlainText   // remote string: never auto-detect rich text
            text: page.card.title
        }
        Text {
            width: parent.width
            wrapMode: Text.WordWrap
            visible: text !== ""
            color: "#ccffffff"
            font.family: platformStyle.fontFamilyRegular
            font.pixelSize: platformStyle.fontSizeMedium
            textFormat: Text.PlainText   // remote string: never auto-detect rich text
            text: page.card.sub
        }

        Repeater {
            model: page.card.rows
            Text {
                width: page.width - 4 * platformStyle.paddingLarge
                elide: Text.ElideRight
                color: "#ffffff"
                font.family: platformStyle.fontFamilyRegular
                font.pixelSize: platformStyle.fontSizeLarge
                font.bold: true
                textFormat: Text.PlainText   // remote string: never auto-detect rich text
                text: (index + 1) + "  " + modelData
            }
        }
    }

    MouseArea {
        anchors.fill: parent
        onClicked: page.step(mouse.x < width / 3 ? -1 : 1)
    }
}
