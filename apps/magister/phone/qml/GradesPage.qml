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
        subjectList.positionViewAtBeginning();
        refresh();
    }

    function avgNumber(s) {
        if (!s) return NaN;
        if (s.average !== null && s.average !== undefined) return s.average;
        if (s.average_unweighted !== null && s.average_unweighted !== undefined) return s.average_unweighted;
        return NaN;
    }

    function avgLabel(s) {
        if (!s) return "—";
        if (s.average !== null && s.average !== undefined) return Format.formatAverage(s.average);
        if (s.average_magister) return Format.gradeValue(s.average_magister);
        if (s.average_unweighted !== null && s.average_unweighted !== undefined) return Format.formatAverage(s.average_unweighted);
        return "—";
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

    Item {
        id: topArea
        width: parent.width
        height: topCol.height

        Column {
            id: topCol
            width: parent.width
            spacing: 6

            StaleBar {
                show: page.stale
                text: Format.staleLabel(page.updatedAt)
            }

            Flickable {
                visible: page.years.length > 1
                width: parent.width
                height: 52
                contentWidth: yearRow.width + 16
                contentHeight: 52
                clip: true
                Row {
                    id: yearRow
                    x: 8
                    y: 4
                    spacing: 6
                    Repeater {
                        model: page.years
                        delegate: Chip {
                            text: modelData.label || modelData.id
                            preferredWidth: Math.min(230, (modelData.label ? modelData.label.length : 4) * 8 + 30)
                            selected: modelData.id === page.selectedYear
                            onClicked: page.selectYear(modelData.id)
                        }
                    }
                }
            }

            Text {
                x: 10
                width: parent.width - 20
                visible: page.weightsPending
                textFormat: Text.PlainText
                wrapMode: Text.Wrap
                text: Strings.weightsPending
                color: app.subColor
                font.pixelSize: 11
                font.italic: true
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
    }

    Item {
        anchors { top: topArea.bottom; left: parent.left; right: parent.right; bottom: parent.bottom }

        ListView {
            id: subjectList
            anchors.fill: parent
            clip: true
            model: page.subjects
            delegate: Item {
                width: subjectList.width
                height: 78

                Rectangle {
                    x: 8
                    y: 4
                    width: parent.width - 16
                    height: 68
                    radius: 6
                    color: subjectMouse.pressed ? "#1E3A54" : app.cardColor
                    border.width: 1
                    border.color: app.borderColor

                    Text {
                        x: 10
                        y: 9
                        width: parent.width - 80
                        textFormat: Text.PlainText
                        elide: Text.ElideRight
                        text: modelData.name || ""
                        color: app.textColor
                        font.pixelSize: 15
                        font.bold: true
                    }
                    Text {
                        x: 10
                        y: 31
                        width: parent.width - 80
                        textFormat: Text.PlainText
                        elide: Text.ElideRight
                        text: (modelData.teacher ? modelData.teacher + " · " : "")
                              + (modelData.grades ? modelData.grades.length : 0)
                              + (modelData.grades && modelData.grades.length === 1 ? " cijfer" : " cijfers")
                        color: app.subColor
                        font.pixelSize: 11
                    }
                    Text {
                        x: 10
                        y: 48
                        width: parent.width - 80
                        visible: modelData.weights_complete === false
                        textFormat: Text.PlainText
                        elide: Text.ElideRight
                        text: Strings.weightsPending
                        color: app.accentLight
                        font.pixelSize: 10
                        font.italic: true
                    }

                    Rectangle {
                        width: 58
                        height: 44
                        anchors.right: parent.right
                        anchors.rightMargin: 8
                        anchors.verticalCenter: parent.verticalCenter
                        radius: 6
                        color: page.avgNumber(modelData) >= 5.5 ? "#173D2B" : (isNaN(page.avgNumber(modelData)) ? "#24384D" : "#4A1F26")
                        Text {
                            anchors.centerIn: parent
                            textFormat: Text.PlainText
                            text: page.avgLabel(modelData)
                            color: page.avgNumber(modelData) >= 5.5 ? app.successColor
                                   : (isNaN(page.avgNumber(modelData)) ? app.subColor : app.testColor)
                            font.pixelSize: 17
                            font.bold: true
                        }
                    }
                    MouseArea {
                        id: subjectMouse
                        anchors.fill: parent
                        onClicked: app.openPage("SubjectPage.qml", { subjectId: modelData.id, year: page.selectedYear })
                    }
                }
            }
        }

        Text {
            anchors { left: parent.left; right: parent.right; top: parent.top; topMargin: 24; margins: 16 }
            horizontalAlignment: Text.AlignHCenter
            textFormat: Text.PlainText
            wrapMode: Text.Wrap
            visible: !page.loading && page.subjects.length === 0 && page.error === ""
            text: Strings.noSubjects
            color: app.subColor
            font.pixelSize: 14
        }
        BusyIndicator {
            anchors.centerIn: parent
            visible: page.loading && page.subjects.length === 0
            running: visible
        }
    }
}
