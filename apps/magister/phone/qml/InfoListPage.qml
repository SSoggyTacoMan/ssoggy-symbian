import QtQuick 1.1
import com.nokia.symbian 1.1
import "js/api.js" as Api
import "js/cache.js" as Store
import "js/format.js" as Format
import "js/lists.js" as Lists
import "js/strings.js" as Strings

// One school list: opdrachten, studiewijzers, the parts of one studiewijzer ("guide"),
// activiteiten or verzuim. The kind decides the address, the rows and what a tap opens.
Page {
    id: page
    objectName: "list"
    property string kind: ""
    property string guideId: ""
    property string heading: ""
    property variant doc: null
    property variant rows: Lists.rows(kind, doc, app.nowIso)
    property bool loading: false
    property bool stale: false
    property string error: ""

    function address() {
        var base = app.baseUrl, child = app.childId;
        if (kind === "assignments") return Api.assignmentsUrl(base, child);
        if (kind === "studies") return Api.studiesUrl(base, child);
        if (kind === "guide") return Api.studyUrl(base, guideId, child);
        if (kind === "activities") return Api.activitiesUrl(base, child);
        return Api.absencesUrl(base, "", "", child);
    }

    function cacheKey() { return "cache:list:" + app.childKey() + ":" + kind + ":" + guideId; }

    function title() {
        if (heading !== "") return heading;
        if (kind === "assignments") return Strings.assignmentsTitle;
        if (kind === "studies") return Strings.studiesTitle;
        if (kind === "activities") return Strings.activitiesTitle;
        return Strings.absencesTitle;
    }

    function emptyText() {
        if (kind === "assignments") return Strings.noAssignments;
        if (kind === "studies") return Strings.noStudies;
        if (kind === "guide") return Strings.noSections;
        if (kind === "activities") return Strings.noActivities;
        return Strings.noAbsences;
    }

    function load() {
        var key = cacheKey();
        if (!doc) doc = Store.getJson(key, null);
        loading = true;
        error = "";
        app.getJson(address(), function (status, data, err) {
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

    function open(id) {
        if (kind === "assignments") {
            var a = Lists.find(doc.items, id);
            var meta = [a.subject, a.due ? Strings.dueLabel + Lists.moment(a.due) : "",
                        a.submitted_at ? Strings.submittedLabel + Lists.moment(a.submitted_at) : "",
                        a.graded_at ? Strings.gradedLabel + Lists.moment(a.graded_at) : "",
                        a.teachers && a.teachers.length ? Strings.teacherLabel + a.teachers.join(", ") : ""];
            var text = a.description || "";
            if (a.feedback) text += "\n\n" + Strings.feedbackTitle + "\n" + a.feedback;
            if (a.status === "open" && a.can_submit) text += "\n\n" + Strings.handInElsewhere;
            app.openPage("DetailPage.qml", { heading: a.title, meta: Lists.join(meta), plain: text });
        } else if (kind === "studies") {
            app.openPage("InfoListPage.qml", { kind: "guide", guideId: id, heading: Lists.find(doc.items, id).title });
        } else if (kind === "guide") {
            app.openPage("DetailPage.qml", { heading: Lists.find(doc.sections, id).title, guideId: guideId, sectionId: id });
        } else if (kind === "activities") {
            app.openPage("ActivityPage.qml", { activityId: id, heading: Lists.find(doc.items, id).title });
        }
    }

    Component.onCompleted: load()
    tools: BackTools {}

    Rectangle { anchors.fill: parent; color: app.pageColor; z: -1 }

    Column {
        id: top
        width: parent.width
        BackHeader { text: page.title() }
        StaleBar {
            show: page.stale
            text: Format.staleLabel(page.doc ? page.doc.updated_at : "")
        }
        Text {
            x: 10
            width: parent.width - 20
            visible: page.error !== "" && !page.doc
            textFormat: Text.PlainText
            wrapMode: Text.Wrap
            text: page.error
            color: app.testColor
            font.pixelSize: 13
        }
    }

    ListView {
        id: list
        anchors { top: top.bottom; topMargin: 4; left: parent.left; right: parent.right; bottom: parent.bottom }
        clip: true
        model: page.rows
        delegate: Item {
            width: list.width
            height: 74

            Rectangle {
                x: 8
                y: 3
                width: parent.width - 16
                height: 68
                radius: 6
                color: area.pressed ? "#1E3A54" : app.cardColor
                border.color: app.borderColor
                border.width: 1
            }
            Text {
                x: 18
                y: 10
                width: parent.width - (modelData.badge ? 136 : 36)
                textFormat: Text.PlainText
                elide: Text.ElideRight
                text: modelData.title
                color: app.textColor
                font.pixelSize: 14
                font.bold: true
            }
            Text {
                x: parent.width - 112
                y: 12
                width: 94
                horizontalAlignment: Text.AlignRight
                textFormat: Text.PlainText
                elide: Text.ElideRight
                text: modelData.badge
                color: modelData.tone === "good" ? app.successColor
                       : (modelData.tone === "bad" ? app.testColor : (modelData.tone === "warn" ? app.warnColor : app.subColor))
                font.pixelSize: 11
                font.bold: true
            }
            Text {
                x: 18
                y: 32
                width: parent.width - 36
                textFormat: Text.PlainText
                elide: Text.ElideRight
                text: modelData.sub
                color: app.subColor
                font.pixelSize: 12
            }
            Text {
                x: 18
                y: 50
                width: parent.width - 36
                textFormat: Text.PlainText
                elide: Text.ElideRight
                text: modelData.extra
                color: app.subColor
                font.pixelSize: 11
                font.italic: true
            }
            MouseArea {
                id: area
                anchors.fill: parent
                onClicked: page.open(modelData.id)
            }
        }
    }

    Text {
        anchors.centerIn: parent
        width: parent.width - 40
        horizontalAlignment: Text.AlignHCenter
        visible: !page.loading && !!page.doc && page.rows.length === 0
        textFormat: Text.PlainText
        wrapMode: Text.Wrap
        text: page.emptyText()
        color: app.subColor
        font.pixelSize: 14
    }
    BusyIndicator {
        anchors.centerIn: parent
        visible: page.loading && !page.doc
        running: visible
    }
}
