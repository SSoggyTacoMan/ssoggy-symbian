// A user's profile card (quality plan D6): avatar, name, status, roles in the open
// server, mutual servers, and a Message button that opens (or creates) the DM.
// Opened by tapping an avatar in chat.
import QtQuick 1.1
import com.nokia.symbian 1.1
import "js/theme.js" as T

Page {
    id: page
    property variant client
    property variant app
    property string userId: ""
    property string guildId: ""
    objectName: "userprofile"
    orientationLock: PageOrientation.LockPortrait

    property variant profile: null
    property bool loading: false
    property string error: ""
    property bool dmBusy: false

    tools: ToolBarLayout {
        ToolButton { iconSource: "toolbar-back"; onClicked: pageStack.pop() }
    }

    Rectangle { anchors.fill: parent; color: T.bgChat }

    PageHeader {
        id: header
        title: "Profile"
        client: page.client
    }

    Flickable {
        id: flick
        anchors.top: header.bottom
        anchors.bottom: parent.bottom
        width: parent.width
        contentHeight: col.height + 16
        clip: true
        boundsBehavior: Flickable.StopAtBounds

        Column {
            id: col
            x: T.pad; y: 12
            width: parent.width - 2 * T.pad
            spacing: 12

            Row {
                spacing: 12
                Image {
                    width: 64; height: 64
                    sourceSize.width: 64; sourceSize.height: 64
                    source: page.profile && page.client ? page.client.mediaUrl(page.profile.avatar) : ""
                    asynchronous: true; smooth: false
                    Rectangle { anchors.fill: parent; color: T.skeleton; visible: parent.status !== Image.Ready }
                }
                Column {
                    spacing: 2
                    anchors.verticalCenter: parent.verticalCenter
                    Text {
                        textFormat: Text.PlainText
                        text: page.profile ? page.profile.name : "…"
                        color: platformStyle.colorNormalLight
                        font.pixelSize: T.fontLarge; font.bold: true
                    }
                    Text {
                        textFormat: Text.PlainText
                        text: page.profile ? "@" + page.profile.username : ""
                        color: platformStyle.colorNormalMid
                        font.pixelSize: T.fontSmall
                    }
                    Text {
                        textFormat: Text.PlainText
                        visible: !!(page.profile && page.profile.status)
                        text: !page.profile ? "" : page.profile.status === "dnd" ? "Do Not Disturb"
                            : page.profile.status === "idle" ? "Idle"
                            : page.profile.status === "invisible" ? "Offline" : "Online"
                        color: page.profile && page.profile.status === "online" ? "#3ba55c" : platformStyle.colorNormalDark
                        font.pixelSize: T.fontSmall
                    }
                }
            }

            Text {
                textFormat: Text.PlainText
                visible: page.profile && page.profile.bio !== ""
                width: parent.width
                wrapMode: Text.Wrap
                text: page.profile ? page.profile.bio : ""
                color: platformStyle.colorNormalLight
                font.pixelSize: T.fontSmall
            }

            Column {
                width: parent.width
                spacing: 4
                visible: page.profile && page.profile.roles && page.profile.roles.length > 0
                Text { textFormat: Text.PlainText; text: "Roles"; color: platformStyle.colorNormalMid; font.pixelSize: T.fontSmall; font.bold: true }
                Text {
                    textFormat: Text.PlainText
                    width: parent.width
                    wrapMode: Text.Wrap
                    text: page.profile ? page.profile.roles.map(function (r) { return r.name; }).join(", ") : ""
                    color: platformStyle.colorNormalLight
                    font.pixelSize: T.fontSmall
                }
            }

            Column {
                width: parent.width
                spacing: 4
                visible: page.profile && page.profile.mutual && page.profile.mutual.length > 0
                Text { textFormat: Text.PlainText; text: "Mutual servers"; color: platformStyle.colorNormalMid; font.pixelSize: T.fontSmall; font.bold: true }
                Text {
                    textFormat: Text.PlainText
                    width: parent.width
                    wrapMode: Text.Wrap
                    text: page.profile ? page.profile.mutual.map(function (g) { return g.name; }).join(", ") : ""
                    color: platformStyle.colorNormalLight
                    font.pixelSize: T.fontSmall
                }
            }

            Button {
                width: parent.width
                text: page.dmBusy ? "Opening…" : "Message"
                enabled: !page.dmBusy && !page.loading && page.error === ""
                onClicked: page.openDm()
            }
            Text {
                visible: page.error !== ""
                textFormat: Text.PlainText
                width: parent.width
                wrapMode: Text.Wrap
                color: page.error === "rate_limited" ? "#fee75c" : "#ed4245"
                font.pixelSize: T.fontSmall
                text: page.error === "rate_limited"
                      ? "Too many requests — try again in a moment."
                      : "Couldn't load this profile."
            }
        }
    }
    ScrollDecorator { flickableItem: flick }

    BusyIndicator {
        anchors.centerIn: parent
        visible: page.loading
        running: visible
    }

    function load() {
        if (!page.client || page.userId === "") return;
        page.loading = true;
        page.error = "";
        page.client.userProfile(page.userId, page.guildId, function (err, d) {
            page.loading = false;
            if (err) { page.error = err; return; }
            page.profile = d;
        });
    }

    function openDm() {
        page.dmBusy = true;
        page.client.openDm(page.userId, function (err, channel) {
            page.dmBusy = false;
            if (err) { page.error = err; return; }
            pageStack.pop();
            page.app.openChat(channel.id);
        });
    }

    Component.onCompleted: load()
}
