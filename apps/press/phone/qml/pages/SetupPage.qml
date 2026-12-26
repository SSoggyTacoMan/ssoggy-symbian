// First start: connect to the built-in relay by itself. Or pair with your own: its address and code.
import QtQuick 1.1
import com.nokia.symbian 1.1
import "../components"
import "../js/config.js" as Config
import "../js/strings.js" as S
import "../js/theme.js" as T
import "../js/util.js" as U

Page {
    id: page
    property variant client
    property variant app
    property string error: ""
    property bool busy: false
    property bool auto: false
    property bool builtIn: Config.relay !== ""
    property bool joinMode: auto && builtIn
    objectName: "setup"

    function join() {
        auto = true;
        error = "";
        busy = true;
        client.join(function (ok, message) {
            busy = false;
            if (ok)
                page.app.goHome();
            else
                error = message;
        });
    }
    // The page's properties are set after it is made.
    Timer { interval: 50; running: true; onTriggered: if (page.joinMode && page.client) page.join() }
    // Back from switching on Wi-Fi: try again without being asked.
    Connections {
        target: page.client
        onActiveChanged: if (page.client.active && page.joinMode && page.error !== "" && !page.busy) page.join()
    }

    function go() {
        error = U.relayUrl(address.text) === "" ? S.fillAddress : (U.hasCode(code.text) ? "" : S.fillCode);
        if (error !== "")
            return;
        busy = true;
        client.pair(address.text, code.text, device.text, function (ok, message) {
            busy = false;
            if (ok) {
                page.app.toast(message);
                page.app.goHome();
            } else {
                error = message;
            }
        });
    }

    Rectangle { anchors.fill: parent; color: T.bg }
    Header { id: header; title: page.joinMode ? S.appName : S.setupTitle }
    Column {
        visible: page.joinMode
        anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter; margins: T.pad }
        spacing: T.pad
        PlainText {
            width: parent.width
            text: page.error !== "" ? page.error : S.joining
            horizontalAlignment: Text.AlignHCenter
            wrapMode: Text.WordWrap
            color: page.error !== "" ? T.red : T.text2
        }
        PushButton { visible: !page.busy && page.error !== ""; anchors.horizontalCenter: parent.horizontalCenter; width: parent.width; text: S.retry; onClicked: page.join() }
        PushButton { visible: !page.busy && page.error !== ""; anchors.horizontalCenter: parent.horizontalCenter; width: parent.width; quiet: true; text: S.ownRelay; onClicked: { page.auto = false; page.error = ""; } }
    }
    Flickable {
        visible: !page.joinMode
        anchors { left: parent.left; right: parent.right; top: header.bottom; bottom: parent.bottom }
        contentHeight: form.height + 2 * T.pad
        clip: true
        Column {
            id: form
            anchors { left: parent.left; right: parent.right; top: parent.top; margins: T.pad }
            spacing: T.pad
            PushButton { visible: page.builtIn; enabled: !page.busy; width: parent.width; quiet: true; text: S.standardRelay; onClicked: page.join() }
            PlainText { width: parent.width; text: S.setupIntro; wrapMode: Text.WordWrap; color: T.text2; font.pixelSize: T.small }
            PlainText { text: S.relayAddress; font.pixelSize: T.small; font.bold: true }
            TextField {
                id: address
                width: parent.width
                placeholderText: S.relayPlaceholder
                inputMethodHints: Qt.ImhNoPredictiveText | Qt.ImhNoAutoUppercase | Qt.ImhUrlCharactersOnly
                Component.onCompleted: text = page.client && page.client.base !== Config.relay ? page.client.base.replace("http://", "") : ""
            }
            PlainText { text: S.pairCode; font.pixelSize: T.small; font.bold: true }
            TextField {
                id: code
                width: parent.width
                placeholderText: S.pairCodePlaceholder
                inputMethodHints: Qt.ImhDigitsOnly
                maximumLength: 7
            }
            PlainText { text: S.deviceName; font.pixelSize: T.small; font.bold: true }
            TextField {
                id: device
                width: parent.width
                placeholderText: S.deviceDefault
                maximumLength: 40
                Component.onCompleted: text = page.client && page.client.deviceName ? page.client.deviceName : S.deviceDefault
            }
            PlainText { visible: text !== ""; width: parent.width; text: page.error; wrapMode: Text.WordWrap; color: T.red; font.pixelSize: T.small }
            PushButton { text: page.busy ? S.pairBusy : S.pairButton; enabled: !page.busy; onClicked: page.go() }
            SettingRow {
                x: -T.pad
                width: parent.width + 2 * T.pad
                title: S.demoRelay
                detail: S.demoHint
                toggle: true
                checked: code.text === "123456"
                onClicked: code.text = checked ? "" : "123456"
            }
        }
    }

    tools: ToolBarLayout {
        ToolButton { iconSource: "toolbar-back"; onClicked: Qt.quit() }
    }
}
