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
    property variant books: []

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
                books = Api.sortBooks(data.books, app.sortMode);
                Store.cacheLibrary(JSON.stringify(data));
                error = "";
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
        if (p.ok && p.data.books)
            books = Api.sortBooks(p.data.books, app.sortMode);
    }

    function reSort() {
        books = Api.sortBooks(books, app.sortMode);
    }

    function removeBook(id) {
        deleteDialog.bookId = id;
        deleteDialog.open();
    }

    title: "Symao3"

    ListView {
        id: list
        anchors.fill: parent
        model: books
        clip: true
        delegate: ListItem {
            id: row
            height: titleText.height + subText.height + 2 * platformStyle.paddingMedium
            onClicked: app.pageStack.push(Qt.resolvedUrl("BookPage.qml"), { bookId: modelData.id })
            onPressAndHold: libraryPage.removeBook(modelData.id)

            ListItemText {
                id: titleText
                anchors { left: parent.left; right: parent.right; top: parent.top; margins: platformStyle.paddingMedium }
                role: "Title"
                color: app.textColor
                text: modelData.title + (modelData.author ? " — " + modelData.author : "")
            }
            ListItemText {
                id: subText
                anchors { left: parent.left; right: parent.right; bottom: parent.bottom; margins: platformStyle.paddingMedium }
                role: "SubTitle"
                color: app.subColor
                text: modelData.chapters + " chapter" + (modelData.chapters === 1 ? "" : "s")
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
            text: libraryPage.error !== "" ? libraryPage.error
                 : "No books yet.\nUpload an EPUB from the relay's /upload page."
            horizontalAlignment: Text.AlignHCenter
        }
        Label {
            anchors { horizontalCenter: parent.horizontalCenter; bottom: parent.bottom; margins: platformStyle.paddingSmall }
            visible: libraryPage.error !== "" && books.length > 0
            color: app.subColor
            text: libraryPage.error + " (showing the last good list)"
            font.italic: true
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
