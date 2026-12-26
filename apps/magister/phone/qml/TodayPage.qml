import QtQuick 1.1
import com.nokia.symbian 1.1
import "js/api.js" as Api
import "js/cache.js" as Store
import "js/format.js" as Format
import "js/lists.js" as Lists
import "js/strings.js" as Strings

// Vandaag: now / next lesson, today's timetable, latest grades and unread messages.
Item {
    id: page
    property bool active: false
    property bool loaded: false
    property bool refreshed: false
    property bool loading: false
    property int asked: 0               // which round of requests is the latest; older answers are dropped
    property variant scheduleData: null
    property variant gradesData: null
    property variant messagesData: null
    property variant absenceData: null
    property string absenceText: Lists.absenceLine(absenceData, day ? day.date : "")
    property bool stale: false
    property string updatedAt: ""
    property string scheduleError: ""
    property string gradesError: ""
    property string messagesError: ""

    property bool canSchedule: app.hasCapability("schedule")
    property bool canGrades: app.hasCapability("grades")
    property bool canMessages: app.hasCapability("messages")
    property string clock: ""            // the relay's time by now; moves on without asking the relay
    property string today: clock.substring(0, 10)
    property variant day: Api.todayDay(scheduleData, today)
    property variant nowNextObj: Api.nowNext(scheduleData, clock)
    property variant rows: Api.scheduleRows(day)
    property variant latest: Api.latestGrades(gradesData, 3)
    property int unread: Api.totalUnread(messagesData ? messagesData.folders : [])
    property variant unreadItems: Lists.unread(messagesData ? messagesData.items : [], 3)

    function scheduleKey() { return "cache:schedule:" + app.childKey(); }
    function gradesKey() { return "cache:grades:" + app.childKey() + ":current"; }
    function messagesKey() { return "cache:messages:list:" + app.childKey() + ":default:"; }

    function showSchedule(schedule) {
        clock = Format.clockAt(schedule, new Date().getTime());
        scheduleData = schedule;
    }

    function loadCache() {
        showSchedule(Store.getJson(scheduleKey(), null));
        gradesData = Store.getJson(gradesKey(), null);
        messagesData = Store.getJson(messagesKey(), null);
        absenceData = null;
        computeMeta(false);
    }

    function computeMeta(failed) {
        var u = "";
        if (scheduleData && scheduleData.updated_at) u = scheduleData.updated_at;
        else if (gradesData && gradesData.updated_at) u = gradesData.updated_at;
        else if (messagesData && messagesData.updated_at) u = messagesData.updated_at;
        updatedAt = u;
        var st = !!failed;
        if (scheduleData && scheduleData.stale) st = true;
        if (gradesData && gradesData.stale) st = true;
        if (messagesData && messagesData.stale) st = true;
        stale = st;
    }

    // A school can switch something off while it is on screen.
    function dropForbidden() {
        if (!app.hasCapability("schedule")) {
            showSchedule(null);
            scheduleError = "";
        }
        if (!app.hasCapability("grades")) {
            gradesData = null;
            gradesError = "";
        }
        if (!app.hasCapability("messages")) {
            messagesData = null;
            messagesError = "";
        }
        if (!app.hasCapability("absences")) absenceData = null;
    }

    function refresh() {
        if (!app.configured) return;
        refreshed = true;
        loading = true;
        var mine = asked + 1;
        asked = mine;
        var scheduleAt = scheduleKey(), gradesAt = gradesKey(), messagesAt = messagesKey();
        // Asking for what the school switched off would look like an outage.
        var schedule = app.hasCapability("schedule"), grades = app.hasCapability("grades"), messages = app.hasCapability("messages");
        dropForbidden();
        if (app.hasCapability("absences")) {
            app.getJson(Api.absencesUrl(app.baseUrl, "", "", app.childId), function (status, data) {
                if (mine === asked) absenceData = status === 200 ? data : null;      // no line is not an error here
            });
        }
        var pending = 1 + (schedule ? 1 : 0) + (grades ? 1 : 0) + (messages ? 1 : 0);
        var failed = false;

        function oneDone() {
            pending--;
            if (pending > 0) return;
            loading = false;
            loaded = true;
            computeMeta(failed);
        }

        if (schedule) app.getJson(Api.scheduleUrl(app.baseUrl, "", "", app.childId), function (status, data, err) {
            if (mine !== asked) return;
            if (status === 200 && data) {
                showSchedule(Api.received(data));
                Store.setJsonBounded(scheduleAt, data, Store.CACHE_LIMIT_SCHEDULE);
                scheduleError = "";
            } else {
                failed = true;
                if (!scheduleData) scheduleError = Strings.error(err);
            }
            oneDone();
        });
        if (grades) app.getJson(Api.gradesUrl(app.baseUrl, "", app.childId), function (status, data, err) {
            if (mine !== asked) return;
            if (status === 200 && data) {
                gradesData = data;
                Store.setJsonBounded(gradesAt, data, Store.CACHE_LIMIT_GRADES);
                gradesError = "";
            } else {
                failed = true;
                if (!gradesData) gradesError = Strings.error(err);
            }
            oneDone();
        });
        if (messages) app.getJson(Api.messagesUrl(app.baseUrl, "", "", 0, Api.MESSAGES_PAGE), function (status, data, err) {
            if (mine !== asked) return;
            if (status === 200 && data) {
                messagesData = data;
                Store.setJsonBounded(messagesAt, data, Store.CACHE_LIMIT_MESSAGES);
                messagesError = "";
            } else {
                failed = true;
                if (!messagesData) messagesError = Strings.error(err);
            }
            oneDone();
        });
        oneDone();
    }

    function markReadLocally(id) {
        if (!messagesData) return;
        var copy = {};
        var k;
        for (k in messagesData) copy[k] = messagesData[k];
        var changed = false;
        var items = [];
        var wasUnread = false;
        for (var i = 0; i < (messagesData.items || []).length; i++) {
            var it = messagesData.items[i];
            var row = {};
            for (k in it) row[k] = it[k];
            if (row.id === id && row.unread) {
                row.unread = false;
                wasUnread = true;
                changed = true;
            }
            items.push(row);
        }
        if (!changed) return;
        copy.items = items;
        if (wasUnread && messagesData.folders) {
            var folders = [];
            for (var j = 0; j < messagesData.folders.length; j++) {
                var f = messagesData.folders[j];
                var fr = {};
                for (k in f) fr[k] = f[k];
                if (fr.id === messagesData.folder && fr.unread > 0)
                    fr.unread = fr.unread - 1;
                folders.push(fr);
            }
            copy.folders = folders;
        }
        messagesData = copy;
        Store.setJsonBounded(messagesKey(), copy, Store.CACHE_LIMIT_MESSAGES);
        computeMeta(false);
    }

    Connections {
        target: app
        onDataRevChanged: {
            page.loadCache();
            page.refreshed = false;
            if (page.active) page.refresh();
        }
        onMessageMarkedRead: page.markReadLocally(id)
        onCapabilitiesChanged: page.dropForbidden()
    }

    // "Nu" and "Volgende les" move on while somebody is looking; a new day is asked for once.
    function tick() {
        var was = today;
        clock = Format.clockAt(scheduleData, new Date().getTime());
        if (was !== "" && today !== was) refresh();
    }
    Timer {
        interval: 30000
        repeat: true
        triggeredOnStart: true
        running: page.active && app.inFront
        onTriggered: page.tick()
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

    function heroLabel() {
        var it = nowNextObj.item;
        if (it) return nowNextObj.isNow ? Strings.now : Strings.nextLesson;
        if (day && day.known) return rows.length > 0 ? Strings.noMoreToday : Strings.noLessonsToday;
        return loading ? Strings.loading : Strings.noCurrentLesson;
    }
    function heroAside() {
        var it = nowNextObj.item;
        if (!it) return "";
        if (!nowNextObj.isNow) return Format.startsIn(clock, it.start);
        return clock !== "" ? "nog " + Format.duration(Format.minutesBetween(clock, it.end)) : "tot " + Format.formatTime(it.end);
    }
    function heroDone() {
        var it = nowNextObj.item;
        if (!it || !nowNextObj.isNow || clock === "") return 0;
        return Math.max(0.02, Math.min(1, Format.minutesBetween(it.start, clock) / Format.minutesBetween(it.start, it.end)));
    }

    PageHeader {
        id: header
        title: Strings.tabToday
        sub: page.day ? Format.formatDateLong(page.day.date) : ""
        stale: page.stale || app.relayOffline
        updatedAt: page.updatedAt
        IconButton { icon: "refresh"; onClicked: app.manualRefresh() }
    }

    Flickable {
        anchors { top: header.bottom; left: parent.left; right: parent.right; bottom: parent.bottom }
        contentWidth: width
        contentHeight: col.height + 20
        clip: true

        Column {
            id: col
            width: parent.width
            spacing: ui.gap

            EmptyState {
                visible: !page.canSchedule && !page.canGrades && !page.canMessages
                icon: "calendar"
                title: Strings.nothingAllowed
            }

            // ---- now or next: the one thing to see at a glance
            Box {
                id: hero
                property variant it: page.nowNextObj.item
                property bool isNow: page.nowNextObj.isNow
                x: ui.margin
                visible: page.canSchedule
                width: parent.width - 2 * ui.margin
                height: heroCol.height + 28
                radius: ui.radius
                color: heroArea.pressed ? ui.pressed : (isNow ? ui.accentFill : ui.card)

                Column {
                    id: heroCol
                    x: ui.pad
                    y: 13
                    width: parent.width - 2 * ui.pad
                    spacing: 6

                    Item {
                        width: parent.width
                        height: 20
                        Txt {
                            width: parent.width - aside.width - 8
                            text: page.heroLabel()
                            color: hero.isNow ? ui.accent : ui.sub
                            font.pixelSize: ui.small
                            font.bold: true
                        }
                        Txt {
                            id: aside
                            anchors.right: parent.right
                            text: page.heroAside()
                            elide: Text.ElideNone
                            color: hero.isNow ? ui.accent : ui.sub
                            font.pixelSize: ui.small
                            font.bold: hero.isNow
                        }
                    }
                    Txt {
                        width: parent.width
                        visible: text !== ""
                        text: hero.it ? hero.it.title || "" : ""
                        font.pixelSize: 28
                        font.bold: true
                    }
                    Row {
                        visible: !!hero.it
                        width: parent.width
                        height: 24
                        spacing: 14
                        Fact { width: 150; icon: "clock"; text: hero.it ? Format.formatTimeRange(hero.it.start, hero.it.end) : "" }
                        Fact { width: parent.width - 164; icon: "pin"; text: hero.it ? hero.it.location || "" : "" }
                    }
                    Box {
                        visible: hero.isNow && page.clock !== ""
                        width: parent.width
                        height: 5
                        radius: 2
                        color: ui.page
                        Box { width: parent.width * page.heroDone(); height: parent.height; radius: 2; color: ui.solid }
                    }
                    Txt {
                        property variant after: hero.isNow ? Api.lessonAfter(page.day, hero.it) : null
                        width: parent.width
                        visible: !!after
                        text: after ? Strings.then + Format.formatTime(after.start) + "  " + after.title
                                      + (after.location ? " \u00b7 " + after.location : "") : ""
                        color: ui.sub
                        font.pixelSize: ui.small
                    }
                }
                MouseArea {
                    id: heroArea
                    anchors.fill: parent
                    enabled: !!hero.it
                    onClicked: app.openLesson(hero.it)
                }
            }

            Notice {
                icon: "absent"
                text: page.absenceText
                tappable: true
                onClicked: app.openPage("InfoListPage.qml", { kind: "absences" })
            }

            // ---- the day
            Section {
                visible: page.canSchedule
                text: Strings.lessonsTitle
                action: Strings.wholeWeek
                onClicked: app.openTab("schedule")
            }
            EmptyState {
                visible: page.scheduleError !== "" && !page.scheduleData
                icon: "warn"
                title: Strings.notLoaded
                text: page.scheduleError
                action: Strings.retry
                onClicked: page.refresh()
            }
            Par {
                x: ui.margin
                width: parent.width - 2 * ui.margin
                visible: text !== ""
                text: !page.canSchedule || !page.day || page.rows.length > 0 ? "" : (page.day.known ? Strings.noLessons : Strings.unknownDay)
                color: ui.sub
            }
            Column {
                width: parent.width
                Repeater {
                    model: page.rows
                    delegate: ScheduleRow {
                        width: col.width
                        row: modelData
                        clock: page.clock
                    }
                }
            }

            // ---- latest grades
            Section { visible: page.canGrades; text: Strings.latestGrades; action: Strings.all; onClicked: app.openTab("grades") }
            Par {
                x: ui.margin
                width: parent.width - 2 * ui.margin
                visible: text !== ""
                text: !page.canGrades || page.latest.length > 0 ? "" : (page.gradesData ? Strings.noGrades : page.gradesError)
                color: ui.sub
            }
            Row {
                x: ui.margin
                spacing: ui.gap
                Repeater {
                    model: page.latest
                    delegate: Box {
                        width: (col.width - 2 * ui.margin - 2 * ui.gap) / 3
                        height: 96
                        radius: ui.radius
                        color: gradeArea.pressed ? ui.pressed : ui.card
                        Txt {
                            x: ui.pad
                            y: 9
                            text: Format.gradeValue(modelData.value)
                            elide: Text.ElideNone
                            color: modelData.sufficient === false ? ui.bad : ui.text
                            font.pixelSize: 30
                            font.bold: true
                        }
                        Txt { x: ui.pad; y: 47; width: parent.width - 20; text: modelData.subject || ""; font.pixelSize: ui.small }
                        Txt {
                            x: ui.pad
                            y: 68
                            width: parent.width - 20
                            text: Format.formatDateShort(modelData.date)
                            color: ui.sub
                            font.pixelSize: ui.tiny
                        }
                        MouseArea {
                            id: gradeArea
                            anchors.fill: parent
                            onClicked: app.openPage("SubjectPage.qml", { subjectId: modelData.subject_id, year: "" })
                        }
                    }
                }
            }

            // ---- messages
            Section { visible: page.canMessages; text: Strings.tabMessages; action: Strings.all; onClicked: app.openTab("messages") }
            Par {
                x: ui.margin
                width: parent.width - 2 * ui.margin
                visible: text !== ""
                text: !page.canMessages || page.unreadItems.length > 0 ? ""
                      : (page.messagesData ? Strings.unreadCount(page.unread) : page.messagesError)
                color: ui.sub
            }
            Column {
                width: parent.width
                Repeater {
                    model: page.unreadItems
                    delegate: ListRow {
                        icon: "mail"
                        title: modelData.subject || ""
                        sub: modelData.from || ""
                        chevron: true
                        first: index === 0
                        last: index === page.unreadItems.length - 1
                        onClicked: app.openPage("MessagePage.qml", { messageId: modelData.id })
                    }
                }
            }

            Txt {
                x: ui.margin
                width: parent.width - 2 * ui.margin
                height: 30
                verticalAlignment: Text.AlignBottom
                horizontalAlignment: Text.AlignHCenter
                text: page.loading ? Strings.loading : Format.updatedLabel(page.updatedAt, app.nowIso)
                color: ui.faint
                font.pixelSize: ui.tiny
            }
        }
    }
}
