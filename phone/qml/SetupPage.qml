// Onboarding and connection settings: the relay's address and key, tested live before
// they're saved. The relay holds the Slack session; this phone only ever holds the key.
import QtQuick 1.1
import com.nokia.symbian 1.1
import "js/theme.js" as T

Page {
    id: page
    property variant client
    property variant app
    property bool firstRun: true
    property bool busy: false
    property bool okResult: false
    property string result: ""
    property bool gone: false
    property alias urlField: urlField
    property alias keyField: keyField

    orientationLock: PageOrientation.LockPortrait
    Component.onDestruction: page.gone = true

    // Start using the saved settings right away: the page may be popped during the
    // short "Connected" pause, and a deferred reconnect would be lost with it.
    function connectNow() {
        client.bootstrapped = false;
        client.everOnline = false;
        client.start();
    }

    function test() {
        if (busy) return;
        busy = true;
        result = "";
        client.testRelay(urlField.text, keyField.text, function (ok, msg) {
            if (page.gone || page.status !== PageStatus.Active) return;
            page.busy = false;
            page.okResult = ok;
            page.result = msg;
            if (!ok) return;
            page.client.saveRelay(urlField.text, keyField.text);
            page.busy = true;          // no second test during the pause
            page.connectNow();
            saveTimer.start();
        });
    }

    tools: ToolBarLayout {
        ToolButton {
            iconSource: "toolbar-back"
            onClicked: page.firstRun ? Qt.quit() : pageStack.pop()
        }
    }

    Rectangle { anchors.fill: parent; color: T.bg }

    Flickable {
        id: flick
        anchors.fill: parent
        contentHeight: form.y + form.height + 40
        flickableDirection: Flickable.VerticalFlick

        // Welcome band
        Rectangle {
            id: band
            width: parent.width
            height: page.firstRun ? 200 : 112
            color: T.aubergine
            Rectangle {
                id: tile
                visible: page.firstRun
                x: 24; y: 32
                width: 64; height: 64; radius: 16
                smooth: true
                color: "#5A2A5B"
                Image { anchors.centerIn: parent; width: 38; height: 38; sourceSize.width: 38; sourceSize.height: 38
                        source: "images/hash-on.png"; smooth: true }
            }
            Column {
                x: 24
                anchors.bottom: parent.bottom; anchors.bottomMargin: 20
                width: parent.width - 48
                spacing: 4
                Text {
                    textFormat: Text.PlainText
                    text: page.firstRun ? "Welcome to Symbslack" : "Connection"
                    color: "white"
                    font.pixelSize: page.firstRun ? 26 : T.fontLarge
                    font.bold: true
                }
                Text {
                    width: parent.width
                    textFormat: Text.PlainText
                    text: page.firstRun ? "Slack on your Nokia, through your own relay." : "The relay this phone talks to."
                    wrapMode: Text.Wrap
                    color: "#E3CFE3"
                    font.pixelSize: T.fontSmall
                }
            }
        }

        Column {
            id: form
            x: 24
            y: band.height + 24
            width: parent.width - 48
            spacing: 18

            Field {
                id: urlField
                label: "Relay address"
                placeholder: "192.168.1.20:8080"
                text: page.client ? page.client.relayUrl.replace(/^https?:\/\//, "") : ""
                hints: Qt.ImhUrlCharactersOnly | Qt.ImhNoPredictiveText | Qt.ImhNoAutoUppercase
                hint: "The computer running slackrelay. On the same Wi-Fi, its local address."
                onAccepted: keyField.focusNow()
            }
            Field {
                id: keyField
                label: "Relay key"
                placeholder: "RELAY_KEY from the relay's .env"
                text: page.client ? page.client.relayKey : ""
                secret: true
                onAccepted: page.test()
            }

            PrimaryButton {
                text: page.busy ? (page.okResult ? "Connected" : "Checking…") : "Connect"
                enabled: !page.busy && urlField.text !== "" && keyField.text !== ""
                busy: page.busy
                onClicked: page.test()
            }

            // Result: green tick line or red explanation.
            Rectangle {
                visible: page.result !== ""
                width: parent.width
                height: visible ? resultText.height + 24 : 0
                radius: 8
                smooth: true
                color: page.okResult ? "#0B2A1F" : "#2A0F17"
                border.width: 1
                border.color: page.okResult ? T.greenDeep : "#7A1E3A"
                Text {
                    id: resultText
                    x: 14; y: 12
                    width: parent.width - 28
                    textFormat: Text.PlainText
                    text: page.result
                    wrapMode: Text.Wrap
                    color: page.okResult ? "#7BD3B0" : "#F2A1BA"
                    font.pixelSize: T.fontSmall
                }
            }

            Text {
                width: parent.width
                textFormat: Text.PlainText
                text: "Your Slack sign-in stays on the relay. This phone keeps only the relay key."
                wrapMode: Text.Wrap
                color: T.text3
                font.pixelSize: T.fontTiny
            }
        }
    }

    // Let the user read "Connected" for a moment before moving on.
    Timer {
        id: saveTimer
        interval: 700
        onTriggered: {
            if (page.firstRun) page.app.goHome();
            else pageStack.pop();
        }
    }
}
