import QtQuick 1.1
import com.nokia.symbian 1.1
import "js/Api.js" as Api
import "js/Store.js" as Store

Page {
    id: readerPage
    anchors.margins: platformStyle.paddingMedium
    focus: true  // so the hardware volume keys turn pages (Keys.onPressed below)

    // N8 volume keys turn the page; camera key toggles a bookmark
    Keys.onPressed: {
        if (event.key === Qt.Key_VolumeUp || event.key === Qt.Key_Left) {
            readerPage.go(readerPage.current ? readerPage.current.prev : null);
            event.accepted = true;
        } else if (event.key === Qt.Key_VolumeDown || event.key === Qt.Key_Right) {
            readerPage.go(readerPage.current ? readerPage.current.next : null);
            event.accepted = true;
        } else if (event.key === Qt.Key_Camera) {
            readerPage.addBookmark();
            event.accepted = true;
        }
    }

    Rectangle { anchors.fill: parent; color: app.pageColor; z: -1 }  // theme background

    // thin reading-progress bar along the top edge (fraction of the book read so far)
    Rectangle {
        anchors { top: parent.top; left: parent.left }
        height: 4
        width: readerPage.current ? parent.width * Api.progressFrac(readerPage.current) : 0
        color: "#5EA6FF"
        visible: readerPage.current !== null
        z: 2
    }

    property string bookId: ""
    property int ch: 0
    property int page: 0
    property variant current: null   // last page JSON: {text, prev, next, title, page, pages, ...}
    property bool loading: false
    property string error: ""
    property bool searching: false
    property variant results: []
    property bool showToc: false
    property variant bookInfo: null   // chapters list for the jump-to-chapter overlay
    property alias scrubMax: scrubber.maximumValue  // exposed for the UI harness

    function cacheKey() { return "page:" + bookId + ":" + ch + ":" + page; }

    function loadBookInfo() {
        var cached = Store.getJson("book:" + bookId, null);
        if (cached)
            bookInfo = cached;
        app.getJson("/v1/book/" + bookId, function (status, data) {
            if (status === 200 && data) {
                bookInfo = data;
                Store.setJson("book:" + bookId, data);
            }
        });
    }

    function load() {
        // A page never changes (the book id is the hash of its EPUB), so a cached page is
        // always good: show it at once, and still refresh in the background.
        var cached = Store.getJson(cacheKey(), null);
        if (cached) {
            current = cached;
            error = "";
        }
        loading = true;
        app.getJson("/v1/book/" + bookId + "/ch/" + ch + "?page=" + page, function (status, data, err) {
            loading = false;
            if (status === 200 && data) {
                current = data;
                Store.setJson(cacheKey(), data);
                error = "";
                // remember where we are (fire and forget: a lost write only costs the position)
                app.postJson("/v1/book/" + bookId + "/progress", { ch: ch, page: page }, function () {});
                prefetch(data.next);
            } else if (!cached) {
                error = err === "" ? "Could not load the page." : err;
            }
        });
    }

    // Warm the local cache with the next page, so turning forward is instant (and works
    // offline once read). Fire and forget: a failure just means the next turn loads normally.
    function prefetch(ref) {
        if (!ref)
            return;
        var key = "page:" + bookId + ":" + ref.ch + ":" + ref.page;
        if (Store.getJson(key, null) !== null)
            return;
        app.getJson("/v1/book/" + bookId + "/ch/" + ref.ch + "?page=" + ref.page,
                    function (status, data) {
                        if (status === 200 && data)
                            Store.setJson(key, data);
                    });
    }

    function go(ref) {
        if (!ref)
            return;
        ch = ref.ch;
        page = ref.page;
        results = [];
        searching = false;
        showToc = false;
        load();
    }

    // page scrubber: jump to a book-wide page index (0 = first page of chapter 1)
    function scrubTo(g) {
        if (!bookInfo || !current)
            return;
        var r = Api.globalToRef(bookInfo.chapters, g);
        if (r.ch !== ch || r.page !== page)
            go(r);
    }

    function addBookmark() {
        app.postJson("/v1/book/" + bookId + "/bookmark", { ch: ch, page: page, note: "" },
                     function (status, data, err) {
                         app.toast(status >= 200 && status < 300 ? "Bookmarked" : "Bookmark failed: " + err);
                     });
    }

    function navLabel() {
        if (!current)
            return loading ? "…" : "";
        var s = Api.pageLabel(current);
        var pct = Math.round(Api.progressFrac(current) * 100) + "%";
        var eta = Api.etaLabel(current.book_words, current.chapters, current.ch, current.page, current.pages);
        return eta === "" ? s + " · " + pct : s + " · " + pct + " · " + eta;
    }

    function search(q) {
        if (q === "")
            return;
        app.getJson("/v1/book/" + bookId + "/search?q=" + encodeURIComponent(q), function (status, data) {
            if (status === 200 && data)
                results = data.results;
            else
                results = [];
        });
    }


    Flickable {
        id: flick
        anchors { top: parent.top; left: parent.left; right: parent.right; bottom: navBar.top }
        contentWidth: width
        contentHeight: textItem.height
        clip: true

        Text {
            id: textItem
            width: parent.width
            text: readerPage.current ? readerPage.current.text : ""
            textFormat: Text.StyledText
            wrapMode: Text.Wrap
            color: app.textColor
            font.pixelSize: Api.fontPixelSize(app.fontBoost)
        }

        BusyIndicator {
            anchors.centerIn: parent
            running: readerPage.loading
            visible: readerPage.loading
        }

        // tap the left/right edge to turn the page (drags still flick)
        MouseArea {
            anchors { left: parent.left; top: parent.top; bottom: parent.bottom }
            width: 56
            onClicked: readerPage.go(readerPage.current ? readerPage.current.prev : null)
        }
        MouseArea {
            anchors { right: parent.right; top: parent.top; bottom: parent.bottom }
            width: 56
            onClicked: readerPage.go(readerPage.current ? readerPage.current.next : null)
        }
    }

    // chapter jump overlay (opaque like the search one)
    Item {
        anchors { top: parent.top; left: parent.left; right: parent.right; bottom: navBar.top }
        visible: readerPage.showToc
        Rectangle { anchors.fill: parent; color: app.pageColor }
        Column {
            anchors.fill: parent
            spacing: 0
            Label {
                text: "Chapters"
                color: app.subColor
                font.italic: true
                width: parent.width
                anchors.margins: platformStyle.paddingSmall
            }
            ListView {
                width: parent.width
                height: parent.height - parent.children[0].height
                clip: true
                model: readerPage.bookInfo ? readerPage.bookInfo.chapters : []
                currentIndex: readerPage.ch
                delegate: ListItem {
                    height: tocRow.height + 2 * platformStyle.paddingSmall
                    onClicked: { readerPage.showToc = false; readerPage.go({ ch: index, page: 0 }); }
                    ListItemText {
                        id: tocRow
                        anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter; margins: platformStyle.paddingSmall }
                        role: "Title"
                        color: index === readerPage.ch ? "#5EA6FF" : app.textColor
                        text: Api.tocLabel(modelData, index)
                    }
                }
            }
        }
    }

    // search overlay: replaces the chapter text while open (opaque, so results stay readable)
    Item {
        anchors { top: parent.top; left: parent.left; right: parent.right; bottom: navBar.top }
        visible: readerPage.searching
        Rectangle { anchors.fill: parent; color: app.pageColor }
        Column {
            anchors.fill: parent
            spacing: platformStyle.paddingSmall
            Row {
                width: parent.width
                spacing: platformStyle.paddingSmall
                TextField {
                    id: searchField
                    width: parent.width - searchGo.width - parent.spacing
                    placeholderText: "Search in this book"
                    Keys.onReturnPressed: readerPage.search(text)
                    Keys.onEnterPressed: readerPage.search(text)
                }
                Button {
                    id: searchGo
                    text: "Go"
                    onClicked: readerPage.search(searchField.text)
                }
            }
            ListView {
                width: parent.width
                height: readerPage.height - navBar.height - searchField.height - 3 * platformStyle.paddingSmall
                clip: true
                model: readerPage.results
                delegate: ListItem {
                    height: snip.height + 2 * platformStyle.paddingSmall
                    onClicked: readerPage.go({ ch: modelData.ch, page: modelData.page })
                    ListItemText {
                        id: snip
                        anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter; margins: platformStyle.paddingSmall }
                        role: "Title"
                        color: app.textColor
                        text: "Ch " + (modelData.ch + 1) + " p " + (modelData.page + 1) + ": " + Api.esc(modelData.snippet)
                    }
                }
            }
        }
    }

    Item {
        id: navBar
        anchors { left: parent.left; right: parent.right; bottom: parent.bottom }
        height: navRow.height + 2 * platformStyle.paddingSmall
               + (scrubber.visible ? scrubber.height + platformStyle.paddingSmall : 0)

        // book-wide page scrubber (hidden for single-page books)
        Slider {
            id: scrubber
            anchors { left: parent.left; right: parent.right; top: parent.top }
            visible: readerPage.current !== null && readerPage.current.book_pages > 1
            minimumValue: 0
            maximumValue: Math.max(1, (readerPage.current ? readerPage.current.book_pages : 1) - 1)
            value: readerPage.current && readerPage.bookInfo
                   ? Api.refToGlobal(readerPage.bookInfo.chapters, readerPage.current.ch, readerPage.current.page)
                   : 0
            onValueChanged: if (pressed) readerPage.scrubTo(Math.round(value))
        }

        Row {
            id: navRow
            // Fixed buttons and a wrapping label: the label is long and Belle's buttons size to taste.
            anchors { left: parent.left; right: parent.right; top: scrubber.visible ? scrubber.bottom : parent.top }
            spacing: platformStyle.paddingSmall
            Button {
                width: 72
                text: "‹ Prev"
                enabled: readerPage.current && readerPage.current.prev !== null
                onClicked: readerPage.go(readerPage.current.prev)
            }
            Label {
                anchors.verticalCenter: parent.verticalCenter
                width: navRow.width - 144 - 2 * navRow.spacing
                font.pixelSize: platformStyle.fontSizeSmall
                horizontalAlignment: Text.AlignHCenter
                wrapMode: Text.Wrap
                maximumLineCount: 2       // a long chapter title must not push the text away
                elide: Text.ElideRight
                color: app.subColor
                textFormat: Text.PlainText
text: readerPage.navLabel()
            }
            Button {
                width: 72
                text: "Next ›"
                enabled: readerPage.current && readerPage.current.next !== null
                onClicked: readerPage.go(readerPage.current.next)
            }
        }
    }

    tools: ToolBarLayout {
        ToolButton {
            text: "Back"
            onClicked: app.pageStack.pop()
        }
        ToolButton {
            text: "A-"
            onClicked: { app.fontBoost = Math.max(-2, app.fontBoost - 1); Store.setNum("fontBoost", app.fontBoost); }
        }
        ToolButton {
            text: "A+"
            onClicked: { app.fontBoost = Math.min(3, app.fontBoost + 1); Store.setNum("fontBoost", app.fontBoost); }
        }
        ToolButton {
            text: readerPage.searching ? "Close" : "Search"
            onClicked: {
                readerPage.searching = !readerPage.searching;
                readerPage.showToc = false;
                if (!readerPage.searching)
                    readerPage.results = [];
            }
        }
        ToolButton {
            text: "★"
            onClicked: readerPage.addBookmark()
        }
        ToolButton {
            text: readerPage.showToc ? "Close" : "Chapters"
            onClicked: {
                if (!readerPage.showToc && !readerPage.bookInfo)
                    readerPage.loadBookInfo();
                readerPage.showToc = !readerPage.showToc;
            }
        }
    }

    Component.onCompleted: { load(); loadBookInfo(); }
}
