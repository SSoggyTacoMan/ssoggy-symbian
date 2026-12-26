import QtQuick 1.1
import "js/format.js" as Format
import "js/strings.js" as Strings

// The relay's text of a message or study guide: the marked-up body, its links and its files.
Column {
    id: block
    property variant doc: null          // {body_markup, truncated, links, attachments}
    property int linkCount: doc && doc.links ? doc.links.length : 0
    property int fileCount: doc && doc.attachments ? doc.attachments.length : 0
    signal save(variant attachment)
    width: parent ? parent.width : 360

    Text {
        x: ui.margin
        width: block.width - 2 * ui.margin
        visible: !!block.doc && !!block.doc.body_markup
        textFormat: Text.StyledText
        wrapMode: Text.Wrap
        text: block.doc ? Format.styled(block.doc.body_markup, ui.light ? "#1F55C4" : "#9CBCFF") : ""
        color: ui.text
        font.pixelSize: ui.body
        lineHeight: 1.12
    }
    Item { width: 1; height: 12; visible: !!block.doc && !!block.doc.truncated }
    Notice { visible: !!block.doc && !!block.doc.truncated; icon: "file"; text: Strings.truncatedBody }

    Section { visible: block.linkCount > 0; text: Strings.links }
    Repeater {
        model: block.linkCount > 0 ? block.doc.links : []
        delegate: ListRow {
            icon: "link"
            title: modelData.text ? modelData.text : modelData.url
            tone: "accent"
            first: index === 0
            last: index === block.linkCount - 1
            onClicked: app.openLink(modelData.url)
        }
    }

    Section { visible: block.fileCount > 0; text: Strings.attachments }
    Repeater {
        model: block.fileCount > 0 ? block.doc.attachments : []
        delegate: ListRow {
            icon: /^image\//.test(modelData.mime || "") ? "image" : "file"
            title: modelData.name || ""
            sub: Format.formatSize(modelData.size)
            first: index === 0
            last: index === block.fileCount - 1
            onClicked: block.save(modelData)
            Icon { name: "download"; accent: true }
        }
    }
}
