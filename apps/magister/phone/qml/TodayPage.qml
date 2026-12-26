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
    property variant latestMessage: messagesData && messagesData.items && messagesData.items.length > 0 ? messagesData.items[0] : null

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
        if (!app.hasCapability("schedule")) showSchedule(null);
        if (!app.hasCapability("grades")) gradesData = null;
        if (!app.hasCapability("messages")) messagesData = null;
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
                x: 10
                visible: page.loading || !page.stale
                textFormat: Text.PlainText
                text: page.loading ? Strings.loading : Format.updatedLabel(page.updatedAt)
                color: page.loading ? app.accentLight : app.subColor
                font.pixelSize: 11
            }

            Text {
                x: 10
                width: parent.width - 20
                visible: !page.canSchedule && !page.canGrades && !page.canMessages
                textFormat: Text.PlainText
                wrapMode: Text.Wrap
                text: Strings.nothingAllowed
                color: app.subColor
                font.pixelSize: 13
            }

            // ---- now / next card
            Rectangle {
                x: 8
                visible: page.canSchedule
                width: parent.width - 16
                height: nowCol.height + 24
                radius: 8
                color: app.cardColor
                border.width: 1
                border.color: app.accent

                Column {
                    id: nowCol
                    x: 12
                    y: 12
                    width: parent.width - 24
                    spacing: 4

                    Text {
                        textFormat: Text.PlainText
                        text: page.nowNextObj.item
                              ? (page.nowNextObj.isNow ? Strings.now : Strings.nextLesson)
                              : (page.scheduleError !== "" && !page.scheduleData ? Strings.noCurrentLesson
                                 : (page.day && page.day.known ? Strings.noMoreToday
                                    : (page.loading ? Strings.loading : Strings.noCurrentLesson)))
                        color: app.accentLight
                        font.pixelSize: 12
                        font.bold: true
                    }
                    Text {
                        width: parent.width
                        textFormat: Text.PlainText
                        wrapMode: Text.Wrap
                        maximumLineCount: 2
                        elide: Text.ElideRight
                        visible: text !== ""
                        text: page.nowNextObj.item ? (page.nowNextObj.item.title || "") : ""
                        color: app.textColor
                        font.pixelSize: 20
                        font.bold: true
                    }
                    Text {
                        width: parent.width
                        textFormat: Text.PlainText
                        wrapMode: Text.Wrap
                        visible: text !== ""
                        text: page.nowNextObj.item
                              ? Format.formatTimeRange(page.nowNextObj.item.start, page.nowNextObj.item.end)
                                + (page.nowNextObj.item.location ? " · " + page.nowNextObj.item.location : "")
                                + (page.nowNextObj.item.teachers && page.nowNextObj.item.teachers.length > 0
                                   ? " · " + page.nowNextObj.item.teachers.join(", ") : "")
                              : ""
                        color: app.subColor
                        font.pixelSize: 13
                    }
                }
            }

            Text {
                x: 10
                width: parent.width - 20
                height: Math.max(44, paintedHeight)
                verticalAlignment: Text.AlignVCenter
                visible: page.absenceText !== ""
                textFormat: Text.PlainText
                wrapMode: Text.Wrap
                text: page.absenceText
                color: app.warnColor
                font.pixelSize: 13
                MouseArea {
                    anchors.fill: parent
                    onClicked: app.openPage("InfoListPage.qml", { kind: "absences" })
                }
            }

            // ---- today's timetable
            Text {
                x: 10
                visible: page.canSchedule
                textFormat: Text.PlainText
                text: page.day ? Format.formatDateLong(page.day.date) : Strings.todaySchedule
                color: app.textColor
                font.pixelSize: 15
                font.bold: true
            }

            Text {
                x: 10
                width: parent.width - 20
                visible: page.scheduleError !== "" && !page.scheduleData
                textFormat: Text.PlainText
                wrapMode: Text.Wrap
                text: page.scheduleError
                color: app.testColor
                font.pixelSize: 13
            }
            Text {
                x: 10
                width: parent.width - 20
                visible: !!page.day && !page.day.known
                textFormat: Text.PlainText
                wrapMode: Text.Wrap
                text: Strings.unknownDay
                color: app.warnColor
                font.pixelSize: 13
            }
            Text {
                x: 10
                width: parent.width - 20
                visible: !!page.day && page.day.known && page.rows.length === 0
                textFormat: Text.PlainText
                wrapMode: Text.Wrap
                text: Strings.noLessons
                color: app.subColor
                font.pixelSize: 13
            }
            Repeater {
                model: page.rows
                delegate: ScheduleRow {
                    width: col.width
                    row: modelData
                }
            }

            // ---- latest grades
            Text {
                x: 10
                visible: page.canGrades
                textFormat: Text.PlainText
                text: Strings.latestGrades
                color: app.textColor
                font.pixelSize: 15
                font.bold: true
            }
            Text {
                x: 10
                width: parent.width - 20
                visible: page.gradesError !== "" && !page.gradesData
                textFormat: Text.PlainText
                wrapMode: Text.Wrap
                text: page.gradesError
                color: app.testColor
                font.pixelSize: 13
            }
            Text {
                x: 10
                visible: !!page.gradesData && page.latest.length === 0
                textFormat: Text.PlainText
                text: Strings.noGrades
                color: app.subColor
                font.pixelSize: 13
            }
            Repeater {
                model: page.latest
                delegate: Rectangle {
                    x: 8
                    width: col.width - 16
                    height: 58
                    radius: 6
                    color: app.cardColor
                    border.color: app.borderColor
                    border.width: 1
                    MouseArea {
                        anchors.fill: parent
                        onClicked: app.openTab("grades")
                    }
                    Text {
                        x: 10
                        y: 8
                        width: parent.width - 66
                        textFormat: Text.PlainText
                        elide: Text.ElideRight
                        text: modelData.subject || ""
                        color: app.textColor
                        font.pixelSize: 14
                        font.bold: true
                    }
                    Text {
                        x: 10
                        y: 28
                        width: parent.width - 66
                        textFormat: Text.PlainText
                        elide: Text.ElideRight
                        text: (modelData.description || Strings.catchUp) + " · " + Format.formatDateShort(modelData.date)
                        color: app.subColor
                        font.pixelSize: 11
                    }
                    Rectangle {
                        width: 48
                        height: 40
                        anchors.right: parent.right
                        anchors.rightMargin: 8
                        anchors.verticalCenter: parent.verticalCenter
                        radius: 6
                        color: !modelData.sufficient ? "#4A1F26" : "#173D2B"
                        Text {
                            anchors.centerIn: parent
                            textFormat: Text.PlainText
                            text: Format.gradeValue(modelData.value)
                            color: !modelData.sufficient ? app.testColor : app.successColor
                            font.pixelSize: 17
                            font.bold: true
                        }
                    }
                }
            }
            Chip {
                x: 8
                preferredWidth: col.width - 16
                visible: page.canGrades
                text: Strings.allGrades
                onClicked: app.openTab("grades")
            }

            // ---- unread messages
            Text {
                x: 10
                visible: page.canMessages
                textFormat: Text.PlainText
                text: Strings.tabMessages
                color: app.textColor
                font.pixelSize: 15
                font.bold: true
            }
            Rectangle {
                x: 8
                width: col.width - 16
                height: 60
                visible: page.canMessages
                radius: 6
                color: app.cardColor
                border.color: app.borderColor
                border.width: 1
                MouseArea {
                    anchors.fill: parent
                    onClicked: app.openTab("messages")
                }
                Text {
                    x: 10
                    y: 8
                    width: parent.width - 20
                    textFormat: Text.PlainText
                    elide: Text.ElideRight
                    text: page.messagesError !== "" && !page.messagesData
                          ? page.messagesError
                          : (page.messagesData ? Strings.unreadCount(page.unread) : Strings.loading)
                    color: page.unread > 0 ? app.accentLight : app.subColor
                    font.pixelSize: 14
                    font.bold: page.unread > 0
                }
                Text {
                    x: 10
                    y: 30
                    width: parent.width - 20
                    visible: !!page.latestMessage
                    textFormat: Text.PlainText
                    elide: Text.ElideRight
                    text: page.latestMessage ? page.latestMessage.subject || "" : ""
                    color: app.subColor
                    font.pixelSize: 12
                }
            }
        }
    }

    BusyIndicator {
        anchors.centerIn: parent
        visible: page.loading && !page.scheduleData && !page.gradesData && !page.messagesData
        running: visible
        z: 5
    }
}
