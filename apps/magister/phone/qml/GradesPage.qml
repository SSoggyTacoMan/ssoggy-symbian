import QtQuick 1.1
import com.nokia.symbian 1.1
import "js/api.js" as Api
import "js/cache.js" as Store
import "js/format.js" as Format
import "js/strings.js" as Strings

// Cijfers: year picker, subject list with average chips; tapping opens SubjectPage.
Item {
    id: page
    property bool active: false
    property bool loaded: false
    property bool refreshed: false
    property bool loading: false
    property int asked: 0
    property variant shown: Api.subjectRows(doc)
    property variant summary: Api.overall(shown)

    function yearLabel() {
        for (var i = 0; i < years.length; i++) {
            if (years[i].id === selectedYear) return years[i].label || "";
        }
        return "";
    }
    property variant doc: null
    property variant years: []
    property variant subjects: []
    property string selectedYear: ""
    property string requestedYear: ""
    property bool weightsPending: false
    property bool stale: false
    property string updatedAt: ""
    property string error: ""
    property string lastChild: ""

    function cacheKey(year) {
        return "cache:grades:" + app.childKey() + ":" + (year ? year : "current");
    }

    function applyData(d, fromCache) {
        doc = d;
        years = d.years || [];
        subjects = d.subjects || [];
        selectedYear = d.selected_year ? d.selected_year : "";
        weightsPending = !!d.weights_pending;
        updatedAt = d.updated_at || "";
        stale = !!fromCache || !!d.stale;
    }

    function loadCache(yearOverride) {
        var y = yearOverride === undefined ? requestedYear : yearOverride;
        var cached = Store.getJson(cacheKey(y), null);
        if (cached) {
            applyData(cached, false);
            stale = !!(cached && cached.stale);
            return true;
        }
        doc = null;
        subjects = [];
        selectedYear = y ? y : "";
        weightsPending = false;
        updatedAt = "";
        stale = false;
        return false;
    }

    function followChild() {
        if (page.lastChild === app.childId) return;
        page.lastChild = app.childId;
        page.requestedYear = "";
        page.years = [];
        page.loadCache("");
    }

    function refresh() {
        if (!app.configured) return;
        followChild();
        refreshed = true;
        loading = true;
        error = "";
        var reqYear = requestedYear, key = cacheKey(reqYear), child = app.childKey();
        var mine = asked + 1;
        asked = mine;
        app.getJson(Api.gradesUrl(app.baseUrl, reqYear, app.childId), function (status, data, err) {
            if (mine !== asked) return;
            loading = false;
            loaded = true;
            if (status === 200 && data) {
                app.keepPlace(subjectList, function () { applyData(data, false); });
                Store.setJsonBounded(key, data, Store.CACHE_LIMIT_GRADES);
                if (reqYear === "" && data.selected_year)
                    Store.setJsonBounded("cache:grades:" + child + ":" + data.selected_year, data, Store.CACHE_LIMIT_GRADES);
                stale = !!data.stale;
                error = "";
            } else {
                error = Strings.error(err);
                stale = !!doc;
            }
        });
    }

    function selectYear(id) {
        if (requestedYear === id) return;
        requestedYear = id;
        loadCache(id);
        subjectList.contentY = 0;
        refresh();
    }

    function averageText(r) {
        if (!isNaN(r.average)) return Format.formatAverage(r.average);
        return r.magister ? Format.gradeValue(r.magister) : "\u2013";
    }

    function lastText(r) {
        if (!r.last) return Strings.noGrades;
        return Strings.lastGrade + Format.gradeValue(r.last.value) + (r.last.description ? "  \u00b7  " + r.last.description : "");
    }

    Connections {
        target: app
        onDataRevChanged: {
            page.followChild();
            page.refreshed = false;
            if (page.active) page.refresh();
        }
    }
    onActiveChanged: {
        if (active) {
            if (!loaded) loadCache(requestedYear);
            if (!refreshed) refresh();
        }
    }
    Component.onCompleted: {
        lastChild = app.childId;
        loadCache("");
        if (active) refresh();
    }

    PageHeader {
        id: header
        title: Strings.tabGrades
        sub: page.weightsPending ? Strings.weightsPending
             : (page.years.length > 1 ? Format.updatedLabel(page.updatedAt, app.nowIso) : page.yearLabel())
        stale: page.stale || app.relayOffline
        updatedAt: page.updatedAt
        IconButton { icon: "refresh"; onClicked: app.manualRefresh() }
    }

    Flickable {
        id: subjectList
        anchors { top: header.bottom; left: parent.left; right: parent.right; bottom: parent.bottom }
        contentWidth: width
        contentHeight: col.height + 16
        clip: true

        Column {
            id: col
            width: parent.width
            Flickable {
                visible: page.years.length > 1
                width: parent.width
                height: 54
                contentWidth: yearRow.width + 2 * ui.margin
                contentHeight: 50
                Row {
                    id: yearRow
                    x: ui.margin
                    spacing: ui.gap
                    Repeater {
                        model: page.years
                        delegate: Chip {
                            text: modelData.label || modelData.id
                            selected: modelData.id === page.selectedYear
                            onClicked: page.selectYear(modelData.id)
                        }
                    }
                }
            }
            Item {
                width: parent.width
                height: 100
                visible: page.summary.subjects > 0
                Box {
                    x: ui.margin
                    width: parent.width - 2 * ui.margin
                    height: 90
                    radius: ui.radius
                    color: ui.card
                    Txt {
                        id: mean
                        x: ui.pad
                        anchors.verticalCenter: parent.verticalCenter
                        text: Format.formatAverage(page.summary.average)
                        elide: Text.ElideNone
                        font.pixelSize: ui.huge
                        font.bold: true
                    }
                    Column {
                        x: mean.x + mean.width + 16
                        width: parent.width - x - ui.pad
                        anchors.verticalCenter: parent.verticalCenter
                        spacing: 6
                        Txt { width: parent.width; text: Strings.overallOf(page.summary.subjects); color: ui.sub; font.pixelSize: ui.small }
                        Tag { text: Strings.overallLow(page.summary.low); tone: page.summary.low > 0 ? "bad" : "good" }
                    }
                }
            }
            Repeater {
                model: page.shown
                delegate: ListRow {
                    width: col.width
                    title: modelData.name
                    sub: page.lastText(modelData)
                    value: page.averageText(modelData)
                    valueTone: Api.fails(modelData.average) ? "bad" : ""
                    chevron: true
                    first: index === 0
                    last: index === page.shown.length - 1
                    onClicked: app.openPage("SubjectPage.qml", { subjectId: modelData.id, year: page.selectedYear })
                }
            }
        }
    }

    EmptyState {
        y: 150
        visible: page.subjects.length === 0 && !page.loading
        icon: page.error !== "" ? "warn" : "grades"
        title: page.error !== "" ? Strings.notLoaded : Strings.noSubjects
        text: page.error
        action: page.error !== "" ? Strings.retry : ""
        onClicked: page.refresh()
    }
    BusyIndicator {
        anchors.centerIn: parent
        platformInverted: ui.light
        visible: page.loading && page.subjects.length === 0
        running: visible
    }
}
