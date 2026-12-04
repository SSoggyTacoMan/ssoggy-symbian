// First run: find the computer running the Symspot relay and pair with it.
//
// Pairing: the phone asks the relay for a code, shows it, and waits while
// you approve the same code on the computer's setup page. The relay then
// hands this phone a token it sends with every request.
import QtQuick 1.1
import com.nokia.symbian 1.1
import "../components"
import "../js/relay.js" as Relay
import "../js/pending.js" as Pending

Page {
    id: page
    property Item store
    property bool showMiniPlayer: false
    property string message: ""   // shown on the start screen (e.g. after unpairing)
    property string mode: "find"  // find | manual | pairing
    property string target: ""    // relay being paired with
    property string pairId: ""
    property string code: ""
    property string error: ""
    property bool busy: false

    signal paired()
    signal exitRequested()

    orientationLock: PageOrientation.LockPortrait

    ListModel { id: found }

    function connectTo(address) {
        var base = relay.normalize(address);
        if (base === "") {
            error = "That doesn't look like an address. Try 192.168.1.20:8800.";
            return;
        }
        Pending.abort();
        error = "";
        busy = true;
        target = base;
        // First a quick check that a Symspot relay answers there.
        Pending.set(Relay.request("GET", base + "/v1/health", null, function (err, body) {
            if (err || !body || body.name !== "symspot-relay") {
                busy = false;
                error = err && err.code !== "network"
                        ? "Something answered at " + base + ", but it isn't Symspot."
                        : "Can't reach " + base + ". Is the relay running, and is its port open to this phone?";
                return;
            }
            Pending.set(Relay.request("POST", base + "/v1/pair", {name: "Nokia N8"}, function (err2, pair) {
                busy = false;
                if (err2 || !pair || !pair.id) {
                    error = "The computer didn't accept the pairing request. Try again.";
                    return;
                }
                pairId = pair.id;
                code = pair.code;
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
                relay.base = target;
                relay.token = body.token;
                settings.setValue("relay/base", target);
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
        Pending.abort();
        mode = "find";
        busy = false;
        error = reason || "";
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

            Text {
                color: "#1db954"
                font.family: platformStyle.fontFamilyRegular
                font.pixelSize: 40
                font.bold: true
                text: "Symspot"
            }

            Text {
                width: parent.width
                wrapMode: Text.WordWrap
                color: platformStyle.colorNormalLight
                font.family: platformStyle.fontFamilyRegular
                font.pixelSize: platformStyle.fontSizeMedium
                text: "Spotify on your N8, through the Symspot relay on your computer or server. On the same WLAN it’s found automatically; otherwise type its address below."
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
                text: page.error
            }

            ListHeading {
                width: parent.width
                ListItemText {
                    anchors.fill: parent.paddingItem
                    role: "Heading"
                    text: relay.discovering ? "Looking for your computer…" : "Computers found"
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
                        ListItemText { mode: foundItem.mode; role: "Title"; text: model.name }
                        ListItemText { mode: foundItem.mode; role: "SubTitle"; text: model.url }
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
                text: "Nothing found on this WLAN. If the relay runs on a server, type its address below (for example 203.0.113.10:8800)."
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
                ListItemText { anchors.fill: parent.paddingItem; role: "Heading"; text: "Or enter the address" }
            }

            TextField {
                id: address
                width: parent.width
                placeholderText: "192.168.1.20:8800"
                text: relay.base
                inputMethodHints: Qt.ImhNoAutoUppercase | Qt.ImhNoPredictiveText | Qt.ImhUrlCharactersOnly
            }

            Button {
                width: parent.width
                text: "Connect"
                enabled: !page.busy && address.text !== ""
                onClicked: page.connectTo(address.text)
            }
        }
    }

    // --- pairing -------------------------------------------------------------
    Column {
        anchors.centerIn: parent
        width: parent.width - 4 * platformStyle.paddingLarge
        spacing: platformStyle.paddingLarge * 1.5
        visible: page.mode === "pairing"

        Text {
            width: parent.width
            horizontalAlignment: Text.AlignHCenter
            wrapMode: Text.WordWrap
            color: platformStyle.colorNormalLight
            font.family: platformStyle.fontFamilyRegular
            font.pixelSize: platformStyle.fontSizeLarge
            font.bold: true
            text: "Approve this phone on your computer"
        }

        Text {
            anchors.horizontalCenter: parent.horizontalCenter
            color: "#1db954"
            font.family: platformStyle.fontFamilyRegular
            font.pixelSize: 64
            font.bold: true
            font.letterSpacing: 8
            text: page.code
        }

        Text {
            width: parent.width
            horizontalAlignment: Text.AlignHCenter
            wrapMode: Text.WordWrap
            color: platformStyle.colorNormalMid
            font.family: platformStyle.fontFamilyRegular
            font.pixelSize: platformStyle.fontSizeSmall
            text: "Open the relay’s setup page (http://127.0.0.1:8800/setup on its computer, or through your SSH tunnel) and approve the code shown here."
        }

        BusyIndicator {
            anchors.horizontalCenter: parent.horizontalCenter
            width: 40
            height: 40
            running: page.mode === "pairing"
        }

        Button {
            anchors.horizontalCenter: parent.horizontalCenter
            text: "Cancel"
            onClicked: page.cancel("")
        }
    }

    Component.onCompleted: relay.discover()
    Component.onDestruction: {
        poller.stop();
        Pending.abort();
    }
}
