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
    property string clock: ""

    function today() { return clock.substring(0, 10); }
    function tick() { clock = Format.clockAt(doc, new Date().getTime()); }
    Timer {
        interval: 30000
        repeat: true
        triggeredOnStart: true
        running: page.active && app.inFront
        onTriggered: page.tick()
    }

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
        tick();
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

    PageHeader {
        id: header
        title: page.week || !page.selectedDay ? Strings.tabSchedule : Format.dayName(page.selectedDay.date, page.today())
        sub: page.selectedDay ? (page.week ? "" : Format.formatDateShort(page.selectedDay.date) + "  \u00b7  ")
                                + "week " + Format.weekNumber(page.selectedDay.date) : ""
        stale: page.stale || app.relayOffline
        updatedAt: page.updatedAt
        IconButton { icon: page.week ? "calendar" : "list"; onClicked: page.week = !page.week }
        IconButton { icon: "refresh"; onClicked: app.manualRefresh() }
    }

    // ---- the coming seven days; a dot marks a day with a test
    Row {
        id: strip
        anchors.top: header.bottom
        x: ui.margin - 4
        visible: !page.week && page.days.length > 0
        height: visible ? 82 : 0
        Repeater {
            model: page.days
            delegate: Item {
                id: cell
                property bool chosen: index === page.selectedIndex
                property bool free: modelData.known && modelData.items.length === 0
                width: (page.width - 2 * ui.margin + 8) / page.days.length
                height: 82
                Txt {
                    anchors.horizontalCenter: parent.horizontalCenter
                    y: 4
                    text: Format.weekdayShort(modelData.date)
                    elide: Text.ElideNone
                    color: cell.chosen ? ui.accent : ui.sub
                    font.pixelSize: ui.tiny
                }
                Box {
                    anchors.horizontalCenter: parent.horizontalCenter
                    y: 25
                    width: 42
                    height: 42
                    radius: 21
                    color: cell.chosen ? ui.solid : (dayArea.pressed ? ui.pressed : (cell.free ? ui.page : ui.card))
                    Txt {
                        anchors.centerIn: parent
                        text: Format.dayNumber(modelData.date)
                        elide: Text.ElideNone
                        color: cell.chosen ? ui.ink : (cell.free ? ui.faint : ui.text)
                        font.pixelSize: ui.strong
                        font.bold: true
                    }
                }
                Box {
                    visible: Api.hasTest(modelData)
                    anchors.horizontalCenter: parent.horizontalCenter
                    y: 72
                    width: 6
                    height: 6
                    radius: 3
                    color: ui.bad
                }
                MouseArea { id: dayArea; anchors.fill: parent; onClicked: page.selectDay(index) }
            }
        }
    }

    Item {
        anchors { top: strip.bottom; left: parent.left; right: parent.right; bottom: parent.bottom }

        ListView {
            id: weekList
            anchors.fill: parent
            visible: page.week
            clip: true
            model: page.week ? Lists.weekRows(page.days) : []
            footer: Item { width: 1; height: 16 }
            delegate: Item {
                width: weekList.width
                height: 46
                Tile {
                    visible: !modelData.header
                    x: ui.margin
                    width: parent.width - 2 * ui.margin
                    height: parent.height
                    first: !!modelData.first
                    last: !!modelData.last
                    inset: 72
                    down: weekArea.pressed
                }
                Txt {
                    visible: modelData.header
                    x: ui.margin
                    anchors { bottom: parent.bottom; bottomMargin: 8 }
                    width: parent.width - 2 * ui.margin
                    text: modelData.header ? Format.formatDateLong(page.days[modelData.index].date) : ""
                    font.pixelSize: ui.strong
                    font.bold: true
                }
                Txt {
                    x: ui.margin + ui.pad
                    anchors.verticalCenter: parent.verticalCenter
                    visible: !modelData.header
                    text: modelData.time
                    elide: Text.ElideNone
                    color: ui.sub
                    font.pixelSize: ui.small
                }
                Txt {
                    x: ui.margin + (modelData.time ? 72 : ui.pad)
                    width: parent.width - x - ui.margin - ui.pad - place.width - 8
                    anchors.verticalCenter: parent.verticalCenter
                    visible: !modelData.header
                    text: modelData.header ? "" : modelData.text
                    color: modelData.tone === "off" ? ui.faint : (modelData.tone ? ui.tone(modelData.tone) : ui.text)
                    font.strikeout: modelData.tone === "off" && modelData.id !== ""
                    font.bold: modelData.tone === "bad"
                }
                Txt {
                    id: place
                    anchors { right: parent.right; rightMargin: ui.margin + ui.pad; verticalCenter: parent.verticalCenter }
                    text: modelData.header ? "" : Format.trimText(modelData.sub, 14)
                    elide: Text.ElideNone
                    color: ui.sub
                    font.pixelSize: ui.small
                }
                MouseArea {
                    id: weekArea
                    anchors.fill: parent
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
            footer: Item { width: 1; height: 16 }
            delegate: ScheduleRow {
                width: dayList.width
                row: modelData
                clock: page.selectedDay && page.selectedDay.date === page.today() ? page.clock : ""
            }
        }

        EmptyState {
            y: 48
            visible: !page.week && !!page.selectedDay && page.rows.length === 0
            icon: page.selectedDay && page.selectedDay.known ? "check" : "warn"
            title: page.selectedDay && page.selectedDay.known ? Strings.noLessons : Strings.unknownDay
            action: page.nextIdx >= 0 ? Strings.goTo + Format.dayName(page.days[page.nextIdx].date, page.today()).toLowerCase() : ""
            onClicked: page.goNextDay()
        }
        EmptyState {
            y: 48
            visible: page.error !== "" && !page.doc
            icon: "warn"
            title: Strings.notLoaded
            text: page.error
            action: Strings.retry
            onClicked: page.refresh()
        }
        BusyIndicator {
            anchors.centerIn: parent
            platformInverted: ui.light
            visible: page.loading && !page.doc
            running: visible
        }
    }
}
