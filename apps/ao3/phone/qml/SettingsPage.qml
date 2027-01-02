import QtQuick 1.1
import com.nokia.symbian 1.1
import "js/Api.js" as Api
import "js/Store.js" as Store

Page {
    id: settingsPage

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
                app.toast("Connected. Your library has " + Api.plural(n, "book") + ".");
            } else {
                app.toast(x.status === 403 ? "The relay answered, but the key is wrong." : app.errText(x.status, x.responseText));
            }
            settingsPage.showPin(base);
        };
        x.send(null);
    }

    function save() {
        Store.set("baseUrl", urlField.text.replace(/\s+/g, ""));
        Store.set("relayKey", keyField.text);
        Store.setNum("rechunkChars", Api.clampChars(rechunkField.text));
        app.reloadSettings();
        app.toast("Settings saved");
        app.pageStack.pop();
    }

    Flickable {
        anchors.fill: parent
        contentWidth: width
        contentHeight: col.height + 2 * platformStyle.paddingLarge
        clip: true

        Column {
            id: col
            x: platformStyle.paddingLarge
            y: platformStyle.paddingLarge
            width: parent.width - 2 * x
            spacing: platformStyle.paddingMedium

            Label { text: "Relay address"; color: app.textColor }
            TextField {
                id: urlField
                width: parent.width
                platformInverted: app.platformInverted
                text: app.baseUrl
                placeholderText: "https://your-relay.example/ao3"
                inputMethodHints: Qt.ImhNoPredictiveText | Qt.ImhUrlCharactersOnly
            }
            Label { text: "Relay key"; color: app.textColor }
            TextField {
                id: keyField
                width: parent.width
                platformInverted: app.platformInverted
                text: app.relayKey
                echoMode: TextInput.Password
            }
            Label {
                width: parent.width
                wrapMode: Text.Wrap
                font.pixelSize: platformStyle.fontSizeSmall
                color: app.subColor
                text: "The key is the one you set up the relay with. It stays on this phone and is only sent to your relay."
            }
            Button {
                width: parent.width
                platformInverted: app.platformInverted
                text: "Test connection"
                enabled: urlField.text !== "" && keyField.text !== ""
                onClicked: settingsPage.testConnection()
            }
            Label {
                visible: settingsPage.pin !== ""
                width: parent.width
                wrapMode: Text.WrapAnywhere
                font.pixelSize: platformStyle.fontSizeSmall
                color: app.subColor
                text: "Relay certificate (SHA-1): " + settingsPage.pin.toUpperCase()
            }
            Button {
                visible: settingsPage.pin !== ""
                width: parent.width
                platformInverted: app.platformInverted
                text: "Forget certificate"
                onClicked: {
                    app.trust(settingsPage.pinUrl);
                    relayTrust.forget();
                    settingsPage.pin = "";
                    app.toast("Certificate forgotten. The next connection keeps the one it sees.");
                }
            }

            Item { width: 1; height: platformStyle.paddingMedium }
            Label { text: "Theme"; color: app.textColor }
            // each swatch is drawn in its own theme's page and text colours
            Row {
                id: themes
                width: parent.width
                spacing: platformStyle.paddingMedium
                Repeater {
                    model: ListModel {
                        ListElement { key: "dark"; name: "Dark"; page: "#000000"; ink: "#FFFFFF" }
                        ListElement { key: "light"; name: "Light"; page: "#F2F2F2"; ink: "#1A1A1A" }
                        ListElement { key: "sepia"; name: "Sepia"; page: "#F4ECD8"; ink: "#3B2F1E" }
                    }
                    Rectangle {
                        width: (themes.width - 2 * themes.spacing) / 3
                        height: 64
                        color: model.page
                        border.width: app.theme === model.key ? 3 : 1
                        border.color: app.theme === model.key ? app.accentColor : app.subColor
                        Label { anchors.centerIn: parent; text: model.name; color: model.ink; textFormat: Text.PlainText }
                        MouseArea {
                            anchors.fill: parent
                            onClicked: { Store.set("theme", model.key); app.theme = model.key; }
                        }
                    }
                }
            }

            Item { width: 1; height: platformStyle.paddingMedium }
            Label { text: "Page length"; color: app.textColor }
            TextField {
                id: rechunkField
                width: parent.width
                platformInverted: app.platformInverted
                text: "" + app.rechunkChars
                inputMethodHints: Qt.ImhDigitsOnly
            }
            Label {
                width: parent.width
                wrapMode: Text.Wrap
                font.pixelSize: platformStyle.fontSizeSmall
                color: app.subColor
                text: "In characters, from 1,000 to 20,000. To use it on a book you already have, open the book and choose Change page length from its menu."
            }

            Item { width: 1; height: platformStyle.paddingMedium }
            Label {
                width: parent.width
                wrapMode: Text.Wrap
                color: app.textColor
                text: "Pages you've read are saved on this phone so you can reread them offline."
            }
            Button {
                width: parent.width
                platformInverted: app.platformInverted
                text: "Clear saved pages"
                onClicked: {
                    Store.clearContentCache();
                    app.toast("Saved pages cleared");
                }
            }
        }
    }

    tools: ToolBarLayout {
        ToolButton {
            iconSource: "toolbar-back"
            platformInverted: app.platformInverted
            onClicked: app.pageStack.pop()
        }
        ToolButton {
            text: "Save"
            platformInverted: app.platformInverted
            onClicked: settingsPage.save()
        }
    }
}
