import QtQuick 1.1
import com.nokia.symbian 1.1
import "js/Util.js" as Util
import "js/Store.js" as Store

Page {
    id: page
    objectName: "chatListPage"
    orientationLock: PageOrientation.LockPortrait
    property string menuChatId: ""
    property bool menuUnread: false
    property bool menuMuted: false
    property string menuNumber: ""         // the long-pressed chat's phone number, "" for groups
    property bool refreshing: false

    // Search and filters. With neither, the list shows app.chats itself (live, no copying);
    // otherwise `view` holds the matching rows and is rebuilt when the chats change.
    property bool searchOpen: false
    property string query: ""
    property string filter: "all"          // all | unread | groups
    property bool filtered: query !== "" || filter !== "all"
    property bool searchingServer: false
    property variant messageHits: []
    property variant searchXhr: null

    ListModel { id: view }

    tools: ToolBarLayout {
        ToolButton {
            iconSource: "toolbar-back"
            onClicked: {
                if (page.searchOpen)
                    page.closeSearch();
                else
                    platform.minimize();  // keeps running so new messages still notify; Exit is in the menu
            }
        }
        ToolButton {
            iconSource: "toolbar-search"
            onClicked: page.searchOpen ? page.closeSearch() : page.openSearch()
        }
        ToolButton {
            iconSource: "toolbar-refresh"
            onClicked: page.refresh()
        }
        ToolButton {
            iconSource: "toolbar-menu"
            onClicked: mainMenu.open()
        }
    }

    function refresh() {
        refreshing = true;
        app.refreshMe(null);
        app.loadChats(function () { page.refreshing = false; });
        app.reconnect();
    }

    function openChat(chatId, row) {
        var c = app.chatById(chatId) || row;
        pageStack.push(Qt.resolvedUrl("ChatPage.qml"), {
            chatId: c.chatId, chatName: c.name, initials: c.initials, isGroup: c.group,
            unreadAtOpen: c.unread, muted: c.muted, selectedMessageId: row && row.msgId || ""
        });
    }

    function openArchived() {
        pageStack.push(Qt.resolvedUrl("ArchivedPage.qml"), { listPage: page });
    }

    function openStarred() {
        var starred = pageStack.push(Qt.resolvedUrl("StarredPage.qml"));
        starred.openAt.connect(function (chatId, row) {
            pageStack.pop(null, true);
            page.openChat(chatId, row);
        });
    }


    // ------------------------------------------------------------ search & filters
    function openSearch() {
        searchOpen = true;
        searchField.text = "";
        searchField.forceActiveFocus();
    }

    function closeSearch() {
        searchOpen = false;
        searchField.text = "";
        searchField.closeSoftwareInputPanel();
        list.forceActiveFocus();
    }

    function matches(c, q) {
        if (filter === "unread" && c.unread === 0)
            return false;
        if (filter === "groups" && !c.group)
            return false;
        if (q === "")
            return true;
        return c.name.toLowerCase().indexOf(q) >= 0 || c.chatId.split("@")[0].indexOf(q) >= 0;
    }

    function row(c, section) {
        return { chatId: c.chatId, name: c.name, initials: c.initials, group: c.group, snippet: c.snippet,
                 snippetMe: c.snippetMe, snippetType: c.snippetType, ts: c.ts, unread: c.unread, muted: c.muted,
                 typing: c.typing, typingUntil: c.typingUntil, section: section, msgId: "" };
    }

    function rebuild() {
        view.clear();
        if (!filtered)
            return;
        var q = query.toLowerCase();
        var rows = [];
        for (var i = 0; i < app.chats.count; i++) {
            var c = app.chats.get(i);
            if (matches(c, q))
                rows.push(row(c, q !== "" ? "Chats" : ""));
        }
        // the setting only reorders the plain list; search results keep their sections
        if (q === "" && filter === "all" && app.unreadFirstPref)
            rows = Util.unreadFirst(rows);
        for (var r = 0; r < rows.length; r++)
            view.append(rows[r]);
        // searching reaches archived chats too (WhatsApp-side and phone-only); the Unread and
        // Groups chips keep to the main list
        for (var a = 0; q !== "" && filter === "all" && a < app.archived.count; a++) {
            var old = app.archived.get(a);
            if (matches(old, q))
                view.append(row(old, "Chats"));
        }
        for (var l = 0; q !== "" && filter === "all" && l < app.localArchived.count; l++) {
            var mine = app.localArchived.get(l);
            if (matches(mine, q))
                view.append(row(mine, "Chats"));
        }
        var hits = messageHits;
        for (var j = 0; j < hits.length; j++) {
            var m = hits[j];
            // a listed chat may have moved since the search was answered; the hit speaks for unlisted ones
            var model = app.modelOf(m.chat);
            if (filter !== "all" && (model ? model !== app.chats : m.archived))
                continue;
            var hitChat = app.chatById(m.chat);
            if (!matches(hitChat || { group: !!m.group, unread: m.unread || 0 }, ""))
                continue;
            view.append({ chatId: m.chat, name: m.chat_name, initials: m.chat_initials || "#", group: !!m.group,
                          snippet: (m.author ? m.author + ": " : "") + Util.hitExcerpt(Util.messagePreview(m.type, m.body), q),
                          snippetMe: !!m.me,
                          snippetType: m.type, ts: m.ts, unread: 0, muted: false, typing: "", typingUntil: 0,
                          section: "Messages", msgId: m.id });
        }
    }

    // The answer is the newest word on a chat's archiving only if the lists did not change since it was
    // asked; then a listed chat that disagrees moves, so no stale list outvotes it. Otherwise the lists win.
    function adoptHitArchiving() {
        var moved = false;
        for (var i = 0; i < messageHits.length; i++) {
            var m = messageHits[i];
            if (m.archived !== undefined && app.setArchived(m.chat, !!m.archived))
                moved = true;
        }
        if (moved)
            app.saveChats();
    }

    // Messages are searched on the server (it keeps what was loaded before); chats right here.
    function searchServer() {
        if (searchXhr)
            searchXhr.abort();
        if (query.length < 2) {
            messageHits = [];
            searchingServer = false;
            rebuild();
            return;
        }
        searchingServer = true;
        var asked = query;
        var epoch = app.linkEpoch;
        var listRev = app.chatsRev;
        searchXhr = app.request("GET", "/search?q=" + encodeURIComponent(query), null, function (status, data) {
            if (epoch !== app.linkEpoch || asked !== page.query)
                return;  // account or query changed meanwhile
            page.searchingServer = false;
            page.messageHits = status === 200 && data ? data.messages : [];
            if (listRev === app.chatsRev)
                page.adoptHitArchiving();
            page.rebuild();
        });
    }

    onQueryChanged: {
        messageHits = [];
        rebuild();
        searchTimer.restart();
    }
    onFilterChanged: rebuild()
    Connections { target: app; onUnreadFirstPrefChanged: page.rebuild() }

    Timer { id: searchTimer; interval: 400; onTriggered: page.searchServer() }
    Timer { id: rebuildTimer; interval: 150; onTriggered: page.rebuild() }

    Connections {
        target: app
        onChatsUpdated: if (page.filtered) rebuildTimer.restart()
        // hits of chats in neither list keep the archiving they were found with: ask again
        onChatsLoaded: if (page.query.length >= 2) page.searchServer()
    }

    // ------------------------------------------------------------ header
    Rectangle {
        id: header
        anchors { left: parent.left; right: parent.right; top: parent.top }
        height: 52
        color: Qt.rgba(1, 1, 1, 0.06)

        Text {
            anchors { left: parent.left; leftMargin: platformStyle.paddingLarge; verticalCenter: parent.verticalCenter }
            text: "Chats"
            color: platformStyle.colorNormalLight
            font.family: platformStyle.fontFamilyRegular
            font.pixelSize: platformStyle.fontSizeLarge + 4
            font.bold: true
        }
        BusyIndicator {
            anchors { right: parent.right; rightMargin: platformStyle.paddingLarge; verticalCenter: parent.verticalCenter }
            width: 28
            height: 28
            running: page.refreshing || page.searchingServer
            visible: running
        }
        Rectangle {
            anchors.bottom: parent.bottom
            width: parent.width
            height: 1
            color: Qt.rgba(1, 1, 1, 0.12)
        }
    }

    Item {  // search field, slides open under the header
        id: searchBar
        anchors { left: parent.left; right: parent.right; top: header.bottom }
        height: page.searchOpen ? 60 : 0
        clip: true
        Behavior on height { enabled: !Store.liteMode();  NumberAnimation { duration: 180; easing.type: Easing.OutQuad } }

        TextField {
            id: searchField
            anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter; margins: platformStyle.paddingMedium }
            placeholderText: "Search chats and messages"
            inputMethodHints: Qt.ImhNoPredictiveText
            opacity: page.searchOpen ? 1 : 0
            Behavior on opacity { enabled: !Store.liteMode();  NumberAnimation { duration: 180 } }
            onTextChanged: page.query = text.replace(/^\s+|\s+$/g, "")
        }
    }

    Row {  // filter chips: All · Unread · Groups
        id: chips
        anchors { left: parent.left; leftMargin: platformStyle.paddingLarge; top: searchBar.bottom }
        height: 46
        spacing: platformStyle.paddingMedium

        Repeater {
            model: [{ key: "all", label: "All" }, { key: "unread", label: "Unread" }, { key: "groups", label: "Groups" }]
            Rectangle {
                property bool on: page.filter === modelData.key
                anchors.verticalCenter: parent.verticalCenter
                height: 32
                width: chipText.paintedWidth + 28
                radius: 16
                smooth: true
                color: on ? Qt.rgba(0.145, 0.827, 0.4, 0.25) : Qt.rgba(1, 1, 1, 0.08)
                Behavior on color { enabled: !Store.liteMode();  ColorAnimation { duration: 150 } }
                scale: chipMouse.pressed ? 0.94 : 1
                Behavior on scale { enabled: !Store.liteMode();  NumberAnimation { duration: 80 } }
                Text {
                    id: chipText
                    anchors.centerIn: parent
                    text: modelData.label
                    color: parent.on ? app.green : platformStyle.colorNormalLight
                    font.family: platformStyle.fontFamilyRegular
                    font.pixelSize: platformStyle.fontSizeMedium
                    font.bold: parent.on
                }
                MouseArea {
                    id: chipMouse
                    anchors.fill: parent
                    anchors.margins: -6
                    onClicked: page.filter = modelData.key
                }
            }
        }
    }

    Column {
        id: banners
        anchors { left: parent.left; right: parent.right; top: chips.bottom }

        Banner {
            visible: app.keyRejected
            kind: "error"
            text: "The server no longer accepts your key. Tap to open settings."
            onClicked: pageStack.push(Qt.resolvedUrl("SettingsPage.qml"))
        }
        Banner {
            visible: !app.keyRejected && !app.online
            kind: "warn"
            text: "Reconnecting..."
            onClicked: page.refresh()
        }
        Banner {
            visible: app.online && app.gatewayDown
            kind: "warn"
            text: "The WhatsApp gateway on the server isn't answering."
        }
        Banner {
            visible: app.online && !app.gatewayDown && app.accountState === "connecting"
            kind: "info"
            text: "Connecting to WhatsApp..."
        }
    }

    ListView {
        id: list
        anchors { left: parent.left; right: parent.right; top: banners.bottom; bottom: parent.bottom }
        clip: true
        model: page.filtered ? view : app.chats
        cacheBuffer: 400
        // One slim row under the last chat: out of the way, and absent when nothing is archived.
        footer: ListItem {
            objectName: "archivedRow"
            property bool shown: !page.filtered && (app.archived.count + app.localArchived.count) > 0
            width: list.width
            height: shown ? 52 : 0
            visible: shown
            onClicked: page.openArchived()
            Text {
                objectName: "archivedRowText"
                anchors.centerIn: parent
                text: "Archived (" + (app.archived.count + app.localArchived.count) + ")"
                color: platformStyle.colorNormalMid
                font.family: platformStyle.fontFamilyRegular
                font.pixelSize: platformStyle.fontSizeMedium
            }
        }
        section.property: page.query !== "" ? "section" : ""
        section.delegate: ListHeading {
            width: list.width
            ListItemText { anchors.fill: parent.paddingItem; role: "Heading"; text: section }
        }
        delegate: ChatDelegate {
            onClicked: page.openChat(model.chatId, model)
            onPressAndHold: {
                var c = app.chatById(model.chatId);
                if (!c)
                    return;
                page.menuChatId = c.chatId;
                page.menuNumber = c.group ? "" : Util.phoneOf(c.chatId);
                page.menuUnread = c.unread > 0;
                page.menuMuted = c.muted;
                chatMenu.open();
            }
        }
    }

    ScrollDecorator { flickableItem: list }

    EmptyState {
        anchors.centerIn: list
        anchors.verticalCenterOffset: -30
        width: list.width - 4 * platformStyle.paddingLarge
        visible: list.count === 0 && !page.searchingServer
        icon: page.query !== "" ? "search"
            : page.filter === "unread" ? "done"
            : app.accountState === "ready" ? "chat" : "wait"
        title: page.query !== "" ? "Nothing found"
             : page.filter === "unread" ? "All caught up"
             : page.filter === "groups" ? "No groups yet"
             : app.accountState === "ready" ? "No chats yet" : "Getting your chats..."
        hint: page.query !== "" ? "No chat names or messages match \"" + page.query + "\". Messages are searched in chats you've opened on this phone or that have received new messages."
            : page.filter === "unread" ? "You've read everything."
            : page.filter === "groups" ? "Group chats you're in show up here."
            : app.accountState === "ready" ? "New messages will show up here." : "This can take a moment the first time."
    }

    ContextMenu {
        id: chatMenu
        MenuLayout {
            MenuItem {
                text: "Call"
                visible: page.menuNumber !== ""
                onClicked: app.call(page.menuNumber)
            }
            MenuItem {
                text: page.menuUnread ? "Mark as read" : "Mark as unread"
                onClicked: {
                    if (page.menuUnread)
                        app.markRead(page.menuChatId);
                    else
                        app.markUnread(page.menuChatId);
                    app.saveChats();
                }
            }
            MenuItem {
                text: page.menuMuted ? "Unmute notifications" : "Mute notifications"
                onClicked: {
                    var muted = !page.menuMuted;
                    app.setChatField(page.menuChatId, "muted", muted);
                    app.request("POST", "/chats/" + encodeURIComponent(page.menuChatId) + "/mute", { muted: muted }, null);
                }
            }
            MenuItem {
                text: "Hide chat"
                onClicked: hideDialog.open()
            }
            MenuItem {
                text: "Archive on this phone"
                onClicked: {
                    app.setLocalArchived(page.menuChatId, true);
                    page.rebuild();
                }
            }
        }
    }

    QueryDialog {
        id: hideDialog
        titleText: "Hide chat?"
        message: "It comes back when a new message arrives. Nothing is deleted in WhatsApp."
        acceptButtonText: "Hide"
        rejectButtonText: "Cancel"
        onAccepted: {
            app.request("DELETE", "/chats/" + encodeURIComponent(page.menuChatId), null, null);
            app.removeChat(page.menuChatId);
            app.saveChats();
        }
    }

    Menu {
        id: mainMenu
        MenuLayout {
            MenuItem { text: "Search"; onClicked: page.openSearch() }
            MenuItem {
                text: "Archived chats"
                visible: app.archived.count > 0
                onClicked: page.openArchived()
            }
            MenuItem { text: "Starred messages"; onClicked: page.openStarred() }
            MenuItem { text: "Settings"; onClicked: pageStack.push(Qt.resolvedUrl("SettingsPage.qml")) }
            MenuItem { text: "Exit"; onClicked: Qt.quit() }
        }
    }

    onStatusChanged: {
        if (status === PageStatus.Activating)
            app.openChat = "";
    }
}
