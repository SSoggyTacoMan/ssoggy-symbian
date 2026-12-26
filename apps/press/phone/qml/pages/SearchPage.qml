// Search in everything the relay has.
import QtQuick 1.1
import com.nokia.symbian 1.1
import "../components"
import "../js/strings.js" as S
import "../js/theme.js" as T

Page {
    id: page
    property variant client
    property variant app
    property bool asked: false
    objectName: "search"

    function go() {
        if (input.text.replace(/\s+/g, "") === "")
            return;
        input.focus = false;
        asked = true;
        client.search(input.text);
    }
    Component.onDestruction: if (page.client) page.client.clearSearch()

    Rectangle { anchors.fill: parent; color: T.bg }
    Header { id: header; title: S.search }
    TextField {
        id: input
        anchors { left: parent.left; right: button.left; top: header.bottom; margins: T.pad }
        placeholderText: S.searchPlaceholder
        inputMethodHints: Qt.ImhNoPredictiveText
        Keys.onReturnPressed: page.go()
        Keys.onEnterPressed: page.go()
    }
    PushButton {
        id: button
        anchors { right: parent.right; rightMargin: T.pad; verticalCenter: input.verticalCenter }
        width: 92
        text: S.search
        onClicked: page.go()
    }
    EntryList {
        id: list
        anchors { left: parent.left; right: parent.right; top: input.bottom; topMargin: T.pad; bottom: parent.bottom }
        client: page.client
        app: page.app
        name: "search"
        model: page.client ? page.client.searchModel : null
    }
    PlainText {
        anchors.centerIn: list
        visible: page.asked && page.client.searchModel.count === 0
        text: page.client && page.client.searching ? S.loading : S.searchNothing
        color: T.text2
    }

    tools: ToolBarLayout {
        ToolButton { iconSource: "toolbar-back"; onClicked: page.app.pop() }
    }
}
