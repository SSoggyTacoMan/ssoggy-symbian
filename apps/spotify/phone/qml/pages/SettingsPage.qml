// Settings: which computer, Spotify sign-in status, sound format, about.
import QtQuick 1.1
import com.nokia.symbian 1.1
import "../js/quality.js" as Quality
import "../components"
import "../js/util.js" as Util
import "../js/relay.js" as Relay

Page {
    id: page
    property Item store
    property bool showMiniPlayer: true
    property string siteLink: page.store.setup.link ? page.store.setup.link : ""
    property bool codeBusy: false
    property string scrobbling: ""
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

    Component.onCompleted: {
        // Older relays don't know the question: then there is nothing to say.
        Relay.get("/v1/scrobble/status", function (err, body) {
            if (!err && body)
                page.scrobbling = Util.scrobbleLine(body.services);
        });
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
                      ? "The relay's key changed since you paired, so Symspot won't talk to it: someone may be between this phone and the relay. If you reinstalled the relay yourself, forget its key below and pair again."
                      : page.store.secure
                        ? (relay.pin !== "" ? "Encrypted (HTTPS). Relay key " + Util.shortFp(relay.pin) + "." : "Encrypted (HTTPS).")
                        : "Not encrypted (HTTP). Fine on your own WLAN only."
            }

            Button {
                x: platformStyle.paddingLarge
                width: parent.width - 2 * x
                visible: page.store.certChanged || (page.store.secure && relay.pin !== "")
                text: "Forget relay key and pair again"
                onClicked: unpairDialog.open()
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
                id: addressButtons
                x: platformStyle.paddingLarge
                width: parent.width - 2 * x
                spacing: platformStyle.paddingMedium

                // Two equal halves: Belle's buttons size to their text and
                // ran off the 360 px screen.
                Button {
                    width: (addressButtons.width - addressButtons.spacing) / 2
                    text: "Save address"
                    onClicked: page.saveAddress()
                }
                Button {
                    width: (addressButtons.width - addressButtons.spacing) / 2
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

            Label { textFormat: Text.PlainText;  // remote string: never auto-detect rich text
                x: platformStyle.paddingLarge
                width: parent.width - 2 * x
                wrapMode: Text.WordWrap
                visible: text !== ""
                color: platformStyle.colorNormalMid
                text: page.scrobbling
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
                    text: "Auto"
                    checked: page.store.quality === "auto"
                    onClicked: page.store.setQuality("auto")
                }
                Button {
                    text: "High"
                    checked: page.store.quality === "high"
                    onClicked: page.store.setQuality("high")
                }
                Button {
                    text: "Low"
                    enabled: page.store.mp3Allowed
                    checked: page.store.quality === "low"
                    onClicked: page.store.setQuality("low")
                }
            }

            Label { textFormat: Text.PlainText;  // remote string: never auto-detect rich text
                x: platformStyle.paddingLarge
                width: parent.width - 2 * x
                wrapMode: Text.WordWrap
                color: platformStyle.colorNormalMid
                font.pixelSize: platformStyle.fontSizeSmall
                text: "Streaming quality. Now: " + Quality.describe(page.store.streamChoice)
                      + (page.store.quality === "auto" ? " Auto plays PCM on your WLAN and MP3 over the internet." : "")
                      + (page.store.mp3Allowed ? "" : " MP3 isn't available: this phone can't run the local stream proxy.")
            }

            ButtonRow {
                x: platformStyle.paddingLarge
                width: parent.width - 2 * x
                exclusive: true

                Button {
                    text: "WLAN buffer"
                    checked: page.store.bufferPreset === "wlan"
                    onClicked: page.store.setBufferPreset("wlan")
                }
                Button {
                    text: "Mobile buffer"
                    checked: page.store.bufferPreset === "mobile"
                    onClicked: page.store.setBufferPreset("mobile")
                }
            }

            Label {
                x: platformStyle.paddingLarge
                width: parent.width - 2 * x
                wrapMode: Text.WordWrap
                color: platformStyle.colorNormalMid
                font.pixelSize: platformStyle.fontSizeSmall
                textFormat: Text.PlainText
                text: page.store.bufferPreset === "wlan"
                      ? "Short buffer: skips feel quick. Use Mobile if music cuts out on 3G."
                      : "Longer buffer: fewer cut-outs on 3G, skips take a moment longer."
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

            ListHeading {
                width: parent.width
                ListItemText { anchors.fill: parent.paddingItem; role: "Heading"; text: "Look and feel" }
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
                    text: "Lite mode: less motion (no backdrop fade, scrolling titles or breathing cover)"
                }
                Switch {
                    id: liteSwitch
                    anchors { right: parent.right; verticalCenter: parent.verticalCenter }
                    checked: page.store.lite
                    onCheckedChanged: if (checked !== page.store.lite) page.store.setLite(checked)
                }
            }

            Item {
                x: platformStyle.paddingLarge
                width: parent.width - 2 * x
                height: Math.max(lyricsLabel.height, lyricsSwitch.height)

                Label {
                    id: lyricsLabel
                    anchors { left: parent.left; right: lyricsSwitch.left; rightMargin: platformStyle.paddingMedium
                              verticalCenter: parent.verticalCenter }
                    wrapMode: Text.WordWrap
                    text: "Large lyrics: easier to read in daylight"
                }
                Switch {
                    id: lyricsSwitch
                    anchors { right: parent.right; verticalCenter: parent.verticalCenter }
                    checked: page.store.lyricsScale > 1
                    onCheckedChanged: if (checked !== (page.store.lyricsScale > 1)) page.store.setLyricsLarge(checked)
                }
            }

            Label {
                x: platformStyle.paddingLarge
                width: parent.width - 2 * x
                wrapMode: Text.WordWrap
                color: platformStyle.colorNormalMid
                font.pixelSize: platformStyle.fontSizeSmall
                text: "On until a test on the N8 shows the full effects keep up (Phone test → Motion)."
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
                ListItemText { anchors.fill: parent.paddingItem; role: "Heading"; text: "Lyrics" }
            }

            Button {
                x: platformStyle.paddingLarge
                width: parent.width - 2 * x
                text: "Where lyrics come from"
                enabled: page.store.connected
                onClicked: pageStack.push(Qt.resolvedUrl("LyricsSourcesPage.qml"), {store: page.store})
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
                      + (typeof buildFeatures !== "undefined" && buildFeatures !== "full" ? " · " + buildFeatures : "")
                      + (devMode ? " · developer mode (screens load from the computer)" : "")
                      + "\nNot affiliated with Spotify. Needs Spotify Premium."
            }

            // What the start-up guard left out after a launch that closed by itself (startupguard.h).
            Label {
                x: platformStyle.paddingLarge
                width: parent.width - 2 * x
                visible: text !== ""
                wrapMode: Text.WordWrap
                textFormat: Text.PlainText
                color: platformStyle.colorNormalLight
                font.pixelSize: platformStyle.fontSizeSmall
                text: typeof startupNotes !== "undefined" ? startupNotes : ""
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
