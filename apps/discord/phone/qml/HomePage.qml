// Home: Discord mobile's layout on a Belle phone. Four tabs under the title strip:
//   Chats     like Discord's Wear OS app: every DM, plus the server channels that pinged
//             you or that you opened lately; pings and unread first (Client.rankChats)
//   Servers   your servers; a server opens its channel list (ChannelsPage)
//   Mentions  recent pings from everywhere; tap one to open that conversation
//   You       your status (Online / Idle / Do Not Disturb / Invisible) and the app's settings
// Lists use the platform's ListItem / ListItemText / ListHeading so they follow the
// phone's theme; Discord-only meanings (badges, status colours) come from js/theme.js.
import QtQuick 1.1
import com.nokia.symbian 1.1
import "js/theme.js" as T
import "js/util.js" as U

Page {
    id: page
    property variant client
    property variant app
    property string initialTab: ""
    property bool tabRestored: false
    objectName: "home"
    orientationLock: PageOrientation.LockPortrait

    property bool connected: page.client && page.client.bootstrapped
    property bool failed: page.client && !page.client.bootstrapped
                          && (page.client.connState === "offline" || page.client.connState === "auth")

    function openTab(name) {
        var t = name === "servers" ? serversTab : name === "mentions" ? mentionsTab : name === "you" ? youTab : dmsTab;
        tabs.currentTab = t;
    }
    function tabName(t) {
        return t === serversTab ? "servers" : t === mentionsTab ? "mentions" : t === youTab ? "you" : "dms";
    }

    tools: ToolBarLayout {
        // Hides like Messaging (main.qml backAtHome); Options -> Exit really quits.
        ToolButton { iconSource: "toolbar-back"; onClicked: page.app.leaveHome() }
        ToolButton {
            iconSource: "toolbar-refresh"
            visible: tabs.currentTab === mentionsTab
            onClicked: page.client.loadMentions(false)
        }
        ToolButton { iconSource: "toolbar-menu"; onClicked: menu.open() }
    }

    Menu {
        id: menu
        content: MenuLayout {
            MenuItem { text: "Reconnect"; onClicked: page.client.start() }
            MenuItem { text: "Connection settings"; onClicked: page.app.openSetup(false) }
            MenuItem { text: "Sign out of Discord"; onClicked: page.app.confirmSignOut() }
            MenuItem { text: "Exit"; onClicked: Qt.quit() }
        }
    }

    Rectangle { anchors.fill: parent; color: T.bgChat }

    PageHeader {
        id: header
        title: tabs.currentTab === serversTab ? "Servers"
             : tabs.currentTab === mentionsTab ? "Mentions"
             : tabs.currentTab === youTab ? "You" : "Chats"
        client: page.client
    }

    // D9: outbox banner — "N waiting to send" with a tap to retry all
    Rectangle {
        id: waitingBanner
        anchors.top: header.bottom
        width: parent.width
        height: visible ? 40 : 0
        color: T.bgRaised
        border.color: T.line
        visible: page.client && page.client.pendingRev >= 0 && page.client.waitingCount() > 0
        clip: true
        Text {
            textFormat: Text.PlainText
            anchors.centerIn: parent
            color: T.orange
            font.pixelSize: T.fontSmall
            text: page.client ? (page.client.waitingCount() + " waiting to send — tap to retry all") : ""
        }
        MouseArea {
            anchors.fill: parent
            onClicked: if (page.client) { page.client.retryAll(); page.app.toast("Retrying…"); }
        }
    }

    TabBar {
        id: tabBar
        anchors.top: waitingBanner.bottom
        width: parent.width
        TabButton {
            tab: dmsTab
            text: page.client && page.client.chatMentions > 0 ? "Chats (" + page.client.chatMentions + ")" : "Chats"
        }
        TabButton { tab: serversTab; text: "Servers" }
        TabButton { tab: mentionsTab; text: "Mentions" }
        TabButton { tab: youTab; text: "You" }
    }

    TabGroup {
        id: tabs
        anchors.top: tabBar.bottom
        anchors.bottom: parent.bottom
        width: parent.width
        currentTab: dmsTab
        visible: !page.failed

        onCurrentTabChanged: {
            if (!page.client) return;
            if (page.tabRestored) page.client.setSetting("homeTab", page.tabName(currentTab));
            // Pings are fetched fresh each time the tab is opened: they are few and change.
            if (currentTab === mentionsTab && page.connected) page.client.loadMentions(false);
        }

        // ---------------------------------------------------------------- Chats
        // (still `dmsTab` and saved as "dms": the setting outlives the rename)
        Item {
            id: dmsTab
            anchors.fill: parent

            ListView {
                id: dmList
                anchors.fill: parent
                clip: true
                model: page.client ? page.client.chatModel : null
                cacheBuffer: 400

                delegate: ListItem {
                    id: item
                    height: Math.max(implicitHeight, 60)
                    // Chats holds server channels too: muted if the channel or its server is.
                    property bool muted: page.client && page.client.muteRev >= 0 && page.client.channelMuted(cid)
                    onClicked: page.app.openChat(cid)
                    onPressAndHold: page.app.muteMenuFor(cid)

                    Image {
                        id: dmIcon
                        anchors.left: item.paddingItem.left
                        anchors.verticalCenter: parent.verticalCenter
                        width: T.avatar; height: T.avatar
                        sourceSize.width: T.avatar; sourceSize.height: T.avatar
                        source: page.client && icon !== "" ? page.client.mediaUrl(icon) : ""
                        asynchronous: true
                        smooth: false
                        Rectangle { anchors.fill: parent; radius: width / 2; color: T.skeleton; visible: dmIcon.status !== Image.Ready }
                    }
                    // A server channel shows its server underneath; a DM is one line.
                    Column {
                        anchors.left: dmIcon.right; anchors.leftMargin: platformStyle.paddingLarge
                        anchors.right: dmBadge.left; anchors.rightMargin: platformStyle.paddingMedium
                        anchors.verticalCenter: parent.verticalCenter
                        ListItemText {
                            textFormat: Text.PlainText  // remote strings: never auto-detect rich text
                            role: "Title"
                            width: parent.width
                            text: name
                            elide: Text.ElideRight
                            // No `mode` passed: ListItemText would overwrite this binding on press.
                            color: item.mode === "pressed" ? platformStyle.colorPressed
                                 : item.muted ? platformStyle.colorNormalDark
                                 : hasUnread ? platformStyle.colorNormalLight : platformStyle.colorNormalMid
                        }
                        ListItemText {
                            textFormat: Text.PlainText
                            role: "SubTitle"
                            width: parent.width
                            visible: sub !== ""
                            text: sub
                            elide: Text.ElideRight
                        }
                    }
                    Badge {
                        lite: page.client ? page.client.liteMode : false
                        id: dmBadge
                        anchors.right: item.paddingItem.right
                        anchors.verticalCenter: parent.verticalCenter
                        mentions: model.mentions
                        unread: model.hasUnread && model.mentions === 0 && !item.muted
                    }
                }
            }
            ScrollDecorator { flickableItem: dmList }

            Text {
                textFormat: Text.PlainText
                visible: page.connected && page.client.ready && dmList.count === 0
                anchors.centerIn: parent
                width: parent.width - 48
                horizontalAlignment: Text.AlignHCenter
                wrapMode: Text.Wrap
                text: "No chats yet. Open a server to start one."
                color: platformStyle.colorNormalMid
                font.pixelSize: T.fontNormal
            }
        }

        // ---------------------------------------------------------------- Servers
        // A list (not an icon grid) on purpose: at 360 px wide, names and unread counts
        // stay readable, and it scales to many servers without guessing icons.
        Item {
            id: serversTab
            anchors.fill: parent

            ListView {
                id: serverList
                anchors.fill: parent
                clip: true
                model: page.client ? page.client.guildModel : null
                cacheBuffer: 400

                // Native Belle row: themed press highlight, separator, drill-down arrow.
                delegate: ListItem {
                    id: sItem
                    height: Math.max(implicitHeight, 64)
                    subItemIndicator: true
                    property bool muted: page.client && page.client.muteRev >= 0 && page.client.isMuted(gid)
                    onClicked: page.app.openGuild(gid)
                    onPressAndHold: page.app.muteMenuFor(gid)

                    Image {
                        id: sIcon
                        anchors.left: sItem.paddingItem.left
                        anchors.verticalCenter: parent.verticalCenter
                        width: 48; height: 48
                        sourceSize.width: 48; sourceSize.height: 48
                        source: page.client ? page.client.mediaUrl(model.icon) : ""
                        asynchronous: true
                        smooth: false
                        Rectangle { anchors.fill: parent; radius: 24; color: T.skeleton; visible: sIcon.status !== Image.Ready }
                    }
                    ListItemText {
                        textFormat: Text.PlainText  // remote strings: never auto-detect rich text
                        role: "Title"
                        anchors.left: sIcon.right; anchors.leftMargin: platformStyle.paddingLarge
                        anchors.right: sBadge.left; anchors.rightMargin: platformStyle.paddingMedium
                        anchors.verticalCenter: parent.verticalCenter
                        text: name
                        elide: Text.ElideRight
                        color: sItem.mode === "pressed" ? platformStyle.colorPressed
                             : sItem.muted ? platformStyle.colorNormalDark
                             : hasUnread ? platformStyle.colorNormalLight : platformStyle.colorNormalMid
                    }
                    Badge {
                        lite: page.client ? page.client.liteMode : false
                        id: sBadge
                        // Leave room for the drill-down arrow ListItem draws on the right.
                        anchors.right: sItem.paddingItem.right; anchors.rightMargin: platformStyle.graphicSizeSmall + platformStyle.paddingMedium
                        anchors.verticalCenter: parent.verticalCenter
                        mentions: model.mentions
                        unread: model.hasUnread && model.mentions === 0 && !sItem.muted
                    }
                }
            }
            ScrollDecorator { flickableItem: serverList }

            Text {
                textFormat: Text.PlainText
                visible: page.connected && page.client.ready && serverList.count === 0
                anchors.centerIn: parent
                width: parent.width - 48
                horizontalAlignment: Text.AlignHCenter
                wrapMode: Text.Wrap
                text: "You're not in any servers yet."
                color: platformStyle.colorNormalMid
                font.pixelSize: T.fontNormal
            }
        }

        // ---------------------------------------------------------------- Mentions
        Item {
            id: mentionsTab
            anchors.fill: parent

            ListView {
                id: mentionList
                anchors.fill: parent
                clip: true
                model: page.client ? page.client.mentionModel : null
                cacheBuffer: 600

                // Where each ping was posted, as native list headings.
                section.property: "where"
                section.delegate: ListHeading {
                    width: mentionList.width
                    ListItemText {
                        textFormat: Text.PlainText  // remote strings: never auto-detect rich text
                        anchors.fill: parent.paddingItem
                        role: "Heading"
                        text: section
                    }
                }

                delegate: Item {
                    id: mRow
                    width: mentionList.width
                    height: Math.max(mCol.height + 16, T.touch)

                    Rectangle {
                        anchors.fill: parent
                        color: mMouse.pressed ? T.bgPressed : "transparent"
                    }
                    Image {
                        id: mAvatar
                        x: T.pad; y: 8
                        width: T.avatar; height: T.avatar
                        sourceSize.width: T.avatar; sourceSize.height: T.avatar
                        source: page.client ? page.client.mediaUrl(avatar) : ""
                        asynchronous: true
                        smooth: false
                        Rectangle { anchors.fill: parent; radius: width / 2; color: T.skeleton; visible: mAvatar.status !== Image.Ready }
                    }
                    Column {
                        id: mCol
                        x: T.pad + T.avatar + 12; y: 8
                        width: mRow.width - x - T.pad
                        spacing: 2
                        Item {
                            width: parent.width
                            height: mName.height
                            Text {
                                id: mName
                                textFormat: Text.PlainText  // remote strings: never auto-detect rich text
                                width: Math.min(implicitWidth, parent.width - mTime.width - 8)
                                text: author
                                elide: Text.ElideRight
                                color: authorColor !== "" ? authorColor : platformStyle.colorNormalLight
                                font.pixelSize: T.fontNormal
                                font.bold: true
                            }
                            Text {
                                id: mTime
                                textFormat: Text.PlainText
                                anchors.left: mName.right; anchors.leftMargin: 8
                                anchors.baseline: mName.baseline
                                text: U.dayLabel(ts) + " " + U.clock(ts)
                                color: platformStyle.colorNormalDark
                                font.pixelSize: T.fontTiny
                            }
                        }
                        Text {
                            textFormat: Text.PlainText  // remote strings: never auto-detect rich text
                            width: parent.width
                            text: body !== "" ? body : (attachLabel !== "" || thumb !== "" ? "[attachment]" : "")
                            wrapMode: Text.Wrap
                            maximumLineCount: 3
                            elide: Text.ElideRight
                            color: platformStyle.colorNormalLight
                            font.pixelSize: T.fontSmall
                        }
                    }
                    Rectangle { anchors.bottom: parent.bottom; x: T.pad; width: parent.width - 2 * T.pad; height: 1; color: T.line }
                    MouseArea {
                        id: mMouse
                        anchors.fill: parent
                        onClicked: page.app.openChat(cid, mid)
                    }
                }

                footer: Item {
                    width: mentionList.width
                    height: page.client && page.client.mentionsMore ? T.touch + 16 : 0
                    Button {
                        visible: page.client && page.client.mentionsMore
                        anchors.centerIn: parent
                        width: parent.width - 2 * T.pad
                        text: page.client && page.client.mentionsLoading ? "Loading…" : "Older mentions"
                        enabled: page.client && !page.client.mentionsLoading
                        onClicked: page.client.loadMentions(true)
                    }
                }
            }
            ScrollDecorator { flickableItem: mentionList }

            BusyIndicator {
                anchors.centerIn: parent
                visible: page.client && page.client.mentionsLoading && mentionList.count === 0
                running: visible
            }

            Column {
                anchors.centerIn: parent
                width: parent.width - 48
                spacing: 16
                visible: page.client && !page.client.mentionsLoading && mentionList.count === 0
                         && (page.client.mentionsFailed || page.client.mentionsLoaded)
                Text {
                    textFormat: Text.PlainText
                    width: parent.width
                    horizontalAlignment: Text.AlignHCenter
                    wrapMode: Text.Wrap
                    text: page.client && page.client.mentionsFailed ? "Couldn't load your mentions."
                                                                   : "No mentions in the last week."
                    color: platformStyle.colorNormalMid
                    font.pixelSize: T.fontNormal
                }
                Button {
                    width: parent.width
                    visible: page.client && page.client.mentionsFailed
                    text: "Try again"
                    onClicked: page.client.loadMentions(false)
                }
            }
        }

        // ---------------------------------------------------------------- You
        Item {
            id: youTab
            anchors.fill: parent

            Flickable {
                id: youFlick
                anchors.fill: parent
                contentHeight: youCol.height
                clip: true

                Column {
                    id: youCol
                    width: parent.width

                    // Who is signed in, with the status everyone sees.
                    Item {
                        width: parent.width
                        height: 96
                        Image {
                            id: meImg
                            x: platformStyle.paddingLarge
                            anchors.verticalCenter: parent.verticalCenter
                            width: 64; height: 64
                            sourceSize.width: 64; sourceSize.height: 64
                            source: page.client && page.client.meAvatar !== "" ? page.client.mediaUrl(page.client.meAvatar) : ""
                            asynchronous: true
                            smooth: false
                            Rectangle { anchors.fill: parent; radius: 32; color: T.skeleton; visible: meImg.status !== Image.Ready }
                        }
                        // Status dot on the avatar, ringed in the background colour like Discord's.
                        Rectangle {
                            x: meImg.x + 64 - 20; y: meImg.y + 64 - 20
                            width: 22; height: 22; radius: 11
                            color: T.bgChat
                            Rectangle {
                                anchors.centerIn: parent
                                width: 16; height: 16; radius: 8
                                color: page.client ? T.statusColor(page.client.myStatus) : T.offline
                            }
                        }
                        Column {
                            anchors.left: meImg.right; anchors.leftMargin: platformStyle.paddingLarge
                            anchors.right: parent.right; anchors.rightMargin: platformStyle.paddingLarge
                            anchors.verticalCenter: parent.verticalCenter
                            spacing: 4
                            Text {
                                textFormat: Text.PlainText  // remote strings: never auto-detect rich text
                                width: parent.width
                                text: page.client ? page.client.meName : ""
                                elide: Text.ElideRight
                                color: platformStyle.colorNormalLight
                                font.pixelSize: T.fontLarge
                                font.bold: true
                            }
                            Text {
                                textFormat: Text.PlainText
                                width: parent.width
                                text: page.client ? T.statusLabel(page.client.myStatus) : ""
                                color: platformStyle.colorNormalMid
                                font.pixelSize: T.fontSmall
                            }
                        }
                    }

                    ListHeading {
                        width: parent.width
                        ListItemText { anchors.fill: parent.paddingItem; role: "Heading"; text: "Status" }
                    }

                    Repeater {
                        model: ListModel {
                            ListElement { key: "online";    hint: "" }
                            ListElement { key: "idle";      hint: "" }
                            ListElement { key: "dnd";       hint: "No notifications on your other devices" }
                            ListElement { key: "invisible"; hint: "Look offline, still use Discord as usual" }
                        }
                        delegate: ListItem {
                            id: stItem
                            width: youCol.width
                            enabled: page.connected && page.client.signedIn && !page.client.statusPending
                            onClicked: page.client.setStatus(key)

                            Rectangle {
                                id: stDot
                                anchors.left: stItem.paddingItem.left
                                anchors.verticalCenter: parent.verticalCenter
                                width: 16; height: 16; radius: 8
                                color: T.statusColor(key)
                            }
                            Column {
                                anchors.left: stDot.right; anchors.leftMargin: platformStyle.paddingLarge
                                anchors.right: stCheck.left; anchors.rightMargin: platformStyle.paddingMedium
                                anchors.verticalCenter: parent.verticalCenter
                                ListItemText { role: "Title"; width: parent.width; text: T.statusLabel(key) }
                                ListItemText { role: "SubTitle"; width: parent.width; text: hint; visible: hint !== "" }
                            }
                            Text {
                                id: stCheck
                                textFormat: Text.PlainText
                                anchors.right: stItem.paddingItem.right
                                anchors.verticalCenter: parent.verticalCenter
                                text: "✓"
                                visible: page.client && page.client.myStatus === key
                                color: platformStyle.colorNormalLight
                                font.pixelSize: T.fontLarge
                            }
                        }
                    }

                    ListHeading {
                        width: parent.width
                        ListItemText { anchors.fill: parent.paddingItem; role: "Heading"; text: "App" }
                    }
                    ListItem {
                        width: parent.width
                        subItemIndicator: true
                        onClicked: page.app.openSetup(false)
                        Column {
                            anchors.left: parent.paddingItem.left; anchors.right: parent.paddingItem.right
                            anchors.verticalCenter: parent.verticalCenter
                            ListItemText { role: "Title"; width: parent.width; text: "Connection settings" }
                            ListItemText {
                                role: "SubTitle"
                                width: parent.width
                                textFormat: Text.PlainText
                                text: page.client ? (page.client.direct ? "Direct mode: this phone talks to Discord"
                                                                        : "Relay: " + page.client.relayUrl) : ""
                                elide: Text.ElideRight
                            }
                        }
                    }
                    ListItem {
                        width: parent.width
                        onClicked: {
                            page.client.gifQuality = page.client.gifQuality === 1 ? 0 : 1;
                            page.client.setSetting("gifQuality", page.client.gifQuality === 1 ? "1" : "0");
                            page.app.toast(page.client.gifQuality === 1 ? "GIF quality: Low (smaller downloads)"
                                                                     : "GIF quality: Normal");
                        }
                        ListItemText {
                            anchors.left: parent.paddingItem.left
                            anchors.verticalCenter: parent.verticalCenter
                            role: "Title"
                            width: parent.width
                            text: "GIF quality: " + (page.client && page.client.gifQuality === 1 ? "Low" : "Normal")
                        }
                        ListItemText {
                            anchors.left: parent.paddingItem.left
                            role: "SubTitle"
                            width: parent.width
                            text: "Low plays GIFs at 120 px instead of 200 px, to save data"
                        }
                    }
                    ListItem {
                        width: parent.width
                        onClicked: {
                            // D7: while the app is hidden — normal / slow (60 s) / off
                            var order = ["normal", "slow", "off"];
                            var cur = page.client.hiddenPoll;
                            var next = order[(order.indexOf(cur) + 1) % order.length];
                            page.client.hiddenPoll = next;
                            page.client.setSetting("hiddenPoll", next);
                            page.app.toast("While hidden: " + (next === "normal" ? "Normal polling"
                                                  : next === "slow" ? "Slow (about once a minute)"
                                                  : "Off (no polling while hidden)"));
                        }
                        ListItemText {
                            anchors.left: parent.paddingItem.left
                            anchors.verticalCenter: parent.verticalCenter
                            role: "Title"
                            width: parent.width
                            text: "While hidden: " + (page.client && page.client.hiddenPoll === "slow" ? "Slow"
                                                       : page.client && page.client.hiddenPoll === "off" ? "Off"
                                                       : "Normal")
                        }
                        ListItemText {
                            anchors.left: parent.paddingItem.left
                            role: "SubTitle"
                            width: parent.width
                            text: "Slow polls about once a minute, off stops polling while the app is in the background — saves battery"
                        }
                    }
                    ListItem {
                        width: parent.width
                        onClicked: {
                            // D7: repeat unread-mention pop-ups at most 3 times, 5 min apart
                            var on = !page.client.remindMentions;
                            page.client.remindMentions = on;
                            page.client.setSetting("remindMentions", on ? "1" : "0");
                            page.app.toast(on ? "Will remind about unread mentions (up to 3 times)"
                                             : "Reminders off");
                        }
                        ListItemText {
                            anchors.left: parent.paddingItem.left
                            anchors.verticalCenter: parent.verticalCenter
                            role: "Title"
                            width: parent.width
                            text: "Remind about unread mentions: " + (page.client && page.client.remindMentions ? "On" : "Off")
                        }
                        ListItemText {
                            anchors.left: parent.paddingItem.left
                            role: "SubTitle"
                            width: parent.width
                            text: "While the app is hidden, repeat the pop-up at most 3 times, 5 minutes apart"
                        }
                    }
                    ListItem {
                        width: parent.width
                        subItemIndicator: true
                        onClicked: page.app.openDeviceCheck()
                        ListItemText {
                            anchors.left: parent.paddingItem.left
                            anchors.verticalCenter: parent.verticalCenter
                            role: "Title"
                            width: parent.width
                            text: "Device check"
                        }
                    }
                    ListItem {
                        width: parent.width
                        onClicked: {
                            // D9: dark/light; applies at startup (bindings don't re-evaluate)
                            var on = !page.client.lightTheme;
                            page.client.lightTheme = on;
                            page.client.setSetting("lightTheme", on ? "1" : "0");
                            page.app.toast(on ? "Light theme (applies on next start)"
                                             : "Dark theme (applies on next start)");
                        }
                        ListItemText {
                            anchors.left: parent.paddingItem.left
                            anchors.verticalCenter: parent.verticalCenter
                            role: "Title"
                            width: parent.width
                            text: "Theme: " + (page.client && page.client.lightTheme ? "Light" : "Dark")
                        }
                        ListItemText {
                            anchors.left: parent.paddingItem.left
                            role: "SubTitle"
                            width: parent.width
                            text: "Light also flips the phone's Belle style; applies on next start"
                        }
                    }
                    ListItem {
                        width: parent.width
                        onClicked: {
                            // D9: font scale Small 0.9 / Normal 1 / Large 1.15, next start
                            var order = [0.9, 1, 1.15];
                            var cur = page.client.fontScale;
                            var next = order[(order.indexOf(cur) + 1) % order.length];
                            page.client.fontScale = next;
                            page.client.setSetting("fontScale", String(next));
                            page.app.toast("Font size: " + (next === 0.9 ? "Small" : next === 1.15 ? "Large" : "Normal")
                                           + " (applies on next start)");
                        }
                        ListItemText {
                            anchors.left: parent.paddingItem.left
                            anchors.verticalCenter: parent.verticalCenter
                            role: "Title"
                            width: parent.width
                            text: "Font size: " + (page.client && page.client.fontScale === 0.9 ? "Small"
                                                  : page.client && page.client.fontScale === 1.15 ? "Large" : "Normal")
                        }
                        ListItemText {
                            anchors.left: parent.paddingItem.left
                            role: "SubTitle"
                            width: parent.width
                            text: "Scales all text; applies on next start"
                        }
                    }
                    ListItem {
                        width: parent.width
                        onClicked: {
                            var on = !page.client.compactMessages;
                            page.client.compactMessages = on;
                            page.client.setSetting("compactMessages", on ? "1" : "0");
                            page.app.toast((on ? "Compact" : "Cozy") + " messages (applies on next start)");
                        }
                        ListItemText {
                            anchors.left: parent.paddingItem.left
                            anchors.verticalCenter: parent.verticalCenter
                            role: "Title"
                            width: parent.width
                            text: "Messages: " + (page.client && page.client.compactMessages ? "Compact" : "Cozy")
                        }
                        ListItemText {
                            anchors.left: parent.paddingItem.left
                            role: "SubTitle"
                            width: parent.width
                            text: "Compact drops the avatars; tap a name for the profile"
                        }
                    }
                    ListItem {
                        width: parent.width
                        onClicked: {
                            var on = !page.client.clock12;
                            page.client.clock12 = on;
                            page.client.setSetting("clock12", on ? "1" : "0");
                            page.app.toast((on ? "12-hour" : "24-hour") + " clock (applies on next start)");
                        }
                        ListItemText {
                            anchors.left: parent.paddingItem.left
                            anchors.verticalCenter: parent.verticalCenter
                            role: "Title"
                            width: parent.width
                            text: "Clock: " + (page.client && page.client.clock12 ? "12-hour" : "24-hour")
                        }
                    }
                    ListItem {
                        width: parent.width
                        onClicked: {
                            var on = !page.client.liteMode;
                            page.client.liteMode = on;
                            page.client.setSetting("liteMode", on ? "1" : "0");
                            page.app.toast(on ? "Reduce animation: on" : "Reduce animation: off");
                        }
                        ListItemText {
                            anchors.left: parent.paddingItem.left
                            anchors.verticalCenter: parent.verticalCenter
                            role: "Title"
                            width: parent.width
                            text: "Reduce animation: " + (page.client && page.client.liteMode ? "On" : "Off")
                        }
                        ListItemText {
                            anchors.left: parent.paddingItem.left
                            role: "SubTitle"
                            width: parent.width
                            text: "New messages, badges and sheets appear instantly instead of animating; applies at once"
                        }
                    }
                    ListItem {
                        width: parent.width
                        subItemIndicator: true
                        onClicked: page.app.openDiagnostics()
                        ListItemText {
                            anchors.left: parent.paddingItem.left
                            anchors.verticalCenter: parent.verticalCenter
                            role: "Title"
                            width: parent.width
                            text: "Diagnostics"
                        }
                        ListItemText {
                            anchors.left: parent.paddingItem.left
                            role: "SubTitle"
                            width: parent.width
                            text: "Last 50 connection events (no tokens, no message text); copyable"
                        }
                    }
                    ListItem {
                        width: parent.width
                        onClicked: page.app.confirmWipe()
                        ListItemText {
                            anchors.left: parent.paddingItem.left
                            anchors.verticalCenter: parent.verticalCenter
                            role: "Title"
                            text: "Sign out and wipe"
                            color: T.red
                        }
                        ListItemText {
                            anchors.left: parent.paddingItem.left
                            role: "SubTitle"
                            width: parent.width
                            text: "Signs out and deletes the token, settings, drafts, mutes and caches on this phone"
                        }
                    }
                    ListItem {
                        width: parent.width
                        onClicked: page.app.confirmSignOut()
                        ListItemText {
                            anchors.left: parent.paddingItem.left
                            anchors.verticalCenter: parent.verticalCenter
                            role: "Title"
                            text: "Sign out of Discord"
                            color: T.red
                        }
                    }
                }
            }
            ScrollDecorator { flickableItem: youFlick }
        }
    }

    // ---- before the first /bootstrap: loading, or why it can't connect ----------
    Skeleton {
        lite: page.client ? page.client.liteMode : false
        x: platformStyle.paddingLarge; y: tabBar.y + tabBar.height + 18
        width: parent.width - 2 * platformStyle.paddingLarge
        visible: page.client && !page.client.bootstrapped && !page.failed
                 && tabs.currentTab !== youTab && tabs.currentTab !== mentionsTab
    }

    // Unreachable / bad key on launch: say what to check, offer the fix.
    Column {
        visible: page.failed
        anchors.centerIn: parent
        width: parent.width - 48
        spacing: 16
        Text {
            textFormat: Text.PlainText
            width: parent.width
            horizontalAlignment: Text.AlignHCenter
            wrapMode: Text.Wrap
            text: page.client && page.client.connState === "auth" ? "The relay rejected the key"
                : page.client && page.client.directBroken ? "Direct mode didn't start"
                : page.client && page.client.direct ? "Can't reach Discord" : "Can't reach the relay"
            color: platformStyle.colorNormalLight
            font.pixelSize: T.fontLarge
            font.bold: true
        }
        Text {
            textFormat: Text.PlainText  // remote strings: never auto-detect rich text
            width: parent.width
            horizontalAlignment: Text.AlignHCenter
            wrapMode: Text.Wrap
            text: page.client ? (page.client.connState === "auth"
                    ? "Check RELAY_KEY in the relay's .env."
                    : page.client.directBroken ? "This build's in-app relay failed to load. Use relay mode in Connection settings."
                    : page.client.direct ? "Check the connection. Retrying automatically."
                    : page.client.relayUrl + "\nIs the relay running? Retrying automatically.") : ""
            color: platformStyle.colorNormalMid
            font.pixelSize: T.fontSmall
        }
        Button { width: parent.width; visible: !(page.client && page.client.directBroken); text: "Retry now"; onClicked: page.client.start() }
        Button { width: parent.width; text: "Connection settings"; onClicked: page.app.openSetup(false) }
    }

    // Connected, but the lists are still empty: say why (DMs and Servers only).
    Text {
        textFormat: Text.PlainText
        visible: page.connected && (tabs.currentTab === dmsTab || tabs.currentTab === serversTab)
                 && page.client.guildModel.count === 0 && page.client.dmModel.count === 0
                 && (!page.client.ready || page.client.stopped !== "")
        anchors.centerIn: parent
        width: parent.width - 48
        horizontalAlignment: Text.AlignHCenter
        wrapMode: Text.Wrap
        text: page.client && page.client.stopped !== "" ? "Connection stopped: a Discord message was too large for this phone.\nOptions > Reconnect tries again."
            : page.client && page.client.connState === "online" ? "Loading your servers…"
            : "Waiting for the connection…"
        color: platformStyle.colorNormalMid
        font.pixelSize: T.fontNormal
    }

    // Opened on the Mentions tab before the first /bootstrap: load once it's in.
    Connections {
        target: page.client
        onBootstrappedChanged: if (page.connected && tabs.currentTab === mentionsTab && !page.client.mentionsLoaded)
                                   page.client.loadMentions(false)
    }

    Component.onCompleted: {
        if (page.client) openTab(initialTab || page.client.setting("homeTab", "dms"));
        tabRestored = true;
    }
}
