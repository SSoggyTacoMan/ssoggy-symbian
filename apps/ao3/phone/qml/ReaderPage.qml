import QtQuick 1.1
import com.nokia.symbian 1.1
import "js/Api.js" as Api
import "js/Store.js" as Store

Page {
    id: readerPage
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

    property string bookId: ""
    property int ch: 0
    property int page: 0
    property variant current: null   // last page JSON: {text, prev, next, title, page, pages, ...}
    property bool loading: false
    property string error: ""
    property bool searching: false
    property variant results: []
    property string searchNote: ""    // what the search overlay says when it has no hits to show
    property int searchSeq: 0         // drops answers to a search that was replaced or closed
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
                error = err === "" ? "The relay sent something unexpected. Try again later." : err;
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
        closeSearch();
        showToc = false;
        flick.contentY = 0;   // a new page starts at its top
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
                         app.toast(status >= 200 && status < 300 ? "Page bookmarked" : "Couldn't bookmark this page. " + err);
                     });
    }

    function navLabel() {
        if (!current)
            return "";
        var eta = Api.etaLabel(current.book_words, current.chapters, current.ch, current.page, current.pages);
        return eta === "" ? Api.pageLabel(current) : Api.pageLabel(current) + ", " + eta;
    }

    function setFont(boost) {
        app.fontBoost = Math.max(-2, Math.min(3, boost));
        Store.setNum("fontBoost", app.fontBoost);
    }

    function closeSearch() {
        searchSeq++;
        searching = false;
        results = [];
        searchNote = "";
    }

    function search(q) {
        if (q === "")
            return;
        var mine = ++searchSeq;
        searchNote = "Searching\u2026";
        results = [];
        app.getJson("/v1/book/" + bookId + "/search?q=" + encodeURIComponent(q), function (status, data, err) {
            if (mine !== searchSeq)
                return;
            if (status === 200 && data) {
                results = data.results;
                searchNote = results.length > 0 ? "" : "\"" + q + "\" isn't in this book.";
            } else {
                results = [];
                searchNote = err;
            }
        });
    }

    Flickable {
        id: flick
        anchors { top: parent.top; left: parent.left; right: parent.right; bottom: navBar.top }
        contentWidth: width
        contentHeight: textItem.height + 2 * platformStyle.paddingLarge
        clip: true

        Text {
            id: textItem
            x: platformStyle.paddingLarge
            y: platformStyle.paddingLarge
            width: parent.width - 2 * x
            text: readerPage.current ? readerPage.current.text : ""
            textFormat: Text.StyledText
            wrapMode: Text.Wrap
            lineHeight: 1.2
            color: app.textColor
            font.pixelSize: Api.fontPixelSize(app.fontBoost)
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

    BusyIndicator {
        anchors.centerIn: flick
        platformInverted: app.platformInverted
        running: visible
        visible: readerPage.loading && readerPage.current === null
    }
    Label {
        anchors { left: parent.left; right: parent.right; verticalCenter: flick.verticalCenter; margins: 2 * platformStyle.paddingLarge }
        horizontalAlignment: Text.AlignHCenter
        wrapMode: Text.Wrap
        color: app.subColor
        visible: readerPage.current === null
        textFormat: Text.PlainText
        text: readerPage.error
    }

    // chapter list, over the text (opaque; the MouseArea keeps taps off the page edges below)
    Item {
        anchors { top: parent.top; left: parent.left; right: parent.right; bottom: navBar.top }
        visible: readerPage.showToc
        Rectangle { anchors.fill: parent; color: app.pageColor }
        MouseArea { anchors.fill: parent }
        ListView {
            anchors.fill: parent
            clip: true
            model: readerPage.bookInfo ? readerPage.bookInfo.chapters : []
            currentIndex: readerPage.ch
            delegate: ListItem {
                height: 56
                platformInverted: app.platformInverted
                onClicked: { readerPage.showToc = false; readerPage.go({ ch: index, page: 0 }); }
                ListItemText {
                    id: tocPages
                    anchors { right: parent.right; rightMargin: platformStyle.paddingLarge; verticalCenter: parent.verticalCenter }
                    role: "SubTitle"
                    color: app.subColor
                    text: Api.tocPages(modelData)
                }
                ListItemText {
                    anchors {
                        left: parent.left; right: tocPages.left; verticalCenter: parent.verticalCenter
                        leftMargin: platformStyle.paddingLarge; rightMargin: platformStyle.paddingMedium
                    }
                    role: "Title"
                    color: index === readerPage.ch ? app.accentColor : app.textColor
                    textFormat: Text.PlainText
                    text: Api.tocLabel(modelData, index)
                }
            }
        }
    }

    // search, over the text in the same way
    Item {
        anchors { top: parent.top; left: parent.left; right: parent.right; bottom: navBar.top }
        visible: readerPage.searching
        Rectangle { anchors.fill: parent; color: app.pageColor }
        MouseArea { anchors.fill: parent }
        TextField {
            id: searchField
            anchors { left: parent.left; right: searchGo.left; top: parent.top; margins: platformStyle.paddingLarge }
            platformInverted: app.platformInverted
            placeholderText: "Search in this book"
            Keys.onReturnPressed: readerPage.search(text)
            Keys.onEnterPressed: readerPage.search(text)
        }
        Button {
            id: searchGo
            anchors { right: parent.right; rightMargin: platformStyle.paddingLarge; verticalCenter: searchField.verticalCenter }
            width: 96
            platformInverted: app.platformInverted
            text: "Search"
            onClicked: readerPage.search(searchField.text)
        }
        Label {
            anchors { left: parent.left; right: parent.right; top: searchField.bottom; margins: 2 * platformStyle.paddingLarge }
            horizontalAlignment: Text.AlignHCenter
            wrapMode: Text.Wrap
            color: app.subColor
            textFormat: Text.PlainText
            text: readerPage.searchNote
        }
        ListView {
            anchors {
                top: searchField.bottom; topMargin: platformStyle.paddingLarge
                left: parent.left; right: parent.right; bottom: parent.bottom
            }
            clip: true
            model: readerPage.results
            delegate: ListItem {
                height: hitCol.height + 2 * platformStyle.paddingMedium
                platformInverted: app.platformInverted
                onClicked: readerPage.go({ ch: modelData.ch, page: modelData.page })
                Column {
                    id: hitCol
                    anchors {
                        left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter
                        leftMargin: platformStyle.paddingLarge; rightMargin: platformStyle.paddingLarge
                    }
                    ListItemText {
                        width: parent.width
                        role: "SubTitle"
                        color: app.subColor
                        text: Api.hitPlaceLabel({ ch: modelData.ch, page: modelData.page })
                    }
                    ListItemText {
                        width: parent.width
                        role: "SubTitle"
                        color: app.textColor
                        wrapMode: Text.Wrap
                        maximumLineCount: 4
                        textFormat: Text.PlainText
                        text: modelData.snippet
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
        Rectangle { width: parent.width; height: 1; color: app.lineColor }

        // book-wide page scrubber (hidden for single-page books)
        Slider {
            id: scrubber
            anchors {
                left: parent.left; right: parent.right; top: parent.top
                leftMargin: platformStyle.paddingLarge; rightMargin: platformStyle.paddingLarge; topMargin: platformStyle.paddingSmall
            }
            platformInverted: app.platformInverted
            visible: readerPage.current !== null && readerPage.current.book_pages > 1
            minimumValue: 0
            maximumValue: Math.max(1, (readerPage.current ? readerPage.current.book_pages : 1) - 1)
            value: readerPage.current && readerPage.bookInfo
                   ? Api.refToGlobal(readerPage.bookInfo.chapters, readerPage.current.ch, readerPage.current.page)
                   : 0
            onValueChanged: if (pressed) readerPage.scrubTo(Math.round(value))
        }

        Item {
            id: navRow
            anchors {
                left: parent.left; right: parent.right; bottom: parent.bottom
                leftMargin: platformStyle.paddingLarge; rightMargin: platformStyle.paddingLarge; bottomMargin: platformStyle.paddingSmall
            }
            height: Math.max(prevBtn.height, place.height)
            Button {
                id: prevBtn
                anchors { left: parent.left; verticalCenter: parent.verticalCenter }
                width: 64
                platformInverted: app.platformInverted
                text: "Prev"
                enabled: readerPage.current !== null && !!readerPage.current.prev
                onClicked: readerPage.go(readerPage.current.prev)
            }
            Column {
                id: place
                anchors {
                    left: prevBtn.right; right: nextBtn.left; verticalCenter: parent.verticalCenter
                    leftMargin: platformStyle.paddingMedium; rightMargin: platformStyle.paddingMedium
                }
                Label {
                    width: parent.width
                    horizontalAlignment: Text.AlignHCenter
                    elide: Text.ElideRight
                    font.pixelSize: platformStyle.fontSizeSmall
                    color: app.textColor
                    textFormat: Text.PlainText
                    text: readerPage.current ? Api.tocLabel(readerPage.current, readerPage.current.ch) : ""
                }
                Label {
                    width: parent.width
                    horizontalAlignment: Text.AlignHCenter
                    wrapMode: Text.Wrap
                    font.pixelSize: platformStyle.fontSizeSmall
                    color: app.subColor
                    text: readerPage.navLabel()
                }
            }
            Button {
                id: nextBtn
                anchors { right: parent.right; verticalCenter: parent.verticalCenter }
                width: 64
                platformInverted: app.platformInverted
                text: "Next"
                enabled: readerPage.current !== null && !!readerPage.current.next
                onClicked: readerPage.go(readerPage.current.next)
            }
        }
    }

    Menu {
        id: menu
        platformInverted: app.platformInverted
        content: MenuLayout {
            MenuItem {
                text: "Bookmark this page"
                platformInverted: app.platformInverted
                onClicked: readerPage.addBookmark()
            }
            MenuItem {
                text: "Larger text"
                platformInverted: app.platformInverted
                visible: app.fontBoost < 3
                onClicked: readerPage.setFont(app.fontBoost + 1)
            }
            MenuItem {
                text: "Smaller text"
                platformInverted: app.platformInverted
                visible: app.fontBoost > -2
                onClicked: readerPage.setFont(app.fontBoost - 1)
            }
        }
    }

    tools: ToolBarLayout {
        // back closes an open overlay first
        ToolButton {
            iconSource: "toolbar-back"
            platformInverted: app.platformInverted
            onClicked: {
                if (readerPage.searching)
                    readerPage.closeSearch();
                else if (readerPage.showToc)
                    readerPage.showToc = false;
                else
                    app.pageStack.pop();
            }
        }
        ToolButton {
            iconSource: "toolbar-search"
            platformInverted: app.platformInverted
            onClicked: {
                readerPage.showToc = false;
                if (readerPage.searching)
                    readerPage.closeSearch();
                else
                    readerPage.searching = true;
            }
        }
        ToolButton {
            text: "Chapters"
            platformInverted: app.platformInverted
            onClicked: {
                readerPage.closeSearch();
                if (!readerPage.showToc && !readerPage.bookInfo)
                    readerPage.loadBookInfo();
                readerPage.showToc = !readerPage.showToc;
            }
        }
        ToolButton {
            iconSource: "toolbar-menu"
            platformInverted: app.platformInverted
            onClicked: menu.open()
        }
    }

    Component.onCompleted: { load(); loadBookInfo(); }
}
