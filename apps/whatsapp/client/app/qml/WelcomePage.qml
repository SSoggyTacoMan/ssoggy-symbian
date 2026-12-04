import QtQuick 1.1
import com.nokia.symbian 1.1
import "js/Util.js" as Util

// First run: relay address + personal key -> Test connection -> Continue.
Page {
    id: page
    orientationLock: PageOrientation.LockPortrait
    property bool tested: false
    property bool busy: false
    property string result: ""
    property bool fromSettings: false

    tools: ToolBarLayout {
        ToolButton {
            iconSource: "toolbar-back"
            onClicked: page.fromSettings ? pageStack.pop() : Qt.quit()
        }
    }

    function test() {
        var base = config.normalize(address.text);
        if (base === "") {
            result = "Enter the server address, e.g. 192.168.1.10:8080";
            return;
        }
        busy = true;
        tested = false;
        result = "";
        config.setPending(address.text, key.text);
        app.request("GET", "/health", null, function (status, data) {
            if (status !== 200 || !data || !data.ok) {
                busy = false;
                result = status === 0 ? "Can't reach " + base + ". Check the address and your connection." : "That isn't a Belle Chat server (" + status + ")";
                return;
            }
            var tls = base.indexOf("https:") === 0;
            app.request("GET", "/me", null, function (s2, me) {
                busy = false;
                if (s2 === 200 && me) {
                    tested = true;
                    result = "Connected as " + me.name
                             + (tls ? "\nEncrypted. Server certificate " + config.pendingCertHint() : "");
                } else {
                    result = s2 === 401 ? "The server doesn't accept this key." : Util.friendlyError(s2, me);
                }
            }, base);
        }, base);
    }

    function proceed() {
        config.save(address.text, key.text);
        app.start();
    }

    Flickable {
        id: flick
        anchors.fill: parent
        contentHeight: column.height + 2 * platformStyle.paddingLarge
        clip: true

        Column {
            id: column
            x: platformStyle.paddingLarge
            y: platformStyle.paddingLarge
            width: parent.width - 2 * platformStyle.paddingLarge
            spacing: platformStyle.paddingLarge

            Row {
                spacing: platformStyle.paddingLarge
                Image {
                    source: "../icons/bellechat.svg"
                    width: 56
                    height: 56
                    sourceSize.width: 56
                    sourceSize.height: 56
                    smooth: true
                }
                Column {
                    anchors.verticalCenter: parent.verticalCenter
                    Label { text: "Belle Chat"; font.pixelSize: platformStyle.fontSizeLarge + 6; font.bold: true }
                    Label { text: "Unofficial client for WhatsApp"; color: platformStyle.colorNormalMid; font.pixelSize: platformStyle.fontSizeSmall }
                }
            }

            Label {
                width: parent.width
                wrapMode: Text.WordWrap
                text: "Connects to the Belle Chat server on your home network. Ask the person who runs it for the address and your personal key."
            }

            Label { text: "Server address"; color: platformStyle.colorNormalMid; font.pixelSize: platformStyle.fontSizeSmall }
            TextField {
                id: address
                width: parent.width
                text: config.address
                placeholderText: "192.168.1.10:8080"
                inputMethodHints: Qt.ImhUrlCharactersOnly | Qt.ImhNoPredictiveText | Qt.ImhNoAutoUppercase
                onTextChanged: page.tested = false
            }

            Label { text: "Your key"; color: platformStyle.colorNormalMid; font.pixelSize: platformStyle.fontSizeSmall }
            TextField {
                id: key
                width: parent.width
                placeholderText: config.keyHint !== "" ? "Leave empty to keep " + config.keyHint : "bc_..."
                inputMethodHints: Qt.ImhNoPredictiveText | Qt.ImhNoAutoUppercase | Qt.ImhSensitiveData
                onTextChanged: page.tested = false
            }

            Button {
                width: parent.width
                text: page.busy ? "Testing..." : "Test connection"
                enabled: !page.busy
                onClicked: page.test()
            }

            Label {
                width: parent.width
                visible: page.result !== ""
                wrapMode: Text.WordWrap
                text: page.result
                color: page.tested ? app.green : "#FF8A80"
            }

            Button {
                width: parent.width
                visible: page.tested
                text: "Continue"
                onClicked: page.proceed()
            }

            Label {
                width: parent.width
                wrapMode: Text.WordWrap
                color: platformStyle.colorNormalMid
                font.pixelSize: platformStyle.fontSizeSmall
                text: "Not affiliated with WhatsApp or Meta. Linking an unofficial client can get a number restricted or banned. Use it only with a number you're willing to risk."
            }
        }
    }

    ScrollDecorator { flickableItem: flick }
}
