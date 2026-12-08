import QtQuick 1.1
import com.nokia.symbian 1.1

Page {
    id: page
    orientationLock: PageOrientation.LockPortrait

    tools: ToolBarLayout {
        ToolButton {
            iconSource: "toolbar-back"
            onClicked: Qt.quit()
        }
        ToolButton {
            iconSource: "toolbar-refresh"
            enabled: !app.loading
            onClicked: app.refresh()
        }
        ToolButton {
            iconSource: "toolbar-settings"
            onClicked: pageStack.push(Qt.resolvedUrl("SettingsPage.qml"))
        }
    }

    Rectangle {
        id: header
        anchors { left: parent.left; right: parent.right; top: parent.top }
        height: 52
        color: Qt.rgba(1, 1, 1, 0.06)
        Text {
            anchors { left: parent.left; leftMargin: platformStyle.paddingLarge; verticalCenter: parent.verticalCenter }
            text: "Symstore"
            color: platformStyle.colorNormalLight
            font.family: platformStyle.fontFamilyRegular
            font.pixelSize: platformStyle.fontSizeLarge + 4
            font.bold: true
        }
        Text {
            anchors { right: parent.right; rightMargin: platformStyle.paddingLarge; verticalCenter: parent.verticalCenter }
            visible: app.updates > 0
            text: app.updates === 1 ? "1 update" : app.updates + " updates"
            color: "#6DBF73"
            font.family: platformStyle.fontFamilyRegular
            font.pixelSize: platformStyle.fontSizeMedium
            font.bold: true
        }
        BusyIndicator {
            anchors { right: parent.right; rightMargin: platformStyle.paddingLarge; verticalCenter: parent.verticalCenter }
            visible: app.loading
            running: app.loading
        }
        Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Qt.rgba(1, 1, 1, 0.12) }
    }

    // Why the list is empty or stale: tap to try again.
    Rectangle {
        id: problem
        anchors { left: parent.left; right: parent.right; top: header.bottom }
        visible: app.catalogError !== ""
        height: visible ? errorText.paintedHeight + 2 * platformStyle.paddingMedium : 0
        color: "#B3261E"
        Text {
            id: errorText
            anchors {
                left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter
                leftMargin: platformStyle.paddingLarge; rightMargin: platformStyle.paddingLarge
            }
            text: app.catalogError + "  Tap to retry."
            color: "white"
            wrapMode: Text.WordWrap
            font.family: platformStyle.fontFamilyRegular
            font.pixelSize: platformStyle.fontSizeSmall
        }
        MouseArea { anchors.fill: parent; onClicked: app.refresh() }
    }

    ListView {
        id: list
        anchors { left: parent.left; right: parent.right; top: problem.bottom; bottom: parent.bottom }
        clip: true
        model: app.rows
        delegate: ListItem {
            subItemIndicator: false
            onClicked: pageStack.push(Qt.resolvedUrl("AppDetailPage.qml"), { appId: model.appId })
            ListItemText {
                anchors { left: parent.paddingItem.left; right: pill.left; top: parent.paddingItem.top }
                role: "Title"
                text: model.name
            }
            ListItemText {
                anchors { left: parent.paddingItem.left; right: pill.left; bottom: parent.paddingItem.bottom }
                role: "SubTitle"
                text: model.detail
            }
            StatusPill {
                id: pill
                anchors { right: parent.paddingItem.right; verticalCenter: parent.verticalCenter }
                kind: model.appState
                text: model.label
            }
        }
    }

    // Before the first successful load.
    Column {
        anchors.centerIn: parent
        spacing: platformStyle.paddingMedium
        visible: app.rows.count === 0 && !app.loading && app.catalogError === ""
        Label {
            anchors.horizontalCenter: parent.horizontalCenter
            text: "Nothing loaded yet"
        }
        Button {
            anchors.horizontalCenter: parent.horizontalCenter
            text: "Check for apps"
            onClicked: app.refresh()
        }
    }

    Text {
        anchors { left: parent.left; right: parent.right; bottom: parent.bottom; margins: platformStyle.paddingLarge }
        visible: app.skippedNote !== ""
        text: app.skippedNote
        color: platformStyle.colorDisabledLight
        horizontalAlignment: Text.AlignHCenter
        font.family: platformStyle.fontFamilyRegular
        font.pixelSize: platformStyle.fontSizeSmall
    }
}
