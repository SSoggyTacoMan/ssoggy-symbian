import QtQuick 1.1
import com.nokia.symbian 1.1
import "js/format.js" as Format
import "js/strings.js" as Strings

// The relay's text of a message or study guide: the marked-up body, its links and its files.
Column {
    id: block
    property variant doc: null          // {body_markup, truncated, links, attachments}
    signal save(variant attachment)
    width: parent ? parent.width : 360
    spacing: 8

    Rectangle {
        x: 8
        width: block.width - 16
        height: bodyText.height + 24
        visible: !!block.doc && !!block.doc.body_markup
        radius: 6
        color: app.cardColor
        border.color: app.borderColor
        border.width: 1

        Text {
            id: bodyText
            x: 12
            y: 12
            width: parent.width - 24
            textFormat: Text.StyledText
            wrapMode: Text.Wrap
            text: block.doc ? Format.styled(block.doc.body_markup, "#7CB6F0") : ""
            color: app.textColor
            font.pixelSize: 14
        }
    }
    Text {
        x: 12
        width: block.width - 24
        visible: !!block.doc && !!block.doc.truncated
        textFormat: Text.PlainText
        wrapMode: Text.Wrap
        text: Strings.truncatedBody
        color: app.subColor
        font.pixelSize: 11
        font.italic: true
    }

    Text {
        x: 12
        visible: !!block.doc && !!block.doc.links && block.doc.links.length > 0
        textFormat: Text.PlainText
        text: Strings.links
        color: app.textColor
        font.pixelSize: 14
        font.bold: true
    }
    Repeater {
        model: block.doc && block.doc.links ? block.doc.links : []
        delegate: Rectangle {
            x: 8
            width: block.width - 16
            height: 44
            radius: 6
            color: linkMouse.pressed ? "#1E3A54" : app.cardColor
            border.color: app.borderColor
            border.width: 1
            Text {
                x: 10
                width: parent.width - 20
                anchors.verticalCenter: parent.verticalCenter
                textFormat: Text.PlainText
                elide: Text.ElideRight
                text: modelData.text ? modelData.text : modelData.url
                color: app.accentLight
                font.pixelSize: 13
            }
            MouseArea {
                id: linkMouse
                anchors.fill: parent
                onClicked: app.openLink(modelData.url)
            }
        }
    }

    Text {
        x: 12
        visible: !!block.doc && !!block.doc.attachments && block.doc.attachments.length > 0
        textFormat: Text.PlainText
        text: Strings.attachments
        color: app.textColor
        font.pixelSize: 14
        font.bold: true
    }
    Repeater {
        model: block.doc && block.doc.attachments ? block.doc.attachments : []
        delegate: Rectangle {
            x: 8
            width: block.width - 16
            height: 58
            radius: 6
            color: app.cardColor
            border.color: app.borderColor
            border.width: 1
            Text {
                x: 10
                y: 8
                width: parent.width - 128
                textFormat: Text.PlainText
                elide: Text.ElideRight
                text: modelData.name || ""
                color: app.textColor
                font.pixelSize: 13
                font.bold: true
            }
            Text {
                x: 10
                y: 29
                width: parent.width - 128
                textFormat: Text.PlainText
                elide: Text.ElideRight
                text: Format.formatSize(modelData.size) + (modelData.mime ? " · " + modelData.mime : "")
                color: app.subColor
                font.pixelSize: 10
            }
            Chip {
                x: parent.width - 116
                y: 7
                preferredWidth: 108
                text: Strings.download
                onClicked: block.save(modelData)
            }
        }
    }
}
