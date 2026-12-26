import QtQuick 1.1
import com.nokia.symbian 1.1
import "js/strings.js" as Strings

// The root after pairing: the five tab pages, and what shows when there is no account to show them for.
Page {
    id: home
    objectName: "home"
    property string title: Strings.appName

    property string currentTab: "today"
    property bool showLoading: !app.sessionLoaded && app.sessionError === ""
    property bool showOffline: !app.sessionLoaded && app.sessionError !== ""
    property bool showNoAccount: app.sessionLoaded && !app.account
    property bool showPages: app.sessionLoaded && !!app.account
    property bool needsLogin: !!app.account && app.account.state === "needs_login"

    function canShow(name) {
        if (name === "today" || name === "more") return true;
        return app.hasCapability(name);
    }

    function ensureTab() {
        if (!canShow(currentTab)) currentTab = "today";
    }

    function openTab(name) {
        currentTab = canShow(name) ? name : "today";
    }

    Connections {
        target: app
        onAccountChanged: home.ensureTab()
        onCapabilitiesChanged: home.ensureTab()
        onDataRevChanged: home.ensureTab()
    }

    // A tab comes up instead of jumping in. Lite mode leaves it out.
    onCurrentTabChanged: if (!app.liteMode) tabIn.restart()
    ParallelAnimation {     // gated by liteMode
        id: tabIn
        NumberAnimation { target: tabs; property: "opacity"; from: 0.2; to: 1; duration: 170 }      // gated by liteMode
        NumberAnimation { target: tabs; property: "y"; from: tabs.offset + 14; to: tabs.offset; duration: 170; easing.type: Easing.OutQuad }     // gated by liteMode
    }

    Rectangle { anchors.fill: parent; color: ui.page; z: -1 }

    Item {
        id: login
        width: parent.width
        height: home.needsLogin ? loginNotice.height + 16 : 0
        Notice {
            id: loginNotice
            y: 8
            text: home.needsLogin ? (app.openRelay ? Strings.authExpiredOpen : Strings.authExpired) : ""
            tappable: app.openRelay
            onClicked: app.openPage("SignInPage.qml", {})
        }
    }

    Item {
        id: tabs
        property int offset: login.height
        y: offset
        width: parent.width
        height: parent.height - offset
        visible: home.showPages

        TodayPage {
            id: todayPage
            objectName: "todayPage"
            anchors.fill: parent
            visible: home.currentTab === "today"
            active: home.showPages && visible
        }
        SchedulePage {
            objectName: "schedulePage"
            anchors.fill: parent
            visible: home.currentTab === "schedule" && app.hasCapability("schedule")
            active: home.showPages && home.currentTab === "schedule"
        }
        GradesPage {
            objectName: "gradesPage"
            anchors.fill: parent
            visible: home.currentTab === "grades" && app.hasCapability("grades")
            active: home.showPages && home.currentTab === "grades"
        }
        MessagesPage {
            objectName: "messagesPage"
            anchors.fill: parent
            visible: home.currentTab === "messages" && app.hasCapability("messages")
            active: home.showPages && home.currentTab === "messages"
        }
        MorePage {
            objectName: "morePage"
            anchors.fill: parent
            visible: home.currentTab === "more"
            active: home.showPages && home.currentTab === "more"
        }
    }

    BusyIndicator {
        anchors.centerIn: parent
        width: 48
        height: 48
        platformInverted: ui.light
        visible: home.showLoading
        running: visible
    }
    EmptyState {
        y: 120
        visible: home.showOffline
        icon: "relay"
        title: Strings.sessionOfflineTitle
        text: app.sessionError !== "" ? app.sessionError : Strings.sessionOfflineBody
        action: Strings.retry
        onClicked: app.loadSession(function () {})
    }
    Btn {
        x: 32
        y: parent.height - 72
        width: parent.width - 64
        visible: home.showOffline
        text: Strings.pairAgain
        onClicked: app.goSetup("")
    }
    EmptyState {
        y: 120
        visible: home.showNoAccount && !app.openRelay
        icon: "person"
        title: Strings.noAccountTitle
        text: Strings.noAccountBody
        action: Strings.retry
        onClicked: app.loadSession(function () {})
    }

    SignIn {
        objectName: "signIn"
        anchors.fill: parent
        visible: home.showNoAccount && app.openRelay
        active: visible
    }

    tools: ToolBarLayout {
        NavBar { current: home.currentTab; unread: todayPage.unread; alert: home.needsLogin; onChosen: home.openTab(name) }
    }
}
