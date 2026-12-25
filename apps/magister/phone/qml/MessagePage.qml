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
                stale = true;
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
                readError = Strings.error(err);
            }
        });
    }

    function save(att) {
        app.saveAttachment(Api.attachmentUrl(app.baseUrl, messageId, att.id), att.name);
    }

    function dateLine() {
        if (!doc) return "";
        var when = app.nowIso ? Format.formatMessageDate(doc.date, app.nowIso) : Format.formatDateShort(Format.isoDate(doc.date));
        return Strings.fromLabel + ": " + (doc.from || "") + " · " + when;
    }

    function recipientsLine() {
        if (!doc) return "";
        var parts = [];
        if (doc.to && doc.to.length > 0) parts.push(Strings.toLabel + ": " + doc.to.join(", "));
        if (doc.cc && doc.cc.length > 0) parts.push("CC: " + doc.cc.join(", "));
        return parts.join("\n");
    }

    Component.onCompleted: load()

    property string title: doc ? doc.subject : Strings.messagesTitle
    Rectangle { anchors.fill: parent; color: app.pageColor; z: -1 }

    tools: ToolBarLayout {
        ToolButton {
            iconSource: "toolbar-back"
            onClicked: app.goBack()
        }
    }

    Flickable {
        anchors.fill: parent
        contentWidth: width
        contentHeight: col.height + 28
        clip: true

        Column {
            id: col
            width: parent.width
            spacing: 8

            StaleBar {
                show: page.stale
                text: Format.staleLabel(page.updatedAt)
            }

            Text {
                x: 12
                width: parent.width - 24
                textFormat: Text.PlainText
                wrapMode: Text.Wrap
                text: page.doc ? (page.doc.subject || "") : (page.loading ? Strings.loading : Strings.messagesTitle)
                color: app.textColor
                font.pixelSize: 20
                font.bold: true
            }
            Text {
                x: 12
                width: parent.width - 24
                visible: !!page.doc
                textFormat: Text.PlainText
                wrapMode: Text.Wrap
                text: page.dateLine()
                color: app.subColor
                font.pixelSize: 12
            }
            Text {
                x: 12
                width: parent.width - 24
                visible: text !== ""
                textFormat: Text.PlainText
                wrapMode: Text.Wrap
                text: page.recipientsLine()
                color: app.subColor
                font.pixelSize: 11
            }
            Text {
                x: 12
                width: parent.width - 24
                visible: page.readError !== ""
                textFormat: Text.PlainText
                wrapMode: Text.Wrap
                text: page.readError
                color: app.testColor
                font.pixelSize: 12
            }
            Chip {
                x: 12
                visible: !!page.doc && page.unread
                preferredWidth: 190
                text: page.readBusy ? Strings.loading : Strings.markRead
                onClicked: page.markRead()
            }
            Text {
                x: 12
                width: parent.width - 24
                visible: page.error !== "" && !page.doc
                textFormat: Text.PlainText
                wrapMode: Text.Wrap
                text: page.error
                color: app.testColor
                font.pixelSize: 13
            }

            Rectangle {
                x: 8
                width: parent.width - 16
                height: bodyText.height + 24
                visible: !!page.doc
                radius: 6
                color: app.cardColor
                border.color: app.borderColor
                border.width: 1

                Text {
                    id: bodyText
                    x: 12
                    y: 12
                    width: parent.width - 24
                    textFormat: Text.StyledText
                    wrapMode: Text.Wrap
                    text: page.doc ? Format.styled(page.doc.body_markup, "#7CB6F0") : ""
                    color: app.textColor
                    font.pixelSize: 14
                }
            }
            Text {
                x: 12
                width: parent.width - 24
                visible: !!page.doc && !!page.doc.truncated
                textFormat: Text.PlainText
                wrapMode: Text.Wrap
                text: Strings.truncatedBody
                color: app.subColor
                font.pixelSize: 11
                font.italic: true
            }

            Text {
                x: 12
                visible: !!page.doc && page.doc.links && page.doc.links.length > 0
                textFormat: Text.PlainText
                text: Strings.links
                color: app.textColor
                font.pixelSize: 14
                font.bold: true
            }
            Repeater {
                model: page.doc && page.doc.links ? page.doc.links : []
                delegate: Rectangle {
                    x: 8
                    width: col.width - 16
                    height: 44
                    radius: 6
                    color: linkMouse.pressed ? "#1E3A54" : app.cardColor
                    border.color: app.borderColor
                    border.width: 1
                    Text {
                        x: 10
                        width: parent.width - 20
                        anchors.verticalCenter: parent.verticalCenter
                        textFormat: Text.PlainText
                        elide: Text.ElideRight
                        text: modelData.text ? modelData.text : modelData.url
                        color: app.accentLight
                        font.pixelSize: 13
                    }
                    MouseArea {
                        id: linkMouse
                        anchors.fill: parent
                        onClicked: app.openLink(modelData.url)
                    }
                }
            }

            Text {
                x: 12
                visible: !!page.doc && page.doc.attachments && page.doc.attachments.length > 0
                textFormat: Text.PlainText
                text: Strings.attachments
                color: app.textColor
                font.pixelSize: 14
                font.bold: true
            }
            Repeater {
                model: page.doc && page.doc.attachments ? page.doc.attachments : []
                delegate: Rectangle {
                    x: 8
                    width: col.width - 16
                    height: 58
                    radius: 6
                    color: app.cardColor
                    border.color: app.borderColor
                    border.width: 1
                    Text {
                        x: 10
                        y: 8
                        width: parent.width - 128
                        textFormat: Text.PlainText
                        elide: Text.ElideRight
                        text: modelData.name || ""
                        color: app.textColor
                        font.pixelSize: 13
                        font.bold: true
                    }
                    Text {
                        x: 10
                        y: 29
                        width: parent.width - 128
                        textFormat: Text.PlainText
                        elide: Text.ElideRight
                        text: Format.formatSize(modelData.size) + (modelData.mime ? " · " + modelData.mime : "")
                        color: app.subColor
                        font.pixelSize: 10
                    }
                    Chip {
                        x: parent.width - 116
                        y: 7
                        preferredWidth: 108
                        text: Strings.download
                        onClicked: page.save(modelData)
                    }
                }
            }
        }
    }

    BusyIndicator {
        anchors.centerIn: parent
        visible: page.loading && !page.doc
        running: visible
        z: 5
    }
}
