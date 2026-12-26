import QtQuick 1.1
import com.nokia.symbian 1.1
import "js/api.js" as Api
import "js/cache.js" as Store
import "js/format.js" as Format
import "js/lists.js" as Lists
import "js/strings.js" as Strings

// Rooster: a week strip (today + the next 6 days), time gutter, breaks and the next
// school day jump when a day is empty.
Item {
    id: page
    property bool active: false
    property bool loaded: false
    property bool refreshed: false
    property bool loading: false
    property int asked: 0
    property variant doc: null
    property bool stale: false
    property string updatedAt: ""
    property string error: ""
    property string selectedDate: ""
    property int selectedIndex: 0
    property bool week: false

    property variant days: doc && doc.days ? doc.days : []
    property variant selectedDay: days.length > 0 && selectedIndex >= 0 && selectedIndex < days.length ? days[selectedIndex] : null
    property variant rows: Api.scheduleRows(selectedDay)
    property int nextIdx: Api.nextSchoolDay(days, selectedIndex)

    function cacheKey() { return "cache:schedule:" + app.childKey(); }

    function findDate(dateStr) {
        for (var i = 0; i < days.length; i++) {
            if (days[i].date === dateStr) return i;
        }
        return -1;
    }

    function applyData(d, fromCache) {
        app.keepPlace(dayList, function () {
            app.keepPlace(weekList, function () { showDays(d); });
        });
        if (d && d.updated_at) updatedAt = d.updated_at;
        stale = !!fromCache || !!(d && d.stale);
    }

    function showDays(d) {
        doc = d;
        var idx = selectedDate !== "" ? findDate(selectedDate) : -1;
        if (idx < 0) {
            idx = Math.max(0, Api.todayIndex(days, Format.clockAt(d, new Date().getTime()).substring(0, 10)));
        }
        if (days.length > 0) {
            selectedIndex = idx;
            selectedDate = days[idx].date;
        }
    }

    // What this child's week was last time, or nothing: never the week of the child shown before.
    function loadCache() {
        var cached = Store.getJson(cacheKey(), null);
        if (cached) {
            applyData(cached, false);
        } else {
            doc = null;
            updatedAt = "";
            stale = false;
        }
    }

    function refresh() {
        if (!app.configured) return;
        refreshed = true;
        loading = true;
        error = "";
        var mine = asked + 1, key = cacheKey();
        asked = mine;
        app.getJson(Api.scheduleUrl(app.baseUrl, "", "", app.childId), function (status, data, err) {
            if (mine !== asked) return;
            loading = false;
            loaded = true;
            if (status === 200 && data) {
                applyData(Api.received(data), false);
                Store.setJsonBounded(key, data, Store.CACHE_LIMIT_SCHEDULE);
                stale = !!data.stale;
                error = "";
            } else {
                error = Strings.error(err);
                stale = !!doc;
            }
        });
    }

    function selectDay(i) {
        if (i < 0 || i >= days.length) return;
        selectedIndex = i;
        selectedDate = days[i].date;
        dayList.positionViewAtBeginning();
    }

    function goNextDay() {
        if (nextIdx >= 0) selectDay(nextIdx);
    }

    Connections {
        target: app
        onDataRevChanged: {
            page.loadCache();
            page.refreshed = false;
            if (page.active) page.refresh();
        }
    }
    onActiveChanged: {
        if (active) {
            if (!loaded) loadCache();
            if (!refreshed) refresh();
        }
    }
    Component.onCompleted: {
        loadCache();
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

            Item {
                width: parent.width
                height: 44
                Text {
                    x: 10
                    width: parent.width - 110
                    anchors.verticalCenter: parent.verticalCenter
                    textFormat: Text.PlainText
                    elide: Text.ElideRight
                    text: page.week ? Strings.weekView
                          : (page.selectedDay ? Format.formatDateLong(page.selectedDay.date) : Strings.scheduleSubtitle)
                    color: app.textColor
                    font.pixelSize: 16
                    font.bold: true
                }
                Chip {
                    x: parent.width - 94
                    preferredWidth: 88
                    text: page.week ? Strings.dayView : Strings.weekView
                    onClicked: page.week = !page.week
                }
            }

            Item {
                width: parent.width
                visible: !page.week
                height: visible ? 58 : 0
                Row {
                    id: dayRow
                    width: parent.width

                    Repeater {
                        model: page.days
                        delegate: Item {
                            width: page.days.length > 0 ? page.width / page.days.length : 0
                            height: 58
                            Rectangle {
                                anchors.fill: parent
                                anchors.margins: 2
                                radius: 6
                                color: index === page.selectedIndex ? app.accent
                                       : (dayMouse.pressed ? "#234563" : app.cardColor)
                                border.width: 1
                                border.color: index === page.selectedIndex ? app.accent : app.borderColor
                                Column {
                                    anchors.centerIn: parent
                                    spacing: 1
                                    Text {
                                        anchors.horizontalCenter: parent.horizontalCenter
                                        textFormat: Text.PlainText
                                        text: Format.weekdayShort(modelData.date)
                                        color: index === page.selectedIndex ? "#FFFFFF" : app.subColor
                                        font.pixelSize: 11
                                    }
                                    Text {
                                        anchors.horizontalCenter: parent.horizontalCenter
                                        textFormat: Text.PlainText
                                        text: Format.dayNumber(modelData.date)
                                        color: index === page.selectedIndex ? "#FFFFFF" : app.textColor
                                        font.pixelSize: 17
                                        font.bold: true
                                    }
                                }
                            }
                            MouseArea {
                                id: dayMouse
                                anchors.fill: parent
                                onClicked: page.selectDay(index)
                            }
                        }
                    }
                }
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
            id: weekList
            anchors.fill: parent
            visible: page.week
            clip: true
            model: page.week ? Lists.weekRows(page.days) : []
            delegate: Item {
                width: weekList.width
                height: modelData.header ? 44 : 28
                Text {
                    visible: modelData.header
                    x: 10
                    anchors.bottom: parent.bottom
                    anchors.bottomMargin: 4
                    textFormat: Text.PlainText
                    text: modelData.header ? modelData.text : ""
                    color: app.accentLight
                    font.pixelSize: 14
                    font.bold: true
                }
                Text {
                    x: 14
                    anchors.verticalCenter: parent.verticalCenter
                    textFormat: Text.PlainText
                    text: modelData.time
                    color: app.subColor
                    font.pixelSize: 12
                }
                Text {
                    x: 62
                    width: parent.width - 142
                    anchors.verticalCenter: parent.verticalCenter
                    visible: !modelData.header
                    textFormat: Text.PlainText
                    elide: Text.ElideRight
                    text: modelData.header ? "" : modelData.text
                    color: modelData.tone === "bad" ? app.testColor
                           : (modelData.tone === "warn" ? app.warnColor : (modelData.tone === "off" ? app.subColor : app.textColor))
                    font.pixelSize: 13
                    font.strikeout: modelData.tone === "off"
                }
                Text {
                    x: parent.width - 74
                    width: 64
                    anchors.verticalCenter: parent.verticalCenter
                    horizontalAlignment: Text.AlignRight
                    textFormat: Text.PlainText
                    elide: Text.ElideRight
                    text: modelData.sub
                    color: app.subColor
                    font.pixelSize: 11
                }
                MouseArea {
                    anchors.fill: parent
                    enabled: modelData.header          // only the day lines are tall enough to tap
                    onClicked: {
                        page.selectDay(modelData.index);
                        page.week = false;
                    }
                }
            }
        }

        ListView {
            id: dayList
            anchors.fill: parent
            visible: !page.week
            clip: true
            model: page.rows
            delegate: ScheduleRow {
                width: dayList.width
                row: modelData
            }
        }

        Text {
            anchors { left: parent.left; right: parent.right; top: parent.top; topMargin: 20; margins: 16 }
            horizontalAlignment: Text.AlignHCenter
            textFormat: Text.PlainText
            wrapMode: Text.Wrap
            visible: !page.week && !!page.selectedDay && !page.selectedDay.known
            text: Strings.unknownDay
            color: app.warnColor
            font.pixelSize: 14
        }

        Column {
            anchors.centerIn: parent
            width: parent.width - 40
            spacing: 10
            visible: !page.week && !!page.selectedDay && page.selectedDay.known && page.rows.length === 0
            Text {
                width: parent.width
                horizontalAlignment: Text.AlignHCenter
                textFormat: Text.PlainText
                wrapMode: Text.Wrap
                text: Strings.noLessons
                color: app.subColor
                font.pixelSize: 14
            }
            Chip {
                anchors.horizontalCenter: parent.horizontalCenter
                visible: page.nextIdx >= 0
                preferredWidth: 190
                text: Strings.nextSchoolDay
                onClicked: page.goNextDay()
            }
        }

        BusyIndicator {
            anchors.centerIn: parent
            visible: page.loading && !page.doc
            running: visible
        }
    }
}
