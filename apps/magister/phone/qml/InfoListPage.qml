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
    property string at: app.now()        // the time that decides what is late; a clock that ran would reset the list
    property variant rows: Lists.rows(kind, doc, at)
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
                at = app.now();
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
            var text = a.description || "";
            if (a.feedback) text += "\n\n" + Strings.feedbackTitle + "\n" + a.feedback;
            if (a.status === "open" && a.can_submit) text += "\n\n" + Strings.handInElsewhere;
            app.openPage("DetailPage.qml", { heading: a.title, facts: Lists.assignmentFacts(a), plain: text });
        } else if (kind === "studies") {
            app.openPage("InfoListPage.qml", { kind: "guide", guideId: id, heading: Lists.find(doc.items, id).title });
        } else if (kind === "guide") {
            app.openPage("DetailPage.qml", { heading: Lists.find(doc.sections, id).title, guideId: guideId, sectionId: id });
        } else if (kind === "activities") {
            app.openPage("ActivityPage.qml", { activityId: id, heading: Lists.find(doc.items, id).title });
        }
    }

    function emptyIcon() {
        if (kind === "assignments") return "task";
        if (kind === "activities") return "flag";
        return kind === "absences" ? "check" : "book";
    }

    Connections {       // another day: what was open may be late now
        target: app
        onNowIsoChanged: app.keepPlace(list, function () { page.at = app.now(); })
    }
    Component.onCompleted: load()
    tools: BackTools {}

    Rectangle { anchors.fill: parent; color: ui.page; z: -1 }

    PageHeader {
        id: header
        title: page.title()
        titleSize: page.kind === "guide" ? ui.title : ui.large
        stale: page.stale
        updatedAt: page.doc ? page.doc.updated_at : ""
    }

    ListView {
        id: list
        anchors { top: header.bottom; topMargin: 4; left: parent.left; right: parent.right; bottom: parent.bottom }
        clip: true
        model: page.rows
        footer: Item { width: 1; height: 16 }
        delegate: ListRow {
            width: list.width
            title: modelData.title
            sub: modelData.sub
            extra: modelData.extra
            tag: modelData.badge
            tagTone: modelData.tone
            titleLines: 2
            chevron: page.kind !== "absences"
            tappable: page.kind !== "absences"
            first: index === 0
            last: index === page.rows.length - 1
            onClicked: page.open(modelData.id)
        }
    }

    EmptyState {
        y: 130
        visible: page.rows.length === 0 && !page.loading
        icon: page.error !== "" ? "warn" : page.emptyIcon()
        title: page.error !== "" ? Strings.notLoaded : page.emptyText()
        text: page.error
        action: page.error !== "" ? Strings.retry : ""
        onClicked: page.load()
    }
    BusyIndicator {
        anchors.centerIn: parent
        platformInverted: ui.light
        visible: page.loading && !page.doc
        running: visible
    }
}
