import QtQuick 1.1
import "js/strings.js" as Strings

// The five tabs. One item in Belle's toolbar, because that also leaves room for hidden ones: a school can
// switch a tab off, and then the others share the width.
Item {
    id: bar
    property string current: ""
    property int unread: 0
    property bool alert: false
    property int shown: 2 + (app.hasCapability("schedule") ? 1 : 0) + (app.hasCapability("grades") ? 1 : 0)
                        + (app.hasCapability("messages") ? 1 : 0)
    property int each: Math.floor(360 / shown)
    signal chosen(string name)
    implicitWidth: 360          // Belle's ToolBarLayout goes by these, not by width
    implicitHeight: 52
    width: 360
    height: 52

    Row {
        NavTab { width: bar.each; icon: "today"; label: Strings.tabToday; on: bar.current === "today"; onClicked: bar.chosen("today") }
        NavTab {
            width: bar.each
            visible: app.hasCapability("schedule")
            icon: "calendar"
            label: Strings.tabSchedule
            on: bar.current === "schedule"
            onClicked: bar.chosen("schedule")
        }
        NavTab {
            width: bar.each
            visible: app.hasCapability("grades")
            icon: "grades"
            label: Strings.tabGrades
            on: bar.current === "grades"
            onClicked: bar.chosen("grades")
        }
        NavTab {
            width: bar.each
            visible: app.hasCapability("messages")
            icon: "mail"
            label: Strings.tabMessages
            count: bar.unread
            on: bar.current === "messages"
            onClicked: bar.chosen("messages")
        }
        NavTab { width: bar.each; icon: "more"; label: Strings.tabMore; alert: bar.alert; on: bar.current === "more"; onClicked: bar.chosen("more") }
    }
}
