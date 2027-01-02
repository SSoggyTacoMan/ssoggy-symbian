import QtQuick 1.1
import com.nokia.symbian 1.1
import "js/Api.js" as Api
import "js/Store.js" as Store

Page {
    id: bookPage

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
                error = err === "" ? "The relay sent something unexpected. Try again later." : err;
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
                app.toast("Couldn't start over. " + err);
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
                             app.toast("Page length changed. This book now has " + Api.plural(data.pages, "page") + ".");
                         } else {
                             app.toast("Couldn't change the page length. " + err);
                         }
                         load();
                     });
    }

    function delBookmark(i) {
        app.request("DELETE", Api.bookmarkUrl(app.baseUrl, bookId, i), null, function (status, text) {
            if (status === 200 || status === 204)
                load();
            else
                app.toast("Couldn't delete the bookmark. " + app.errText(status, text));
        });
    }

    Item {
        id: header
        anchors { top: parent.top; left: parent.left; right: parent.right }
        height: Math.max(cover.visible ? cover.height : 0, info.height) + 2 * platformStyle.paddingLarge

        Image {
            id: cover
            anchors { left: parent.left; top: parent.top; margins: platformStyle.paddingLarge }
            width: 110
            height: 156
            sourceSize.width: width   // decode at display size, never the raw cover's pixels
            sourceSize.height: height
            fillMode: Image.PreserveAspectFit
            source: bookPage.coverUri
            visible: bookPage.coverUri !== "" && status === Image.Ready
            onStatusChanged: if (status === Image.Error) bookPage.coverUri = ""  // data: URI unsupported -> no cover
        }

        Column {
            id: info
            anchors {
                left: cover.visible ? cover.right : parent.left; right: parent.right; top: parent.top
                margins: platformStyle.paddingLarge
            }
            spacing: platformStyle.paddingSmall
            Label {
                width: parent.width
                color: app.textColor
                font.pixelSize: platformStyle.fontSizeLarge
                wrapMode: Text.Wrap
                maximumLineCount: 4
                elide: Text.ElideRight
                textFormat: Text.PlainText
                text: book ? book.title : ""
            }
            Label {
                width: parent.width
                color: app.textColor
                font.pixelSize: platformStyle.fontSizeSmall
                elide: Text.ElideRight
                textFormat: Text.PlainText
                text: book ? book.author || "Anonymous" : ""
            }
            Label {
                width: parent.width
                color: app.subColor
                font.pixelSize: platformStyle.fontSizeSmall
                wrapMode: Text.Wrap
                text: Api.bookStatsLabel(book)
            }
        }
    }

    Column {
        id: readBox
        anchors {
            top: header.bottom; left: parent.left; right: parent.right
            leftMargin: platformStyle.paddingLarge; rightMargin: platformStyle.paddingLarge
        }
        spacing: platformStyle.paddingMedium
        visible: book !== null
        Button {
            width: parent.width
            platformInverted: app.platformInverted
            text: Api.bookProgressLabel(book) === "" ? "Start reading" : "Continue reading"
            onClicked: {
                var at = Api.continueAt(book);
                bookPage.openAt(at.ch, at.page);
            }
        }
        Label {
            width: parent.width
            horizontalAlignment: Text.AlignHCenter
            font.pixelSize: platformStyle.fontSizeSmall
            color: app.subColor
            visible: text !== ""
            text: Api.bookPlaceLabel(book)
        }
        Item { width: 1; height: platformStyle.paddingSmall }
    }

    Label {
        anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter; margins: 2 * platformStyle.paddingLarge }
        horizontalAlignment: Text.AlignHCenter
        wrapMode: Text.Wrap
        color: app.subColor
        textFormat: Text.PlainText
        text: bookPage.error
    }
    BusyIndicator {
        anchors.centerIn: parent
        platformInverted: app.platformInverted
        running: visible
        visible: book === null && bookPage.error === ""
    }

    ListView {
        id: toc
        anchors { top: readBox.bottom; left: parent.left; right: parent.right; bottom: marksBox.top }
        model: book ? book.chapters : []
        clip: true
        delegate: ListItem {
            height: 56
            platformInverted: app.platformInverted
            onClicked: bookPage.openAt(index, 0)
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
                color: app.textColor
                textFormat: Text.PlainText
                text: Api.tocLabel(modelData, index)
            }
        }
    }

    Column {
        id: marksBox
        anchors { left: parent.left; right: parent.right; bottom: parent.bottom }
        visible: book !== null && book.bookmarks && book.bookmarks.length > 0
        height: visible ? marksTitle.height + marksList.height + 1 : 0
        Rectangle { width: parent.width; height: 1; color: app.lineColor }
        Item {
            id: marksTitle
            width: parent.width
            height: marksName.height + 2 * platformStyle.paddingMedium
            Label {
                id: marksName
                anchors { left: parent.left; leftMargin: platformStyle.paddingLarge; verticalCenter: parent.verticalCenter }
                text: "Bookmarks"
                font.pixelSize: platformStyle.fontSizeSmall
                color: app.accentColor
            }
            Label {
                anchors { right: parent.right; rightMargin: platformStyle.paddingLarge; verticalCenter: parent.verticalCenter }
                text: "Hold to delete"
                font.pixelSize: platformStyle.fontSizeSmall
                color: app.subColor
            }
        }
        ListView {
            id: marksList
            width: parent.width
            height: Math.min(contentHeight, 144)
            clip: true
            model: book && book.bookmarks ? book.bookmarks : []
            delegate: ListItem {
                height: 48
                platformInverted: app.platformInverted
                onClicked: bookPage.openAt(modelData.ch, modelData.page)
                onPressAndHold: { markDialog.mark = index; markDialog.open(); }
                ListItemText {
                    anchors {
                        left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter
                        leftMargin: platformStyle.paddingLarge; rightMargin: platformStyle.paddingLarge
                    }
                    role: "SubTitle"
                    color: app.textColor
                    textFormat: Text.PlainText
                    text: Api.bookmarkLabel(modelData)
                }
            }
        }
    }

    QueryDialog {
        id: markDialog
        property int mark: -1
        platformInverted: app.platformInverted
        titleText: "Delete bookmark?"
        message: "You'll keep your place in the book."
        acceptButtonText: "Delete"
        rejectButtonText: "Cancel"
        onAccepted: bookPage.delBookmark(mark)
    }

    QueryDialog {
        id: repageDialog
        platformInverted: app.platformInverted
        titleText: "Change page length?"
        message: "This splits the book into pages of " + Api.fmtNum(app.rechunkChars)
                 + " characters, the length chosen in Settings. You'll lose your place and bookmarks in it."
        acceptButtonText: "Change"
        rejectButtonText: "Cancel"
        onAccepted: bookPage.repage()
    }

    Menu {
        id: menu
        platformInverted: app.platformInverted
        content: MenuLayout {
            MenuItem {
                text: "Start over"
                platformInverted: app.platformInverted
                visible: Api.bookProgressLabel(book) !== ""
                onClicked: bookPage.startOver()
            }
            MenuItem {
                text: "Change page length"
                platformInverted: app.platformInverted
                onClicked: repageDialog.open()
            }
        }
    }

    tools: ToolBarLayout {
        ToolButton {
            iconSource: "toolbar-back"
            platformInverted: app.platformInverted
            onClicked: app.pageStack.pop()
        }
        ToolButton {
            iconSource: "toolbar-refresh"
            platformInverted: app.platformInverted
            onClicked: bookPage.load()
        }
        ToolButton {
            iconSource: "toolbar-menu"
            platformInverted: app.platformInverted
            enabled: book !== null
            onClicked: menu.open()
        }
    }

    Component.onCompleted: load()
}
