// Feeds: the subscriptions, adding one, and the bundle of Dutch media.
import QtQuick 1.1
import com.nokia.symbian 1.1
import "../components"
import "../js/format.js" as F
import "../js/strings.js" as S
import "../js/theme.js" as T
import "../js/util.js" as U

Item {
    id: tab
    property variant client
    property variant app
    property bool adding: false
    property bool ready: client ? true : false
    property int chosen: 0
    property string chosenTitle: ""

    function toTop() { list.positionViewAtBeginning(); }
    function openMenu(id, title) {
        chosen = id;
        chosenTitle = title;
        menu.open();
    }
    function add(url) {
        adding = true;
        client.addFeed(url, function (ok, message) {
            adding = false;
            tab.app.toast(message);
        });
    }

    Header {
        id: header
        title: S.tabFeeds
        detail: tab.adding ? S.addBusy : (tab.ready && tab.client.presetAll > 0 ? S.presetBusy(tab.client.presetDone, tab.client.presetAll) : "")
        room: 48
        onClicked: tab.toTop()
        IconButton {
            anchors { right: parent.right; rightMargin: 4; verticalCenter: parent.verticalCenter }
            icon: "add.png"
            enabled: !tab.adding
            onClicked: { prompt.mode = "add"; prompt.ask(S.addFeed, S.addFeedPlaceholder, "", S.add); }
        }
    }

    ListView {
        id: list
        anchors { left: parent.left; right: parent.right; top: header.bottom; bottom: parent.bottom }
        clip: true
        model: tab.ready ? tab.client.feedModel : null
        delegate: Rectangle {
            width: list.width
            height: 64
            color: rowMouse.pressed ? T.pressed : T.bg
            Rectangle {
                id: tile
                anchors { left: parent.left; leftMargin: T.pad; verticalCenter: parent.verticalCenter }
                width: 36; height: 36
                radius: 6
                color: icon.status === Image.Ready ? "transparent" : T.pressed
                PlainText { anchors.centerIn: parent; visible: icon.status !== Image.Ready; text: model.letter; color: T.accent; font.bold: true }
                Image {
                    id: icon
                    anchors.fill: parent
                    sourceSize.width: 36; sourceSize.height: 36
                    asynchronous: true
                    source: model.icon !== "" && tab.ready ? tab.client.base + model.icon : ""
                }
            }
            PlainText {
                anchors { left: tile.right; leftMargin: T.pad; right: count.left; rightMargin: 8; verticalCenter: parent.verticalCenter }
                text: model.title
                font.pixelSize: T.normal - 1
            }
            PlainText {
                id: count
                anchors { right: warning.visible ? warning.left : parent.right; rightMargin: T.pad; verticalCenter: parent.verticalCenter }
                text: model.unread > 0 ? F.badge(model.unread) : ""
                color: T.accent
                font.pixelSize: T.small
                font.bold: true
            }
            Rectangle { anchors.bottom: parent.bottom; x: T.pad; width: parent.width - 2 * T.pad; height: 1; color: T.line }
            MouseArea {
                id: rowMouse
                anchors.fill: parent
                onClicked: tab.app.openFeed(model.fid, model.title)
                onPressAndHold: tab.openMenu(model.fid, model.title)
            }
            IconButton {
                id: warning
                visible: model.problem !== ""
                anchors { right: parent.right; rightMargin: 4; verticalCenter: parent.verticalCenter }
                icon: "warning.png"
                onClicked: tab.app.tell(S.feedProblem, model.problem)
            }
        }
        footer: Column {
            width: list.width
            PlainText {
                x: T.pad; width: list.width - 2 * T.pad; height: implicitHeight + 2 * T.pad
                visible: tab.ready && tab.client.feedModel.count > 0
                verticalAlignment: Text.AlignVCenter
                wrapMode: Text.WordWrap
                text: S.holdHint
                color: T.text3
                font.pixelSize: T.tiny
            }
            Repeater {
                model: tab.ready ? tab.client.presets : []
                Column {
                    visible: modelData.missing > 0
                    x: T.pad
                    width: list.width - 2 * T.pad
                    height: visible ? implicitHeight : 0
                    spacing: 8
                    Item { width: 1; height: 8 }
                    PlainText { text: S.suggestions; color: T.text2; font.pixelSize: T.tiny; font.bold: true }
                    PlainText { width: parent.width; text: modelData.name; font.bold: true }
                    PushButton { text: S.presetText(modelData.missing); onClicked: tab.client.installPreset(modelData.id) }
                    Item { width: 1; height: 8 }
                }
            }
        }
        ScrollDecorator { flickableItem: list }
    }

    EmptyState {
        anchors { horizontalCenter: parent.horizontalCenter; bottom: parent.bottom; bottomMargin: 60 }
        visible: tab.ready && tab.client.feedModel.count === 0 && !tab.client.loading
        title: tab.ready && tab.client.offline ? S.offlineEmpty : S.noFeeds
        text: tab.ready && tab.client.offline ? "" : S.noFeedsText
    }

    ContextMenu {
        id: menu
        content: MenuLayout {
            MenuItem { text: S.rename; onClicked: { prompt.mode = "rename"; prompt.ask(S.rename, S.renamePlaceholder, tab.chosenTitle, S.save); } }
            MenuItem { text: S.refreshFeed; onClicked: tab.client.refreshFeed(tab.chosen) }
            MenuItem {
                text: S.remove
                onClicked: {
                    var id = tab.chosen;
                    tab.app.confirm(tab.chosenTitle, S.removeAsk, S.remove, function () { tab.client.removeFeed(id); });
                }
            }
        }
    }

    Prompt {
        id: prompt
        property string mode: "add"
        allowEmpty: mode === "rename"       // an empty name brings the feed's own title back
        onAccepted: {
            if (mode === "add")
                tab.add(text);
            else
                tab.client.renameFeed(tab.chosen, text);
        }
    }
}
