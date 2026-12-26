// Home: Slack mobile's four tabs on a Belle phone. The tabs live in the native bottom
// toolbar (Back left, Options right, as every Belle app), the aubergine strip on top:
//   Home      Threads, Unreads, your sidebar sections, direct messages
//   DMs       conversations with people, most recent first, with a preview line
//   Activity  mentions, thread replies and reactions, with filters
//   You       presence, Do Not Disturb, notification and app settings
import QtQuick 1.1
import com.nokia.symbian 1.1
import "js/theme.js" as T
import "js/util.js" as U

Page {
    id: page
    property variant client
    property variant app
    objectName: "home"
    orientationLock: PageOrientation.LockPortrait

    property string tab: "home"
    property bool connected: page.client && page.client.bootstrapped
    property bool failed: page.client && !page.client.bootstrapped
                          && (page.client.connState === "offline" || page.client.connState === "auth")

    function openTab(name) {
        if (name !== "dms" && name !== "activity" && name !== "you") name = "home";
        if (tab === name) {
            // Tapping the open tab again scrolls back to the top, as on Slack.
            if (name === "home") homeList.positionViewAtBeginning();
            else if (name === "dms") dmList.positionViewAtBeginning();
            else if (name === "activity") activityList.positionViewAtBeginning();
            return;
        }
        tab = name;
        if (!client) return;
        client.setSetting("homeTab", name);
        // Activity is fetched fresh each time the tab opens: it is small and changes.
        if (name === "activity" && connected) client.loadActivity(false);
    }

    tools: ToolBarLayout {
        // Back hides the app (alerts keep coming, as in Symchat); Exit in the menu quits.
        ToolButton { platformInverted: T.isLight; iconSource: "toolbar-back"; onClicked: nativeApi.minimize() }
        TabIcon { name: "home"; current: page.tab; mentions: page.client ? page.client.homeMentions : 0
                  dot: page.client && page.client.homeHasUnread; onClicked: page.openTab("home") }
        TabIcon { name: "dms"; current: page.tab; mentions: page.client ? page.client.dmMentions : 0
                  dot: page.client && page.client.dmUnread > 0; onClicked: page.openTab("dms") }
        TabIcon { name: "activity"; current: page.tab; mentions: page.client ? page.client.activityUnread : 0
                  onClicked: page.openTab("activity") }
        TabIcon { name: "you"; current: page.tab; onClicked: page.openTab("you")
                  dot: page.client && page.client.dndActive }
        ToolButton { platformInverted: T.isLight; iconSource: "toolbar-menu"; onClicked: menu.open() }
    }

    Menu {
        platformInverted: T.isLight
        id: menu
        content: MenuLayout {
            MenuItem { platformInverted: T.isLight; text: "Search"; onClicked: page.app.openSearch() }
            MenuItem { platformInverted: T.isLight; text: "Threads"; onClicked: page.app.openThreads() }
            MenuItem { platformInverted: T.isLight; text: "Mark all as read"; onClicked: page.client.markAllRead() }
            MenuItem { platformInverted: T.isLight; text: "Reconnect"; onClicked: page.client.start() }
            MenuItem { platformInverted: T.isLight; text: "Connection settings"; onClicked: page.app.openSetup(false) }
            MenuItem { platformInverted: T.isLight; text: "Sign out"; onClicked: page.app.confirmSignOut() }
            MenuItem { platformInverted: T.isLight; text: "Exit"; onClicked: Qt.quit() }
        }
    }

    Rectangle { id: pageBg; anchors.fill: parent; color: T.bg }

    // Connection pill: floats under the header as on the chat page, so the title keeps its room.
    StatusPill {
        id: pill
        client: page.client
        anchors.top: header.bottom; anchors.topMargin: 8
        anchors.horizontalCenter: parent.horizontalCenter
        z: 3
    }

    // ---- aubergine header ---------------------------------------------------------
    Rectangle {
        id: header
        width: parent.width
        height: page.tab === "home" ? 108 : 56
        color: T.aubergine
        z: 2

        Avatar {
            id: teamTile
            x: T.pad; y: 10
            size: 36
            square: true
            name: page.client ? page.client.teamName : ""
            uid: page.client ? page.client.teamDomain : ""
            visible: page.tab === "home"
        }
        Text {
            anchors.left: page.tab === "home" ? teamTile.right : parent.left
            anchors.leftMargin: page.tab === "home" ? 10 : T.pad + 2
            anchors.right: meAvatar.left
            anchors.rightMargin: 8
            y: 14
            textFormat: Text.PlainText
            text: page.tab === "dms" ? "Direct messages" : page.tab === "activity" ? "Activity"
                : page.tab === "you" ? "You" : (page.client && page.client.teamName !== "" ? page.client.teamName : "Symbslack")
            elide: Text.ElideRight
            color: "white"
            font.pixelSize: T.fontLarge
            font.bold: true
        }
        Avatar {
            id: meAvatar
            anchors.right: parent.right; anchors.rightMargin: T.pad
            y: 12
            size: 32
            corners: "aubergine"
            name: page.client ? page.client.meName : ""
            uid: page.client ? page.client.meId : ""
            source: page.client && page.client.meAvatar !== "" ? page.client.avatarUrl(page.client.meAvatar, 32) : ""
            presence: page.client && page.client.bootstrapped ? page.client.presence : ""
            MouseArea { anchors.fill: parent; anchors.margins: -8; onClicked: page.openTab("you") }
        }

        // "Jump to or search…", inside the strip like Slack's.
        Rectangle {
            visible: page.tab === "home"
            x: T.pad; y: 58
            width: parent.width - 2 * T.pad
            height: 38
            radius: 8
            smooth: true
            color: searchMouse.pressed ? "#6E3D6F" : "#5A2A5B"
            Image {
                id: searchIcon
                x: 10; anchors.verticalCenter: parent.verticalCenter
                width: 22; height: 22
                sourceSize.width: 22; sourceSize.height: 22
                source: "images/tab-search-on.png"
                opacity: 0.75
                smooth: true
            }
            Text {
                anchors.left: searchIcon.right; anchors.leftMargin: 8
                anchors.verticalCenter: parent.verticalCenter
                textFormat: Text.PlainText
                text: "Jump to or search…"
                color: "#E3CFE3"
                font.pixelSize: T.fontSmall
            }
            MouseArea { id: searchMouse; anchors.fill: parent; onClicked: page.app.openSearch() }
        }
    }

    // ================================================================== Home
    TopKeeper { id: homeTop; view: homeList }

    ListView {
        id: homeList
        objectName: "homeList"
        anchors.top: header.bottom
        anchors.topMargin: homePull.busy ? homePull.height : 0     // the spinner sits in the gap
        anchors.bottom: parent.bottom
        width: parent.width
        visible: page.tab === "home" && !page.failed
        clip: true
        cacheBuffer: 240
        model: page.client ? page.client.homeModel : null

        header: Column {
            width: homeList.width
            onHeightChanged: homeTop.settle()
            Item { width: parent.width; height: 6 }
            HomeShortcut {
                icon: "images/thread.png"
                title: "Threads"
                onClicked: page.app.openThreads()
            }
            HomeShortcut {
                icon: T.icon("at")
                iconOpacity: 0.65
                title: "Mentions & reactions"
                onClicked: { page.openTab("activity"); }
            }
            Rectangle { x: T.pad; width: parent.width - 2 * T.pad; height: 1; color: T.line }
            Item { width: parent.width; height: 4 }
        }
        footer: Item { width: homeList.width; height: 16 }

        delegate: Item {
            id: row
            width: homeList.width
            height: model.row === "heading" ? 44 : 44

            // ---- section heading: tap to fold
            Item {
                visible: model.row === "heading"
                anchors.fill: parent
                Rectangle { anchors.fill: parent; color: headMouse.pressed ? T.pressed : "transparent" }
                Image {
                    id: chev
                    x: T.pad; anchors.verticalCenter: parent.verticalCenter
                    width: 16; height: 16
                    sourceSize.width: 16; sourceSize.height: 16
                    source: model.collapsed ? "images/chevron-right.png" : "images/chevron-down.png"
                }
                Text {
                    anchors.left: chev.right; anchors.leftMargin: 10
                    anchors.right: headBadge.left; anchors.rightMargin: 8
                    anchors.verticalCenter: parent.verticalCenter
                    textFormat: Text.PlainText
                    text: model.title
                    elide: Text.ElideRight
                    color: T.text2
                    font.pixelSize: T.fontSmall
                    font.bold: true
                }
                Badge {
                    id: headBadge
                    anchors.right: parent.right; anchors.rightMargin: T.pad + 4
                    anchors.verticalCenter: parent.verticalCenter
                    unread: model.collapsed && model.count > 0
                }
                MouseArea { id: headMouse; anchors.fill: parent; onClicked: { page.app.tap(); page.client.toggleSection(model.sid); } }
            }

            // ---- a conversation
            Item {
                visible: model.row === "channel"
                anchors.fill: parent
                property bool bright: model.hasUnread && !model.muted || model.mentions > 0
                Rectangle {
                    x: 6; width: parent.width - 12; height: parent.height
                    radius: 6
                    smooth: true
                    color: chMouse.pressed ? T.pressed : "transparent"
                }
                Image {
                    id: glyph
                    visible: model.kind === "text" || model.kind === "private"
                    x: T.pad + 4; anchors.verticalCenter: parent.verticalCenter
                    width: 20; height: 20
                    sourceSize.width: 20; sourceSize.height: 20
                    source: parent.bright ? T.icon(model.kind === "private" ? "lock-on" : "hash-on")
                                          : (model.kind === "private" ? "images/lock.png" : "images/hash.png")
                    smooth: true
                    opacity: model.muted ? 0.45 : 1
                }
                Avatar {
                    visible: model.kind === "dm" || model.kind === "group"
                    x: T.pad + 2; anchors.verticalCenter: parent.verticalCenter
                    size: 24
                    square: model.kind === "group"
                    name: model.kind === "group" ? U.groupCount(model.name) + "" : model.name
                    uid: model.cid
                    source: model.kind === "dm" && model.icon !== "" && page.client ? page.client.avatarUrl(model.icon, 24) : ""
                    presence: model.kind === "dm" ? model.presence : ""
                    opacity: model.muted ? 0.45 : 1
                }
                Text {
                    anchors.left: parent.left; anchors.leftMargin: T.pad + 36
                    anchors.right: chBadge.left; anchors.rightMargin: 10
                    anchors.verticalCenter: parent.verticalCenter
                    textFormat: Text.PlainText
                    text: model.name
                    elide: Text.ElideRight
                    color: parent.bright ? T.textBright : (model.muted ? T.text3 : T.text2)
                    font.pixelSize: T.fontNormal - 1
                    font.bold: parent.bright
                }
                Badge {
                    id: chBadge
                    anchors.right: parent.right; anchors.rightMargin: T.pad + 4
                    anchors.verticalCenter: parent.verticalCenter
                    mentions: model.mentions
                }
                MouseArea {
                    id: chMouse
                    anchors.fill: parent
                    onClicked: page.app.openChat(model.cid, "")
                    onPressAndHold: page.openRowMenu(model.cid)
                }
            }
        }
    }
    ScrollDecorator { platformInverted: T.isLight; flickableItem: homeList; visible: homeList.visible }
    PullRefresh {
        id: homePull
        anchors.top: header.bottom
        flick: homeList
        z: 2
        onRefresh: page.client.bootstrap(function () { homePull.busy = false; })
    }

    // ================================================================== DMs
    ListView {
        id: dmList
        anchors.top: header.bottom
        anchors.bottom: parent.bottom
        width: parent.width
        visible: page.tab === "dms" && !page.failed
        clip: true
        cacheBuffer: 240
        model: page.client ? page.client.dmModel : null

        // All / Unread, as Slack's DM filter. Rows are hidden (height 0), not removed, so
        // switching is instant and the model stays the one Client keeps current.
        property bool unreadOnly: false
        header: Column {
            width: dmList.width
            Row {
                x: T.pad
                spacing: 8
                Item { width: 1; height: 50 }
                FilterChip {
                    anchors.verticalCenter: parent.verticalCenter
                    text: "All"
                    on: !dmList.unreadOnly
                    onClicked: { page.app.tap(); dmList.unreadOnly = false; }
                }
                FilterChip {
                    anchors.verticalCenter: parent.verticalCenter
                    text: page.client && page.client.dmUnread > 0 ? "Unread  " + page.client.dmUnread : "Unread"
                    on: dmList.unreadOnly
                    onClicked: { page.app.tap(); dmList.unreadOnly = true; }
                }
            }
            Text {
                visible: dmList.unreadOnly && page.client && page.client.dmUnread === 0
                x: T.pad
                height: visible ? 64 : 0
                verticalAlignment: Text.AlignVCenter
                textFormat: Text.PlainText
                text: "You’re all caught up"
                color: T.text2
                font.pixelSize: T.fontSmall
            }
        }

        delegate: Item {
            width: dmList.width
            visible: !dmList.unreadOnly || model.hasUnread
            height: visible ? 72 : 0
            Rectangle { anchors.fill: parent; color: dmMouse.pressed ? T.pressed : "transparent" }
            Avatar {
                id: dmAvatar
                x: T.pad; anchors.verticalCenter: parent.verticalCenter
                size: 44
                square: model.kind === "group"
                name: model.name
                uid: model.cid
                source: model.kind === "dm" && model.icon !== "" && page.client ? page.client.avatarUrl(model.icon, 44) : ""
                presence: model.kind === "dm" ? model.presence : ""
            }
            Text {
                id: dmName
                anchors.left: dmAvatar.right; anchors.leftMargin: 12
                anchors.right: dmTime.left; anchors.rightMargin: 8
                y: 13
                textFormat: Text.PlainText
                text: model.name
                elide: Text.ElideRight
                color: T.textBright
                font.pixelSize: T.fontNormal
                font.bold: model.hasUnread
            }
            Text {
                id: dmTime
                anchors.right: parent.right; anchors.rightMargin: T.pad
                anchors.baseline: dmName.baseline
                textFormat: Text.PlainText
                text: U.shortTime(model.previewTs)
                color: model.hasUnread ? T.textBright : T.text3
                font.pixelSize: T.fontTiny
            }
            Text {
                anchors.left: dmName.left
                anchors.right: dmBadge.visible ? dmBadge.left : parent.right
                anchors.rightMargin: T.pad
                y: 40
                textFormat: Text.PlainText
                text: model.preview !== "" ? model.preview : "No messages yet"
                elide: Text.ElideRight
                maximumLineCount: 1
                color: model.hasUnread ? T.text : T.text3
                font.pixelSize: T.fontSmall
            }
            Badge {
                id: dmBadge
                anchors.right: parent.right; anchors.rightMargin: T.pad
                y: 41
                mentions: model.mentions
                unread: model.hasUnread && model.mentions === 0
            }
            Rectangle { anchors.bottom: parent.bottom; x: dmName.x; width: parent.width - x; height: 1; color: T.line }
            MouseArea {
                id: dmMouse
                anchors.fill: parent
                onClicked: page.app.openChat(model.cid, "")
                onPressAndHold: page.openRowMenu(model.cid)
            }
        }
    }
    ScrollDecorator { platformInverted: T.isLight; flickableItem: dmList; visible: dmList.visible }
    EmptyState {
        visible: page.tab === "dms" && page.connected && dmList.count === 0
        anchors.centerIn: dmList
        title: "No direct messages yet"
        text: "Conversations with people show up here."
    }

    // ================================================================== Activity
    Item {
        id: activityTab
        anchors.top: header.bottom
        anchors.bottom: parent.bottom
        width: parent.width
        visible: page.tab === "activity" && !page.failed

        // Filter chips (Slack's activity views).
        Row {
            id: chips
            x: T.pad; y: 10
            spacing: 8
            Repeater {
                model: ListModel {
                    ListElement { vid: "all"; label: "All" }
                    ListElement { vid: "mentions"; label: "Mentions" }
                    ListElement { vid: "threads"; label: "Threads" }
                    ListElement { vid: "reactions"; label: "Reactions" }
                }
                delegate: FilterChip {
                    text: label
                    on: page.client && page.client.activityView === vid
                    onClicked: { page.app.tap(); page.client.loadActivity(false, vid); }
                }
            }
        }

        ListView {
            id: activityList
            anchors.top: chips.bottom; anchors.topMargin: 8
            anchors.bottom: parent.bottom
            width: parent.width
            clip: true
            cacheBuffer: 240
            model: page.client ? page.client.activityModel : null

            delegate: Column {
                width: activityList.width
                Item {
                    visible: model.day !== ""
                    width: parent.width
                    height: visible ? 34 : 0
                    Text {
                        x: T.pad; anchors.bottom: parent.bottom; anchors.bottomMargin: 6
                        textFormat: Text.PlainText
                        text: model.day
                        color: T.text2
                        font.pixelSize: T.fontTiny
                        font.bold: true
                    }
                }
                Item {
                    width: parent.width
                    height: Math.max(actCol.height + 24, 76)
                    Rectangle {
                        anchors.fill: parent
                        color: actMouse.pressed ? T.pressed : (model.unread ? T.unreadTint : "transparent")
                    }
                    Rectangle {
                        visible: model.unread
                        x: 4; y: 30
                        width: 7; height: 7; radius: 4
                        color: T.blue
                        smooth: true
                    }
                    Avatar {
                        id: actAvatar
                        x: T.pad + 2; y: 12
                        size: 40
                        corners: model.unread ? "unread" : ""
                        name: model.title
                        source: model.avatar !== "" && page.client ? page.client.avatarUrl(model.avatar, 40) : ""
                    }
                    // What happened, as a small badge on the avatar.
                    Rectangle {
                        x: actAvatar.x + 26; y: actAvatar.y + 26
                        width: 22; height: 22; radius: 11
                        smooth: true
                        color: model.kind === "mention" ? T.red : model.kind === "thread" ? T.blue
                             : model.kind === "reaction" ? T.elevated : T.greenDeep
                        border.width: 2
                        border.color: T.bg
                        Image {
                            anchors.centerIn: parent
                            width: model.kind === "reaction" ? 14 : 13; height: width
                            sourceSize.width: width; sourceSize.height: height
                            smooth: true
                            source: model.kind === "reaction" && model.reaction !== "" && page.client ? page.client.emojiUrl(model.reaction, 16)
                                  : model.kind === "thread" ? "images/thread-on.png" : "images/at.png"
                        }
                    }
                    Column {
                        id: actCol
                        anchors.left: actAvatar.right; anchors.leftMargin: 14
                        anchors.right: parent.right; anchors.rightMargin: T.pad
                        y: 11
                        spacing: 2
                        Item {
                            width: parent.width
                            height: whereText.height
                            Text {
                                id: whereText
                                width: parent.width - actTime.width - 8
                                textFormat: Text.PlainText
                                text: model.where
                                elide: Text.ElideRight
                                color: T.text2
                                font.pixelSize: T.fontTiny
                            }
                            Text {
                                id: actTime
                                anchors.right: parent.right
                                textFormat: Text.PlainText
                                text: U.clock(model.ts)
                                color: T.text3
                                font.pixelSize: T.fontTiny
                            }
                        }
                        Text {
                            width: parent.width
                            textFormat: Text.PlainText
                            text: model.title
                            elide: Text.ElideRight
                            color: T.textBright
                            font.pixelSize: T.fontSmall + 1
                            font.bold: true
                        }
                        Text {
                            width: parent.width
                            textFormat: Text.PlainText
                            text: model.text
                            wrapMode: Text.Wrap
                            maximumLineCount: 2
                            elide: Text.ElideRight
                            color: T.text
                            font.pixelSize: T.fontSmall
                        }
                    }
                    MouseArea {
                        id: actMouse
                        anchors.fill: parent
                        onClicked: {
                            if (model.unread) page.client.markActivity(index, true);
                            if (model.threadTs !== "" && model.threadTs !== model.messageTs) page.app.openThread(model.cid, model.threadTs);
                            else page.app.openChat(model.cid, model.messageTs);
                        }
                        onPressAndHold: {
                            actMenu.index = index;
                            actMenu.unread = model.unread;
                            page.app.tap();
                            actMenu.open();
                        }
                    }
                }
            }
            footer: Item {
                width: activityList.width
                height: page.client && page.client.activityMore ? T.touch + 16 : 16
                Button {
                    platformInverted: T.isLight
                    visible: page.client && page.client.activityMore
                    anchors.centerIn: parent
                    width: parent.width - 2 * T.pad
                    text: page.client && page.client.activityLoading ? "Loading…" : "Older"
                    enabled: page.client && !page.client.activityLoading
                    onClicked: page.client.loadActivity(true)
                }
            }
        }
        ScrollDecorator { platformInverted: T.isLight; flickableItem: activityList }

        BusyIndicator {
            platformInverted: T.isLight
            anchors.centerIn: activityList
            visible: page.client && page.client.activityLoading && activityList.count === 0
            running: visible
        }
        EmptyState {
            anchors.centerIn: activityList
            visible: page.client && !page.client.activityLoading && activityList.count === 0
                     && (page.client.activityFailed || page.client.activityLoaded)
            title: page.client && page.client.activityFailed ? "Couldn't load activity" : "You're all caught up"
            text: page.client && page.client.activityFailed ? "Check the connection and try again."
                                                            : "Mentions, thread replies and reactions show up here."
            action: page.client && page.client.activityFailed ? "Try again" : ""
            onActionClicked: page.client.loadActivity(false)
        }
    }

    // Long-press on a conversation (Home and DMs), as the Slack app's sidebar menu.
    function openRowMenu(cid) {
        var c = page.client ? page.client.conversation(cid) : null;
        if (!c) return;
        var u = page.client.unreadOf(cid);
        rowMenu.cid = cid;
        rowMenu.kind = c.kind;
        rowMenu.muted = c.muted;
        rowMenu.unread = u.has_unread || u.unread > 0 || u.mentions > 0;
        page.app.tap();
        rowMenu.open();
    }
    ContextMenu {
        platformInverted: T.isLight
        id: rowMenu
        property string cid: ""
        property string kind: ""
        property bool muted: false
        property bool unread: false
        MenuLayout {
            MenuItem {
                platformInverted: T.isLight
                text: rowMenu.unread ? "Mark as read" : "Mark as unread"
                onClicked: rowMenu.unread ? page.client.markConversationRead(rowMenu.cid)
                                          : page.client.markConversationUnread(rowMenu.cid)
            }
            MenuItem {
                platformInverted: T.isLight
                text: rowMenu.muted ? "Unmute" : "Mute"
                onClicked: page.client.setConversationMuted(rowMenu.cid, !rowMenu.muted)
            }
            MenuItem {
                platformInverted: T.isLight
                visible: rowMenu.kind === "dm" || rowMenu.kind === "group"
                text: "Close conversation"
                onClicked: page.client.closeConversation(rowMenu.cid)
            }
            MenuItem {
                platformInverted: T.isLight
                text: "Copy link"
                onClicked: page.app.copy(page.client.conversationLink(rowMenu.cid))
            }
        }
    }

    ContextMenu {
        platformInverted: T.isLight
        id: actMenu
        property int index: -1
        property bool unread: false
        MenuLayout {
            MenuItem { platformInverted: T.isLight; text: actMenu.unread ? "Mark as read" : "Mark as unread"
                       onClicked: page.client.markActivity(actMenu.index, actMenu.unread) }
        }
    }

    // ================================================================== You
    YouTab {
        id: youTab
        anchors.top: header.bottom
        anchors.bottom: parent.bottom
        width: parent.width
        visible: page.tab === "you"
        client: page.client
        app: page.app
    }

    // ---- before the first /bootstrap: loading, or why it can't connect ----------
    Skeleton {
        lite: client ? client.liteMode : false
        x: T.pad; y: header.height + 24
        width: parent.width - 2 * T.pad
        avatars: false
        visible: page.client && !page.client.bootstrapped && !page.failed && (page.tab === "home" || page.tab === "dms")
    }

    EmptyState {
        visible: page.failed
        anchors.centerIn: parent
        icon: page.client && page.client.connState === "auth" ? "" : "images/offline.png"
        title: page.client && page.client.connState === "auth" ? "The relay rejected the key"
             : page.client && page.client.direct ? "Can't reach Slack" : "Can't reach the relay"
        text: page.client ? (page.client.connState === "auth" ? "Check RELAY_KEY in the relay's .env."
                             : page.client.direct ? "Check the phone's connection. Retrying automatically."
                             : page.client.relayUrl + "\nIs the relay running? Retrying automatically.") : ""
        action: "Retry now"
        secondary: "Connection settings"
        onActionClicked: page.client.start()
        onSecondaryClicked: page.app.openSetup(false)
    }

    // Opened on the Activity tab before the first /bootstrap: load once it's in.
    Connections {
        target: page.client
        onBootstrappedChanged: if (page.connected && page.tab === "activity" && !page.client.activityLoaded)
                                   page.client.loadActivity(false)
    }

    Component.onCompleted: if (page.client) openTab(page.client.setting("homeTab", "home"))
}
