import QtQuick 1.1
import com.nokia.symbian 1.1
import "js/format.js" as Format
import "js/strings.js" as Strings

// Meer: account, child switcher for parents, relay, Lite mode, refresh and uncouple.
Item {
    id: page
    property bool active: false

    function childSelected(id, index) {
        if (app.childId !== "") return app.childId === id;
        return index === 0;
    }

    function schoolLists() {
        var all = [{ kind: "assignments", title: Strings.assignmentsTitle }, { kind: "studies", title: Strings.studiesTitle },
                   { kind: "activities", title: Strings.activitiesTitle }, { kind: "absences", title: Strings.absencesTitle }];
        var out = [];
        for (var i = 0; i < all.length; i++) {
            if (app.hasCapability(all[i].kind)) out.push(all[i]);
        }
        return out;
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

            Text {
                x: 12
                textFormat: Text.PlainText
                text: Strings.accountTitle
                color: app.textColor
                font.pixelSize: 15
                font.bold: true
            }

            Rectangle {
                x: 8
                width: col.width - 16
                height: accountCol.height + 24
                radius: 8
                color: app.cardColor
                border.color: app.account && app.account.state === "needs_login" ? app.warnColor : app.borderColor
                border.width: 1

                Column {
                    id: accountCol
                    x: 12
                    y: 12
                    width: parent.width - 24
                    spacing: 5

                    Text {
                        width: parent.width
                        textFormat: Text.PlainText
                        elide: Text.ElideRight
                        text: app.account ? (app.account.name || "—") : "—"
                        color: app.textColor
                        font.pixelSize: 18
                        font.bold: true
                    }
                    Text {
                        width: parent.width
                        textFormat: Text.PlainText
                        elide: Text.ElideRight
                        text: Strings.accountSchool + ": " + (app.account ? (app.account.school || "—") : "—")
                        color: app.subColor
                        font.pixelSize: 12
                    }
                    Text {
                        width: parent.width
                        textFormat: Text.PlainText
                        wrapMode: Text.Wrap
                        text: Strings.accountState + ": "
                              + (app.account && app.account.state === "needs_login" ? Strings.accountNeedsLogin : Strings.accountOk)
                              + (app.demo ? " · " + Strings.demoBadge : "")
                        color: app.account && app.account.state === "needs_login" ? app.warnColor : app.subColor
                        font.pixelSize: 12
                    }
                }
            }

            Text {
                x: 12
                visible: app.kids.length > 1
                textFormat: Text.PlainText
                text: Strings.childLabel
                color: app.textColor
                font.pixelSize: 15
                font.bold: true
            }
            Flickable {
                visible: app.kids.length > 1
                width: parent.width
                height: 52
                contentWidth: childRow.width + 16
                contentHeight: 52
                clip: true
                Row {
                    id: childRow
                    x: 8
                    y: 4
                    spacing: 6
                    Repeater {
                        model: app.kids
                        delegate: Chip {
                            text: modelData.name || modelData.id
                            preferredWidth: Math.min(200, (modelData.name ? modelData.name.length : 4) * 8 + 28)
                            selected: page.childSelected(modelData.id, index)
                            onClicked: app.setChild(modelData.id)
                        }
                    }
                }
            }
            Text {
                x: 12
                width: parent.width - 24
                visible: app.kids.length === 1
                textFormat: Text.PlainText
                wrapMode: Text.Wrap
                text: Strings.childLabel + ": " + (app.kids.length > 0 ? app.kids[0].name : "")
                color: app.subColor
                font.pixelSize: 12
            }

            Text {
                x: 12
                visible: schoolColumn.height > 0
                textFormat: Text.PlainText
                text: Strings.schoolTitle
                color: app.textColor
                font.pixelSize: 15
                font.bold: true
            }
            Column {
                id: schoolColumn
                x: 8
                spacing: 6
                Repeater {
                    model: page.schoolLists()
                    delegate: Chip {
                        preferredWidth: col.width - 16
                        text: modelData.title
                        onClicked: app.openPage("InfoListPage.qml", { kind: modelData.kind })
                    }
                }
            }

            Text {
                x: 12
                textFormat: Text.PlainText
                text: Strings.relayTitle
                color: app.textColor
                font.pixelSize: 15
                font.bold: true
            }
            Rectangle {
                x: 8
                width: col.width - 16
                height: relayCol.height + 24
                radius: 8
                color: app.cardColor
                border.color: app.borderColor
                border.width: 1

                Column {
                    id: relayCol
                    x: 12
                    y: 12
                    width: parent.width - 24
                    spacing: 5
                    Text {
                        width: parent.width
                        textFormat: Text.PlainText
                        elide: Text.ElideRight
                        text: Strings.relayAddress + ": " + app.baseUrl
                        color: app.textColor
                        font.pixelSize: 13
                    }
                    Text {
                        width: parent.width
                        textFormat: Text.PlainText
                        text: Strings.relayDemo + ": " + (app.demo ? Strings.yes : Strings.no)
                        color: app.subColor
                        font.pixelSize: 12
                    }
                }
            }
            Chip {
                x: 8
                preferredWidth: col.width - 16
                text: Strings.pairAgain
                onClicked: relayDialog.open()
            }

            Text {
                x: 12
                textFormat: Text.PlainText
                text: Strings.settingsTitle
                color: app.textColor
                font.pixelSize: 15
                font.bold: true
            }
            Rectangle {
                x: 8
                width: col.width - 16
                height: 64
                radius: 8
                color: app.cardColor
                border.color: app.borderColor
                border.width: 1
                Text {
                    x: 12
                    y: 12
                    width: parent.width - 86
                    textFormat: Text.PlainText
                    wrapMode: Text.Wrap
                    text: Strings.liteMode + "\n" + Strings.liteHint
                    color: app.textColor
                    font.pixelSize: 13
                }
                Switch {
                    id: liteSwitch
                    anchors { right: parent.right; rightMargin: 12; verticalCenter: parent.verticalCenter }
                    checked: app.liteMode
                    onClicked: app.setLiteMode(liteSwitch.checked)
                }
            }

            Chip {
                x: 8
                preferredWidth: col.width - 16
                strong: true
                text: Strings.refreshAll
                onClicked: app.manualRefresh()
            }
            Chip {
                x: 8
                preferredWidth: col.width - 16
                danger: true
                text: Strings.unpairButton
                onClicked: unpairDialog.open()
            }
            Chip {
                x: 8
                preferredWidth: col.width - 16
                text: Strings.quitApp
                onClicked: Qt.quit()
            }

            Text {
                x: 12
                textFormat: Text.PlainText
                text: Strings.aboutTitle
                color: app.textColor
                font.pixelSize: 15
                font.bold: true
            }
            Text {
                x: 12
                width: parent.width - 24
                textFormat: Text.PlainText
                wrapMode: Text.Wrap
                text: Strings.aboutVersion + app.appVersionText + "\n" + Strings.aboutBody + "\n" + Strings.attachmentsFolder
                color: app.subColor
                font.pixelSize: 12
            }
        }
    }

    QueryDialog {
        id: unpairDialog
        titleText: Strings.unpairTitle
        message: Strings.unpairBody
        acceptButtonText: Strings.unpairButton
        rejectButtonText: Strings.cancel
        platformInverted: false
        onAccepted: app.unpairDevice()
    }

    QueryDialog {
        id: relayDialog
        titleText: Strings.pairAgain
        message: Strings.unpairBody
        acceptButtonText: Strings.unpairButton
        rejectButtonText: Strings.cancel
        platformInverted: false
        onAccepted: app.unpairDevice()
    }
}
