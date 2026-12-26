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
            neededText = Format.formatAverage(r.value);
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

    function valueColor(g) {
        if (!g || g.counts === false) return app.subColor;
        if (g.value === null || g.value === undefined) return app.subColor;
        if (g.sufficient === false) return app.testColor;
        if (g.sufficient === true) return app.successColor;
        return app.textColor;
    }

    function valueBg(g) {
        if (!g || g.counts === false || g.value === null || g.value === undefined) return "#24384D";
        if (g.sufficient === false) return "#4A1F26";
        if (g.sufficient === true) return "#173D2B";
        return "#24384D";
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
                text: page.subjectObj ? page.subjectObj.name : (page.loading ? Strings.loading : Strings.tabGrades)
                color: app.textColor
                font.pixelSize: 22
                font.bold: true
            }
            Text {
                x: 12
                width: parent.width - 24
                visible: text !== ""
                textFormat: Text.PlainText
                wrapMode: Text.Wrap
                text: page.subjectObj && page.subjectObj.teacher ? page.subjectObj.teacher : ""
                color: app.subColor
                font.pixelSize: 13
            }

            Rectangle {
                x: 8
                width: parent.width - 16
                height: avgCol.height + 24
                radius: 8
                color: app.cardColor
                border.color: app.accent
                border.width: 1

                Column {
                    id: avgCol
                    x: 12
                    y: 12
                    width: parent.width - 24
                    spacing: 4
                    Text {
                        textFormat: Text.PlainText
                        text: page.subjectObj && page.subjectObj.average !== null && page.subjectObj.average !== undefined
                              ? Format.formatAverage(page.subjectObj.average)
                              : (page.subjectObj && page.subjectObj.average_magister
                                 ? Format.gradeValue(page.subjectObj.average_magister) : "—")
                        color: page.subjectObj && page.subjectObj.average !== null && page.subjectObj.average !== undefined && page.subjectObj.average < 5.5
                               ? app.testColor : app.textColor
                        font.pixelSize: 32
                        font.bold: true
                    }
                    Text {
                        textFormat: Text.PlainText
                        text: page.subjectObj && page.subjectObj.average !== null && page.subjectObj.average !== undefined
                              ? Strings.weightedAverage
                              : (page.subjectObj && page.subjectObj.average_magister ? Strings.magisterAverage : Strings.weightedAverage)
                        color: app.subColor
                        font.pixelSize: 12
                    }
                    Text {
                        textFormat: Text.PlainText
                        visible: !!page.subjectObj && page.subjectObj.average_unweighted !== null && page.subjectObj.average_unweighted !== undefined
                        text: Strings.unweightedAverage + ": "
                              + (page.subjectObj ? Format.formatAverage(page.subjectObj.average_unweighted) : "—")
                        color: app.subColor
                        font.pixelSize: 12
                    }
                    Text {
                        width: parent.width
                        textFormat: Text.PlainText
                        wrapMode: Text.Wrap
                        visible: !!page.subjectObj && !Api.hasWeights(page.subjectObj)
                        text: page.subjectObj && page.subjectObj.weights_complete === false
                              ? Strings.weightsPending : Strings.weightsNeeded
                        color: app.accentLight
                        font.pixelSize: 11
                        font.italic: true
                    }
                }
            }

            // ---- calculation card
            Rectangle {
                x: 8
                width: parent.width - 16
                height: calcCol.height + 24
                radius: 8
                color: app.cardColor
                border.color: app.borderColor
                border.width: 1

                Column {
                    id: calcCol
                    x: 12
                    y: 12
                    width: parent.width - 24
                    spacing: 6

                    Text {
                        textFormat: Text.PlainText
                        text: Strings.calcTitle
                        color: app.textColor
                        font.pixelSize: 15
                        font.bold: true
                    }
                    Row {
                        spacing: 8
                        height: 48
                        Text {
                            width: 118
                            anchors.verticalCenter: parent.verticalCenter
                            textFormat: Text.PlainText
                            wrapMode: Text.Wrap
                            text: Strings.calcTarget
                            color: app.subColor
                            font.pixelSize: 12
                        }
                        TextField {
                            id: targetField
                            width: 90
                            height: 44
                            text: "7,0"
                            inputMethodHints: Qt.ImhFormattedNumbersOnly
                            onTextChanged: if (page.ready) page.recalc()
                        }
                    }
                    Row {
                        spacing: 8
                        height: 48
                        Text {
                            width: 118
                            anchors.verticalCenter: parent.verticalCenter
                            textFormat: Text.PlainText
                            wrapMode: Text.Wrap
                            text: Strings.calcWeight
                            color: app.subColor
                            font.pixelSize: 12
                        }
                        TextField {
                            id: weightField
                            width: 90
                            height: 44
                            text: "1,0"
                            inputMethodHints: Qt.ImhFormattedNumbersOnly
                            onTextChanged: if (page.ready) page.recalc()
                        }
                    }
                    Text {
                        width: parent.width
                        textFormat: Text.PlainText
                        wrapMode: Text.Wrap
                        text: Strings.calcNeeded + ": " + page.neededText
                        color: page.neededState === "good" || page.neededState === "ok" ? app.successColor
                               : (page.neededState === "pending" ? app.accentLight : app.testColor)
                        font.pixelSize: 14
                        font.bold: page.neededState === "ok"
                    }

                    Item { width: 1; height: 4 }
                    Text {
                        textFormat: Text.PlainText
                        text: Strings.whatIfTitle
                        color: app.textColor
                        font.pixelSize: 15
                        font.bold: true
                    }
                    Row {
                        spacing: 8
                        height: 48
                        Text {
                            width: 118
                            anchors.verticalCenter: parent.verticalCenter
                            textFormat: Text.PlainText
                            wrapMode: Text.Wrap
                            text: Strings.whatIfGrade
                            color: app.subColor
                            font.pixelSize: 12
                        }
                        TextField {
                            id: whatIfField
                            width: 90
                            height: 44
                            text: "8,0"
                            inputMethodHints: Qt.ImhFormattedNumbersOnly
                            onTextChanged: if (page.ready) page.recalc()
                        }
                    }
                    Text {
                        width: parent.width
                        textFormat: Text.PlainText
                        wrapMode: Text.Wrap
                        text: Strings.projected + ": " + page.projectedText
                        color: page.projectedState === "ok" ? app.successColor
                               : (page.projectedState === "pending" ? app.accentLight : app.testColor)
                        font.pixelSize: 14
                        font.bold: page.projectedState === "ok"
                    }
                }
            }

            // ---- grades
            Text {
                x: 12
                width: parent.width - 24
                textFormat: Text.PlainText
                text: Strings.tabGrades + (page.gradeRows.length > 0 ? " (" + page.gradeRows.length + ")" : "")
                color: app.textColor
                font.pixelSize: 15
                font.bold: true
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
            Text {
                x: 12
                width: parent.width - 24
                visible: !page.loading && !!page.subjectObj && page.gradeRows.length === 0
                textFormat: Text.PlainText
                text: Strings.noGradesForSubject
                color: app.subColor
                font.pixelSize: 13
            }
            Repeater {
                model: page.gradeRows
                delegate: Rectangle {
                    x: 8
                    width: col.width - 16
                    height: 64
                    radius: 6
                    color: app.cardColor
                    border.color: app.borderColor
                    border.width: 1
                    opacity: modelData.counts === false ? 0.72 : 1.0

                    Rectangle {
                        x: 8
                        width: 50
                        height: 44
                        anchors.verticalCenter: parent.verticalCenter
                        radius: 6
                        color: page.valueBg(modelData)
                        Text {
                            anchors.centerIn: parent
                            textFormat: Text.PlainText
                            text: Format.gradeValue(modelData.value)
                            color: page.valueColor(modelData)
                            font.pixelSize: 18
                            font.bold: true
                        }
                    }
                    Text {
                        x: 68
                        y: 8
                        width: parent.width - 82
                        textFormat: Text.PlainText
                        elide: Text.ElideRight
                        text: modelData.description ? modelData.description : "—"
                        color: app.textColor
                        font.pixelSize: 14
                        font.bold: true
                    }
                    Text {
                        x: 68
                        y: 31
                        width: parent.width - 82
                        textFormat: Text.PlainText
                        elide: Text.ElideRight
                        text: page.gradeNote(modelData)
                        color: app.subColor
                        font.pixelSize: 11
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
