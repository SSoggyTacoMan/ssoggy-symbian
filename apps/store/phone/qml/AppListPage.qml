import QtQuick 1.1
import com.nokia.symbian 1.1
import "js/Catalog.js" as Catalog

Page {
    id: page
    orientationLock: PageOrientation.LockPortrait

    // Ticks once a minute so "checked 5 min ago" stays true while the page is open.
    property variant now: new Date().getTime()
    Timer {
        interval: 60000
        repeat: true
        running: page.status === PageStatus.Active
        onTriggered: page.now = new Date().getTime()
    }
    onStatusChanged: if (status === PageStatus.Active) now = new Date().getTime()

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
            visible: app.updates > 0 && !app.loading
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
            text: app.catalogError
                  + (app.rows.count > 0 && app.checkedAt > 0 ? "  Showing the list from " + Catalog.ago(app.checkedAt, page.now) + "." : "")
                  + "  Tap to retry."
            color: "white"
            wrapMode: Text.WordWrap
            font.family: platformStyle.fontFamilyRegular
            font.pixelSize: platformStyle.fontSizeSmall
        }
        MouseArea { anchors.fill: parent; onClicked: app.refresh() }
    }

    // The manager first: a newer Symstore may be needed to read the catalog at all (selfOnly).
    Rectangle {
        id: selfBanner
        anchors { left: parent.left; right: parent.right; top: problem.bottom }
        visible: app.selfUpdate || app.selfOnly
        height: visible ? selfText.paintedHeight + 2 * platformStyle.paddingMedium : 0
        color: "#2E7D32"
        Text {
            id: selfText
            anchors {
                left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter
                leftMargin: platformStyle.paddingLarge; rightMargin: platformStyle.paddingLarge
            }
            text: app.selfOnly
                  ? "The store has moved on: update Symstore to see the apps again. Tap to update."
                  : "A new Symstore is ready. Tap to update it first."
            color: "white"
            wrapMode: Text.WordWrap
            font.family: platformStyle.fontFamilyRegular
            font.pixelSize: platformStyle.fontSizeSmall
        }
        MouseArea {
            anchors.fill: parent
            onClicked: pageStack.push(Qt.resolvedUrl("AppDetailPage.qml"), { appId: config.selfId })
        }
    }

    // When the list was last checked, so an offline or stale list is visibly so.
    Text {
        id: checked
        anchors {
            left: parent.left; right: parent.right; top: selfBanner.bottom
            leftMargin: platformStyle.paddingLarge; rightMargin: platformStyle.paddingLarge
        }
        visible: app.checkedAt > 0 || app.fromBundle
        height: visible ? paintedHeight + platformStyle.paddingSmall * 2 : 0
        verticalAlignment: Text.AlignVCenter
        text: (app.loading ? "Checking… · " : (app.fromBundle ? "Came with Symstore · " : "Checked " + Catalog.ago(app.checkedAt, page.now) + " · "))
              + (app.release !== "" ? app.release : "")
        color: platformStyle.colorDisabledLight
        font.family: platformStyle.fontFamilyRegular
        font.pixelSize: platformStyle.fontSizeSmall
    }

    ListView {
        id: list
        anchors { left: parent.left; right: parent.right; top: checked.bottom; bottom: parent.bottom }
        clip: true
        model: app.rows
        delegate: ListItem {
            subItemIndicator: false
            onClicked: pageStack.push(Qt.resolvedUrl("AppDetailPage.qml"), { appId: model.appId })
            ListItemText { textFormat: Text.PlainText;  // remote string: never auto-detect rich text
                anchors { left: parent.paddingItem.left; right: pill.left; top: parent.paddingItem.top }
                role: "Title"
                text: model.name
            }
            ListItemText { textFormat: Text.PlainText;  // remote string: never auto-detect rich text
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
