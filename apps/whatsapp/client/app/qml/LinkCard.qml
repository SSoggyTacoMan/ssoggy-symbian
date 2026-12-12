import QtQuick 1.1
import com.nokia.symbian 1.1

// A link preview the relay read (W5): picture, title, a line of description and the site.
// The phone never opens the page itself; a tap on the bubble opens the link as before.
Item {
    id: card
    property string msgId: ""
    property variant info: ({})     // {url, title, desc?, thumb?}
    property bool mine: false
    property real cardW: 230

    width: cardW
    height: Math.max(pic.visible ? 56 : 0, words.height) + 10

    Rectangle {
        anchors.fill: parent
        radius: 6
        color: Qt.rgba(0, 0, 0, card.mine ? 0.18 : 0.22)
    }
    Rectangle { width: 3; height: parent.height; color: card.mine ? "white" : app.green; opacity: 0.7 }

    Image {
        id: pic
        x: 9
        y: 5
        width: 56
        height: 56
        visible: card.info.thumb === true && status !== Image.Error
        asynchronous: true
        fillMode: Image.PreserveAspectCrop
        clip: true
        smooth: true
        sourceSize: Qt.size(112, 112)   // 2x the 56 px box: bound the decode on a 680 MHz CPU
        source: card.info.thumb === true ? config.relayUrl + "/media/" + encodeURIComponent(card.msgId) + "/preview" : ""
    }

    Column {
        id: words
        x: pic.visible ? pic.x + pic.width + 8 : 11
        y: 5
        width: card.cardW - x - 6
        spacing: 1
        Text {
            width: parent.width
            text: card.info.title || ""
            wrapMode: Text.Wrap
            maximumLineCount: 2
            elide: Text.ElideRight
            textFormat: Text.PlainText
            color: card.mine ? "white" : platformStyle.colorNormalLight
            font.family: platformStyle.fontFamilyRegular
            font.pixelSize: platformStyle.fontSizeSmall
            font.bold: true
        }
        Text {
            width: parent.width
            visible: text !== ""
            text: card.info.desc || ""
            wrapMode: Text.Wrap
            maximumLineCount: 2
            elide: Text.ElideRight
            textFormat: Text.PlainText
            color: card.mine ? "#CDE7E0" : platformStyle.colorNormalMid
            font.family: platformStyle.fontFamilyRegular
            font.pixelSize: platformStyle.fontSizeSmall - 2
        }
        Text {
            width: parent.width
            text: siteOf(card.info.url || "")
            elide: Text.ElideRight
            textFormat: Text.PlainText
            color: card.mine ? "#CDE7E0" : platformStyle.colorNormalMid
            font.family: platformStyle.fontFamilyRegular
            font.pixelSize: platformStyle.fontSizeSmall - 3
        }
    }

    function siteOf(url) {
        var m = /^https?:\/\/(?:www\.)?([^\/:?#]+)/i.exec(url);
        return m ? m[1] : "";
    }
}
