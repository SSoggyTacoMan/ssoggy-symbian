import QtQuick 1.1
import com.nokia.symbian 1.1
import "js/Api.js" as Api
import "js/Store.js" as Store

Page {
    id: bookPage
    anchors.margins: platformStyle.paddingMedium

    Rectangle { anchors.fill: parent; color: app.pageColor; z: -1 }  // theme background

    property string bookId: ""
    property variant book: null
    property string coverUri: ""
    property string error: ""

    function load() {
        error = "";
        var cached = Store.getJson("book:" + bookId, null);  // book content is immutable per id
        if (cached) {
            book = cached;
            if (cached.cover)
                loadCover();
        }
        app.getJson("/v1/book/" + bookId, function (status, data, err) {
            if (status === 200 && data) {
                book = data;
                Store.setJson("book:" + bookId, data);
                if (data.cover)
                    loadCover();
            } else if (!cached) {
                error = err === "" ? "Could not load the book." : err;
            }
        });
    }

    // QML Image cannot send the X-Relay-Key header, so the relay inlines the cover as base64 JSON.
    function loadCover() {
        app.getJson("/v1/book/" + bookId + "/cover?inline=1", function (status, data, err) {
            if (status === 200 && data && data.b64)
                coverUri = Api.dataUri(data.mime, data.b64);
        });
    }

    function openAt(ch, page) {
        app.pageStack.push(Qt.resolvedUrl("ReaderPage.qml"), { bookId: bookId, ch: ch, page: page });
    }

    function startOver() {
        app.postJson("/v1/book/" + bookId + "/progress", { ch: 0, page: 0 }, function (status, data, err) {
            if (status >= 200 && status < 300)
                load();
            else
                app.toast("Could not reset progress: " + err);
        });
    }

    // Re-page this book at the page size from Settings (relay resets progress/bookmarks:
    // page numbers move). The book keeps its id, so this page just reloads.
    function repage() {
        app.postJson("/v1/book/" + encodeURIComponent(bookId) + "/rechunk?chars=" + Api.clampChars(app.rechunkChars),
                     {},
                     function (status, data, err) {
                         if (status >= 200 && status < 300 && data) {
                             // page boundaries moved: the phone's cached pages are stale now
                             Store.clearContentCache();
                             app.toast("Re-paged: " + data.pages + " pages (progress reset)");
                         } else {
                             app.toast("Re-page failed: " + err);
                         }
                         load();
                     });
    }

    function delBookmark(i) {
        app.request("DELETE", Api.bookmarkUrl(app.baseUrl, bookId, i), null, function (status) {
            if (status === 200 || status === 204)
                load();
            else
                app.toast("Could not remove the bookmark (HTTP " + status + ")");
        });
    }

    title: book ? book.title : "Book"

    Flickable {
        anchors.fill: parent
        contentWidth: width
        contentHeight: headerColumn.height + toc.height
        clip: true

        Column {
            id: headerColumn
            width: parent.width
            spacing: platformStyle.paddingMedium

            Image {
                id: cover
                anchors.horizontalCenter: parent.horizontalCenter
                width: Math.min(parent.width - 2 * platformStyle.paddingLarge, 200)
                height: width * 1.4
                sourceSize.width: width   // decode at display size, never the raw cover's pixels
                sourceSize.height: height
                fillMode: Image.PreserveAspectFit
                source: bookPage.coverUri
                visible: bookPage.coverUri !== "" && status === Image.Ready
                onStatusChanged: if (status === Image.Error) bookPage.coverUri = ""  // data: URI unsupported -> no cover
            }
            Label {
                width: parent.width
                color: app.textColor
                textFormat: Text.PlainText
text: book ? Api.esc(book.title) : ""
                font.bold: true
                wrapMode: Text.Wrap
            }
            Label {
                width: parent.width
                color: app.subColor
                textFormat: Text.PlainText
text: book ? Api.esc(book.author || "Anonymous") + " · " + book.chapters.length + " chapters" : ""
                font.italic: true
            }
            Label {
                width: parent.width
                color: app.subColor
                textFormat: Text.PlainText
text: book ? Api.bookStatsLabel(book) : ""
                visible: text !== ""
                font.italic: true
            }
            Button {
                anchors.horizontalCenter: parent.horizontalCenter
                visible: book !== null && Api.bookProgressLabel(book) !== ""
                text: "Continue — " + Api.bookProgressLabel(book)
                onClicked: {
                    var at = Api.continueAt(book);
                    bookPage.openAt(at.ch, at.page);
                }
            }
            Button {
                anchors.horizontalCenter: parent.horizontalCenter
                visible: book !== null && Api.bookProgressLabel(book) !== ""
                text: "Start over"
                onClicked: bookPage.startOver()
            }
            Label {
                color: app.subColor
                textFormat: Text.PlainText
text: Api.esc(bookPage.error)
                visible: bookPage.error !== ""
            }
        }

        ListView {
            id: toc
            y: headerColumn.height + platformStyle.paddingMedium
            width: parent.width
            height: bookPage.height - y - marksBox.height
            model: book ? book.chapters : []
            clip: true
            delegate: ListItem {
                height: tocText.height + 2 * platformStyle.paddingMedium
                onClicked: bookPage.openAt(index, 0)
                ListItemText {
                    id: tocText
                    anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter; margins: platformStyle.paddingMedium }
                    role: "Title"
                    color: app.textColor
                    textFormat: Text.PlainText
text: Api.tocLabel(modelData, index)
                }
            }
        }

        // bookmarks, pinned to the bottom of the scroll area
        Column {
            id: marksBox
            anchors { left: parent.left; right: parent.right; bottom: parent.bottom }
            visible: book !== null && book.bookmarks && book.bookmarks.length > 0
            height: visible ? marksTitle.height + marksList.height : 0
            Label {
                id: marksTitle
                text: "Bookmarks (" + (book && book.bookmarks ? book.bookmarks.length : 0) + "):"
                color: app.subColor
                font.italic: true
            }
            ListView {
                id: marksList
                width: parent.width
                height: Math.min(contentHeight, 160)
                clip: true
                model: book ? book.bookmarks : []
                delegate: ListItem {
                    height: markText.height + 2 * platformStyle.paddingSmall
                    onClicked: bookPage.openAt(modelData.ch, modelData.page)
                    onPressAndHold: bookPage.delBookmark(index)
                    ListItemText {
                        id: markText
                        anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter; margins: platformStyle.paddingSmall }
                        role: "SubTitle"
                        color: app.subColor
                        textFormat: Text.PlainText
text: "★ " + Api.bookmarkLabel(modelData)
                    }
                }
            }
        }
    }

    tools: ToolBarLayout {
        ToolButton {
            text: "Back"
            onClicked: app.pageStack.pop()
        }
        ToolButton {
            text: "Reload"
            onClicked: bookPage.load()
        }
        ToolButton {
            text: "Re-page"
            visible: book !== null
            onClicked: bookPage.repage()
        }
    }

    Component.onCompleted: load()
}
