// Settings: which computer, Spotify sign-in status, sound format, about.
import QtQuick 1.1
import com.nokia.symbian 1.1
import "../components"
import "../js/util.js" as Util
import "../js/relay.js" as Relay

Page {
    id: page
    property Item store
    property bool showMiniPlayer: true
    property string siteLink: page.store.setup.link ? page.store.setup.link : ""
    property bool codeBusy: false
    signal unpairRequested()
    signal exitRequested()

    orientationLock: PageOrientation.LockPortrait

    function phoneText(status) {
        switch (status) {
        case "ready": return "Ready to play on this phone.";
        case "starting": return "Starting…";
        case "needs_login": return "Needs approving on the setup page (step 3).";
        case "logging_in": return "Waiting for sign-in in the computer's browser…";
        case "missing": return "librespot isn't installed on the computer.";
        case "error": return "Stopped with an error. See the setup page.";
        default: return "Off.";
        }
    }

    // A one-time code that signs a computer's browser in to the relay's
    // setup site: this phone is already trusted, so it can vouch for it.
    function signInComputer() {
        codeBusy = true;
        Relay.request("POST", Relay.url("/v1/browser-code"), {}, Relay.checked(function (err, body) {
            codeBusy = false;
            if (err || !body || !body.code) {
                page.store.toast(err && err.code === "no_public_site"
                                 ? "This relay has no setup site. Use http://127.0.0.1:8800/setup on its computer."
                                 : "Couldn't get a code from the relay. Try again.");
                return;
            }
            codeDialog.message = "Go to " + body.link.replace(/^https?:[\/]{2}/, "")
                    + " and type this code:\n\n" + body.code
                    + "\n\nIt works once, for ten minutes.";
            codeDialog.open();
        }));
    }

    function saveAddress() {
        var base = relay.normalize(address.text);
        if (base === "") {
            store.toast("That doesn't look like an address. Try symspot.example.com or 192.168.1.20.");
            return;
        }
        relay.base = base;
        settings.setValue("relay/base", base);
        address.text = base;
        store.toast("Saved. Connecting to " + base);
    }

    Connections {
        target: relay
        onRelayFound: {
            address.text = url;
            page.store.toast("Found " + name + " at " + url);
        }
    }

    tools: ToolBarLayout {
        ToolButton {
            iconSource: "toolbar-back"
            onClicked: pageStack.pop()
        }
    }

    Flickable {
        id: flick
        anchors.fill: parent
        anchors.bottomMargin: page.store.barSpace
        contentHeight: column.height + 2 * platformStyle.paddingLarge
        clip: true

        Column {
            id: column
            width: parent.width
            spacing: platformStyle.paddingMedium

            Item {
                width: parent.width
                height: 64

                Text {
                    anchors.left: parent.left
                    anchors.leftMargin: platformStyle.paddingLarge
                    anchors.bottom: parent.bottom
                    color: platformStyle.colorNormalLight
                    font.family: platformStyle.fontFamilyRegular
                    font.pixelSize: 28
                    font.bold: true
                    text: "Settings"
                }
            }

            ListHeading {
                width: parent.width
                ListItemText { anchors.fill: parent.paddingItem; role: "Heading"; text: "Appearance" }
            }

            Item {
                x: platformStyle.paddingLarge
                width: parent.width - 2 * x
                height: Math.max(liteLabel.height, liteSwitch.height)

                Label {
                    id: liteLabel
                    anchors { left: parent.left; right: liteSwitch.left; rightMargin: platformStyle.paddingMedium
                              verticalCenter: parent.verticalCenter }
                    wrapMode: Text.WordWrap
                    text: "Reduce animation (Lite mode): screens switch instantly instead of cross-fading"
                }
                Switch {
                    id: liteSwitch
                    anchors { right: parent.right; verticalCenter: parent.verticalCenter }
                    checked: page.store.liteMode
                    onCheckedChanged: page.store.setLiteMode(checked)
                }
            }

            ListHeading {
                width: parent.width
                ListItemText { anchors.fill: parent.paddingItem; role: "Heading"; text: "Computer" }
            }

            Label { textFormat: Text.PlainText;  // remote string: never auto-detect rich text
                x: platformStyle.paddingLarge
                width: parent.width - 2 * x
                wrapMode: Text.WordWrap
                color: page.store.connected ? "#1db954" : platformStyle.colorNormalMid
                text: page.store.connected ? "Connected to " + page.store.base
                      : page.store.reconnecting ? "Can't reach " + page.store.base + ". Retrying…"
                      : "Not connected."
            }

            Label { textFormat: Text.PlainText;  // remote string: never auto-detect rich text
                x: platformStyle.paddingLarge
                width: parent.width - 2 * x
                wrapMode: Text.WordWrap
                color: page.store.certChanged ? "#e57373" : platformStyle.colorNormalMid
                font.pixelSize: platformStyle.fontSizeSmall
                text: page.store.certChanged
                      ? "The relay showed a different certificate than when you paired, so Symspot won't talk to it. If you reinstalled the relay, unpair and pair again."
                      : page.store.secure
                        ? (relay.pin !== "" ? "Encrypted (HTTPS). Relay key " + Util.shortFp(relay.pin) + "." : "Encrypted (HTTPS).")
                        : "Not encrypted (HTTP). Fine on your own WLAN only."
            }

            TextField {
                id: address
                x: platformStyle.paddingLarge
                width: parent.width - 2 * x
                text: page.store.base
                placeholderText: "symspot.example.com or 192.168.1.20"
                inputMethodHints: Qt.ImhNoAutoUppercase | Qt.ImhNoPredictiveText | Qt.ImhUrlCharactersOnly
            }

            Row {
                x: platformStyle.paddingLarge
                spacing: platformStyle.paddingMedium

                Button {
                    text: "Save address"
                    onClicked: page.saveAddress()
                }
                Button {
                    text: relay.discovering ? "Searching…" : "Find it"
                    enabled: !relay.discovering
                    onClicked: relay.discover()
                }
            }

            ListHeading {
                width: parent.width
                ListItemText { anchors.fill: parent.paddingItem; role: "Heading"; text: "Spotify" }
            }

            Label { textFormat: Text.PlainText;  // remote string: never auto-detect rich text
                x: platformStyle.paddingLarge
                width: parent.width - 2 * x
                wrapMode: Text.WordWrap
                text: page.store.signedIn
                      ? "Signed in" + (page.store.setup.account ? " as " + page.store.setup.account : "") + "."
                      : (page.siteLink !== ""
                         ? "Not signed in. Finish setting up on a computer: tap below."
                         : "Not signed in. Open http://127.0.0.1:8800/setup on the computer.")
            }

            Button {
                x: platformStyle.paddingLarge
                width: parent.width - 2 * x
                visible: page.siteLink !== ""
                enabled: !page.codeBusy
                text: page.codeBusy ? "Getting a code…" : "Sign in on a computer"
                onClicked: page.signInComputer()
            }

            Label { textFormat: Text.PlainText;  // remote string: never auto-detect rich text
                x: platformStyle.paddingLarge
                width: parent.width - 2 * x
                wrapMode: Text.WordWrap
                color: platformStyle.colorNormalMid
                text: "Phone player: " + page.phoneText(page.store.phone.status)
            }

            ListHeading {
                width: parent.width
                ListItemText { anchors.fill: parent.paddingItem; role: "Heading"; text: "Sound on this phone" }
            }

            ButtonRow {
                x: platformStyle.paddingLarge
                width: parent.width - 2 * x
                exclusive: true

                Button {
                    text: "Best (PCM)"
                    checked: page.store.playFormat === "pcm"
                    onClicked: page.store.setAudioFormat("pcm")
                }
                Button {
                    text: "Data saver (MP3)"
                    enabled: page.store.mp3Allowed
                    checked: page.store.playFormat === "mp3"
                    onClicked: page.store.setAudioFormat("mp3")
                }
            }

            Label { textFormat: Text.PlainText;  // remote string: never auto-detect rich text
                x: platformStyle.paddingLarge
                width: parent.width - 2 * x
                wrapMode: Text.WordWrap
                color: platformStyle.colorNormalMid
                font.pixelSize: platformStyle.fontSizeSmall
                text: (page.store.playFormat === "pcm"
                       ? "CD-quality sound with no decoding on the phone. Needs about 1.4 Mbit/s."
                       : "160 kbit/s MP3, decoded by the phone. Uses far less data; needs Qt Mobility's audio.")
                      + (page.store.mp3Allowed ? "" : " MP3 isn't available: this phone can't run the local stream proxy.")
                      + (page.store.remote && page.store.playFormat === "pcm" ? " On mobile data, Data saver uses about a ninth as much." : "")
            }

            Label {
                x: platformStyle.paddingLarge
                width: parent.width - 2 * x
                wrapMode: Text.WordWrap
                visible: page.store.playFormat === "pcm" && pcm.underruns > 0
                color: platformStyle.colorNormalMid
                font.pixelSize: platformStyle.fontSizeSmall
                text: "The connection dropped out " + pcm.underruns + (pcm.underruns === 1 ? " time" : " times")
                      + ", so Symspot now buffers " + (pcm.targetBufferMs / 1000).toFixed(1) + " s before playing."
            }

            ListHeading {
                width: parent.width
                visible: page.store.hasNowPlaying
                ListItemText { anchors.fill: parent.paddingItem; role: "Heading"; text: "On the rest of the phone" }
            }

            Item {
                x: platformStyle.paddingLarge
                width: parent.width - 2 * x
                height: Math.max(popupLabel.height, popupSwitch.height)
                visible: page.store.hasNowPlaying

                Label {
                    id: popupLabel
                    anchors { left: parent.left; right: popupSwitch.left; rightMargin: platformStyle.paddingMedium
                              verticalCenter: parent.verticalCenter }
                    wrapMode: Text.WordWrap
                    text: "Show each new song in a popup while Symspot is in the background"
                }
                Switch {
                    id: popupSwitch
                    anchors { right: parent.right; verticalCenter: parent.verticalCenter }
                    checked: page.store.hasNowPlaying && nowPlaying.popups
                    onCheckedChanged: if (page.store.hasNowPlaying) nowPlaying.popups = checked
                }
            }

            Label { textFormat: Text.PlainText;  // remote string: never auto-detect rich text
                x: platformStyle.paddingLarge
                width: parent.width - 2 * x
                wrapMode: Text.WordWrap
                visible: page.store.hasNowPlaying
                color: platformStyle.colorNormalMid
                font.pixelSize: platformStyle.fontSizeSmall
                text: !page.store.hasNowPlaying ? ""
                      : (nowPlaying.widgetAvailable
                         ? "Home screen widget: hold the home screen, choose Add content, then Symspot."
                         : "Home screen widget: not available on this phone.")
                        + (nowPlaying.bluetoothInfo
                           ? "\nCar stereos and Bluetooth headsets with a display show the song."
                           : "")
            }

            ListHeading {
                width: parent.width
                ListItemText { anchors.fill: parent.paddingItem; role: "Heading"; text: "About" }
            }

            Label {
                x: platformStyle.paddingLarge
                width: parent.width - 2 * x
                wrapMode: Text.WordWrap
                color: platformStyle.colorNormalMid
                font.pixelSize: platformStyle.fontSizeSmall
                text: "Symspot " + appVersion + " · Qt " + qtVersion
                      + (devMode ? " · developer mode (screens load from the computer)" : "")
                      + "\nNot affiliated with Spotify. Needs Spotify Premium."
            }

            Item { width: 1; height: platformStyle.paddingMedium }

            Button {
                x: platformStyle.paddingLarge
                width: parent.width - 2 * x
                text: "Phone test"
                onClicked: pageStack.push(Qt.resolvedUrl("PhoneTestPage.qml"), {store: page.store})
            }

            Button {
                x: platformStyle.paddingLarge
                width: parent.width - 2 * x
                text: "Unpair this phone"
                onClicked: unpairDialog.open()
            }

            Button {
                x: platformStyle.paddingLarge
                width: parent.width - 2 * x
                text: "Exit Symspot"
                onClicked: page.exitRequested()
            }
        }
    }

    ScrollDecorator {
        flickableItem: flick
    }

    QueryDialog {
        id: unpairDialog
        titleText: "Unpair this phone?"
        message: "You'll need to pair it again to use Symspot."
        acceptButtonText: "Unpair"
        rejectButtonText: "Cancel"
        onAccepted: page.unpairRequested()
    }

    QueryDialog {
        id: codeDialog
        titleText: "Sign in on a computer"
        acceptButtonText: "Done"
    }
}
