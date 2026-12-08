// Search, Slack style: typing filters your conversations at once ("Jump to"); Enter or
// the Search row searches messages, and chips switch to people, channels or files.
import QtQuick 1.1
import com.nokia.symbian 1.1
import "js/theme.js" as T
import "js/util.js" as U

Page {
    id: page
    property variant client
    property variant app
    objectName: "search"
    orientationLock: PageOrientation.LockPortrait

    property alias field: input
    property string module: "messages"
    property bool searched: false          // results showing (vs. the jump list)
    property variant jump: []

    function refreshJump() { jump = client ? client.jumpList(input.text, 8) : []; }
    function submit() {
        if (U.trim(input.text) === "") return;
        searched = true;
        client.search(input.text, module);
        input.closeSoftwareInputPanel();
    }
    // Scoped search ("in:#general "): the cursor waits after it for the words.
    function prefill(q) {
        input.text = q;
        input.cursorPosition = q.length;
        refreshJump();
    }
    function setModule(m) {
        module = m;
        if (U.trim(input.text) !== "") submit();
    }
    function openResult(i) {
        var r = client.searchModel.get(i);
        if (r.cid === "") return;
        if (r.kind === "message" && r.threadTs !== "" && r.threadTs !== r.ts) app.openThread(r.cid, r.threadTs);
        else app.openChat(r.cid, r.kind === "message" ? r.ts : "");
    }

    tools: ToolBarLayout {
        ToolButton { platformInverted: T.isLight; iconSource: "toolbar-back"; onClicked: pageStack.pop() }
    }

    Component.onCompleted: refreshJump()
    onStatusChanged: if (status === PageStatus.Active && !searched) { input.forceActiveFocus(); }

    Rectangle { anchors.fill: parent; color: T.bg }

    // ---- search field on the aubergine strip ---------------------------------------------
    Rectangle {
        id: header
        width: parent.width
        height: 64
        color: T.aubergine
        z: 2
        Rectangle {
            x: T.pad; anchors.verticalCenter: parent.verticalCenter
            width: parent.width - 2 * T.pad
            height: 42
            radius: 8
            smooth: true
            color: "#5A2A5B"
            border.width: input.activeFocus ? 1 : 0
            border.color: "#B98BBA"
            Image {
                id: glass
                x: 10; anchors.verticalCenter: parent.verticalCenter
                width: 22; height: 22; sourceSize.width: 22; sourceSize.height: 22
                source: "images/tab-search-on.png"; opacity: 0.8; smooth: true
            }
            TextInput {
                id: input
                anchors.left: glass.right; anchors.leftMargin: 8
                anchors.right: clearBtn.left; anchors.rightMargin: 4
                anchors.verticalCenter: parent.verticalCenter
                color: "white"
                selectionColor: T.blue
                font.pixelSize: T.fontSmall + 1
                onTextChanged: { page.searched = false; page.refreshJump(); }
                Keys.onReturnPressed: page.submit()
                Keys.onEnterPressed: page.submit()
            }
            Text {
                anchors.left: input.left; anchors.verticalCenter: parent.verticalCenter
                visible: input.text === ""
                textFormat: Text.PlainText
                text: "Jump to or search…"
                color: "#E3CFE3"
                font.pixelSize: T.fontSmall + 1
            }
            MouseArea {
                anchors.fill: parent; z: -1
                onClicked: { input.forceActiveFocus(); input.openSoftwareInputPanel(); }
            }
            MouseArea {
                id: clearBtn
                visible: input.text !== ""
                anchors.right: parent.right
                width: visible ? 44 : 0; height: parent.height
                onClicked: { input.text = ""; input.forceActiveFocus(); }
                Image { anchors.centerIn: parent; width: 16; height: 16; sourceSize.width: 16; sourceSize.height: 16
                        source: "images/close.png"; smooth: true; opacity: 0.8 }
            }
        }
    }

    // ---- module chips (once searching) ----------------------------------------------------
    Row {
        id: chips
        visible: page.searched
        anchors.top: header.bottom; anchors.topMargin: visible ? 10 : 0
        x: T.pad
        height: visible ? 34 : 0
        spacing: 8
        Repeater {
            model: ListModel {
                ListElement { mid: "messages"; label: "Messages" }
                ListElement { mid: "people"; label: "People" }
                ListElement { mid: "channels"; label: "Channels" }
                ListElement { mid: "files"; label: "Files" }
            }
            delegate: Rectangle {
                property bool on: page.module === mid
                width: chipText.paintedWidth + 24
                height: 34; radius: 17
                smooth: true
                color: on ? T.textBright : (chipMouse.pressed ? T.pressed : T.bg)
                border.width: on ? 0 : 1
                border.color: T.lineStrong
                Text { id: chipText; anchors.centerIn: parent; textFormat: Text.PlainText; text: label
                       color: parent.on ? T.bg : T.text; font.pixelSize: T.fontTiny; font.bold: parent.on }
                MouseArea { id: chipMouse; anchors.fill: parent; anchors.margins: -4; onClicked: { page.app.tap(); page.setModule(mid); } }
            }
        }
    }

    // ---- jump list: conversations, plus "Search for …" ---------------------------------------
    Flickable {
        id: jumpFlick
        visible: !page.searched
        anchors.top: header.bottom
        anchors.bottom: parent.bottom
        width: parent.width
        contentHeight: jumpCol.height + 16
        clip: true
        Column {
            id: jumpCol
            width: parent.width
            SheetItem {
                visible: U.trim(input.text) !== ""
                icon: "images/search-dim.png"
                text: "Search for “" + input.text + "”"
                onClicked: page.submit()
            }
            SectionLabel { text: input.text === "" ? "Conversations" : "Jump to" }
            Repeater {
                model: page.jump
                delegate: Item {
                    width: jumpCol.width
                    height: 48
                    Rectangle { anchors.fill: parent; color: jm.pressed ? T.pressed : "transparent" }
                    Image {
                        visible: modelData.kind === "text" || modelData.kind === "private"
                        x: T.pad + 4; anchors.verticalCenter: parent.verticalCenter
                        width: 20; height: 20; sourceSize.width: 20; sourceSize.height: 20
                        source: modelData.kind === "private" ? "images/lock.png" : "images/hash.png"; smooth: true
                    }
                    Avatar {
                        visible: modelData.kind === "dm" || modelData.kind === "group"
                        x: T.pad + 2; anchors.verticalCenter: parent.verticalCenter
                        size: 26
                        square: modelData.kind === "group"
                        name: modelData.name
                        uid: modelData.id
                        source: modelData.kind === "dm" && modelData.icon !== "" && page.client ? page.client.avatarUrl(modelData.icon, 26) : ""
                        presence: modelData.kind === "dm" ? modelData.presence : ""
                    }
                    Text {
                        anchors.left: parent.left; anchors.leftMargin: T.pad + 38
                        anchors.right: parent.right; anchors.rightMargin: T.pad
                        anchors.verticalCenter: parent.verticalCenter
                        textFormat: Text.PlainText
                        text: modelData.name
                        elide: Text.ElideRight
                        color: modelData.unread ? T.textBright : T.text
                        font.pixelSize: T.fontNormal - 2
                        font.bold: modelData.unread
                    }
                    MouseArea { id: jm; anchors.fill: parent; onClicked: page.app.openChat(modelData.id, "") }
                }
            }
        }
    }

    // ---- results --------------------------------------------------------------------------
    ListView {
        id: results
        visible: page.searched
        anchors.top: chips.bottom; anchors.topMargin: 8
        anchors.bottom: parent.bottom
        width: parent.width
        clip: true
        model: page.client ? page.client.searchModel : null
        delegate: Item {
            width: results.width
            height: Math.max(64, resCol.height + 22)
            Rectangle { anchors.fill: parent; color: rm.pressed ? T.pressed : "transparent" }
            Avatar {
                id: resAvatar
                x: T.pad; y: 11
                size: 36
                visible: model.kind === "message" || model.kind === "person"
                name: model.kind === "person" ? model.name : model.author
                uid: model.user
                source: model.avatar !== "" && page.client ? page.client.avatarUrl(model.avatar, 36) : ""
            }
            Rectangle {
                visible: model.kind === "channel" || model.kind === "file"
                x: T.pad; y: 11
                width: 36; height: 36; radius: 8
                smooth: true
                color: model.kind === "file" ? T.blue : T.elevated
                Image { visible: model.kind === "channel"; anchors.centerIn: parent; width: 20; height: 20
                        sourceSize.width: 20; sourceSize.height: 20; source: T.icon("hash-on"); smooth: true }
                Text { visible: model.kind === "file"; anchors.centerIn: parent; textFormat: Text.PlainText
                       text: "FILE"; color: "white"; font.pixelSize: 10; font.bold: true }
            }
            Column {
                id: resCol
                anchors.left: parent.left; anchors.leftMargin: T.pad + 48
                anchors.right: parent.right; anchors.rightMargin: T.pad
                y: 11
                spacing: 2
                Item {
                    width: parent.width
                    height: resTitle.height
                    Text {
                        id: resTitle
                        width: parent.width - resTime.width - 8
                        textFormat: Text.PlainText
                        text: model.kind === "message" ? model.author : model.name
                        elide: Text.ElideRight
                        color: T.textBright
                        font.pixelSize: T.fontSmall
                        font.bold: true
                    }
                    Text {
                        id: resTime
                        anchors.right: parent.right
                        anchors.baseline: resTitle.baseline
                        textFormat: Text.PlainText
                        text: model.kind === "message" ? U.shortTime(model.ts) : model.size
                        color: T.text3
                        font.pixelSize: T.fontTiny - 2
                    }
                }
                Text {
                    visible: model.kind === "message" && model.where !== ""
                    width: parent.width
                    textFormat: Text.PlainText
                    text: model.where
                    elide: Text.ElideRight
                    color: T.text2
                    font.pixelSize: T.fontTiny - 2
                }
                Text {
                    visible: model.text !== ""
                    width: parent.width
                    textFormat: Text.PlainText
                    text: model.text
                    wrapMode: Text.Wrap
                    maximumLineCount: 3
                    elide: Text.ElideRight
                    color: T.text
                    font.pixelSize: T.fontTiny + 1
                }
            }
            Rectangle { anchors.bottom: parent.bottom; x: T.pad + 48; width: parent.width - x; height: 1; color: T.line }
            MouseArea { id: rm; anchors.fill: parent; onClicked: page.openResult(index) }
        }
    }
    ScrollDecorator { platformInverted: T.isLight; flickableItem: results; visible: results.visible }

    BusyIndicator {
        platformInverted: T.isLight
        anchors.centerIn: results
        visible: page.searched && page.client && page.client.searchLoading
        running: visible
    }
    EmptyState {
        anchors.centerIn: results
        visible: page.searched && page.client && !page.client.searchLoading && results.count === 0
        title: page.client && page.client.searchFailed ? "Search didn't work" : "No results"
        text: page.client && page.client.searchFailed ? "Check the connection and try again."
              : "Nothing matches “" + page.client.searchQuery + "”. Try other words, or another tab."
        action: page.client && page.client.searchFailed ? "Try again" : ""
        onActionClicked: page.submit()
    }
}
