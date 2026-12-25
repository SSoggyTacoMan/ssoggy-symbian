import QtQuick 1.1
import com.nokia.symbian 1.1
import "js/strings.js" as Strings

// The root after pairing: header, five bottom tabs (capability-aware) and the tab pages.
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

    function tabTitle(name) {
        if (name === "schedule") return Strings.tabSchedule;
        if (name === "grades") return Strings.tabGrades;
        if (name === "messages") return Strings.tabMessages;
        if (name === "more") return Strings.tabMore;
        return Strings.tabToday;
    }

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

    Rectangle { anchors.fill: parent; color: app.pageColor; z: -1 }

    Rectangle {
        id: header
        width: parent.width
        height: 50
        color: app.headerColor

        Text {
            x: 12
            y: 5
            width: parent.width - 100
            textFormat: Text.PlainText
            elide: Text.ElideRight
            text: home.tabTitle(home.currentTab)
            color: app.textColor
            font.pixelSize: 18
            font.bold: true
        }
        Text {
            x: 12
            y: 28
            width: parent.width - 100
            textFormat: Text.PlainText
            elide: Text.ElideRight
            text: app.account
                  ? (app.account.name || "") + (app.demo ? " · " + Strings.demoBadge : "")
                  : Strings.appName
            color: app.subColor
            font.pixelSize: 10
        }
        Item {
            x: parent.width - 92
            y: 3
            width: 84
            height: 44
            visible: home.showPages
            Text {
                anchors.centerIn: parent
                textFormat: Text.PlainText
                text: Strings.refresh
                color: app.accentLight
                font.pixelSize: 13
                font.bold: true
            }
            MouseArea {
                anchors.fill: parent
                onClicked: app.manualRefresh()
            }
        }
    }

    Rectangle {
        id: globalBanner
        anchors.top: header.bottom
        width: parent.width
        height: visible ? bannerText.height + 12 : 0
        visible: home.needsLogin || (app.sessionLoaded && app.sessionError !== "")
        color: "#3A2B10"

        Text {
            id: bannerText
            x: 10
            y: 6
            width: parent.width - 20
            textFormat: Text.PlainText
            wrapMode: Text.Wrap
            text: home.needsLogin ? Strings.authExpired : Strings.globalOffline
            color: app.warnColor
            font.pixelSize: 12
        }
    }

    Item {
        id: contentArea
        anchors { top: globalBanner.bottom; left: parent.left; right: parent.right; bottom: parent.bottom }

        TodayPage {
            objectName: "todayPage"
            anchors.fill: parent
            visible: home.showPages && home.currentTab === "today"
            active: home.showPages && home.currentTab === "today"
        }
        SchedulePage {
            objectName: "schedulePage"
            anchors.fill: parent
            visible: home.showPages && home.currentTab === "schedule" && app.hasCapability("schedule")
            active: home.showPages && home.currentTab === "schedule"
        }
        GradesPage {
            objectName: "gradesPage"
            anchors.fill: parent
            visible: home.showPages && home.currentTab === "grades" && app.hasCapability("grades")
            active: home.showPages && home.currentTab === "grades"
        }
        MessagesPage {
            objectName: "messagesPage"
            anchors.fill: parent
            visible: home.showPages && home.currentTab === "messages" && app.hasCapability("messages")
            active: home.showPages && home.currentTab === "messages"
        }
        MorePage {
            objectName: "morePage"
            anchors.fill: parent
            visible: home.showPages && home.currentTab === "more"
            active: home.showPages && home.currentTab === "more"
        }

        // ---- full-screen states before the account is ready
        Item {
            anchors.fill: parent
            visible: home.showLoading
            BusyIndicator {
                anchors.centerIn: parent
                running: home.showLoading
            }
        }

        Item {
            anchors.fill: parent
            visible: home.showOffline
            Column {
                anchors.centerIn: parent
                width: parent.width - 48
                spacing: 12
                Text {
                    width: parent.width
                    horizontalAlignment: Text.AlignHCenter
                    textFormat: Text.PlainText
                    wrapMode: Text.Wrap
                    text: Strings.sessionOfflineTitle
                    color: app.textColor
                    font.pixelSize: 19
                    font.bold: true
                }
                Text {
                    width: parent.width
                    horizontalAlignment: Text.AlignHCenter
                    textFormat: Text.PlainText
                    wrapMode: Text.Wrap
                    text: app.sessionError !== "" ? app.sessionError : Strings.sessionOfflineBody
                    color: app.subColor
                    font.pixelSize: 13
                }
                Chip {
                    anchors.horizontalCenter: parent.horizontalCenter
                    preferredWidth: 210
                    text: Strings.retry
                    onClicked: app.loadSession(function () {})
                }
                Chip {
                    anchors.horizontalCenter: parent.horizontalCenter
                    preferredWidth: 240
                    text: Strings.pairAgain
                    onClicked: app.goSetup("")
                }
            }
        }

        Item {
            anchors.fill: parent
            visible: home.showNoAccount
            Column {
                anchors.centerIn: parent
                width: parent.width - 48
                spacing: 12
                Text {
                    width: parent.width
                    horizontalAlignment: Text.AlignHCenter
                    textFormat: Text.PlainText
                    wrapMode: Text.Wrap
                    text: Strings.noAccountTitle
                    color: app.textColor
                    font.pixelSize: 19
                    font.bold: true
                }
                Text {
                    width: parent.width
                    horizontalAlignment: Text.AlignHCenter
                    textFormat: Text.PlainText
                    wrapMode: Text.Wrap
                    text: Strings.noAccountBody
                    color: app.subColor
                    font.pixelSize: 13
                }
                Chip {
                    anchors.horizontalCenter: parent.horizontalCenter
                    preferredWidth: 210
                    text: Strings.retry
                    onClicked: app.loadSession(function () {})
                }
            }
        }
    }

    tools: ToolBarLayout {
        NavTab {
            label: Strings.tabToday
            on: home.currentTab === "today"
            onClicked: home.openTab("today")
        }
        NavTab {
            visible: app.hasCapability("schedule")
            label: Strings.tabSchedule
            on: home.currentTab === "schedule"
            onClicked: home.openTab("schedule")
        }
        NavTab {
            visible: app.hasCapability("grades")
            label: Strings.tabGrades
            on: home.currentTab === "grades"
            onClicked: home.openTab("grades")
        }
        NavTab {
            visible: app.hasCapability("messages")
            label: Strings.tabMessages
            on: home.currentTab === "messages"
            onClicked: home.openTab("messages")
        }
        NavTab {
            label: Strings.tabMore
            on: home.currentTab === "more"
            dot: home.needsLogin
            onClicked: home.openTab("more")
        }
    }
}
