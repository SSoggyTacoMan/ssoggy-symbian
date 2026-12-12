import QtQuick 1.1
import com.nokia.symbian 1.1
import "js/Util.js" as Util

// Group info (W6): picture, name, description and members. Read only: adding, removing or
// promoting people is never offered from this phone.
Page {
    id: page
    property string chatId: ""
    property string chatName: ""
    property string initials: ""
    property bool loading: true
    property string error: ""
    property string desc: ""
    property int count: 0
    property bool announce: false
    property double created: 0

    tools: ToolBarLayout {
        ToolButton { iconSource: "toolbar-back"; onClicked: pageStack.pop() }
    }

    ListModel { id: members }

    function load() {
        loading = true;
        error = "";
        app.request("GET", "/groups/" + encodeURIComponent(chatId), null, function (status, data) {
            loading = false;
            if (status !== 200 || !data) {
                error = Util.friendlyError(status, data);
                return;
            }
            if (data.name)
                chatName = data.name;
            desc = data.desc || "";
            count = data.count || 0;
            announce = !!data.announce;
            created = data.created || 0;
            members.clear();
            var list = data.members || [];
            for (var i = 0; i < list.length; i++)
                members.append({ name: list[i].name, initials: list[i].initials || "?", admin: !!list[i].admin,
                                 owner: !!list[i].owner, me: !!list[i].me });
        });
    }
    Component.onCompleted: load()

    ListView {
        id: list
        anchors.fill: parent
        clip: true
        model: members
        cacheBuffer: 400
        header: Column {
            width: list.width
            spacing: 6
            Item { width: 1; height: 16 }
            Avatar {
                anchors.horizontalCenter: parent.horizontalCenter
                chatId: page.chatId
                initials: page.initials
                size: 96
            }
            Text {
        textFormat: Text.PlainText   // remote string: never let rich text auto-detect
                width: parent.width - 2 * platformStyle.paddingLarge
                anchors.horizontalCenter: parent.horizontalCenter
                horizontalAlignment: Text.AlignHCenter
                text: page.chatName
                wrapMode: Text.Wrap
                color: platformStyle.colorNormalLight
                font.family: platformStyle.fontFamilyRegular
                font.pixelSize: platformStyle.fontSizeLarge
                font.bold: true
            }
            Text {
                anchors.horizontalCenter: parent.horizontalCenter
                visible: page.count > 0
                text: "Group · " + page.count + (page.count === 1 ? " member" : " members")
                      + (page.created > 0 ? " · since " + Qt.formatDate(new Date(page.created * 1000), "MMM yyyy") : "")
                color: platformStyle.colorNormalMid
                font.family: platformStyle.fontFamilyRegular
                font.pixelSize: platformStyle.fontSizeSmall
            }
            Text {
                width: parent.width - 2 * platformStyle.paddingLarge
                anchors.horizontalCenter: parent.horizontalCenter
                visible: page.desc !== ""
                text: page.desc
                horizontalAlignment: Text.AlignHCenter
                wrapMode: Text.Wrap
                textFormat: Text.PlainText
                color: platformStyle.colorNormalLight
                font.family: platformStyle.fontFamilyRegular
                font.pixelSize: platformStyle.fontSizeSmall
            }
            Text {
                width: parent.width - 2 * platformStyle.paddingLarge
                anchors.horizontalCenter: parent.horizontalCenter
                visible: page.announce
                text: "Only admins can send messages"
                color: platformStyle.colorNormalMid
                font.family: platformStyle.fontFamilyRegular
                font.pixelSize: platformStyle.fontSizeSmall
                font.italic: true
            }
            Item { width: 1; height: 8 }
            Text {
                x: platformStyle.paddingLarge
                visible: members.count > 0
                text: members.count < page.count ? "First " + members.count + " members" : "Members"
                color: app.green
                font.family: platformStyle.fontFamilyRegular
                font.pixelSize: platformStyle.fontSizeSmall
                font.bold: true
            }
        }
        delegate: Item {
            width: list.width
            height: 56
            Avatar {
                id: face
                anchors { left: parent.left; leftMargin: platformStyle.paddingLarge; verticalCenter: parent.verticalCenter }
                chatId: ""
                colorKey: model.name
                initials: model.initials
                size: 38
            }
            Text {
        textFormat: Text.PlainText   // remote string: never let rich text auto-detect
                anchors {
                    left: face.right; leftMargin: platformStyle.paddingMedium
                    right: badge.left; rightMargin: platformStyle.paddingMedium
                    verticalCenter: parent.verticalCenter
                }
                text: model.name
                elide: Text.ElideRight
                color: platformStyle.colorNormalLight
                font.family: platformStyle.fontFamilyRegular
                font.pixelSize: platformStyle.fontSizeMedium
            }
            Rectangle {
                id: badge
                anchors { right: parent.right; rightMargin: platformStyle.paddingLarge; verticalCenter: parent.verticalCenter }
                visible: model.admin
                width: visible ? badgeText.paintedWidth + 12 : 0
                height: badgeText.paintedHeight + 4
                radius: 4
                color: "transparent"
                border.color: app.green
                border.width: 1
                Text {
                    id: badgeText
                    anchors.centerIn: parent
                    text: model.owner ? "Owner" : "Admin"
                    color: app.green
                    font.family: platformStyle.fontFamilyRegular
                    font.pixelSize: platformStyle.fontSizeSmall - 2
                }
            }
        }
        footer: Item { width: 1; height: 24 }
    }
    ScrollDecorator { flickableItem: list }

    BusyIndicator {
        anchors.centerIn: parent
        running: page.loading
        visible: running
    }
    Column {
        anchors.centerIn: parent
        visible: !page.loading && page.error !== ""
        spacing: 12
        Label { anchors.horizontalCenter: parent.horizontalCenter; text: page.error; color: platformStyle.colorNormalMid; textFormat: Text.PlainText }  // remote: never auto-detect rich text
        Button { anchors.horizontalCenter: parent.horizontalCenter; text: "Try again"; onClicked: page.load() }
    }
}
