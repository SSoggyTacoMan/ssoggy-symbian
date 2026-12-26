import QtQuick 1.1
import com.nokia.symbian 1.1
import "js/Api.js" as Api
import "js/Store.js" as Store

Page {
    id: settingsPage
    anchors.margins: platformStyle.paddingMedium

    Rectangle { anchors.fill: parent; color: app.pageColor; z: -1 }  // theme background


    // Verifies the entered URL *and key* by listing the library: 200 means both are good.
    // Optional overrides make the flow testable without touching the fields.
    // The kept certificate of the last address shown, and that address: the field may have changed
    // since, and "Forget" must remove the certificate on screen.
    property string pin: ""
    property string pinUrl: ""
    function showPin(url) {
        if (typeof relayTrust === "undefined")
            return;
        app.trust(url);
        pinUrl = url;
        pin = relayTrust.fingerprint();
    }
    Component.onCompleted: showPin(app.baseUrl)

    function testConnection(urlOverride, keyOverride) {
        var base = (urlOverride !== undefined ? urlOverride : urlField.text).replace(/\s+/g, "");
        var key = keyOverride !== undefined ? keyOverride : keyField.text;
        app.trust(base);
        var x = new XMLHttpRequest();
        x.open("GET", Api.libUrl(base), true);
        x.setRequestHeader("X-Relay-Key", key);
        x.onreadystatechange = function () {
            if (x.readyState !== 4)
                return;
            if (x.status === 200) {
                var p = Api.parseJson(x.responseText);
                var n = p.ok && p.data && p.data.books ? p.data.books.length : 0;
                app.toast("Relay OK — " + n + " book" + (n === 1 ? "" : "s"));
            } else {
                app.toast(x.status === 403 ? "Relay answered, but the key is wrong"
                          : x.status === 0 ? app.errText(0, "", {ok: false}) : "No answer (HTTP " + x.status + ")");
            }
            settingsPage.showPin(base);
        };
        x.send(null);
    }

    Flickable {
        anchors.fill: parent
        contentWidth: width
        contentHeight: col.height
        clip: true

        Column {
            id: col
            width: parent.width
            spacing: platformStyle.paddingLarge

            Label { text: "Relay URL"; font.bold: true }
            TextField {
                id: urlField
                width: parent.width
                text: app.baseUrl
                placeholderText: "https://your-relay.example/ao3"
                inputMethodHints: Qt.ImhNoPredictiveText | Qt.ImhUrlCharactersOnly
            }
            Label { text: "Relay key"; font.bold: true }
            TextField {
                id: keyField
                width: parent.width
                text: app.relayKey
                echoMode: TextInput.Password
                placeholderText: "X-Relay-Key value"
            }
            Label {
                text: "The key is sent as the X-Relay-Key header on every request and stored only on this phone."
                font.italic: true
                wrapMode: Text.Wrap
                width: parent.width
            }
            Label {
                visible: settingsPage.pin !== ""
                text: "Relay certificate (SHA-1): " + settingsPage.pin.toUpperCase()
                wrapMode: Text.WrapAnywhere
                width: parent.width
                color: app.subColor
            }
            Button {
                visible: settingsPage.pin !== ""
                text: "Forget relay certificate"
                onClicked: {
                    app.trust(settingsPage.pinUrl);
                    relayTrust.forget();
                    settingsPage.pin = "";
                    app.toast("Forgotten. The next connection keeps the certificate it sees.");
                }
            }
            Label { text: "Theme"; font.bold: true }
            Row {
                spacing: platformStyle.paddingSmall
                Button {
                    text: app.theme === "dark" ? "Dark ✓" : "Dark"
                    onClicked: { Store.set("theme", "dark"); app.reloadSettings(); }
                }
                Button {
                    text: app.theme === "light" ? "Light ✓" : "Light"
                    onClicked: { Store.set("theme", "light"); app.reloadSettings(); }
                }
                Button {
                    text: app.theme === "sepia" ? "Sepia ✓" : "Sepia"
                    onClicked: { Store.set("theme", "sepia"); app.reloadSettings(); }
                }
            }
            Label {
                text: app.theme + " theme on"
                font.italic: true
                color: app.subColor
            }
            Button {
                text: "Save"
                onClicked: {
                    Store.set("baseUrl", urlField.text.replace(/\s+/g, ""));
                    Store.set("relayKey", keyField.text);
                    Store.setNum("rechunkChars", Api.clampChars(rechunkField.text));
                    app.reloadSettings();
                    app.toast("Saved.");
                    app.pageStack.pop();
                }
            }
            Button {
                text: "Test connection"
                enabled: urlField.text !== "" && keyField.text !== ""
                onClicked: settingsPage.testConnection()
            }
            Label { text: "Page size for re-chunking a book (1000–20000)"; font.bold: true }
            TextField {
                id: rechunkField
                width: parent.width
                text: "" + app.rechunkChars
                inputMethodHints: Qt.ImhDigitsOnly
            }
            Label { text: "Cached book text on this phone"; font.bold: true }
            Button {
                text: "Clear cached books and pages"
                onClicked: {
                    Store.clearContentCache();
                    app.toast("Local cache cleared.");
                }
            }
        }
    }

    tools: ToolBarLayout {
        ToolButton {
            text: "Back"
            onClicked: app.pageStack.pop()
        }
    }
}
