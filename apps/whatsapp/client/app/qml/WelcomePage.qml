import QtQuick 1.1
import com.nokia.symbian 1.1
import "js/Util.js" as Util

// First run: type the invite code -> Join. The app redeems it with the built-in server, keeps the key,
// trusts that server's certificate from then on and goes straight to the QR code for linking.
// Self-hosters open "Use another server" for an address and/or a long key.
Page {
    id: page
    orientationLock: PageOrientation.LockPortrait
    property bool busy: false
    property string result: ""
    property bool ok: false
    property bool fromSettings: false
    property bool advanced: fromSettings || (config.address !== "" && config.address !== config.defaultServer)

    tools: ToolBarLayout {
        ToolButton {
            iconSource: "toolbar-back"
            onClicked: page.fromSettings ? pageStack.pop() : Qt.quit()
        }
    }

    function serverText() {
        return page.advanced && address.text.replace(/\s+/g, "") !== "" ? address.text : config.defaultServer;
    }

    function fail(text) {
        busy = false;
        ok = false;
        result = text;
    }

    // Reach the server first (this also pins its certificate), then run `next`.
    function reach(next) {
        var base = config.normalize(serverText());
        if (base === "") {
            fail("That server address doesn't look right.");
            return;
        }
        busy = true;
        ok = false;
        result = "";
        config.setPending(serverText(), page.advanced ? key.text : "");
        app.request("GET", "/health", null, function (status, data) {
            if (status !== 200 || !data || !data.ok) {
                fail(status === 0 ? "Can't reach the server. Check your internet connection and try again."
                                  : "That isn't a Belle Chat server (" + status + ").");
                return;
            }
            next(base);
        }, base);
    }

    function join() {
        var code = invite.text.replace(/[^0-9]/g, "");
        if (code.length !== 9) {
            fail("The invite code has 9 digits.");
            return;
        }
        reach(function (base) {
            app.request("POST", "/invite", { code: code }, function (status, data) {
                if (status === 200 && data && data.key) {
                    config.save(serverText(), data.key);  // also keeps the certificate seen just now
                    busy = false;
                    ok = true;
                    result = "Welcome, " + data.name + "!";
                    startTimer.start();
                } else if (status === 429) {
                    fail("Too many wrong codes. Wait 10 minutes, then try again.");
                } else {
                    fail(data && data.error ? data.error : Util.friendlyError(status, data));
                }
            }, base);
        });
    }

    function useKey() {
        reach(function (base) {
            app.request("GET", "/me", null, function (s2, me) {
                if (s2 === 200 && me) {
                    config.save(serverText(), key.text);
                    busy = false;
                    ok = true;
                    result = "Connected as " + me.name;
                    startTimer.start();
                } else {
                    fail(s2 === 401 ? "The server doesn't accept this key." : Util.friendlyError(s2, me));
                }
            }, base);
        });
    }

    Timer {  // a moment to read "Welcome", then on to the QR code (or the chats when already linked)
        id: startTimer
        interval: 700
        onTriggered: app.start()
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
                text: "Type the invite code you were given. Then scan the code that appears with WhatsApp on your main phone, and you're in."
            }

            TextField {
                id: invite
                width: parent.width
                placeholderText: "123 456 789"
                font.pixelSize: platformStyle.fontSizeLarge + 4
                inputMethodHints: Qt.ImhDigitsOnly | Qt.ImhNoPredictiveText
                maximumLength: 13
                onTextChanged: if (!page.busy) page.result = ""
            }

            Button {
                width: parent.width
                text: page.busy ? "Joining..." : "Join"
                enabled: !page.busy && !page.ok
                onClicked: page.join()
            }

            Label {
                width: parent.width
                visible: page.result !== ""
                wrapMode: Text.WordWrap
                text: page.result
                color: page.ok ? app.green : "#FF8A80"
            }

            Label {  // plain text + tap area: rich-text links ignore `color` and come out dark blue
                visible: !page.advanced
                text: "Use another server, or a key"
                color: platformStyle.colorNormalLink
                font.pixelSize: platformStyle.fontSizeSmall
                font.underline: true
                MouseArea { anchors.fill: parent; anchors.margins: -10; onClicked: page.advanced = true }
            }

            Column {
                width: parent.width
                spacing: platformStyle.paddingMedium
                visible: page.advanced

                Label { text: "Server"; color: platformStyle.colorNormalMid; font.pixelSize: platformStyle.fontSizeSmall }
                TextField {
                    id: address
                    width: parent.width
                    text: config.address
                    placeholderText: config.defaultServer
                    inputMethodHints: Qt.ImhUrlCharactersOnly | Qt.ImhNoPredictiveText | Qt.ImhNoAutoUppercase
                }
                Label {
                    width: parent.width
                    wrapMode: Text.WordWrap
                    color: platformStyle.colorNormalMid
                    font.pixelSize: platformStyle.fontSizeSmall
                    text: "A name like " + config.defaultServer + " connects encrypted. A home server is typed with its port, like 192.168.1.10:8080."
                }

                Label { text: "Key (instead of an invite code)"; color: platformStyle.colorNormalMid; font.pixelSize: platformStyle.fontSizeSmall }
                TextField {
                    id: key
                    width: parent.width
                    placeholderText: config.keyHint !== "" ? "Leave empty to keep " + config.keyHint : "bc_..."
                    inputMethodHints: Qt.ImhNoPredictiveText | Qt.ImhNoAutoUppercase | Qt.ImhSensitiveData
                }
                Button {
                    width: parent.width
                    text: "Connect with key"
                    enabled: !page.busy && (key.text !== "" || config.keyHint !== "")
                    onClicked: page.useKey()
                }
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
