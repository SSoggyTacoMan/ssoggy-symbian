import QtQuick 1.1
import com.nokia.symbian 1.1
import "js/Util.js" as Util
import "js/Store.js" as Store

// First run. The app asks the built-in server how phones join:
//  - open server (RELAY_SIGNUP=open): it signs up by itself and goes straight to the QR code, nothing to type;
//  - invite-only: type the invite code -> Join, then the QR code.
// Either way it keeps the key and trusts that server's certificate from then on.
// Self-hosters open "Use another server" for an address and/or a long key.
Page {
    id: page
    orientationLock: PageOrientation.LockPortrait
    property bool busy: false
    property string result: ""
    property bool ok: false
    property bool fromSettings: false
    property bool advanced: fromSettings || (config.address !== "" && config.address !== config.defaultServer)
    // "": still asking the server; "open" | "invite" | "unreachable"
    property string signupMode: fromSettings ? "invite" : ""
    property bool autoJoining: !advanced && (signupMode === "" || (signupMode === "open" && (busy || ok)))
    // Pairing instead of an invite code: the phone shows pairCode, the server owner approves it.
    property string pairCode: ""
    property string pairToken: ""
    property string pairServer: ""
    property string pairBase: ""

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
        var server = serverText();
        var base = config.normalize(server);
        if (base === "") {
            fail("That server address doesn't look right.");
            return;
        }
        busy = true;
        ok = false;
        result = "";
        config.setPending(server, page.advanced ? key.text : "");
        app.request("GET", "/health", null, function (status, data) {
            if (status !== 200 || !data || !data.ok) {
                fail(status === 0 ? "Can't reach the server. Check your internet connection and try again."
                                  : "That isn't a Symchat server (" + status + ").");
                if (page.signupMode === "")
                    page.signupMode = "unreachable";
                return;
            }
            next(base, data, server);
        }, base);
    }

    // First screen: find out how this server lets phones in, and join by itself when it can.
    function probe() {
        signupMode = "";
        reach(function (base, health, server) {
            if (health.signup === "open") {
                signupMode = "open";
                signup(base, server);
            } else {
                busy = false;
                signupMode = "invite";
            }
        });
    }

    function signup(base, server) {
        busy = true;
        app.request("POST", "/signup", {}, function (status, data) {
            if (status === 200 && data && data.key) {
                config.save(server, data.key);  // also keeps the certificate seen just now
                app.accountChanged();  // replies for the old account are stale from now on
                busy = false;
                ok = true;
                result = "You're in. Now link WhatsApp...";
                startTimer.start();
            } else {
                // full, or turned invite-only meanwhile: the code field takes over
                page.signupMode = "invite";
                fail(status === 429 ? "Too many new phones on this server right now. Try again later, or use an invite code."
                     : data && data.error ? data.error : Util.friendlyError(status, data));
            }
        }, base);
    }

    function join() {
        var code = invite.text.replace(/[^0-9]/g, "");
        if (code.length === 0 && page.advanced) {  // another server: join it without a code if it's open
            reach(function (base, health, server) {
                if (health.signup === "open")
                    signup(base, server);
                else
                    fail("This server is invite-only. Type the invite code.");
            });
            return;
        }
        if (code.length !== 9) {
            fail("The invite code has 9 digits.");
            return;
        }
        reach(function (base, health, server) {
            app.request("POST", "/invite", { code: code }, function (status, data) {
                if (status === 200 && data && data.key) {
                    config.save(server, data.key);  // also keeps the certificate seen just now
                    app.accountChanged();  // replies for the old account are stale from now on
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

    // No invite code: ask the server for a pairing code, show it, wait for the owner's `admin approve`.
    function startPairing() {
        reach(function (base, health, server) {
            if (!health.proto || health.proto < 2) {
                fail("This server can't pair phones yet. Ask its owner for an invite code.");
                return;
            }
            app.request("POST", "/pair", {}, function (status, data) {
                busy = false;
                if (status === 200 && data && data.code) {
                    pairCode = data.code;
                    pairToken = data.token;
                    pairServer = server;
                    pairBase = base;
                    pairTimer.interval = Math.max(3, data.poll || 5) * 1000;
                    pairTimer.start();
                    pairExpiry.interval = (data.expires_in || 900) * 1000;
                    pairExpiry.start();
                } else {
                    fail(status === 429 ? "Too many pairing requests. Try again in an hour."
                         : Util.friendlyError(status, data));
                }
            }, base);
        });
    }

    function stopPairing(text) {
        pairTimer.stop();
        pairExpiry.stop();
        pairCode = "";
        pairToken = "";
        if (text)
            fail(text);
    }

    function pollPairing() {
        if (pairToken === "")
            return;
        var token = pairToken;
        app.request("POST", "/pair/poll", { token: token }, function (status, data) {
            if (token !== pairToken)
                return;  // cancelled meanwhile
            if (status === 200 && data && data.key) {
                stopPairing("");
                config.save(pairServer, data.key);
                app.accountChanged();
                ok = true;
                result = "Approved. Welcome, " + data.name + "!";
                startTimer.start();
            } else if (status === 404) {
                stopPairing("The pairing code expired. Ask for a new one.");
            }  // 202 waiting, or no connection for a moment: keep polling
        }, pairBase);
    }

    Timer { id: pairTimer; repeat: true; onTriggered: page.pollPairing() }
    Timer { id: pairExpiry; onTriggered: page.stopPairing("The pairing code expired. Ask for a new one.") }

    function useKey() {
        reach(function (base) {
            app.request("GET", "/me", null, function (s2, me) {
                if (s2 === 200 && me) {
                    config.save(serverText(), key.text);
                    app.accountChanged();  // replies for the old account are stale from now on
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

    onStatusChanged: if (status === PageStatus.Activating && signupMode === "") probe()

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

            Column {  // centred app icon and name; the icon breathes while the app sets itself up
                width: parent.width
                spacing: platformStyle.paddingSmall
                Item { width: 1; height: page.autoJoining ? 40 : 8 }
                Image {
                    id: appIcon
                    anchors.horizontalCenter: parent.horizontalCenter
                    source: "../icons/symchat.svg"
                    width: 88
                    height: 88
                    sourceSize.width: 88
                    sourceSize.height: 88
                    smooth: true
                    SequentialAnimation on scale {
                        running: page.autoJoining && !page.ok && page.status === PageStatus.Active && !Store.liteMode()
                        loops: Animation.Infinite
                        NumberAnimation { to: 1.08; duration: 700; easing.type: Easing.InOutQuad }
                        NumberAnimation { to: 1; duration: 700; easing.type: Easing.InOutQuad }
                    }
                }
                Label {
                    anchors.horizontalCenter: parent.horizontalCenter
                    text: "Symchat"
                    font.pixelSize: platformStyle.fontSizeLarge + 8
                    font.bold: true
                }
                Label {
                    anchors.horizontalCenter: parent.horizontalCenter
                    text: "Unofficial WhatsApp client"
                    color: platformStyle.colorNormalMid
                    font.pixelSize: platformStyle.fontSizeSmall
                }
                Item { width: 1; height: platformStyle.paddingMedium }
            }

            Column {  // joining by itself: nothing to type
                width: parent.width
                spacing: platformStyle.paddingLarge
                visible: page.autoJoining

                BusyIndicator {
                    anchors.horizontalCenter: parent.horizontalCenter
                    width: 48
                    height: 48
                    running: parent.visible && !page.ok
                    visible: running
                }
                Label {
                    width: parent.width
                    horizontalAlignment: Text.AlignHCenter
                    wrapMode: Text.WordWrap
                    text: page.ok ? page.result : "Getting things ready..."
                    color: page.ok ? app.green : platformStyle.colorNormalLight
                }
            }

            Column {  // the server could not be reached on the first try
                width: parent.width
                spacing: platformStyle.paddingLarge
                visible: page.signupMode === "unreachable" && !page.advanced

                Label { width: parent.width; wrapMode: Text.WordWrap; color: "#FF8A80"; text: page.result }
                Button {
                    width: parent.width
                    text: page.busy ? "Trying..." : "Try again"
                    enabled: !page.busy
                    onClicked: page.probe()
                }
            }

            Label {
                width: parent.width
                visible: page.signupMode === "invite" || page.advanced
                wrapMode: Text.WordWrap
                text: page.advanced ? "Type an invite code, or leave it empty if the server lets anyone join. Then scan the code that appears with WhatsApp on your main phone."
                                    : "Type the invite code you were given. Then scan the code that appears with WhatsApp on your main phone, and you're in."
            }

            TextField {
                id: invite
                visible: page.signupMode === "invite" || page.advanced
                width: parent.width
                placeholderText: "123 456 789"
                font.pixelSize: platformStyle.fontSizeLarge + 4
                inputMethodHints: Qt.ImhDigitsOnly | Qt.ImhNoPredictiveText
                maximumLength: 13
                onTextChanged: if (!page.busy) page.result = ""
            }

            Button {
                visible: invite.visible
                width: parent.width
                text: page.busy ? "Joining..." : "Join"
                enabled: !page.busy && !page.ok
                onClicked: page.join()
            }

            Label {
                width: parent.width
                visible: page.result !== "" && invite.visible
                wrapMode: Text.WordWrap
                text: page.result
                color: page.ok ? app.green : "#FF8A80"
            }

            Label {  // no invite code: pair instead
                visible: invite.visible && page.pairCode === "" && !page.ok
                text: "No code? Pair this phone instead"
                color: platformStyle.colorNormalLink
                font.pixelSize: platformStyle.fontSizeSmall
                font.underline: true
                MouseArea { anchors.fill: parent; anchors.margins: -10; enabled: !page.busy; onClicked: page.startPairing() }
            }

            Column {
                id: pairBox
                width: parent.width
                spacing: platformStyle.paddingMedium
                visible: page.pairCode !== ""

                Label {
                    width: parent.width
                    wrapMode: Text.WordWrap
                    text: "Give this code to the server's owner. When they approve it, this phone joins by itself."
                }
                Label {
                    anchors.horizontalCenter: parent.horizontalCenter
                    text: page.pairCode
                    font.pixelSize: platformStyle.fontSizeLarge + 14
                    font.bold: true
                    font.letterSpacing: 2
                }
                Label {
                    width: parent.width
                    wrapMode: Text.WordWrap
                    color: platformStyle.colorNormalMid
                    font.pixelSize: platformStyle.fontSizeSmall
                    text: "They run: admin approve " + page.pairCode + "\nWaiting for approval..."
                }
                Button {
                    width: parent.width
                    text: "Cancel"
                    onClicked: page.stopPairing("")
                }
            }

            Label {  // plain text + tap area: rich-text links ignore `color` and come out dark blue
                visible: !page.advanced && !(page.autoJoining && page.ok)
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
