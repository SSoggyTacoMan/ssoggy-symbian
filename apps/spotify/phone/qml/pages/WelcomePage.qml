// First run: find the computer running the Symspot relay and pair with it.
//
// Pairing: the phone asks the relay for a code, shows it, and waits while
// you enter it on the relay's setup site (any computer, for a relay with a
// public site; the first time, that makes your account) or approve it on the
// setup page of the relay computer. The
// relay then hands this phone a token it sends with every request.
//
// Over HTTPS the relay's certificate is its own (self-signed). The phone
// shows its fingerprint while pairing, so you can compare it with the setup
// page, and pins it once you approve: later connections must show the same.
import QtQuick 1.1
import com.nokia.symbian 1.1
import "../components"
import "../js/relay.js" as Relay
import "../js/pending.js" as Pending
import "../js/util.js" as Util
import "../js/config.js" as Config

Page {
    id: page
    property Item store
    property bool showMiniPlayer: false
    property string message: ""   // shown on the start screen (e.g. after unpairing)
    property string mode: "find"  // find | manual | pairing
    property string target: ""    // relay being paired with
    property string pairId: ""
    property string code: ""
    property string link: ""         // the relay's public setup site, if it has one
    property string codeLink: ""     // that site with this code filled in (also as a QR code)
    property bool autoTried: false   // connected to the built-in relay by itself once
    property string error: ""
    property bool busy: false
    property string fingerprint: ""  // relay's certificate (HTTPS), pinned on approval
    property string fallback: ""     // plain-HTTP address to try next (LAN only)
    property bool away: false        // another page (Local) is on top of this one
    property bool autoHeld: false    // the automatic connection waited for that

    signal paired()
    signal exitRequested()

    orientationLock: PageOrientation.LockPortrait

    ListModel { id: found }

    function connectTo(address) {
        var typed = address.replace(/^\s+|\s+$/g, "");
        var base = relay.normalize(typed);
        if (base === "") {
            error = "That doesn't look like an address. Try symspot.example.com or 192.168.1.20.";
            return;
        }
        // A LAN address typed without a port may be a relay that has no
        // HTTPS: try its plain-HTTP port next. Never for internet addresses,
        // where that would let someone in between turn the encryption off.
        fallback = "";
        if (typed.indexOf("://") < 0 && !/:\d+\/?$/.test(typed)
                && Util.isPrivateHost(Util.hostOf(base)))
            fallback = relay.normalize(typed + ":8800");
        if (base.indexOf("https://") === 0 && !sslSupported) {
            if (fallback === "") {
                error = "This phone's Qt has no HTTPS support, so it can only reach a relay on the same WLAN.";
                return;
            }
            base = fallback;
            fallback = "";
        }
        check(base);
    }

    function check(base) {
        Pending.abort();
        error = "";
        busy = true;
        target = base;
        fingerprint = "";
        relay.setPairingTarget(base);
        // First a quick check that a Symspot relay answers there. Across the
        // internet a blocked port can hang for minutes, so give up sooner.
        connectTimeout.restart();
        Pending.set(Relay.request("GET", base + "/v1/health", null, function (err, body) {
            connectTimeout.stop();
            if (err && err.code === "network" && fallback !== "") {
                var next = fallback;
                fallback = "";
                check(next);
                return;
            }
            if (err || !body || body.name !== "symspot-relay") {
                busy = false;
                relay.setPairingTarget("");
                error = err && err.code !== "network"
                        ? "Something answered at " + base + ", but it isn't Symspot."
                        : "Can't reach " + base + ". Is the relay running, and is its port open to this phone?";
                return;
            }
            if (base.indexOf("https://") === 0) {
                fingerprint = relay.fingerprintFor(base);
                if (fingerprint === "") {
                    busy = false;
                    relay.setPairingTarget("");
                    error = "Couldn't read the relay's certificate at " + base + ".";
                    return;
                }
            }
            Pending.set(Relay.request("POST", base + "/v1/pair", {name: "Nokia N8"}, function (err2, pair) {
                busy = false;
                if (err2 || !pair || !pair.id) {
                    relay.setPairingTarget("");
                    error = "The computer didn't accept the pairing request. Try again.";
                    return;
                }
                pairId = pair.id;
                code = pair.code;
                link = pair.link || "";
                codeLink = pair.code_link || "";
                mode = "pairing";
                poller.start();
            }));
        }));
    }

    function checkPairing() {
        Pending.set(Relay.request("GET", target + "/v1/pair/" + pairId, null, function (err, body) {
            if (mode !== "pairing")
                return;
            if (err) {
                if (err.code !== "network")
                    poller.stop();
                return;   // network blips: keep asking
            }
            if (body.state === "approved" && body.token) {
                poller.stop();
                // The token must have come from the relay whose key was shown.
                if (fingerprint !== "" && relay.fingerprintFor(target) !== fingerprint) {
                    cancel("The relay's certificate changed during pairing, so it wasn't saved. Try again.");
                    return;
                }
                relay.pin = fingerprint;
                relay.base = target;
                relay.token = body.token;
                relay.setPairingTarget("");
                settings.setValue("relay/base", target);
                settings.setValue("relay/pin", fingerprint);
                settings.setValue("relay/token", body.token);
                page.paired();
            } else if (body.state === "denied") {
                cancel("Pairing was declined on the computer.");
            } else if (body.state === "expired") {
                cancel("The code expired. Try again.");
            }
        }));
    }

    function cancel(reason) {
        poller.stop();
        connectTimeout.stop();
        Pending.abort();
        relay.setPairingTarget("");
        mode = "find";
        busy = false;
        error = reason || "";
    }

    Timer {
        id: connectTimeout
        interval: 15000
        onTriggered: {
            Pending.abort();
            if (page.fallback !== "") {
                var next = page.fallback;
                page.fallback = "";
                page.check(next);
                return;
            }
            page.busy = false;
            relay.setPairingTarget("");
            page.error = "No answer from " + page.target + ". Is the relay running, and is its port open to this phone?";
        }
    }

    Timer {
        id: poller
        interval: 1500
        repeat: true
        onTriggered: page.checkPairing()
    }

    Connections {
        target: relay
        onRelayFound: found.append({url: url, name: name})
        // Nothing on this WLAN: go to the built-in relay by itself, so a
        // fresh install goes straight to its code. Not after an unpairing
        // (the message explains that first) and only once.
        onDiscoveringChanged: page.maybeAutoConnect()
    }

    function maybeAutoConnect() {
        if (!relay.discovering && found.count === 0 && !autoTried && mode === "find"
                && !busy && message === "" && Config.defaultRelay !== "") {
            if (away) {
                autoHeld = true;   // tried again when this page is back on top
                return;
            }
            autoTried = true;
            connectTo(Config.defaultRelay);
        }
    }

    tools: ToolBarLayout {
        ToolButton {
            iconSource: "toolbar-back"
            onClicked: {
                if (page.mode === "find")
                    page.exitRequested();
                else
                    page.cancel("");
            }
        }
        ToolButton {
            iconSource: "toolbar-refresh"
            enabled: page.mode === "find" && !relay.discovering
            onClicked: {
                found.clear();
                relay.discover();
            }
        }
    }

    // The colour mesh other pages get from the relay; there is none to ask yet.
    Image {
        anchors.fill: parent
        asynchronous: true
        fillMode: Image.Stretch
        sourceSize.width: 360
        sourceSize.height: 640
        source: "../images/welcome_mesh.jpg"
    }
    Rectangle {
        anchors.fill: parent
        color: "#59000000"
    }

    // --- find / manual -----------------------------------------------------
    Flickable {
        anchors.fill: parent
        contentHeight: startColumn.height + 2 * platformStyle.paddingLarge
        visible: page.mode !== "pairing"
        clip: true

        Column {
            id: startColumn
            x: platformStyle.paddingLarge
            y: platformStyle.paddingLarge
            width: parent.width - 2 * x
            spacing: platformStyle.paddingLarge

            Row {
                spacing: platformStyle.paddingMedium

                Rectangle {
                    width: 44
                    height: 44
                    radius: 22
                    color: "#1db954"
                    anchors.verticalCenter: parent.verticalCenter

                    Image {
                        anchors.centerIn: parent
                        width: 26
                        height: 26
                        smooth: true
                        source: "../images/note.png"
                    }
                }

                Text {
                    anchors.verticalCenter: parent.verticalCenter
                    color: platformStyle.colorNormalLight
                    font.family: platformStyle.fontFamilyRegular
                    font.pixelSize: 34
                    font.bold: true
                    text: "Symspot"
                }
            }

            Text {
                width: parent.width
                wrapMode: Text.WordWrap
                color: platformStyle.colorNormalLight
                font.family: platformStyle.fontFamilyRegular
                font.pixelSize: platformStyle.fontSizeMedium
                text: "Spotify on your N8, through your Symspot relay."
            }

            Text {
                width: parent.width
                wrapMode: Text.WordWrap
                visible: page.message !== ""
                color: "#ffb74d"
                font.family: platformStyle.fontFamilyRegular
                font.pixelSize: platformStyle.fontSizeSmall
                text: page.message
            }

            Text {
                width: parent.width
                wrapMode: Text.WordWrap
                visible: page.error !== ""
                color: "#e57373"
                font.family: platformStyle.fontFamilyRegular
                font.pixelSize: platformStyle.fontSizeSmall
                textFormat: Text.PlainText   // remote string: never auto-detect rich text
                text: page.error
            }

            CapsuleButton {
                width: parent.width
                visible: Config.defaultRelay !== ""
                enabled: !page.busy
                text: "Connect to " + Config.defaultRelay
                onClicked: page.connectTo(Config.defaultRelay)
            }

            ListHeading {
                width: parent.width
                ListItemText {
                    anchors.fill: parent.paddingItem
                    role: "Heading"
                    text: relay.discovering ? "Looking on this WLAN…" : "Relay on this WLAN"
                }
            }

            Repeater {
                model: found

                ListItem {
                    id: foundItem
                    width: startColumn.width
                    subItemIndicator: true
                    enabled: !page.busy
                    onClicked: page.connectTo(model.url)

                    Column {
                        anchors.fill: foundItem.paddingItem
                        ListItemText { mode: foundItem.mode; role: "Title"; text: model.name; textFormat: Text.PlainText }  // remote string: never auto-detect rich text
                        ListItemText { mode: foundItem.mode; role: "SubTitle"; text: model.url; textFormat: Text.PlainText }  // remote string: never auto-detect rich text
                    }
                }
            }

            Text {
                width: parent.width
                wrapMode: Text.WordWrap
                visible: !relay.discovering && found.count === 0
                color: platformStyle.colorNormalMid
                font.family: platformStyle.fontFamilyRegular
                font.pixelSize: platformStyle.fontSizeSmall
                text: Config.defaultRelay !== ""
                      ? "None found nearby. That's fine: the button above connects over the internet."
                      : "No relay found nearby. For a relay on a server, type its address below, such as symspot.example.com."
            }

            BusyIndicator {
                anchors.horizontalCenter: parent.horizontalCenter
                width: 40
                height: 40
                running: relay.discovering || page.busy
                visible: running
            }

            ListHeading {
                width: parent.width
                ListItemText { anchors.fill: parent.paddingItem; role: "Heading"; text: "Another relay" }
            }

            TextField {
                id: address
                width: parent.width
                placeholderText: "symspot.example.com or 192.168.1.20"
                text: relay.base
                inputMethodHints: Qt.ImhNoAutoUppercase | Qt.ImhNoPredictiveText | Qt.ImhUrlCharactersOnly
            }

            CapsuleButton {
                width: parent.width
                quiet: Config.defaultRelay !== ""
                text: "Connect"
                enabled: !page.busy && address.text !== ""
                onClicked: page.connectTo(address.text)
            }

            // The phone's own music needs no relay.
            ListHeading {
                width: parent.width
                ListItemText { anchors.fill: parent.paddingItem; role: "Heading"; text: "Without a relay" }
            }

            CapsuleButton {
                width: parent.width
                quiet: true
                text: "Play music on this phone"
                onClicked: page.store.navigate("Local", {})
            }
        }
    }

    // --- pairing -------------------------------------------------------------
    Flickable {
        id: pairFlick
        anchors.fill: parent
        visible: page.mode === "pairing"
        contentHeight: pairColumn.height + 2 * platformStyle.paddingLarge
        clip: true

        Column {
            id: pairColumn
            x: 2 * platformStyle.paddingLarge
            y: platformStyle.paddingLarge
            width: pairFlick.width - 4 * platformStyle.paddingLarge
            spacing: platformStyle.paddingMedium

            Text {
                width: parent.width
                horizontalAlignment: Text.AlignHCenter
                wrapMode: Text.WordWrap
                color: platformStyle.colorNormalLight
                font.family: platformStyle.fontFamilyRegular
                font.pixelSize: platformStyle.fontSizeLarge
                font.bold: true
                text: page.link !== "" ? "Sign in on another device" : "Pair on a computer"
            }

            Text {
                width: parent.width
                horizontalAlignment: Text.AlignHCenter
                wrapMode: Text.WordWrap
                color: platformStyle.colorNormalMid
                font.family: platformStyle.fontFamilyRegular
                font.pixelSize: platformStyle.fontSizeSmall
                text: page.link !== ""
                      ? "On a computer or another phone, open this link (or scan the code):"
                      : "On the relay computer, open"
            }

            // symspot.example.com/c/KQ7M4HXT: the site with this code filled in.
            Text {
                width: parent.width
                horizontalAlignment: Text.AlignHCenter
                wrapMode: Text.WrapAnywhere
                color: platformStyle.colorNormalLight
                font.family: platformStyle.fontFamilyRegular
                font.pixelSize: platformStyle.fontSizeMedium
                font.bold: true
                text: page.codeLink !== "" ? page.codeLink.replace(/^https?:[\/]{2}/, "")
                      : page.link !== "" ? page.link.replace(/^https?:[\/]{2}/, "")
                      : "127.0.0.1:8800/setup"
            }

            // The same link as a QR code, drawn by the relay.
            Rectangle {
                anchors.horizontalCenter: parent.horizontalCenter
                width: 168
                height: 168
                color: "#ffffff"
                visible: page.codeLink !== "" && qr.status !== Image.Error

                // Natural size: the relay draws whole pixels per square,
                // which scaling would smear.
                Image {
                    id: qr
                    anchors.centerIn: parent
                    smooth: false
                    asynchronous: true
                    source: page.codeLink !== "" && page.pairId !== ""
                            ? page.target + "/v1/pair/" + page.pairId + "/qr?s=160" : ""
                }
            }

            Text {
                width: parent.width
                horizontalAlignment: Text.AlignHCenter
                color: platformStyle.colorNormalMid
                font.family: platformStyle.fontFamilyRegular
                font.pixelSize: platformStyle.fontSizeSmall
                text: page.link !== "" ? "Your code (check it matches there):" : "and approve this code:"
            }

            // "KQ7M-4HXT": nine characters, so smaller than a 4-digit code was.
            Text {
                anchors.horizontalCenter: parent.horizontalCenter
                color: "#1db954"
                font.family: platformStyle.fontFamilyRegular
                font.pixelSize: page.code.length > 6 ? 40 : 64
                font.bold: true
                font.letterSpacing: page.code.length > 6 ? 2 : 8
                text: page.code
            }

            Text {
                width: parent.width
                horizontalAlignment: Text.AlignHCenter
                wrapMode: Text.WordWrap
                visible: page.link !== ""
                color: platformStyle.colorNormalMid
                font.family: platformStyle.fontFamilyRegular
                font.pixelSize: platformStyle.fontSizeSmall
                text: "First time? That makes your account, and the site walks you through connecting Spotify "
                      + "(about five minutes). Already have an account? Sign in there first, then enter the code."
            }

            // The relay's key, to compare with the setup page (HTTPS only).
            Rectangle {
                width: parent.width
                height: keyColumn.height + 2 * platformStyle.paddingMedium
                visible: page.fingerprint !== ""
                radius: 8
                color: "#66000000"
                border.color: "#33ffffff"

                Column {
                    id: keyColumn
                    anchors.centerIn: parent
                    width: parent.width - 2 * platformStyle.paddingLarge
                    spacing: 2

                    Text {
                        width: parent.width
                        horizontalAlignment: Text.AlignHCenter
                        color: "#1db954"
                        font.family: platformStyle.fontFamilyRegular
                        font.pixelSize: platformStyle.fontSizeSmall
                        text: "Encrypted connection"
                    }
                    Text {
                        width: parent.width
                        horizontalAlignment: Text.AlignHCenter
                        wrapMode: Text.WordWrap
                        color: platformStyle.colorNormalMid
                        font.family: platformStyle.fontFamilyRegular
                        font.pixelSize: platformStyle.fontSizeSmall
                        text: page.link !== ""
                              ? "The site shows a key too. Only enter the code if they match."
                              : "The setup page should show this key. If not, cancel."
                    }
                    Text {
                        width: parent.width
                        horizontalAlignment: Text.AlignHCenter
                        color: platformStyle.colorNormalLight
                        font.family: "Courier"
                        font.pixelSize: platformStyle.fontSizeMedium
                        font.bold: true
                        text: Util.shortFp(page.fingerprint)
                    }
                }
            }

            Text {
                width: parent.width
                horizontalAlignment: Text.AlignHCenter
                wrapMode: Text.WordWrap
                visible: page.fingerprint === "" && page.target.indexOf("http://") === 0
                color: "#ffb74d"
                font.family: platformStyle.fontFamilyRegular
                font.pixelSize: platformStyle.fontSizeSmall
                text: "Not encrypted: fine on your own WLAN, not over the internet."
            }

            BusyIndicator {
                anchors.horizontalCenter: parent.horizontalCenter
                width: 32
                height: 32
                running: page.mode === "pairing"
            }

            CapsuleButton {
                anchors.horizontalCenter: parent.horizontalCenter
                width: 200
                quiet: true
                text: "Cancel"
                onClicked: page.cancel("")
            }
        }
    }

    // Covered by the Local page: stop connecting or pairing, so a relay that
    // answers later can't replace the page in use with the main screen.
    onStatusChanged: {
        if (status === PageStatus.Deactivating) {
            away = true;
            if (busy || mode === "pairing")
                cancel("");
        } else if (status === PageStatus.Activating) {
            away = false;
            if (autoHeld) {
                autoHeld = false;
                maybeAutoConnect();
            }
        }
    }

    Component.onCompleted: {
        relay.discover();
        maybeAutoConnect();   // no WLAN to look on: go straight on
    }
    Component.onDestruction: {
        poller.stop();
        Pending.abort();
        relay.setPairingTarget("");
    }
}
