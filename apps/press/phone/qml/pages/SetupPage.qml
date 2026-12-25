// Pairing: the relay's address and the code from its page.
import QtQuick 1.1
import com.nokia.symbian 1.1
import "../components"
import "../js/strings.js" as S
import "../js/theme.js" as T
import "../js/util.js" as U

Page {
    id: page
    property variant client
    property variant app
    property string error: ""
    property bool busy: false
    objectName: "setup"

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
    Header { id: header; title: S.setupTitle }
    Flickable {
        anchors { left: parent.left; right: parent.right; top: header.bottom; bottom: parent.bottom }
        contentHeight: form.height + 2 * T.pad
        clip: true
        Column {
            id: form
            anchors { left: parent.left; right: parent.right; top: parent.top; margins: T.pad }
            spacing: T.pad
            PlainText { width: parent.width; text: S.setupIntro; wrapMode: Text.WordWrap; color: T.text2; font.pixelSize: T.small }
            PlainText { text: S.relayAddress; font.pixelSize: T.small; font.bold: true }
            TextField {
                id: address
                width: parent.width
                placeholderText: S.relayPlaceholder
                inputMethodHints: Qt.ImhNoPredictiveText | Qt.ImhNoAutoUppercase | Qt.ImhUrlCharactersOnly
                Component.onCompleted: text = page.client ? page.client.base.replace("http://", "") : ""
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
