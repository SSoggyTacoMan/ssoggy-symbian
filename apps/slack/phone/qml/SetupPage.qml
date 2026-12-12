// Onboarding and connection settings. Two ways to reach Slack:
//  - Relay: the relay's address, tested live before it's saved. The relay holds the Slack
//    session; this phone only holds a secret the relay gave it. A relay locked with
//    RELAY_KEY asks for that key, and only then is there a field for it.
//  - Direct: the app talks to slack.com itself (js/direct.js). Needs TLS 1.2 on the phone
//    (Reborn CFW); the Slack session then lives on the phone. Probed before it's offered.
import QtQuick 1.1
import com.nokia.symbian 1.1
import "js/theme.js" as T
import "js/config.js" as C

Page {
    id: page
    property variant client
    property variant app
    property bool firstRun: true
    property bool busy: false
    property bool okResult: false
    property bool needKey: false       // the relay asked for its RELAY_KEY
    property string result: ""
    property bool gone: false
    property alias urlField: urlField
    property alias keyField: keyField
    property string choice: client ? client.mode : "relay"   // relay | direct, the tab shown
    property string probe: ""          // "" | checking | ok | fail: can this phone reach slack.com?
    property bool choiceTouched: false // once the user picks a tab, the probe stops choosing

    // OWNER DECISION: which way a fresh install starts when the probe has answered. Default:
    // direct when this phone can reach Slack itself (no server needed), as in Symbiscord.
    function chooseMode(directWorks) {
        return directWorks ? "direct" : "relay";
    }

    function runProbe() {
        if (probe === "checking") return;
        probe = "checking";
        client.probeDirect(function (ok) {
            if (page.gone) return;
            page.probe = ok ? "ok" : "fail";
            if (page.firstRun && !page.choiceTouched) page.choice = page.chooseMode(ok);
        });
    }
    function pick(m) {
        choiceTouched = true;
        choice = m;
        result = "";
        if (m === "direct" && probe === "") runProbe();
    }
    function useDirect() {
        if (busy) return;
        client.setMode("direct");
        busy = true;
        okResult = true;
        result = "Direct mode is on. Sign in to Slack next.";
        connectNow();
        saveTimer.start();
    }
    Component.onCompleted: if (firstRun || choice === "direct") runProbe()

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
        client.testRelay(urlField.text, needKey ? keyField.text : "", function (ok, msg, key, media, wantsKey) {
            if (page.gone || page.status !== PageStatus.Active) return;
            page.busy = false;
            page.okResult = ok;
            page.result = msg;
            if (wantsKey) page.needKey = true;
            if (!ok) return;
            page.client.setMode("relay");
            page.client.saveRelay(urlField.text, key, media);
            page.busy = true;          // no second test during the pause
            page.connectNow();
            saveTimer.start();
        });
    }

    tools: ToolBarLayout {
        ToolButton {
            platformInverted: T.isLight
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
                    width: parent.width
                    textFormat: Text.PlainText
                    text: page.firstRun ? "Welcome to Symbslack" : "Connection"
                    wrapMode: Text.Wrap
                    color: "white"
                    font.pixelSize: page.firstRun ? 23 : T.fontLarge
                    font.bold: true
                }
                Text {
                    width: parent.width
                    textFormat: Text.PlainText
                    text: page.firstRun ? "Slack on your Nokia." : "How this phone reaches Slack."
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

            // Relay | Direct
            Row {
                spacing: 8
                FilterChip { text: "Through a relay"; on: page.choice === "relay"; onClicked: page.pick("relay") }
                FilterChip { text: "Directly"; on: page.choice === "direct"; onClicked: page.pick("direct") }
            }

            // ---- direct
            Column {
                visible: page.choice === "direct"
                width: parent.width
                spacing: 14
                Text {
                    width: parent.width
                    textFormat: Text.PlainText
                    text: "The app talks to slack.com itself: no computer at home needed. "
                          + "It needs a phone that speaks TLS 1.2 (Reborn CFW) and does more work on the phone."
                    wrapMode: Text.Wrap
                    color: T.text
                    font.pixelSize: T.fontSmall
                }
                Text {
                    textFormat: Text.PlainText
                    visible: !nativeApi.sslSupported()
                    width: parent.width
                    wrapMode: Text.Wrap
                    color: T.red
                    font.pixelSize: T.fontSmall
                    text: "This phone's Qt has no TLS support, so it can't reach Slack itself. Direct mode needs the Qt TLS patch (Reborn CFW has it). Use the relay instead."
                }
                Row {
                    spacing: 10
                    BusyIndicator {
                        platformInverted: T.isLight
                        visible: page.probe === "checking"
                        running: visible
                        width: 22; height: 22
                    }
                    Text {
                        textFormat: Text.PlainText
                        text: page.probe === "checking" ? "Checking this phone can reach Slack…"
                            : page.probe === "ok" ? "This phone can reach Slack securely."
                            : page.probe === "fail" ? "This phone can't reach slack.com securely. Use a relay."
                            : ""
                        color: page.probe === "ok" ? T.okText : page.probe === "fail" ? T.badText : T.text2
                        font.pixelSize: T.fontSmall
                        width: form.width - 32
                        wrapMode: Text.Wrap
                    }
                }
                PrimaryButton {
                    text: page.probe === "fail" ? "Check again" : (page.busy ? "Starting…" : "Use direct mode")
                    enabled: !page.busy && page.probe !== "checking"
                    busy: page.busy
                    onClicked: page.probe === "fail" ? page.runProbe() : page.useDirect()
                }
            }

            Field {
                id: urlField
                visible: page.choice === "relay"
                label: "Relay address"
                placeholder: "192.168.1.20:8080"
                // https:// is assumed, so only that is hidden: an http:// address keeps its prefix
                text: (page.client && page.client.relayUrl !== "" ? page.client.relayUrl : C.DEFAULT_RELAY)
                      .replace(/^https:\/\//, "")
                hints: Qt.ImhUrlCharactersOnly | Qt.ImhNoPredictiveText | Qt.ImhNoAutoUppercase
                hint: (C.DEFAULT_RELAY !== "" ? "Filled in with the default relay. " : "")
                      + "You can use your own if you want: replace the address "
                      + "(start with http:// for a plain relay on your Wi-Fi)."
                // A different relay decides for itself whether it wants a key.
                onTextChanged: page.needKey = false
                onAccepted: page.needKey ? keyField.focusNow() : page.test()
            }
            Field {
                id: keyField
                visible: page.choice === "relay" && page.needKey
                label: "Relay key"
                placeholder: "RELAY_KEY from the relay's .env"
                secret: true
                onAccepted: page.test()
            }

            PrimaryButton {
                visible: page.choice === "relay"
                text: page.busy ? (page.okResult ? "Connected" : "Checking…") : "Connect"
                enabled: !page.busy && urlField.text !== "" && (!page.needKey || keyField.text !== "")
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
                color: page.okResult ? T.okBox : T.badBox
                border.width: 1
                border.color: page.okResult ? T.greenDeep : T.badLine
                Text {
                    id: resultText
                    x: 14; y: 12
                    width: parent.width - 28
                    textFormat: Text.PlainText
                    text: page.result
                    wrapMode: Text.Wrap
                    color: page.okResult ? T.okText : T.badText
                    font.pixelSize: T.fontSmall
                }
            }

            Text {
                width: parent.width
                textFormat: Text.PlainText
                text: page.choice === "relay"
                      ? "Your Slack sign-in stays on the relay. Whoever runs a relay can read what passes "
                        + "through it, so use one you trust."
                      : "Your Slack sign-in is kept on this phone, in the app's private storage. "
                        + "Anyone who can read the phone's files can use it; sign out to remove it."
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
