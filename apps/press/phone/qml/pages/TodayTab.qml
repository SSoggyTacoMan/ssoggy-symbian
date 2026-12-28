// Vandaag: the newest articles of all feeds, unread ones or everything from today.
import QtQuick 1.1
import "../components"
import "../js/format.js" as F
import "../js/strings.js" as S
import "../js/theme.js" as T

Item {
    id: tab
    property variant client
    property variant app
    property bool ready: client ? true : false
    property bool empty: ready && client.viewModel.count === 0
    // A new relay has no feeds yet: offer the Dutch bundle right here, straight after pairing.
    property bool fresh: ready && client.feedCount === 0 && !client.offline
    property variant bundle: fresh && client.presets.length > 0 && client.presets[0].missing > 0 ? client.presets[0] : null

    function toTop() { list.positionViewAtBeginning(); }
    function status() {
        if (!ready)
            return "";
        if (client.presetAll > 0)
            return S.presetBusy(client.presetDone, client.presetAll);
        var text = client.refreshing ? S.refreshing : F.updated(client.updatedAt, new Date().getTime(), S.updatedAt, S.updatedOn);
        return client.offline ? S.offline + (text ? " — " + text : "") : text;
    }

    Header {
        id: header
        title: S.tabToday
        detail: tab.status()
        room: 96
        onClicked: tab.toTop()
        IconButton {
            anchors { right: read.left; verticalCenter: parent.verticalCenter }
            icon: "refresh.png"
            enabled: tab.ready && !tab.client.refreshing
            onClicked: tab.client.sync(true)
        }
        IconButton {
            id: read
            anchors { right: parent.right; rightMargin: 4; verticalCenter: parent.verticalCenter }
            icon: "all-read.png"
            enabled: tab.ready && !tab.empty
            onClicked: tab.app.confirm(S.allRead, S.allReadAsk, S.yes, function () { tab.client.markAll(tab.client.view); })
        }
    }

    Row {
        id: views
        anchors { left: parent.left; right: parent.right; top: header.bottom }
        height: 48
        Repeater {
            model: [{ name: "unread", label: S.unreadView }, { name: "today", label: S.todayView }]
            Rectangle {
                property bool current: tab.ready && tab.client.view === modelData.name
                width: views.width / 2
                height: views.height
                color: T.bar
                PlainText { anchors.centerIn: parent; text: modelData.label; color: parent.current ? T.text : T.text3; font.pixelSize: T.small }
                Rectangle { visible: parent.current; anchors.bottom: parent.bottom; width: parent.width; height: 3; color: T.accent }
                MouseArea { anchors.fill: parent; onClicked: { tab.client.setView(modelData.name); tab.toTop(); } }
            }
        }
    }

    // "3 nieuwe artikelen": the list doesn't jump while someone reads it.
    Rectangle {
        id: banner
        property bool shown: tab.ready && tab.client.newCount > 0 && !tab.client.loading
        anchors { left: parent.left; right: parent.right; top: views.bottom }
        height: shown ? 48 : 0
        visible: height > 0
        clip: true
        color: bannerMouse.pressed ? T.accentDeep : T.accent
        Behavior on height { enabled: tab.ready && !tab.client.liteMode; NumberAnimation { duration: 180 } }
        PlainText { anchors.centerIn: parent; text: S.newEntries(tab.ready ? tab.client.newCount : 0); color: "#1A0E05"; font.pixelSize: T.small; font.bold: true }
        MouseArea { id: bannerMouse; anchors.fill: parent; onClicked: { tab.toTop(); tab.client.loadView(); } }
    }

    EntryList {
        id: list
        anchors { left: parent.left; right: parent.right; top: banner.bottom; bottom: parent.bottom }
        client: tab.client
        app: tab.app
        name: tab.ready ? tab.client.view : "unread"
        model: tab.ready ? tab.client.viewModel : null
        onAtYBeginningChanged: if (tab.ready) tab.client.listAtTop = atYBeginning
    }

    EmptyState {
        anchors.centerIn: list
        visible: tab.empty && !tab.client.loading
        title: !tab.ready ? "" : tab.client.offline ? S.offlineEmpty : tab.client.feedCount === 0 ? S.noFeeds
               : tab.client.fetching ? S.firstFetch : tab.client.view === "today" ? S.noToday : S.noUnread
        text: !tab.ready ? "" : tab.client.offline ? S.offlineEmptyText : tab.client.feedCount === 0 ? S.noFeedsText
              : tab.client.fetching ? S.firstFetchText : S.noUnreadText
        action: !tab.ready ? "" : tab.client.offline ? S.tryAgain : tab.bundle ? S.addDutch : tab.fresh ? S.addFeed : ""
        secondary: tab.bundle ? S.addFeed : ""
        onClicked: {
            if (tab.client.offline)
                tab.client.sync(false);
            else if (tab.bundle)
                tab.client.installPreset(tab.bundle.id);
            else
                tab.app.openTab("feeds");
        }
        onSecondaryClicked: tab.app.openTab("feeds")
    }
    PlainText { anchors.centerIn: list; visible: tab.empty && tab.client.loading; text: S.loading; color: T.text2 }
}
