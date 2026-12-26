import QtQuick 1.1
import com.nokia.symbian 1.1
import "js/api.js" as Api
import "js/cache.js" as Store
import "js/format.js" as Format
import "js/strings.js" as Strings

// A lesson or an opdracht (all of it came with the list) or one part of a studiewijzer (fetched here).
Page {
    id: page
    objectName: "detail"
    property string heading: ""
    property variant facts: []           // [{icon, text}]
    property variant tags: []            // [{text, tone}]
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
        error = "";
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

    Rectangle { anchors.fill: parent; color: ui.page; z: -1 }

    Flickable {
        anchors.fill: parent
        contentWidth: width
        contentHeight: col.height + 24
        clip: true

        Column {
            id: col
            y: 12
            width: parent.width
            spacing: 14

            Par {
                x: ui.margin
                width: parent.width - 2 * ui.margin
                text: page.heading
                font.pixelSize: ui.title
                font.bold: true
            }
            Row {
                x: ui.margin
                visible: page.tags.length > 0
                spacing: 6
                Repeater { model: page.tags; delegate: Tag { text: modelData.text; tone: modelData.tone } }
            }
            Notice { text: page.stale ? Format.staleLabel(page.doc ? page.doc.updated_at : "", app.nowIso) : "" }
            Box {
                x: ui.margin
                visible: page.facts.length > 0
                width: parent.width - 2 * ui.margin
                height: factCol.height + 26
                radius: ui.radius
                color: ui.card
                Column {
                    id: factCol
                    x: ui.pad
                    y: 13
                    width: parent.width - 2 * ui.pad
                    spacing: 8
                    Repeater { model: page.facts; delegate: Fact { width: factCol.width; wrap: true; icon: modelData.icon; text: modelData.text } }
                }
            }
            Par {
                x: ui.margin
                width: parent.width - 2 * ui.margin
                visible: page.plain !== ""
                text: page.plain
                lineHeight: 1.12
            }
            MarkupBlock {
                doc: page.doc
                onSave: app.saveAttachment(Api.sectionFileUrl(app.baseUrl, page.guideId, page.sectionId, attachment.id, app.childId),
                                           attachment.name)
            }
        }
    }

    EmptyState {
        y: 130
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
