import QtQuick 1.1
import com.nokia.symbian 1.1
import "js/api.js" as Api
import "js/cache.js" as Store
import "js/format.js" as Format
import "js/lists.js" as Lists
import "js/strings.js" as Strings

// Berichten: folder chips, search, unread rows and "Meer laden".
Item {
    id: page
    property bool active: false
    property bool loaded: false
    property bool refreshed: false
    property bool loading: false
    property bool loadingMore: false
    property int asked: 0
    property variant folders: []
    property variant items: []
    property string folderId: ""
    property string requestedFolder: ""
    property string query: ""
    property bool more: false
    property bool stale: false
    property string updatedAt: ""
    property string error: ""
    property string moreError: ""
    property bool searching: false
    property int unread: Api.totalUnread(folders)

    function toggleSearch() {
        searching = !searching;
        if (searching) searchField.forceActiveFocus();
        else clearSearch();
    }
    property string lastChild: ""

    function cacheKey(folder, q) {
        return "cache:messages:list:" + app.childKey() + ":" + (folder ? folder : "default") + ":" + (q ? q : "");
    }

    function applyData(d, fromCache) {
        folders = d.folders || [];
        folderId = d.folder || "";
        items = d.items || [];
        more = !!d.more;
        updatedAt = d.updated_at || "";
        stale = !!fromCache || !!d.stale;
    }

    function loadCache(folder, q) {
        var cached = Store.getJson(cacheKey(folder, q), null);
        if (cached) {
            applyData(cached, false);
            stale = !!(cached && cached.stale);
            return true;
        }
        return false;
    }

    // Another folder, search or child: what was saved of it, or nothing.
    function showList() {
        loadingMore = false;
        moreError = "";
        if (loadCache(requestedFolder, query)) return;
        items = [];
        more = false;
    }

    function followChild() {
        if (lastChild === app.childId) return;
        lastChild = app.childId;
        requestedFolder = "";
        query = "";
        folderId = "";
        folders = [];
        showList();
    }

    function refresh() {
        if (!app.configured) return;
        followChild();
        refreshed = true;
        loading = true;
        error = "";
        moreError = "";
        var reqFolder = requestedFolder;
        var reqQuery = query;
        var key = cacheKey(reqFolder, reqQuery);
        var mine = asked + 1;
        asked = mine;
        app.getJson(Api.messagesUrl(app.baseUrl, reqFolder, reqQuery, 0, Api.MESSAGES_PAGE), function (status, data, err) {
            if (mine !== asked) return;
            loading = false;
            loaded = true;
            if (status === 200 && data) {
                // the pages below stay: news must not throw the reader out of them
                var rest = Lists.below(items, data.items || []), hadMore = more;
                app.keepPlace(msgList, function () {
                    data.items = Lists.append(data.items || [], rest);
                    data.more = rest.length > 0 ? hadMore : data.more;
                    applyData(data, false);
                });
                save(key);
                stale = !!data.stale;
                error = "";
            } else {
                error = Strings.error(err);
                stale = items.length > 0;
            }
        });
    }

    function selectFolder(id) {
        if (requestedFolder === id) return;
        requestedFolder = id;
        query = "";
        searchField.text = "";
        showList();
        msgList.positionViewAtBeginning();
        refresh();
    }

    function doSearch() {
        var q = Format.trimText(searchField.text, 100);
        if (q.length > 0 && q.length < 2) {
            app.toast(Strings.searchTooShort);
            return;
        }
        query = q;
        showList();
        msgList.positionViewAtBeginning();
        refresh();
    }

    function clearSearch() {
        searchField.text = "";
        if (query === "") return;
        query = "";
        showList();
        refresh();
    }

    function loadMore() {
        if (loadingMore || !more) return;
        loadingMore = true;
        moreError = "";
        var skip = items.length;
        var key = cacheKey(requestedFolder, query);
        var reqFolder = folderId !== "" ? folderId : requestedFolder;
        app.getJson(Api.messagesUrl(app.baseUrl, reqFolder, query, skip, Api.MESSAGES_PAGE), function (status, data, err) {
            if (key !== cacheKey(requestedFolder, query)) return;       // another list is on screen by now
            loadingMore = false;
            if (items.length < skip) return;                            // or this one became shorter
            if (status === 200 && data) {
                app.keepPlace(msgList, function () { items = Lists.append(items, data.items || []); });
                more = !!data.more;
            } else {
                moreError = Strings.error(err);
            }
        });
    }

    function markReadLocally(id) {
        var changed = false;
        var wasUnread = false;
        var out = [];
        for (var i = 0; i < items.length; i++) {
            var it = items[i];
            var copy = {};
            for (var k in it) copy[k] = it[k];
            if (copy.id === id && copy.unread) {
                copy.unread = false;
                wasUnread = true;
                changed = true;
            }
            out.push(copy);
        }
        if (!changed) return;
        items = out;
        if (wasUnread) {
            var fs = [];
            for (var j = 0; j < folders.length; j++) {
                var f = folders[j];
                var fr = {};
                for (var kk in f) fr[kk] = f[kk];
                if (fr.id === folderId && fr.unread > 0)
                    fr.unread = fr.unread - 1;
                fs.push(fr);
            }
            folders = fs;
        }
        save(cacheKey(requestedFolder, query));
    }

    // One page is enough for later.
    function save(key) {
        var payload = { folders: folders, folder: folderId, items: items.slice(0, Api.MESSAGES_PAGE),
                        more: more || items.length > Api.MESSAGES_PAGE,
                        updated_at: updatedAt, stale: stale };
        Store.setJsonBounded(key, payload, Store.CACHE_LIMIT_MESSAGES);
    }

    function dateLabel(iso) {
        return app.nowIso ? Format.formatMessageDate(iso, app.nowIso) : Format.formatDateShort(Format.isoDate(iso));
    }

    function folderLabel(f) {
        return f.name + (f.unread > 0 ? " (" + f.unread + ")" : "");
    }

    Connections {
        target: app
        onDataRevChanged: {
            page.followChild();
            // nothing saved any more: somebody else signed in
            if (Store.getJson(page.cacheKey(page.requestedFolder, page.query), null) === null) page.showList();
            page.refreshed = false;
            if (page.active) page.refresh();
        }
        onMessageMarkedRead: page.markReadLocally(id)
    }
    onActiveChanged: {
        if (active) {
            if (!loaded) loadCache(requestedFolder, query);
            if (!refreshed) refresh();
        }
    }
    Component.onCompleted: {
        lastChild = app.childId;
        loadCache("", "");
        if (active) refresh();
    }

    PageHeader {
        id: header
        title: Strings.tabMessages
        sub: page.query !== "" ? Strings.searchedFor + page.query : Strings.unreadCount(page.unread)
        stale: page.stale || app.relayOffline
        updatedAt: page.updatedAt
        IconButton { icon: page.searching ? "close" : "search"; onClicked: page.toggleSearch() }
        IconButton {
            visible: app.hasCapability("compose")
            icon: "compose"
            onClicked: app.openPage("ComposePage.qml", {})
        }
        IconButton { icon: "refresh"; onClicked: app.manualRefresh() }
    }

    Item {
        id: searchBar
        anchors.top: header.bottom
        width: parent.width
        height: visible ? 58 : 0
        visible: page.searching
        TextField {
            id: searchField
            x: ui.margin
            width: parent.width - 2 * ui.margin - 50
            platformInverted: ui.light
            placeholderText: Strings.searchPlaceholder
            onTextChanged: if (text === "") page.clearSearch()
            Keys.onReturnPressed: page.doSearch()
            Keys.onEnterPressed: page.doSearch()
        }
        IconButton { x: parent.width - ui.margin - 44; y: 3; icon: "search"; accent: true; onClicked: page.doSearch() }
    }
    Flickable {
        id: folderBar
        anchors.top: searchBar.bottom
        visible: page.folders.length > 1
        width: parent.width
        height: visible ? 50 : 0
        contentWidth: folderRow.width + 2 * ui.margin
        contentHeight: 50
        Row {
            id: folderRow
            x: ui.margin
            spacing: ui.gap
            Repeater {
                model: page.folders
                delegate: Chip {
                    text: page.folderLabel(modelData)
                    selected: modelData.id === (page.requestedFolder !== "" ? page.requestedFolder : page.folderId)
                    onClicked: page.selectFolder(modelData.id)
                }
            }
        }
    }

    Item {
        anchors { top: folderBar.bottom; left: parent.left; right: parent.right; bottom: parent.bottom }

        ListView {
            id: msgList
            anchors.fill: parent
            clip: true
            model: page.items
            footer: Item {
                width: msgList.width
                height: page.more || page.moreError !== "" ? 76 : 8
                Btn {
                    x: ui.margin
                    y: 14
                    width: parent.width - 2 * ui.margin
                    visible: page.more || page.moreError !== ""
                    text: page.loadingMore ? Strings.loading : (page.moreError !== "" ? Strings.retry : Strings.loadMore)
                    onClicked: page.loadMore()
                }
            }
            delegate: Item {
                width: msgList.width
                height: 74
                Rectangle { anchors.fill: parent; visible: rowArea.pressed; color: ui.pressed }
                Avatar { x: ui.margin; anchors.verticalCenter: parent.verticalCenter; name: modelData.from || ""; strong: !!modelData.unread }
                Txt {
                    x: 64
                    y: 13
                    width: parent.width - x - when.width - ui.margin - 10
                    text: modelData.from || ""
                    font.bold: !!modelData.unread
                }
                Txt {
                    id: when
                    anchors { right: parent.right; rightMargin: ui.margin }
                    y: 15
                    text: page.dateLabel(modelData.date)
                    elide: Text.ElideNone
                    color: modelData.unread ? ui.accent : ui.sub
                    font.pixelSize: ui.tiny
                }
                Txt {
                    x: 64
                    y: 38
                    width: parent.width - x - ui.margin - (modelData.has_attachments ? 26 : 0) - (modelData.unread ? 18 : 0)
                    text: modelData.subject || ""
                    color: modelData.unread ? ui.text : ui.sub
                    font.pixelSize: ui.small
                }
                Icon {
                    visible: !!modelData.has_attachments
                    x: parent.width - ui.margin - 20 - (modelData.unread ? 18 : 0)
                    y: 38
                    width: 20
                    height: 20
                    smooth: true
                    opacity: 0.6
                    name: "clip"
                }
                Box { visible: !!modelData.unread; x: parent.width - ui.margin - 10; y: 43; width: 10; height: 10; radius: 5; color: ui.solid }
                Rectangle { x: 64; width: parent.width - 64; height: 1; anchors.bottom: parent.bottom; color: ui.line }
                MouseArea {
                    id: rowArea
                    anchors.fill: parent
                    onClicked: app.openPage("MessagePage.qml", { messageId: modelData.id })
                }
            }
        }

        EmptyState {
            y: 48
            visible: page.items.length === 0 && !page.loading
            icon: page.error !== "" ? "warn" : (page.query !== "" ? "search" : "mail")
            title: page.error !== "" ? Strings.notLoaded : (page.query !== "" ? Strings.nothingFound : Strings.noMessagesInFolder)
            text: page.error
            action: page.error !== "" ? Strings.retry : ""
            onClicked: page.refresh()
        }
        BusyIndicator {
            anchors.centerIn: parent
            platformInverted: ui.light
            visible: page.loading && page.items.length === 0
            running: visible
        }
    }
}
