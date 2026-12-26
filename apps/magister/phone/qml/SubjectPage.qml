import QtQuick 1.1
import com.nokia.symbian 1.1
import "js/api.js" as Api
import "js/cache.js" as Store
import "js/format.js" as Format
import "js/strings.js" as Strings

// One subject: average header, the "what do I need / what if I get" calculator and all
// grades. Weights come from the relay in the background; the calculator waits for them.
Page {
    id: page
    objectName: "subject"
    property string subjectId: ""
    property string year: ""
    property variant doc: null
    property variant subjectObj: null
    property variant gradeRows: []
    property bool loading: false
    property bool stale: false
    property string updatedAt: ""
    property string error: ""
    property string neededText: ""
    property string neededState: ""
    property string projectedText: ""
    property string projectedState: ""
    property bool ready: false

    function cacheKey() {
        return "cache:grades:" + app.childKey() + ":" + (year ? year : "current");
    }

    function applyData(d) {
        doc = d;
        subjectObj = Api.findSubject(d, subjectId);
        gradeRows = Api.subjectGrades(d, subjectId);
        updatedAt = d && d.updated_at ? d.updated_at : "";
        stale = !!(d && d.stale);
        recalc();
    }

    function load() {
        if (!app.configured) return;
        error = "";
        var key = cacheKey(), child = app.childKey();
        var cached = Store.getJson(key, null);
        if (cached) applyData(cached);
        loading = true;
        app.getJson(Api.gradesUrl(app.baseUrl, year, app.childId), function (status, d, err) {
            loading = false;
            if (status === 200 && d) {
                applyData(d);
                Store.setJsonBounded(key, d, Store.CACHE_LIMIT_GRADES);
                if (year === "" && d.selected_year)
                    Store.setJsonBounded("cache:grades:" + child + ":" + d.selected_year, d, Store.CACHE_LIMIT_GRADES);
                error = "";
            } else {
                error = Strings.error(err);
                stale = !!subjectObj;
            }
        });
    }

    function recalc() {
        if (!ready) return;
        var s = subjectObj;
        if (!s) {
            neededText = "";
            projectedText = "";
            neededState = "";
            projectedState = "";
            return;
        }
        if (!Api.hasWeights(s)) {
            neededText = Strings.weightsNeeded;
            projectedText = Strings.weightsNeeded;
            neededState = "pending";
            projectedState = "pending";
            return;
        }
        var target = Format.parseNumber(targetField.text);
        var weight = Format.parseNumber(weightField.text);
        var whatIf = Format.parseNumber(whatIfField.text);
        var r = Api.neededGrade(s, target, weight);
        if (!r.ok) {
            neededText = r.reason === "no_weights" ? Strings.weightsNeeded : Strings.badInput;
            neededState = r.reason === "no_weights" ? "pending" : "bad";
        } else if (r.value > 10) {
            neededText = Strings.calcImpossibleHigh;
            neededState = "bad";
        } else if (r.value < 1) {
            neededText = Strings.calcImpossibleLow;
            neededState = "good";
        } else {
            neededText = Format.formatNeeded(r.value);
            neededState = "ok";
        }
        var p = Api.projectedAverage(s, whatIf, weight);
        if (!p.ok) {
            projectedText = p.reason === "no_weights" ? Strings.weightsNeeded : Strings.badInput;
            projectedState = p.reason === "no_weights" ? "pending" : "bad";
        } else {
            projectedText = Format.formatAverage(p.value);
            projectedState = "ok";
        }
    }

    function gradeNote(g) {
        if (!g) return "";
        var parts = [];
        if (g.date) parts.push(Format.formatDateShort(g.date));
        if (g.period) parts.push(g.period);
        if (g.counts === false) parts.push(Strings.countsNot);
        else if (g.weight !== null && g.weight !== undefined) parts.push(Strings.weightLabel + Format.formatWeight(g.weight));
        else parts.push(Strings.weightUnknown);
        if (g.exempt) parts.push(Strings.exempt);
        if (g.to_catch_up) parts.push(Strings.catchUp);
        if (g.retake) parts.push(Strings.retake);
        return parts.join(" · ");
    }

    Connections {
        target: app
        onDataRevChanged: {
            if (app.pageStack.currentPage === page) page.load();
        }
    }
    onSubjectObjChanged: if (page.ready) page.recalc()
    Component.onCompleted: {
        ready = true;
        load();
    }

    property string title: subjectObj ? subjectObj.name : Strings.tabGrades
    property variant effect: Api.lastEffect(subjectObj, gradeRows)
    property variant points: Api.chartPoints(gradeRows)
    property real average: Api.averageOf(subjectObj)
    tools: BackTools {}

    Rectangle { anchors.fill: parent; color: ui.page; z: -1 }

    PageHeader {
        id: header
        title: page.title
        sub: page.subjectObj ? page.subjectObj.teacher || "" : ""
        stale: page.stale
        updatedAt: page.updatedAt
    }

    Flickable {
        anchors { top: header.bottom; left: parent.left; right: parent.right; bottom: parent.bottom }
        contentWidth: width
        contentHeight: col.height + 20
        clip: true

        Column {
            id: col
            width: parent.width

            // ---- where you stand
            Box {
                x: ui.margin
                visible: !!page.subjectObj
                width: parent.width - 2 * ui.margin
                height: standing.height + 26
                radius: ui.radius
                color: ui.card
                Column {
                    id: standing
                    x: ui.pad
                    y: 10
                    width: parent.width - 2 * ui.pad
                    spacing: 10
                    Item {
                        width: parent.width
                        height: 60
                        Txt {
                            id: big
                            anchors.verticalCenter: parent.verticalCenter
                            text: isNaN(page.average) ? "\u2013" : Format.formatAverage(page.average)
                            elide: Text.ElideNone
                            color: Api.fails(page.average) ? ui.bad : ui.text
                            font.pixelSize: ui.huge
                            font.bold: true
                        }
                        Column {
                            x: big.width + 16
                            width: parent.width - x
                            anchors.verticalCenter: parent.verticalCenter
                            spacing: 3
                            Txt {
                                width: parent.width
                                text: page.subjectObj && page.subjectObj.average !== null ? Strings.weightedAverage : Strings.unweightedAverage
                                color: ui.sub
                                font.pixelSize: ui.small
                            }
                            Row {
                                visible: !!page.effect
                                spacing: 6
                                Icon { name: page.effect && page.effect.by > 0 ? "up" : "down"; opacity: 0.8 }
                                Txt {
                                    text: page.effect ? (page.effect.by > 0 ? "+" : "\u2212") + Format.formatAverage(Math.abs(page.effect.by))
                                                        + Strings.byLast : ""
                                    elide: Text.ElideNone
                                    color: page.effect && page.effect.by > 0 ? ui.good : ui.bad
                                    font.pixelSize: ui.small
                                }
                            }
                        }
                    }
                    GradeChart { width: parent.width; visible: page.points.length > 1; points: page.points }
                }
            }

            Section { visible: page.gradeRows.length > 0; text: Strings.tabGrades }
            Repeater {
                model: page.gradeRows
                delegate: ListRow {
                    title: modelData.description ? modelData.description : Strings.noDescription
                    sub: page.gradeNote(modelData)
                    value: Format.gradeValue(modelData.value)
                    valueTone: modelData.sufficient === false ? "bad" : ""
                    opacity: modelData.counts === false ? 0.7 : 1
                    tappable: false
                    first: index === 0
                    last: index === page.gradeRows.length - 1
                }
            }
            EmptyState {
                visible: !page.loading && page.gradeRows.length === 0
                icon: page.error !== "" ? "warn" : "grades"
                title: page.error !== "" ? Strings.notLoaded : Strings.noGradesForSubject
                text: page.error
                action: page.error !== "" ? Strings.retry : ""
                onClicked: page.load()
            }

            // ---- what a next grade does
            Section { visible: !!page.subjectObj; text: Strings.calcTitle }
            Box {
                x: ui.margin
                visible: !!page.subjectObj
                width: parent.width - 2 * ui.margin
                height: calc.height + 24
                radius: ui.radius
                color: ui.card
                Column {
                    id: calc
                    x: ui.pad
                    y: 10
                    width: parent.width - 2 * ui.pad
                    spacing: 4
                    Stepper { id: weightField; label: Strings.calcWeight; text: "1,0"; step: 1; low: 0.5; high: 20; onEdited: page.recalc() }
                    Rectangle { width: parent.width; height: 1; color: ui.line }
                    Stepper { id: targetField; label: Strings.calcTarget; text: "7,0"; onEdited: page.recalc() }
                    Answer { text: page.neededState === "ok" ? Strings.calcNeeded : page.neededText; number: page.neededState === "ok" ? page.neededText : ""; tone: page.neededState }
                    Item { width: 1; height: 4 }
                    Rectangle { width: parent.width; height: 1; color: ui.line }
                    Stepper { id: whatIfField; label: Strings.whatIfGrade; text: "8,0"; step: 0.5; onEdited: page.recalc() }
                    Answer { text: page.projectedState === "ok" ? Strings.projected : page.projectedText; number: page.projectedState === "ok" ? page.projectedText : ""; tone: page.projectedState }
                }
            }
        }
    }

    BusyIndicator {
        anchors.centerIn: parent
        platformInverted: ui.light
        visible: page.loading && !page.doc
        running: visible
    }
}
