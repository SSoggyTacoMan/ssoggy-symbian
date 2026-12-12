import QtQuick 1.1
import com.nokia.symbian 1.1
import com.nokia.extras 1.1
import "js/Api.js" as Api
import "js/Store.js" as Store

Page {
    id: libraryPage
    anchors.margins: platformStyle.paddingMedium

    Rectangle { anchors.fill: parent; color: app.pageColor; z: -1 }  // theme background

    property bool loading: false
    property string error: ""
    property string filter: ""
    property variant allBooks: []        // everything the relay sent, before the filter
    property variant books: []           // local title/author matches shown in the list
    property variant globalResults: []  // /v1/search hits inside all books
    property alias continueVisible: continueBtn.visible  // exposed for the UI harness
    property alias continueText: continueBtn.text
    property int coversLoaded: 0  // rows whose cover thumbnail fetched OK (harness assertion)

    function apply() {
        books = Api.sortBooks(Api.filterBooks(allBooks, filter), app.sortMode);
        globalResults = [];
        searchRetry = false;
        searchTimer.interval = 600;
        searchTimer.restart();  // debounced: the relay rate-limits global search to 1 per 2 s
    }

    property bool searchRetry: false  // true while backing off after a 429

    function runGlobalSearch() {
        if (filter.replace(/^\s+|\s+$/g, "") === "" || !app.configured)
            return;
        app.getJson("/v1/search?q=" + encodeURIComponent(filter), function (status, data) {
            if (status === 200 && data && data.results) {
                globalResults = data.results;
                searchRetry = false;
                searchTimer.interval = 600;
            } else if (status === 429 && !searchRetry) {
                // rate-limited (one global search per 2 s): retry the same query once, after the window
                searchRetry = true;
                searchTimer.interval = 2100;
                searchTimer.restart();
            }
        });
    }

    Timer {
        id: searchTimer
        interval: 600
        onTriggered: libraryPage.runGlobalSearch()
    }

    function refresh() {
        if (!app.configured) {
            error = "Set the relay URL and key in Settings first.";
            loadCached();
            return;
        }
        loading = true;
        error = "";
        app.getJson("/v1/library", function (status, data, err) {
            loading = false;
            if (status === 200 && data && data.books) {
                allBooks = data.books;
                Store.cacheLibrary(JSON.stringify(data));
                error = "";
                apply();
            } else {
                error = err === "" ? "Could not reach the relay." : err;
                loadCached();
            }
        });
    }

    function loadCached() {
        var text = Store.cachedLibrary();
        if (text === "")
            return;
        var p = Api.parseJson(text);
        if (p.ok && p.data.books) {
            allBooks = p.data.books;
            apply();
        }
    }

    function reSort() {
        apply();
    }

    function removeBook(id) {
        deleteDialog.bookId = id;
        deleteDialog.open();
    }

    title: "Symao3"

    // "Continue reading" shortcut: the book with the newest progress, when there is one
    Button {
        id: continueBtn
        anchors { top: parent.top; left: parent.left; right: parent.right }
        property variant cont: Api.continueBook(libraryPage.allBooks)
        visible: cont !== null
        text: cont ? "Continue: " + Api.esc(cont.title)
                     + (Api.rowProgressLabel(cont) !== "" ? " (" + Api.rowProgressLabel(cont) + ")" : "") : ""
        onClicked: if (cont) app.pageStack.push(Qt.resolvedUrl("BookPage.qml"), { bookId: cont.id })
    }

    TextField {
        id: filterField
        anchors { top: continueBtn.visible ? continueBtn.bottom : parent.top; left: parent.left; right: parent.right }
        placeholderText: "Filter by title or author"
        text: libraryPage.filter
        onTextChanged: { libraryPage.filter = text; libraryPage.apply(); }
    }

    ListView {
        id: list
        anchors { top: filterField.bottom; left: parent.left; right: parent.right; bottom: hitsBox.top }
        model: books
        clip: true
        delegate: ListItem {
            id: row
            height: Math.max(thumb.height, titleText.height + subText.height) + 2 * platformStyle.paddingMedium
            onClicked: app.pageStack.push(Qt.resolvedUrl("BookPage.qml"), { bookId: modelData.id })
            onPressAndHold: libraryPage.removeBook(modelData.id)

            // cover thumbnail: QML Image can't send the key header, so fetch the inline
            // (base64) form once per row and turn it into a data: URI
            property string coverUri: ""
            Component.onCompleted: {
                // modelData is null transiently on model changes (reading it then throws in the
                // Qt 4.7 engine), so capture what we need now and never touch it in the callback
                var id = modelData ? modelData.id : "";
                var hasCover = modelData ? !!modelData.cover : false;
                if (hasCover && id !== "")
                    app.getJson("/v1/book/" + encodeURIComponent(id) + "/cover?inline=1",
                                function (status, data) {
                                    // the row can be destroyed (book deleted) while the fetch is in
                                    // flight — reading `row` then yields null, so guard before setting
                                    if (row && libraryPage && status === 200 && data && data.b64) {
                                        row.coverUri = Api.dataUri(data.mime, data.b64);
                                        libraryPage.coversLoaded++;
                                    }
                                });
            }
            Image {
                id: thumb
                anchors { left: parent.paddingItem.left; verticalCenter: parent.verticalCenter }
                width: 40
                height: 56
                sourceSize.width: width   // decode at display size, never the raw cover's pixels
                sourceSize.height: height
                fillMode: Image.PreserveAspectCrop
                source: row.coverUri
                visible: row.coverUri !== "" && status === Image.Ready
                onStatusChanged: if (status === Image.Error) row.coverUri = ""  // data: URI unsupported -> no thumb
            }

            ListItemText {
                id: titleText
                anchors { left: parent.left; right: parent.right; top: parent.top; margins: platformStyle.paddingMedium }
                anchors.leftMargin: platformStyle.paddingMedium + (thumb.visible ? thumb.width + platformStyle.paddingSmall : 0)
                role: "Title"
                color: app.textColor
                textFormat: Text.PlainText
text: Api.esc(modelData.title) + (modelData.author ? " — " + Api.esc(modelData.author) : "")
            }
            ListItemText {
                id: subText
                anchors { left: parent.left; right: parent.right; bottom: parent.bottom; margins: platformStyle.paddingMedium }
                anchors.leftMargin: platformStyle.paddingMedium + (thumb.visible ? thumb.width + platformStyle.paddingSmall : 0)
                textFormat: Text.PlainText
role: "SubTitle"
                color: app.subColor
                text: modelData.chapters + " chapter" + (modelData.chapters === 1 ? "" : "s")
                      + (modelData.pages ? " · " + modelData.pages + " p" : "")
                      + (modelData.words ? " · " + Api.fmtNum(modelData.words) + " words" : "")
                      + (Api.rowProgressLabel(modelData) !== "" ? " · " + Api.rowProgressLabel(modelData) : "")
            }
        }

        BusyIndicator {
            anchors.centerIn: parent
            running: libraryPage.loading
            visible: libraryPage.loading
        }
        Label {
            anchors.centerIn: parent
            visible: !libraryPage.loading && books.length === 0
            color: app.subColor
            textFormat: Text.PlainText
text: libraryPage.error !== "" ? Api.esc(libraryPage.error)
                 : (libraryPage.allBooks.length === 0
                    ? "No books yet.\nUpload an EPUB from the relay's /upload page."
                    : "No title/author matches for \"" + Api.esc(libraryPage.filter) + "\".")
            horizontalAlignment: Text.AlignHCenter
        }
        Label {
            anchors { horizontalCenter: parent.horizontalCenter; bottom: parent.bottom; margins: platformStyle.paddingSmall }
            visible: libraryPage.error !== "" && books.length > 0
            color: app.subColor
            textFormat: Text.PlainText
text: Api.esc(libraryPage.error) + " (showing the last good list)"
            font.italic: true
        }
    }

    // global in-book search hits (relay /v1/search), shown under the filtered list
    Item {
        id: hitsBox
        anchors { left: parent.left; right: parent.right; bottom: parent.bottom }
        visible: globalResults.length > 0
        height: visible ? Math.min(220, parent.height * 0.45) : 0
        Label {
            id: hitsTitle
            anchors { top: parent.top; left: parent.left; right: parent.right }
            text: "In all books (" + globalResults.length + "):"
            color: app.subColor
            font.italic: true
        }
        ListView {
            anchors { top: hitsTitle.bottom; left: parent.left; right: parent.right; bottom: parent.bottom }
            clip: true
            model: globalResults
            delegate: ListItem {
                height: hitText.implicitHeight + 2 * platformStyle.paddingSmall
                onClicked: app.pageStack.push(Qt.resolvedUrl("ReaderPage.qml"),
                                               { bookId: modelData.book, ch: modelData.ch, page: modelData.page })
                ListItemText {
                    id: hitText
                    anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter; margins: platformStyle.paddingSmall }
                    role: "SubTitle"
                    color: app.subColor
                    wrapMode: Text.Wrap
                    textFormat: Text.PlainText
text: Api.globalHitLabel(modelData)
                }
            }
        }
    }

    QueryDialog {
        id: deleteDialog
        property string bookId: ""
        titleText: "Remove this book from the relay?"
        acceptButtonText: "Remove"
        rejectButtonText: "Cancel"
        onAccepted: {
            app.deleteBook(bookId, function (ok, err) {
                app.toast(ok ? "Removed." : "Remove failed: " + err);
                refresh();
            });
        }
    }

    tools: ToolBarLayout {
        ToolButton {
            text: "Refresh"
            onClicked: libraryPage.refresh()
        }
        ToolButton {
            text: app.sortMode === "recent" ? "Sort: recent" : "Sort: title"
            onClicked: { app.cycleSort(); libraryPage.reSort(); }
        }
        ToolButton {
            text: "Settings"
            onClicked: app.pageStack.push(Qt.resolvedUrl("SettingsPage.qml"))
        }
    }

    Component.onCompleted: {
        loadCached();
        refresh();
    }
}
