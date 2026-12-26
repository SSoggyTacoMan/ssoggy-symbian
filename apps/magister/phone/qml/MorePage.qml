import QtQuick 1.1
import com.nokia.symbian 1.1
import "js/format.js" as Format
import "js/strings.js" as Strings

// Meer: account, child switcher for parents, relay, Lite mode, refresh and uncouple.
Item {
    id: page
    property bool active: false
    property bool needsLogin: !!app.account && app.account.state === "needs_login"
    property variant lists: schoolLists()

    function childSelected(id, index) {
        if (app.childId !== "") return app.childId === id;
        return index === 0;
    }

    function schoolLists() {
        var all = [{ kind: "assignments", icon: "task", title: Strings.assignmentsTitle }, { kind: "studies", icon: "book", title: Strings.studiesTitle },
                   { kind: "activities", icon: "flag", title: Strings.activitiesTitle }, { kind: "absences", icon: "absent", title: Strings.absencesTitle }];
        var out = [];
        for (var i = 0; i < all.length; i++) {
            if (app.hasCapability(all[i].kind)) out.push(all[i]);
        }
        return out;
    }

    PageHeader { id: header; title: Strings.tabMore; stale: app.relayOffline }

    Flickable {
        anchors { top: header.bottom; left: parent.left; right: parent.right; bottom: parent.bottom }
        contentWidth: width
        contentHeight: col.height + 20
        clip: true

        Column {
            id: col
            width: parent.width

            // ---- who
            Box {
                x: ui.margin
                width: parent.width - 2 * ui.margin
                height: 76
                radius: ui.radius
                color: ui.card
                Avatar { x: ui.pad; anchors.verticalCenter: parent.verticalCenter; width: 48; name: app.account ? app.account.name || "" : ""; strong: true }
                Column {
                    x: 76
                    width: parent.width - x - ui.pad
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: 2
                    Txt { width: parent.width; text: app.account ? app.account.name || "" : ""; font.pixelSize: ui.strong; font.bold: true }
                    Txt {
                        width: parent.width
                        text: page.needsLogin ? Strings.accountNeedsLogin
                              : (app.demo ? Strings.demoBadge : (app.account ? app.account.school || "" : ""))
                        color: page.needsLogin ? ui.warn : ui.sub
                        font.pixelSize: ui.small
                    }
                }
            }
            Flickable {
                visible: app.kids.length > 1
                width: parent.width
                height: 60
                contentWidth: childRow.width + 2 * ui.margin
                contentHeight: 60
                Row {
                    id: childRow
                    x: ui.margin
                    y: 10
                    spacing: ui.gap
                    Repeater {
                        model: app.kids
                        delegate: Chip {
                            text: modelData.name || modelData.id
                            selected: page.childSelected(modelData.id, index)
                            onClicked: app.setChild(modelData.id)
                        }
                    }
                }
            }

            Section { visible: page.lists.length > 0; text: Strings.schoolTitle }
            Repeater {
                model: page.lists
                delegate: ListRow {
                    icon: modelData.icon
                    title: modelData.title
                    chevron: true
                    first: index === 0
                    last: index === page.lists.length - 1
                    onClicked: app.openPage("InfoListPage.qml", { kind: modelData.kind })
                }
            }

            Section { text: Strings.settingsTitle }
            ListRow {
                icon: "theme"
                title: Strings.lightTheme
                last: false
                onClicked: app.setLight(!ui.light)
                Switch { platformInverted: ui.light; checked: ui.light; onClicked: app.setLight(checked) }
            }
            ListRow {
                icon: "motion"
                title: Strings.motion
                first: false
                last: false
                onClicked: app.setLiteMode(!app.liteMode)
                Switch { platformInverted: ui.light; checked: !app.liteMode; onClicked: app.setLiteMode(!checked) }
            }
            ListRow { icon: "refresh"; title: Strings.refreshAll; first: false; onClicked: app.manualRefresh() }

            Section { text: Strings.phoneTitle }
            ListRow {
                icon: "relay"
                title: Strings.pairAgain
                sub: app.baseUrl.replace(/^https?:\/\//, "")
                chevron: true
                last: false
                onClicked: relayDialog.open()
            }
            ListRow { icon: "leave"; title: Strings.unpairLong; tone: "bad"; first: false; last: false; onClicked: unpairDialog.open() }
            ListRow { icon: "power"; title: Strings.quitApp; first: false; onClicked: Qt.quit() }

            Par {
                x: ui.margin
                width: parent.width - 2 * ui.margin
                height: paintedHeight + 24
                verticalAlignment: Text.AlignBottom
                horizontalAlignment: Text.AlignHCenter
                text: Strings.aboutVersion + app.appVersionText + "\n" + Strings.aboutBody + "\n" + Strings.attachmentsFolder
                color: ui.faint
                font.pixelSize: ui.tiny
            }
        }
    }

    QueryDialog {
        id: unpairDialog
        titleText: Strings.unpairTitle
        message: app.openRelay ? Strings.unpairBodyOpen : Strings.unpairBody
        acceptButtonText: Strings.unpairButton
        rejectButtonText: Strings.cancel
        platformInverted: ui.light
        onAccepted: app.unpairDevice()
    }
    QueryDialog {
        id: relayDialog
        titleText: Strings.pairAgain
        message: app.openRelay ? Strings.unpairBodyOpen : Strings.unpairBody
        acceptButtonText: Strings.unpairButton
        rejectButtonText: Strings.cancel
        platformInverted: ui.light
        onAccepted: app.unpairDevice()
    }
}
