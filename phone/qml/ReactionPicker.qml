// "Add reaction": your most used emoji first, then a grid of common ones. The relay draws
// each emoji as a PNG (Symbian fonts have none), so this is a grid of small images.
import QtQuick 1.1
import com.nokia.symbian 1.1
import "js/theme.js" as T
import "js/emojis.js" as E

Sheet {
    id: picker
    property variant client
    property string cid: ""
    property string mid: ""
    signal picked(string key)
    title: "Add reaction"

    property variant common: E.COMMON.slice(0, 35)
    property alias filter: filterInput.text
    property variant matches: filter === "" ? [] : E.match(filter.replace(/[: ]/g, "").toLowerCase(),
                                                           client ? client.topEmoji : [], 35)

    function openFor(cid_, mid_) {
        cid = cid_;
        mid = mid_;
        filterInput.text = "";
        open();
    }

    // Search pill: type "thu" for :thumbsup:-like names; clears each time the sheet opens.
    Rectangle {
        x: T.pad; width: parent.width - 2 * T.pad
        height: 40; radius: 20
        smooth: true
        color: T.container
        border.width: 1
        border.color: filterInput.activeFocus ? "#5E6064" : T.lineStrong
        Image { x: 12; anchors.verticalCenter: parent.verticalCenter; width: 20; height: 20
                sourceSize.width: 20; sourceSize.height: 20; source: "images/search-dim.png" }
        TextInput {
            id: filterInput
            anchors.left: parent.left; anchors.leftMargin: 40
            anchors.right: parent.right; anchors.rightMargin: 14
            anchors.verticalCenter: parent.verticalCenter
            color: T.textBright
            font.pixelSize: T.fontSmall
            inputMethodHints: Qt.ImhNoAutoUppercase | Qt.ImhNoPredictiveText
        }
        Text {
            anchors.fill: filterInput
            visible: filterInput.text === ""
            textFormat: Text.PlainText
            text: "Search emoji"
            color: T.text3
            font.pixelSize: T.fontSmall
            verticalAlignment: Text.AlignVCenter
        }
        MouseArea { anchors.fill: parent; z: -1
                    onClicked: { filterInput.forceActiveFocus(); filterInput.openSoftwareInputPanel(); } }
    }
    Item { width: 1; height: 8 }

    Column {
        width: parent.width
        visible: picker.filter !== ""
        Grid {
            x: T.pad - 2
            columns: 7
            Repeater {
                model: picker.matches
                delegate: EmojiCell { name: modelData; client: picker.client; onPicked: picker.picked(name) }
            }
        }
        Text {
            visible: picker.matches.length === 0
            x: T.pad + 4
            height: 48
            verticalAlignment: Text.AlignVCenter
            textFormat: Text.PlainText
            text: "No emoji match \u201c" + picker.filter + "\u201d"
            color: T.text2
            font.pixelSize: T.fontSmall
        }
    }

    Column {
        width: parent.width
        visible: picker.filter === ""
        Text {
            x: T.pad + 4
            height: 26
            textFormat: Text.PlainText
            text: "Frequently used"
            color: T.text2
            font.pixelSize: T.fontTiny - 1
            font.bold: true
        }
        Grid {
            x: T.pad - 2
            columns: 7
            Repeater {
                model: picker.client ? picker.client.topEmoji.slice(0, 7) : []
                delegate: EmojiCell { name: modelData; client: picker.client; onPicked: picker.picked(name) }
            }
        }
        Item { width: 1; height: 6 }
        Text {
            x: T.pad + 4
            height: 26
            textFormat: Text.PlainText
            text: "Smileys & more"
            color: T.text2
            font.pixelSize: T.fontTiny - 1
            font.bold: true
        }
        Grid {
            x: T.pad - 2
            columns: 7
            Repeater {
                model: picker.common
                delegate: EmojiCell { name: modelData; client: picker.client; onPicked: picker.picked(name) }
            }
        }
    }
}
