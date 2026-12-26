import QtQuick 1.1
import com.nokia.symbian 1.1
import "js/api.js" as Api
import "js/cache.js" as Store
import "js/format.js" as Format
import "js/strings.js" as Strings

// An opdracht (plain text that came with the list) or one part of a studiewijzer (fetched here).
Page {
    id: page
    objectName: "detail"
    property string heading: ""
    property string meta: ""
    property string plain: ""
    property string guideId: ""
    property string sectionId: ""
    property variant doc: null
    property bool loading: false
    property bool stale: false
    property string error: ""

    function load() {
        if (sectionId === "") return;
        var key = "cache:section:" + app.childKey() + ":" + guideId + ":" + sectionId;
        doc = Store.getJson(key, null);
        loading = true;
        app.getJson(Api.sectionUrl(app.baseUrl, guideId, sectionId, app.childId), function (status, data, err) {
            loading = false;
            if (status === 200 && data) {
                doc = data;
                stale = !!data.stale;
                Store.setJsonBounded(key, data, Store.CACHE_LIMIT_MESSAGE);
            } else {
                stale = !!doc;
                error = Strings.error(err);
            }
        });
    }

    Component.onCompleted: load()
    tools: BackTools {}

    Rectangle { anchors.fill: parent; color: app.pageColor; z: -1 }

    BackHeader { id: header; text: page.heading }

    Flickable {
        anchors { top: header.bottom; left: parent.left; right: parent.right; bottom: parent.bottom }
        contentWidth: width
        contentHeight: col.height + 28
        clip: true

        Column {
            id: col
            width: parent.width
            spacing: 8

            StaleBar {
                show: page.stale
                text: Format.staleLabel(page.doc ? page.doc.updated_at : "")
            }
            Text {
                x: 12
                width: parent.width - 24
                visible: page.meta !== ""
                textFormat: Text.PlainText
                wrapMode: Text.Wrap
                text: page.meta
                color: app.subColor
                font.pixelSize: 12
            }
            Text {
                x: 12
                width: parent.width - 24
                visible: page.plain !== ""
                textFormat: Text.PlainText
                wrapMode: Text.Wrap
                text: page.plain
                color: app.textColor
                font.pixelSize: 14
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
            MarkupBlock {
                doc: page.doc
                onSave: app.saveAttachment(Api.sectionFileUrl(app.baseUrl, page.guideId, page.sectionId, attachment.id, app.childId),
                                           attachment.name)
            }
        }
    }

    BusyIndicator {
        anchors.centerIn: parent
        visible: page.loading && !page.doc
        running: visible
    }
}
