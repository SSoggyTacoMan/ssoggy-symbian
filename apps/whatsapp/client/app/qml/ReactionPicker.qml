import QtQuick 1.1
import com.nokia.symbian 1.1
import "js/Emoji.js" as Emoji
import "js/Store.js" as Store

// The reaction picker: WhatsApp's six and "+" for all the others; tap outside to close.
// Part of ChatPage.qml: uses its ids (page, msgs, list, header, contextBar, ...).
Item {
    id: reactPicker
    property bool shown: page.reactIndex >= 0 && page.reactIndex < msgs.count
    property string current: shown ? msgs.get(page.reactIndex).myReaction : ""
    property bool full: false  // the grid of every emoji the app carries
    onShownChanged: if (!shown) full = false
    opacity: shown ? 1 : 0
    visible: opacity > 0
    Behavior on opacity { enabled: !Store.liteMode();  NumberAnimation { duration: 140 } }

    function pick(e) {
        var mid = page.reactId;
        page.reactId = "";
        page.reactY = -1;
        page.react(mid, e);
    }

    Rectangle { anchors.fill: parent; color: Qt.rgba(0, 0, 0, 0.45) }
    MouseArea { anchors.fill: parent; onClicked: { page.reactId = ""; page.reactY = -1; } }

    Rectangle {
        id: quickBar
        visible: !reactPicker.full
        anchors.horizontalCenter: parent.horizontalCenter
        // above the message when we know where it is, else just above the message box
        y: page.reactY >= 0 ? Math.max(header.height + 8, Math.min(page.reactY - height - 6, contextBar.y - height - 8))
                            : contextBar.y - height - 16
        width: quickRow.width + 16
        height: 58
        radius: 29
        smooth: true
        color: "#233138"
        scale: reactPicker.shown ? 1 : 0.7
        Behavior on scale { enabled: !Store.liteMode();  NumberAnimation { duration: 200; easing.type: Easing.OutBack } }
        MouseArea { anchors.fill: parent }  // a tap between the emoji doesn't close it
        Row {
            id: quickRow
            anchors.centerIn: parent
            spacing: 2
            Repeater {
                model: Emoji.BUNDLED.slice(0, Emoji.QUICK)
                EmojiButton {
                    emoji: modelData[0]
                    source: "../emoji/" + modelData[1] + ".png"
                    selected: reactPicker.current !== "" && Emoji.same(reactPicker.current, modelData[0])
                    onPicked: reactPicker.pick(emoji)
                }
            }
            Item {  // more
                width: 42
                height: 42
                Rectangle {
                    anchors.centerIn: parent
                    width: 32
                    height: 32
                    radius: 16
                    smooth: true
                    color: Qt.rgba(1, 1, 1, moreMouse.pressed ? 0.3 : 0.16)
                    Text {
                        anchors.centerIn: parent
                        anchors.verticalCenterOffset: -1
                        text: "+"
                        color: "white"
                        font.family: platformStyle.fontFamilyRegular
                        font.pixelSize: 24
                    }
                }
                MouseArea { id: moreMouse; anchors.fill: parent; onClicked: reactPicker.full = true }
            }
        }
    }

    Rectangle {  // every emoji, in a grid that slides up from the bottom
        id: fullPanel
        anchors { left: parent.left; right: parent.right }
        height: Math.min(330, parent.height - header.height - 20)
        y: reactPicker.full ? parent.height - height : parent.height
        Behavior on y { enabled: !Store.liteMode();  NumberAnimation { duration: 200; easing.type: Easing.OutQuad } }
        color: "#1F2C34"
        MouseArea { anchors.fill: parent }
        Text {
            id: fullTitle
            anchors { left: parent.left; leftMargin: platformStyle.paddingLarge; top: parent.top; topMargin: 10 }
            text: "React with"
            color: platformStyle.colorNormalMid
            font.family: platformStyle.fontFamilyRegular
            font.pixelSize: platformStyle.fontSizeSmall
        }
        GridView {
            id: grid
            anchors { left: parent.left; right: parent.right; top: fullTitle.bottom; topMargin: 6; bottom: parent.bottom }
            anchors.leftMargin: (parent.width - Math.floor(parent.width / 50) * 50) / 2
            clip: true
            cellWidth: 50
            cellHeight: 50
            model: reactPicker.full ? Emoji.BUNDLED : []
            delegate: EmojiButton {
                width: 50
                height: 50
                emoji: modelData[0]
                source: "../emoji/" + modelData[1] + ".png"
                selected: reactPicker.current !== "" && Emoji.same(reactPicker.current, modelData[0])
                onPicked: reactPicker.pick(emoji)
            }
        }
        ScrollDecorator { flickableItem: grid }
    }
}
