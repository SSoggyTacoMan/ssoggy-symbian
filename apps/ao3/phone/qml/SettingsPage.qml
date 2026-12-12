import QtQuick 1.1
import com.nokia.symbian 1.1
import "js/Api.js" as Api
import "js/Store.js" as Store

Page {
    id: settingsPage
    anchors.margins: platformStyle.paddingMedium

    title: "Settings"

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
            Button {
                text: "Save"
                onClicked: {
                    Store.set("baseUrl", urlField.text.replace(/\s+/g, ""));
                    Store.set("relayKey", keyField.text);
                    app.reloadSettings();
                    app.toast("Saved.");
                    app.pageStack.pop();
                }
            }
            Button {
                text: "Test connection"
                enabled: urlField.text !== ""
                onClicked: {
                    var x = new XMLHttpRequest();
                    x.open("GET", Api.healthUrl(urlField.text.replace(/\s+/g, "")), true);
                    x.onreadystatechange = function () {
                        if (x.readyState === 4)
                            app.toast(x.status === 200 ? "Relay answers: OK" : "No answer (HTTP " + x.status + ")");
                    };
                    x.send(null);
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
