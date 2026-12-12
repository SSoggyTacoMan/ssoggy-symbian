import QtQuick 1.1
import com.nokia.symbian 1.1
import "js/Api.js" as Api
import "js/Store.js" as Store

Page {
    id: readerPage
    anchors.margins: platformStyle.paddingMedium

    Rectangle { anchors.fill: parent; color: app.pageColor; z: -1 }  // theme background

    property string bookId: ""
    property int ch: 0
    property int page: 0
    property variant current: null   // last page JSON: {text, prev, next, title, page, pages, ...}
    property bool loading: false
    property string error: ""
    property bool searching: false
    property variant results: []

    function cacheKey() { return "page:" + bookId + ":" + ch + ":" + page; }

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
            } else if (!cached) {
                error = err === "" ? "Could not load the page." : err;
            }
        });
    }

    function go(ref) {
        if (!ref)
            return;
        ch = ref.ch;
        page = ref.page;
        results = [];
        searching = false;
        load();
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
        var eta = Api.etaLabel(current.book_words, current.chapters, current.ch, current.page, current.pages);
        return eta === "" ? s : s + " · " + eta;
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

    title: current ? current.title : "Reading"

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

    // search overlay: replaces the chapter text while open (opaque, so results stay readable)
    Item {
        anchors { top: parent.top; left: parent.left; right: parent.right; bottom: navBar.top }
        visible: readerPage.searching
        Rectangle { anchors.fill: parent; color: app.light ? "#F0F2F2F2" : "#F0000000" }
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
                    onAccepted: readerPage.search(text)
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

        Row {
            id: navRow
            anchors { horizontalCenter: parent.horizontalCenter; top: parent.top }
            spacing: platformStyle.paddingSmall
            Button {
                text: "‹ Prev"
                enabled: readerPage.current && readerPage.current.prev !== null
                onClicked: readerPage.go(readerPage.current.prev)
            }
            Label {
                anchors.verticalCenter: parent.verticalCenter
                color: app.subColor
                text: readerPage.navLabel()
            }
            Button {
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
                if (!readerPage.searching)
                    readerPage.results = [];
            }
        }
        ToolButton {
            text: "★"
            onClicked: readerPage.addBookmark()
        }
    }

    Component.onCompleted: load()
}
