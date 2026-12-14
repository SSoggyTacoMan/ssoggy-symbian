import QtQuick 1.1
import com.nokia.symbian 1.1

Page {
    id: page
    orientationLock: PageOrientation.LockPortrait

    property bool relay: config.get("mode", "direct") === "relay" && config.get("relayHost", "") !== ""
    property bool relayHostMissing: false
    property string pin: fetcher.pinnedFingerprint()

    tools: ToolBarLayout {
        ToolButton {
            iconSource: "toolbar-back"
            onClicked: {
                page.save();
                pageStack.pop();
            }
        }
    }

    // Saved when the page goes, however it goes (back, or the app closing), not only on Back.
    // A changed fetch path loads the catalog again through the new one.
    // Safe to call more than once: it only reloads when the path really changed.
    function save() {
        var before = fetchPath();
        var host = hostField.text.replace(/^\s+|\s+$/g, "").toLowerCase();
        var port = parseInt(portField.text, 10);
        var key = keyField.text.replace(/^\s+|\s+$/g, "");
        var wantRelay = relay && host !== "";
        config.set("mode", wantRelay ? "relay" : "direct");
        config.set("relayHost", host);
        config.set("relayPort", (port > 0 && port < 65536) ? "" + port : "9447");
        config.set("relayKey", key);
        config.set("autoCheck", autoSwitch.checked ? "1" : "0");
        if (fetchPath() !== before)
            app.refresh(true);
        if (relay && host === "") {
            relay = false;
            if (!relayHostMissing)
                app.toast("Enter a relay host to use Relay. Using Direct.");
            relayHostMissing = true;
        } else {
            relayHostMissing = false;
        }
    }
    function fetchPath() {
        var host = config.get("relayHost", "");
        return config.get("mode", "direct") === "relay" && host !== ""
            ? "relay " + host + ":" + config.get("relayPort", "9447") + " " + config.get("relayKey", "")
            : "direct";
    }
    Component.onDestruction: save()

    Rectangle {
        id: header
        anchors { left: parent.left; right: parent.right; top: parent.top }
        height: 52
        color: Qt.rgba(1, 1, 1, 0.06)
        Text {
            anchors { left: parent.left; leftMargin: platformStyle.paddingLarge; verticalCenter: parent.verticalCenter }
            text: "Settings"
            color: platformStyle.colorNormalLight
            font.family: platformStyle.fontFamilyRegular
            font.pixelSize: platformStyle.fontSizeLarge + 4
            font.bold: true
        }
        Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Qt.rgba(1, 1, 1, 0.12) }
    }

    Flickable {
        anchors { left: parent.left; right: parent.right; top: header.bottom; bottom: parent.bottom }
        contentHeight: column.height + platformStyle.paddingLarge
        clip: true

        Column {
            id: column
            width: parent.width

            ListHeading { ListItemText { anchors.fill: parent.paddingItem; role: "Heading"; text: "Fetch apps" } }

            Item {
                width: parent.width
                height: 80
                ButtonRow {
                    anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter; margins: platformStyle.paddingLarge }
                    exclusive: true
                    Button {
                        text: "Direct"
                        checked: !page.relay
                        onClicked: page.relay = false
                    }
                    Button {
                        text: "Relay"
                        checked: page.relay
                        onClicked: page.relay = true
                    }
                }
            }
            Label {
                x: platformStyle.paddingLarge
                width: parent.width - 2 * platformStyle.paddingLarge
                wrapMode: Text.WordWrap
                color: platformStyle.colorDisabledLight
                text: page.relay
                    ? "Through your relay server. Works on any firmware. No relay is set up by default: enter your own relay's host below. The certificate is pinned the first time it connects."
                    : "Straight from GitHub. Needs TLS 1.2 and current certificates (Reborn CFW). If it fails, enter your own relay under Relay."
            }

            Column {
                width: parent.width
                visible: page.relay
                spacing: platformStyle.paddingSmall

                ListHeading { ListItemText { anchors.fill: parent.paddingItem; role: "Heading"; text: "Relay" } }
                Label { x: platformStyle.paddingLarge; text: "Host (required for Relay; empty keeps Direct)" }
                TextField {
                    id: hostField
                    x: platformStyle.paddingLarge
                    width: parent.width - 2 * platformStyle.paddingLarge
                    text: config.get("relayHost", "")
                    inputMethodHints: Qt.ImhNoAutoUppercase | Qt.ImhNoPredictiveText | Qt.ImhUrlCharactersOnly
                }
                Label { x: platformStyle.paddingLarge; text: "Port" }
                TextField {
                    id: portField
                    x: platformStyle.paddingLarge
                    width: parent.width - 2 * platformStyle.paddingLarge
                    text: config.get("relayPort", "9447")
                    inputMethodHints: Qt.ImhDigitsOnly
                }
                Label { x: platformStyle.paddingLarge; text: "Key (only if the relay asks for one)" }
                TextField {
                    id: keyField
                    x: platformStyle.paddingLarge
                    width: parent.width - 2 * platformStyle.paddingLarge
                    text: config.get("relayKey", "")
                    inputMethodHints: Qt.ImhNoAutoUppercase | Qt.ImhNoPredictiveText
                }
                Label {
                    x: platformStyle.paddingLarge
                    width: parent.width - 2 * platformStyle.paddingLarge
                    wrapMode: Text.WordWrap
                    color: platformStyle.colorDisabledLight
                    text: page.pin !== "" ? "Pinned certificate:\n" + page.pin : "No certificate pinned yet. The first connection pins it."
                }
                Button {
                    x: platformStyle.paddingLarge
                    width: parent.width - 2 * platformStyle.paddingLarge
                    text: "Reset pinned certificate"
                    enabled: page.pin !== ""
                    onClicked: {
                        page.save();
                        fetcher.resetPin();
                        page.pin = fetcher.pinnedFingerprint();
                    }
                }
            }

            ListHeading { ListItemText { anchors.fill: parent.paddingItem; role: "Heading"; text: "Updates" } }
            Item {
                width: parent.width
                height: 64
                Label {
                    anchors { left: parent.left; leftMargin: platformStyle.paddingLarge; right: autoSwitch.left; verticalCenter: parent.verticalCenter }
                    wrapMode: Text.WordWrap
                    text: "Check for updates when Symstore opens"
                }
                Switch {
                    id: autoSwitch
                    anchors { right: parent.right; rightMargin: platformStyle.paddingLarge; verticalCenter: parent.verticalCenter }
                    checked: config.get("autoCheck", "1") === "1"
                }
            }

            ListHeading { ListItemText { anchors.fill: parent.paddingItem; role: "Heading"; text: "About" } }
            ListItem {
                subItemIndicator: true
                ListItemText { anchors.left: parent.paddingItem.left; anchors.top: parent.paddingItem.top; role: "Title"; text: "Test this phone" }
                ListItemText { anchors.left: parent.paddingItem.left; anchors.bottom: parent.paddingItem.bottom; role: "SubTitle"; text: "Checks downloads, TLS and the installer" }
                onClicked: {
                    page.save();
                    pageStack.push(Qt.resolvedUrl("DiagnosticsPage.qml"));
                }
            }
            Label {
                x: platformStyle.paddingLarge
                width: parent.width - 2 * platformStyle.paddingLarge
                wrapMode: Text.WordWrap
                color: platformStyle.colorDisabledLight
                text: "Symstore " + config.version + "\nApps come from github.com/" + config.repo
                    + ", unchanged: Symstore never repackages or re-signs a .sis, and checks its SHA-256 before the installer opens."
            }
        }
    }
}
