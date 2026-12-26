import QtQuick 1.1
import com.nokia.symbian 1.1
import "js/api.js" as Api
import "js/cache.js" as Store
import "js/format.js" as Format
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

    function refresh() {
        if (!app.configured) return;
        if (page.lastChild !== app.childId) {
            page.lastChild = app.childId;
            page.requestedFolder = "";
            page.query = "";
            page.folderId = "";
            page.folders = [];
            page.items = [];
            page.loadCache("", "");
        }
        refreshed = true;
        loading = true;
        error = "";
        moreError = "";
        var reqFolder = requestedFolder;
        var reqQuery = query;
        var key = cacheKey(reqFolder, reqQuery);
        var mine = asked + 1;
        asked = mine;
        loadingMore = false;
        app.getJson(Api.messagesUrl(app.baseUrl, reqFolder, reqQuery, 0, Api.MESSAGES_PAGE), function (status, data, err) {
            if (mine !== asked) return;
            loading = false;
            loaded = true;
            if (status === 200 && data) {
                applyData(data, false);
                Store.setJsonBounded(key, data, Store.CACHE_LIMIT_MESSAGES);
                stale = !!data.stale;
                error = "";
            } else {
                error = Strings.error(err);
                stale = true;
            }
        });
    }

    function selectFolder(id) {
        if (requestedFolder === id) return;
        requestedFolder = id;
        query = "";
        searchField.text = "";
        if (!loadCache(id, "")) {
            items = [];
            more = false;
        }
        msgList.positionViewAtBeginning();
        refresh();
    }

    function doSearch() {
        var q = Format.trimText(searchField.text, 100);
        if (q.length > 0 && q.length < 2) {
            error = Strings.searchTooShort;
            return;
        }
        query = q;
        if (!loadCache(requestedFolder, query)) {
            items = [];
            more = false;
        }
        msgList.positionViewAtBeginning();
        refresh();
    }

    function clearSearch() {
        searchField.text = "";
        if (query === "") return;
        query = "";
        if (!loadCache(requestedFolder, "")) {
            items = [];
            more = false;
        }
        refresh();
    }

    function loadMore() {
        if (loadingMore || !more) return;
        loadingMore = true;
        moreError = "";
        var skip = items.length;
        var mine = asked;
        var reqFolder = folderId !== "" ? folderId : requestedFolder;
        app.getJson(Api.messagesUrl(app.baseUrl, reqFolder, query, skip, Api.MESSAGES_PAGE), function (status, data, err) {
            if (mine !== asked) return;         // another folder or search is on screen by now
            loadingMore = false;
            if (status === 200 && data) {
                var merged = items.slice();
                var rows = data.items || [];
                for (var i = 0; i < rows.length; i++) merged.push(rows[i]);
                items = merged;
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
        var payload = { folders: folders, folder: folderId, items: items, more: more,
                        updated_at: updatedAt, stale: stale };
        Store.setJsonBounded(cacheKey(requestedFolder, query), payload, Store.CACHE_LIMIT_MESSAGES);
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
            if (page.lastChild !== app.childId) {
                page.lastChild = app.childId;
                page.requestedFolder = "";
                page.query = "";
                page.folderId = "";
                page.folders = [];
                page.items = [];
                page.loadCache("", "");
            } else {
                page.loadCache(page.requestedFolder, page.query);
            }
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

    Item {
        id: topArea
        width: parent.width
        height: topCol.height

        Column {
            id: topCol
            width: parent.width
            spacing: 4

            StaleBar {
                show: page.stale
                text: Format.staleLabel(page.updatedAt)
            }

            Row {
                x: 8
                y: 4
                spacing: 6
                TextField {
                    id: searchField
                    width: topCol.width - 164
                    height: 44
                    placeholderText: Strings.searchPlaceholder
                    onTextChanged: if (text === "") page.clearSearch()
                }
                Chip {
                    preferredWidth: 70
                    text: Strings.search
                    onClicked: page.doSearch()
                }
                Chip {
                    preferredWidth: 70
                    text: Strings.clear
                    onClicked: page.clearSearch()
                }
            }

            Chip {
                x: 8
                visible: app.hasCapability("compose")
                preferredWidth: parent.width - 16
                strong: true
                text: Strings.newMessage
                onClicked: app.openPage("ComposePage.qml", {})
            }

            Flickable {
                visible: page.folders.length > 0
                width: parent.width
                height: 52
                contentWidth: folderRow.width + 16
                contentHeight: 52
                clip: true
                Row {
                    id: folderRow
                    x: 8
                    y: 4
                    spacing: 6
                    Repeater {
                        model: page.folders
                        delegate: Chip {
                            text: page.folderLabel(modelData)
                            preferredWidth: Math.min(210, page.folderLabel(modelData).length * 8 + 28)
                            selected: modelData.id === (page.requestedFolder !== "" ? page.requestedFolder : page.folderId)
                            onClicked: page.selectFolder(modelData.id)
                        }
                    }
                }
            }

            Text {
                x: 10
                width: parent.width - 20
                visible: page.error !== "" && page.items.length === 0
                textFormat: Text.PlainText
                wrapMode: Text.Wrap
                text: page.error
                color: app.testColor
                font.pixelSize: 13
            }
        }
    }

    Item {
        anchors { top: topArea.bottom; left: parent.left; right: parent.right; bottom: parent.bottom }

        ListView {
            id: msgList
            anchors.fill: parent
            clip: true
            model: page.items
            footer: Item {
                width: msgList.width
                height: page.more || page.moreError !== "" ? 72 : 8
                Chip {
                    anchors.horizontalCenter: parent.horizontalCenter
                    y: 4
                    visible: page.more
                    preferredWidth: 190
                    text: page.loadingMore ? Strings.loading : Strings.loadMore
                    onClicked: page.loadMore()
                }
                Text {
                    anchors { left: parent.left; right: parent.right; top: parent.top; topMargin: 8; leftMargin: 12; rightMargin: 12 }
                    visible: page.moreError !== ""
                    textFormat: Text.PlainText
                    wrapMode: Text.Wrap
                    text: page.moreError
                    color: app.testColor
                    font.pixelSize: 12
                }
            }
            delegate: Item {
                width: msgList.width
                height: 78

                Rectangle {
                    x: 8
                    y: 4
                    width: parent.width - 16
                    height: 70
                    radius: 6
                    color: rowMouse.pressed ? "#1E3A54" : app.cardColor
                    border.color: modelData.unread ? app.accent : app.borderColor
                    border.width: 1

                    Rectangle {
                        visible: !!modelData.unread
                        x: 9
                        y: 12
                        width: 7
                        height: 7
                        radius: 3.5
                        color: app.accentLight
                    }
                    Text {
                        x: 22
                        y: 7
                        width: parent.width - 126
                        textFormat: Text.PlainText
                        elide: Text.ElideRight
                        text: modelData.from || ""
                        color: app.textColor
                        font.pixelSize: 13
                        font.bold: !!modelData.unread
                    }
                    Text {
                        x: parent.width - 116
                        y: 8
                        width: 104
                        horizontalAlignment: Text.AlignRight
                        textFormat: Text.PlainText
                        elide: Text.ElideRight
                        text: page.dateLabel(modelData.date)
                        color: app.subColor
                        font.pixelSize: 10
                    }
                    Text {
                        x: 10
                        y: 28
                        width: parent.width - 20
                        textFormat: Text.PlainText
                        elide: Text.ElideRight
                        text: modelData.subject || ""
                        color: app.textColor
                        font.pixelSize: 13
                        font.bold: !!modelData.unread
                    }
                    Text {
                        x: 10
                        y: 47
                        width: parent.width - 66
                        textFormat: Text.PlainText
                        elide: Text.ElideRight
                        text: modelData.preview ? modelData.preview : ""
                        color: app.subColor
                        font.pixelSize: 11
                    }
                    Text {
                        x: parent.width - 62
                        y: 46
                        width: 52
                        horizontalAlignment: Text.AlignRight
                        visible: !!modelData.has_attachments
                        textFormat: Text.PlainText
                        text: Strings.attachments
                        color: app.accentLight
                        font.pixelSize: 10
                    }
                    MouseArea {
                        id: rowMouse
                        anchors.fill: parent
                        onClicked: app.openPage("MessagePage.qml", { messageId: modelData.id })
                    }
                }
            }
        }

        Text {
            anchors.centerIn: parent
            width: parent.width - 40
            horizontalAlignment: Text.AlignHCenter
            textFormat: Text.PlainText
            wrapMode: Text.Wrap
            visible: !page.loading && page.items.length === 0 && page.error === ""
            text: page.query !== "" ? "Geen berichten gevonden." : Strings.noMessagesInFolder
            color: app.subColor
            font.pixelSize: 14
        }
        BusyIndicator {
            anchors.centerIn: parent
            visible: page.loading && page.items.length === 0
            running: visible
        }
    }
}
