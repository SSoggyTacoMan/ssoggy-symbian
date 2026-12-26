import QtQuick 1.1
import com.nokia.symbian 1.1
import "js/api.js" as Api
import "js/cache.js" as Store
import "js/format.js" as Format
import "js/strings.js" as Strings

// One message: sanitised rich-text body, links and attachments. Opening an unread
// message posts /read once; attachment saves go through the C++ downloader.
Page {
    id: page
    objectName: "message"
    property string messageId: ""
    property variant doc: null
    property bool loading: false
    property bool stale: false
    property string updatedAt: ""
    property string error: ""
    property bool unread: false
    property bool readBusy: false
    property bool readAttempted: false
    property bool readDone: false
    property string readError: ""

    function cacheKey() { return "cache:message:" + messageId; }

    function applyData(d) {
        doc = d;
        unread = page.readDone ? false : !!d.unread;
        updatedAt = d.updated_at || "";
        stale = !!d.stale;
        if (unread) markRead();
    }

    function load() {
        if (!app.configured) return;
        error = "";
        var cached = Store.getJson(cacheKey(), null);
        if (cached) applyData(cached);
        loading = true;
        app.getJson(Api.messageUrl(app.baseUrl, messageId), function (status, d, err) {
            loading = false;
            if (status === 200 && d) {
                applyData(d);
                Store.cacheMessage(messageId, d);
                error = "";
            } else {
                error = Strings.error(err);
                stale = !!doc;
            }
        });
    }

    function markRead() {
        if (!doc || !unread || readBusy || readAttempted) return;
        readAttempted = true;
        readBusy = true;
        readError = "";
        app.postJson(Api.readUrl(app.baseUrl, messageId), {}, function (status, res, err) {
            readBusy = false;
            if (status === 200) {
                readDone = true;
                unread = false;
                var copy = {};
                for (var k in doc) copy[k] = doc[k];
                copy.unread = false;
                doc = copy;
                Store.cacheMessage(messageId, copy);
                app.messageMarkedRead(messageId);
            } else {
                readAttempted = false;
                // a school that doesn't let an app mark messages: nothing to do about it, so nothing to say
                readError = err && err.code === "not_allowed" ? "" : Strings.error(err);
            }
        });
    }

    function save(att) {
        app.saveAttachment(Api.attachmentUrl(app.baseUrl, messageId, att.id), att.name);
    }

    function dateLine() {
        if (!doc) return "";
        var parts = [app.nowIso ? Format.formatMessageDate(doc.date, app.nowIso) : Format.formatDateShort(Format.isoDate(doc.date))];
        if (doc.to && doc.to.length > 0) parts.push(Strings.toWord + doc.to.join(", "));
        if (doc.cc && doc.cc.length > 0) parts.push("cc " + doc.cc.join(", "));
        return parts.join("  \u00b7  ");
    }

    Component.onCompleted: load()

    property string title: doc ? doc.subject : Strings.messagesTitle
    Rectangle { anchors.fill: parent; color: ui.page; z: -1 }

    tools: ToolBarLayout {
        ToolButton { platformInverted: ui.light; iconSource: "toolbar-back"; onClicked: app.goBack() }
        ToolButton {
            visible: !!page.doc && app.hasCapability("compose")
            platformInverted: ui.light
            iconSource: Qt.resolvedUrl("icons/bar-reply-" + (ui.light ? "k" : "w") + ".png")
            onClicked: page.reply()
        }
    }

    function reply() { app.openPage("ComposePage.qml", { replyTo: messageId, replyName: doc.from }); }

    Flickable {
        anchors.fill: parent
        contentWidth: width
        contentHeight: col.height + 24
        clip: true

        Column {
            id: col
            width: parent.width
            y: 12
            spacing: 14

            Par {
                x: ui.margin
                width: parent.width - 2 * ui.margin
                visible: !!page.doc
                text: page.doc ? page.doc.subject || "" : ""
                font.pixelSize: ui.title
                font.bold: true
            }
            Item {
                width: parent.width
                height: Math.max(44, who.height)
                visible: !!page.doc
                Avatar { x: ui.margin; width: 44; name: page.doc ? page.doc.from || "" : ""; strong: true }
                Column {
                    id: who
                    x: 68
                    width: parent.width - x - ui.margin
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: 2
                    Txt { width: parent.width; text: page.doc ? page.doc.from || "" : ""; font.bold: true }
                    Par { width: parent.width; lines: 3; text: page.dateLine(); color: ui.sub; font.pixelSize: ui.small }
                }
            }
            Notice {
                tone: page.readError !== "" ? "bad" : "warn"
                text: page.readError !== "" ? page.readError : (page.stale ? Format.staleLabel(page.updatedAt, app.nowIso) : "")
                tappable: page.readError !== ""
                onClicked: page.markRead()
            }
            Rectangle { x: ui.margin; width: parent.width - 2 * ui.margin; height: 1; visible: !!page.doc; color: ui.line }

            MarkupBlock { doc: page.doc; onSave: page.save(attachment) }
        }
    }

    EmptyState {
        y: 120
        visible: page.error !== "" && !page.doc
        icon: "warn"
        title: Strings.notLoaded
        text: page.error
        action: Strings.retry
        onClicked: page.load()
    }
    BusyIndicator {
        anchors.centerIn: parent
        platformInverted: ui.light
        visible: page.loading && !page.doc
        running: visible
    }
}
