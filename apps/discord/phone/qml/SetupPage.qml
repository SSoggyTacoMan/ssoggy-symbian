// Onboarding and connection settings: relay mode (address + key, tested live before
// saving) or direct mode (no relay; the phone signs in to Discord itself).
import QtQuick 1.1
import com.nokia.symbian 1.1
import "js/theme.js" as T
import "js/config.js" as C
import "js/util.js" as U

Page {
    id: page
    objectName: "setup"
    property variant client
    property variant app
    property bool firstRun: true
    property bool busy: false
    property bool okResult: false
    property string result: ""
    property string certChangedUrl: ""   // address whose certificate failed the last check
    property string choice: client && client.direct ? "direct" : "relay"
    property bool modeChanged: false
    property bool gone: false
    property bool probing: false
    property string probeNote: ""
    property string pinnedCert: ""   // SHA-256 hex of the configured relay's pin, "" = none

    function refreshPinnedCert() {
        var info = nativeApi.pinnedCertInfo();
        try {
            var o = info === "" ? null : JSON.parse(info);
            pinnedCert = o && o.sha256 ? o.sha256 : "";
        } catch (e) { pinnedCert = ""; }
    }
    function forgetPinnedCert() {
        if (!page.client || page.client.relayUrl === "") return;
        nativeApi.forgetRelayCert(page.client.relayUrl);
        refreshPinnedCert();
        page.result = "Forgotten. The next connection shows the trust dialog again.";
        page.okResult = false;
    }

    orientationLock: PageOrientation.LockPortrait
    Component.onDestruction: page.gone = true

    // Which way in to pre-select after the first-run probe. found = { direct, relay }:
    // direct = this phone reached discord.com itself (TLS 1.2 firmware such as Reborn),
    // relay = the built-in relay address answered. Both stay selectable either way.
    function chooseMode(found) {
        if (found.direct) return "direct";   // no server, no key to type
        return "relay";                      // stock Belle: only the relay can reach Discord
    }

    // First launch: find out what works instead of asking the user to know.
    Component.onCompleted: {
        page.refreshPinnedCert();
        // A phone that only needs a new invite already knows how it connects: no probe.
        if (!page.firstRun || !page.client || page.client.direct || page.client.relayUrl !== "") return;
        page.probing = true;
        page.client.probe(function (found) {
            if (page.gone) return;
            page.probing = false;
            page.choice = page.chooseMode(found);
            page.probeNote = found.direct && found.relay ? "Both work on this phone: direct needs no server, the relay keeps your token off the phone."
                : found.direct ? "This phone can reach Discord itself."
                : found.relay ? "This phone can't reach Discord itself, but your relay answered. Enter its key."
                : "Couldn't reach Discord or the relay. Check the WLAN or mobile data, then pick one.";
            if (page.choice === "relay") keyField.forceActiveFocus();
        });
    }

    // Start using the saved settings right away: the page may be popped during the
    // short "Connected…" pause, and a deferred reconnect would be lost with it.
    function connectNow() {
        page.client.bootstrapped = false;
        page.client.everOnline = false;
        page.client.start();
    }

    function testConnection() {
        var checkedUrl = urlField.text;
        page.busy = true;
        page.result = "";
        page.certChangedUrl = "";
        page.client.testRelay(checkedUrl, keyField.text, function (ok, msg, certChanged, session) {
            if (page.gone || page.status !== PageStatus.Active) return;
            page.busy = false;
            if (urlField.text !== checkedUrl) return;
            if (certChanged) page.certChangedUrl = checkedUrl;
            page.okResult = ok;
            page.result = msg;
            if (ok) {
                page.modeChanged = page.modeChanged || page.client.direct;
                page.client.setMode("relay");
                if (session) keyField.text = session;   // the invite code is traded for this phone's key
                page.client.saveRelay(checkedUrl, keyField.text, !!session);
                page.busy = true;          // no second test during the pause
                page.connectNow();
                if (page.firstRun || page.modeChanged) page.app.goHome();
                else saveTimer.start();
            }
        });
    }

    function forgetCheckedRelayCert() {
        if (page.certChangedUrl === "" || page.certChangedUrl !== urlField.text) return;
        nativeApi.forgetRelayCert(page.certChangedUrl);
        page.certChangedUrl = "";
        page.okResult = true;
        page.result = "Forgotten. Tap Connect: this phone then trusts the certificate the relay shows now.";
    }

    function clearCertificateResult() {
        if (page.certChangedUrl === "") return;
        page.certChangedUrl = "";
        page.result = "";
    }

    tools: ToolBarLayout {
        ToolButton {
            iconSource: "toolbar-back"
            onClicked: {
                if (page.firstRun) Qt.quit();
                else if (page.modeChanged) page.app.goHome();  // stale pages belong to the old mode
                else pageStack.pop();
            }
        }
    }

    Rectangle { anchors.fill: parent; color: T.bgChat }

    Flickable {
        anchors.fill: parent
        contentHeight: form.height + 40
        flickableDirection: Flickable.VerticalFlick

        Column {
            id: form
            x: 20; y: 24
            width: parent.width - 40
            spacing: 14

            Text {
                textFormat: Text.PlainText  // remote strings: never auto-detect rich text
                text: "Symbiscord"
                color: platformStyle.colorNormalLight
                font.pixelSize: 30
                font.bold: true
            }
            Row {
                visible: page.probing
                spacing: 12
                BusyIndicator { width: 32; height: 32; running: page.probing }
                Text {
                    textFormat: Text.PlainText
                    anchors.verticalCenter: parent.verticalCenter
                    text: "Checking how this phone can reach Discord…"
                    color: platformStyle.colorNormalMid
                    font.pixelSize: T.fontSmall
                }
            }
            Text {
                textFormat: Text.PlainText
                visible: !page.probing && page.probeNote !== ""
                width: parent.width
                wrapMode: Text.Wrap
                color: T.green
                font.pixelSize: T.fontSmall
                text: page.probeNote
            }
            Text { textFormat: Text.PlainText; text: "Connect through"; color: platformStyle.colorNormalLight; font.pixelSize: T.fontSmall; font.bold: true }
            ButtonRow {
                width: parent.width
                Button {
                    text: "Relay"
                    height: T.touch
                    enabled: !page.busy
                    checked: page.choice === "relay"
                    onClicked: { page.choice = "relay"; page.result = ""; }
                }
                Button {
                    text: "Direct"
                    height: T.touch
                    enabled: !page.busy
                    checked: page.choice === "direct"
                    onClicked: { page.choice = "direct"; page.result = ""; }
                }
            }

            // ---- direct mode
            Text {
                textFormat: Text.PlainText
                visible: page.choice === "direct"
                width: parent.width
                wrapMode: Text.Wrap
                color: platformStyle.colorNormalMid
                font.pixelSize: T.fontSmall
                text: "This phone talks to Discord itself: no relay or server needed. It needs a firmware with TLS 1.2, such as Reborn. You sign in on the next screen."
            }
            Text {
                textFormat: Text.PlainText
                visible: page.choice === "direct"
                width: parent.width
                wrapMode: Text.Wrap
                color: T.red
                font.pixelSize: T.fontSmall
                text: "This signs in as your own account, which breaks Discord's rules: the account can be banned. In direct mode your sign-in token is stored on this phone."
            }
            Text {
                textFormat: Text.PlainText
                visible: page.choice === "direct" && !nativeApi.sslSupported()
                width: parent.width
                wrapMode: Text.Wrap
                color: T.red
                font.pixelSize: T.fontSmall
                text: "This phone's Qt has no TLS support, so it can't reach Discord itself. Direct mode needs the Qt TLS patch (Reborn CFW has it). Use the relay instead."
            }
            Button {
                visible: page.choice === "direct"
                width: parent.width
                height: T.touch
                enabled: !page.busy
                text: page.client && page.client.direct ? "Keep direct mode" : "Use direct mode"
                onClicked: {
                    page.busy = true;
                    page.modeChanged = page.modeChanged || !page.client.direct;
                    page.client.setMode("direct");
                    page.connectNow();
                    if (page.firstRun || page.modeChanged) page.app.goHome();
                    else saveTimer.start();
                }
            }

            // ---- relay mode
            Text {
                textFormat: Text.PlainText  // remote strings: never auto-detect rich text
                visible: page.choice === "relay"
                width: parent.width
                wrapMode: Text.Wrap
                color: platformStyle.colorNormalMid
                font.pixelSize: T.fontSmall
                text: "Enter your relay's address and key (or the invite code you were given), for example https://1.2.3.4:8443. The first connection remembers the relay's certificate; after that, only that relay is trusted."
            }

            Text { visible: page.choice === "relay"; textFormat: Text.PlainText; text: "Relay address"; color: platformStyle.colorNormalLight; font.pixelSize: T.fontSmall; font.bold: true }
            TextField {
                id: urlField
                visible: page.choice === "relay"
                width: parent.width
                text: page.client && page.client.relayUrl !== "" ? page.client.relayUrl
                      : C.DEFAULT_RELAY !== "" ? C.DEFAULT_RELAY : "https://"
                onTextChanged: page.clearCertificateResult()
                placeholderText: "https://1.2.3.4:8443"
                inputMethodHints: Qt.ImhUrlCharactersOnly | Qt.ImhNoPredictiveText | Qt.ImhNoAutoUppercase
            }

            Text { visible: page.choice === "relay"; textFormat: Text.PlainText; text: "Relay key or invite code"; color: platformStyle.colorNormalLight; font.pixelSize: T.fontSmall; font.bold: true }
            TextField {
                id: keyField
                visible: page.choice === "relay"
                width: parent.width
                text: page.client ? page.client.relayKey : ""
                placeholderText: "RELAY_KEY, or an invite code"
                echoMode: TextInput.PasswordEchoOnEdit
                inputMethodHints: Qt.ImhNoPredictiveText | Qt.ImhNoAutoUppercase
            }

            Button {
                visible: page.choice === "relay"
                width: parent.width
                height: T.touch
                text: page.busy ? "Checking…" : "Connect"
                enabled: !page.busy
                onClicked: page.testConnection()
            }

            Button {
                visible: page.choice === "relay" && page.certChangedUrl !== "" && page.certChangedUrl === urlField.text
                width: parent.width
                height: T.touch
                enabled: !page.busy
                text: "Forget relay certificate"
                onClicked: page.forgetCheckedRelayCert()
            }

            // The pinned certificate of the configured relay, with a way to forget it
            // (the trust dialog appears again on the next connection).
            Button {
                id: certInfoBtn
                visible: page.choice === "relay" && page.pinnedCert !== ""
                width: parent.width
                height: T.touch
                text: "Relay certificate: " + U.groupHex(page.pinnedCert, 4).substring(0, 11) + "…"
                onClicked: page.forgetPinnedCert()
            }

            Button {
                width: parent.width
                height: T.touch
                text: "Device check"
                onClicked: page.app.openDeviceCheck()
            }

            Text {
                textFormat: Text.PlainText  // remote strings: never auto-detect rich text
                width: parent.width
                visible: page.result !== ""
                wrapMode: Text.Wrap
                text: page.result
                color: page.okResult ? T.green : T.red
                font.pixelSize: T.fontSmall
            }
        }
    }

    // Let the user read "Connected as ..." for a moment before moving on.
    Timer {
        id: saveTimer
        interval: 700
        onTriggered: {
            // connectNow() already started the new connection.
            if (page.firstRun || page.modeChanged) page.app.goHome();
            else pageStack.pop();
        }
    }
}
