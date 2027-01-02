import QtQuick 1.1
import com.nokia.symbian 1.1
import "js/Api.js" as Api
import "js/Store.js" as Store

Page {
    id: libraryPage

    Rectangle { anchors.fill: parent; color: app.pageColor; z: -1 }  // theme background

    property bool loading: false
    property string error: ""
    property string filter: ""
    property variant allBooks: []        // everything the relay sent, before the filter
    property variant books: []           // local title/author matches shown in the list
    property variant globalResults: []  // /v1/search hits inside all books
    property alias continueVisible: continueRow.visible  // exposed for the UI harness
    property alias continueText: continueTitle.text
    property int coversLoaded: 0  // rows whose cover thumbnail fetched OK (harness assertion)
    property bool searchRetry: false  // true while backing off after a 429

    function apply() {
        books = Api.sortBooks(Api.filterBooks(allBooks, filter), app.sortMode);
        globalResults = [];
        searchRetry = false;
        searchTimer.interval = 600;
        searchTimer.restart();  // debounced: the relay rate-limits global search to 1 per 2 s
    }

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
        error = "";
        if (!app.configured) {
            loadCached();
            return;
        }
        loading = true;
        app.getJson("/v1/library", function (status, data, err) {
            loading = false;
            if (status === 200 && data && data.books) {
                allBooks = data.books;
                Store.cacheLibrary(JSON.stringify(data));
                error = "";   // an overlapping refresh may have failed in the meantime
                apply();
            } else {
                error = err === "" ? "The relay sent something unexpected. Try again later." : err;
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

    function emptyText() {
        if (!app.configured)
            return "Symao3 reads EPUBs from your own relay. Add its address and key to get started.";
        if (error !== "")
            return error;
        if (allBooks.length === 0)
            return "No books yet. Open your relay's address followed by /upload on a computer to add an EPUB.";
        return globalResults.length > 0 ? "No title or author matches." : "Nothing matches \"" + filter + "\".";
    }

    function removeBook(id) {
        deleteDialog.bookId = id;
        deleteDialog.bookTitle = "";
        for (var i = 0; i < allBooks.length; i++)
            if (allBooks[i].id === id)
                deleteDialog.bookTitle = Api.dialogText(allBooks[i].title);
        deleteDialog.open();
    }

    Column {
        id: top
        anchors { top: parent.top; left: parent.left; right: parent.right }

        Label {
            x: platformStyle.paddingLarge
            height: implicitHeight + 2 * platformStyle.paddingMedium
            verticalAlignment: Text.AlignVCenter
            text: "Library"
            font.pixelSize: platformStyle.fontSizeLarge + 4
            color: app.textColor
        }

        // the book with the newest progress, when there is one; out of the way while searching
        ListItem {
            id: continueRow
            property variant cont: Api.continueBook(libraryPage.allBooks)
            visible: cont !== null && libraryPage.filter === ""
            height: continueCol.height + 2 * platformStyle.paddingMedium
            platformInverted: app.platformInverted
            onClicked: if (cont) app.pageStack.push(Qt.resolvedUrl("BookPage.qml"), { bookId: cont.id })
            Column {
                id: continueCol
                anchors {
                    left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter
                    leftMargin: platformStyle.paddingLarge; rightMargin: platformStyle.paddingLarge
                }
                Label {
                    text: "Continue reading"
                    font.pixelSize: platformStyle.fontSizeSmall
                    color: app.accentColor
                }
                Label {
                    id: continueTitle
                    width: parent.width
                    elide: Text.ElideRight
                    font.pixelSize: platformStyle.fontSizeLarge
                    color: app.textColor
                    textFormat: Text.PlainText
                    text: continueRow.cont ? continueRow.cont.title : ""
                }
                Label {
                    width: parent.width
                    elide: Text.ElideRight
                    font.pixelSize: platformStyle.fontSizeSmall
                    color: app.subColor
                    text: Api.rowProgressLabel(continueRow.cont)
                }
            }
        }

        Item {
            visible: app.configured || libraryPage.allBooks.length > 0
            width: parent.width
            height: filterField.height + 2 * platformStyle.paddingMedium
            TextField {
                id: filterField
                anchors {
                    left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter
                    leftMargin: platformStyle.paddingLarge; rightMargin: platformStyle.paddingLarge
                }
                platformInverted: app.platformInverted
                placeholderText: "Search titles, authors and text"
                inputMethodHints: Qt.ImhNoPredictiveText
                text: libraryPage.filter
                onTextChanged: { libraryPage.filter = text; libraryPage.apply(); }
            }
        }

        // the list below is the saved one
        Label {
            visible: libraryPage.error !== "" && libraryPage.allBooks.length > 0
            x: platformStyle.paddingLarge
            width: parent.width - 2 * x
            height: visible ? implicitHeight + platformStyle.paddingMedium : 0
            wrapMode: Text.Wrap
            font.pixelSize: platformStyle.fontSizeSmall
            color: app.subColor
            textFormat: Text.PlainText
            text: libraryPage.error + " This is the saved list."
        }
    }

    ListView {
        id: list
        anchors { top: top.bottom; left: parent.left; right: parent.right; bottom: hitsBox.top }
        model: books
        clip: true
        delegate: ListItem {
            id: row
            height: 76
            platformInverted: app.platformInverted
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
                anchors { left: parent.left; leftMargin: platformStyle.paddingLarge; verticalCenter: parent.verticalCenter }
                width: 40
                height: 56
                sourceSize.width: width   // decode at display size, never the raw cover's pixels
                sourceSize.height: height
                fillMode: Image.PreserveAspectCrop
                clip: true                // PreserveAspectCrop paints outside the item without it
                source: row.coverUri
                visible: row.coverUri !== "" && status === Image.Ready
                onStatusChanged: if (status === Image.Error) row.coverUri = ""  // data: URI unsupported -> no thumb
            }
            ListItemText {
                id: placeText
                anchors { right: parent.right; rightMargin: platformStyle.paddingLarge; verticalCenter: parent.verticalCenter }
                role: "SubTitle"
                color: app.subColor
                text: Api.rowPlaceShort(modelData)
            }
            Column {
                anchors {
                    left: thumb.visible ? thumb.right : parent.left
                    leftMargin: platformStyle.paddingLarge
                    right: placeText.left; rightMargin: platformStyle.paddingMedium
                    verticalCenter: parent.verticalCenter
                }
                ListItemText {
                    width: parent.width
                    role: "Title"
                    color: app.textColor
                    textFormat: Text.PlainText
                    text: modelData.title
                }
                ListItemText {
                    width: parent.width
                    role: "SubTitle"
                    color: app.subColor
                    textFormat: Text.PlainText
                    text: Api.rowSubtitle(modelData)
                }
            }
        }
    }

    BusyIndicator {
        anchors.centerIn: list
        platformInverted: app.platformInverted
        running: visible
        visible: libraryPage.loading && libraryPage.books.length === 0
    }

    Column {
        anchors {
            left: parent.left; right: parent.right; verticalCenter: list.verticalCenter
            leftMargin: 2 * platformStyle.paddingLarge; rightMargin: 2 * platformStyle.paddingLarge
        }
        spacing: platformStyle.paddingLarge
        visible: !libraryPage.loading && libraryPage.books.length === 0
        Label {
            width: parent.width
            wrapMode: Text.Wrap
            horizontalAlignment: Text.AlignHCenter
            color: app.subColor
            textFormat: Text.PlainText
            text: libraryPage.emptyText()
        }
        Button {
            anchors.horizontalCenter: parent.horizontalCenter
            platformInverted: app.platformInverted
            visible: !app.configured
            text: "Open settings"
            onClicked: app.pageStack.push(Qt.resolvedUrl("SettingsPage.qml"))
        }
    }

    // hits inside the books (relay /v1/search), under the filtered list
    Item {
        id: hitsBox
        anchors { left: parent.left; right: parent.right; bottom: parent.bottom }
        visible: globalResults.length > 0
        height: visible ? (books.length === 0 ? parent.height * 0.6 : parent.height * 0.4) : 0
        Rectangle { width: parent.width; height: 1; color: app.lineColor }
        Label {
            id: hitsTitle
            x: platformStyle.paddingLarge
            height: implicitHeight + 2 * platformStyle.paddingMedium
            verticalAlignment: Text.AlignVCenter
            text: "Found inside books"
            font.pixelSize: platformStyle.fontSizeSmall
            color: app.accentColor
        }
        ListView {
            anchors { top: hitsTitle.bottom; left: parent.left; right: parent.right; bottom: parent.bottom }
            clip: true
            model: globalResults
            delegate: ListItem {
                height: hitCol.height + 2 * platformStyle.paddingMedium
                platformInverted: app.platformInverted
                onClicked: app.pageStack.push(Qt.resolvedUrl("ReaderPage.qml"),
                                               { bookId: modelData.book, ch: modelData.ch, page: modelData.page })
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
                        textFormat: Text.PlainText
                        text: Api.hitPlaceLabel(modelData)
                    }
                    ListItemText {
                        width: parent.width
                        role: "SubTitle"
                        color: app.textColor
                        wrapMode: Text.Wrap
                        maximumLineCount: 3
                        textFormat: Text.PlainText
                        text: modelData.snippet
                    }
                }
            }
        }
    }

    QueryDialog {
        id: deleteDialog
        property string bookId: ""
        property string bookTitle: ""
        platformInverted: app.platformInverted
        titleText: "Remove book?"
        message: bookTitle + "\n\nThis deletes it from the relay, along with your place and bookmarks."
        acceptButtonText: "Remove"
        rejectButtonText: "Cancel"
        onAccepted: {
            app.deleteBook(bookId, function (ok, err) {
                app.toast(ok ? "Book removed" : "Couldn't remove the book. " + err);
                refresh();
            });
        }
    }

    Menu {
        id: menu
        platformInverted: app.platformInverted
        content: MenuLayout {
            MenuItem {
                text: app.sortMode === "recent" ? "Sort by title" : "Sort by last read"
                platformInverted: app.platformInverted
                onClicked: { app.cycleSort(); libraryPage.reSort(); }
            }
            MenuItem {
                text: "Settings"
                platformInverted: app.platformInverted
                onClicked: app.pageStack.push(Qt.resolvedUrl("SettingsPage.qml"))
            }
        }
    }

    tools: ToolBarLayout {
        ToolButton {
            iconSource: "toolbar-back"
            platformInverted: app.platformInverted
            onClicked: Qt.quit()
        }
        ToolButton {
            iconSource: "toolbar-refresh"
            platformInverted: app.platformInverted
            onClicked: libraryPage.refresh()
        }
        ToolButton {
            iconSource: "toolbar-menu"
            platformInverted: app.platformInverted
            onClicked: menu.open()
        }
    }

    Component.onCompleted: {
        loadCached();
        refresh();
    }
}
