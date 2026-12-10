// Sign in to Slack. In relay mode the relay holds the session: this page drives its
// sign-in steps and never sees the token or cookie. In direct mode (st.direct) the phone
// itself signs in and keeps the session, so SSO and Token finish here instead.
//   1. Workspace: "acme" or "acme.slack.com" (looked up at Slack).
//   2. A way in, as tabs: Email code (Slack mails a code or link; paste it here, 2FA pin
//      if asked; not offered when the workspace requires SSO), SSO (relay: finish on a computer
//      via the relay's one-time page; direct: the phone's browser, then paste the ul-slack://
//      address it ends on), or Token (relay: paste a session on that computer page; direct:
//      paste it here).
//   Direct mode can also hand the typing to a computer: the phone serves a one-time page on its
//   Wi-Fi address (native/pair.h), the token or SSO address is entered there and comes back by
//   itself (view "pair").
import QtQuick 1.1
import com.nokia.symbian 1.1
import "js/theme.js" as T
import "js/util.js" as U

Page {
    id: page
    property variant client
    property variant app
    objectName: "login"
    orientationLock: PageOrientation.LockPortrait

    property variant st: ({})                  // the relay's login state (GET /login .login)
    property string method: "email"            // email | sso | token
    property bool busy: false
    property string error: ""
    property bool gone: false
    property string lastLink: ""               // the code/link, kept for the 2FA retry
    property bool pairing: false               // direct mode: the phone is serving its one-time page
    property string pairUrl: ""
    property bool pairAsking: false            // the computer sent a sign-in: waiting for a yes
    property variant pairHeld                  // that sign-in's login step, until answered
    property int pairGen: 0                    // which served page: a late answer for another is dropped
    Component.onDestruction: { gone = true; if (pairing) nativeApi.pairStop(); }

    property bool direct: st.direct === true
    property string step: st.step ? st.step : "idle"
    property bool haveTeam: st.team !== undefined && st.team !== "" && step !== "idle"
    property string view: pairing ? "pair"
                        : !haveTeam ? "workspace"
                        : step === "email_sent" ? "code"
                        : step === "two_factor" ? "pin"
                        : step === "confirm" ? "confirm"
                        : direct && step === "sso" ? "ssoDirect"
                        : (step === "sso" || (st.handoff && st.handoff !== "")) ? "handoff"
                        : "method"
    // The relay may name a nicer address for the computer (RELAY_PUBLIC_URL).
    property string handoffUrl: !client || !st.handoff ? ""
                                : st.page_url ? st.page_url : client.relayUrl + "/auth/" + st.handoff
    // What a person types: the address without the code, and the code in two halves.
    property string handoffSite: handoffUrl.replace(/\/auth\/[^\/]*$/, "/auth").replace(/^https:\/\//, "")
    property string handoffCode: handoffUrl === "" ? "" : st.handoff.substr(0, st.handoff.length / 2)
                                 + " " + st.handoff.substr(st.handoff.length / 2)

    // The tabs on the "method" view. SSO-required workspaces have no email sign-in; a
    // workspace that lists no SSO has no SSO tab. Token is always there.
    property bool ssoOnly: st.sso_required === true
    property variant methods: ssoOnly ? ["sso", "token"]
                            : st.sso === true ? ["email", "sso", "token"]
                            : ["email", "token"]
    function methodLabel(k) { return k === "email" ? "Email code" : k === "sso" ? "SSO" : "Token"; }
    function inMethods(k) {
        for (var i = 0; i < methods.length; i++) if (methods[i] === k) return true;
        return false;
    }
    // A new workspace answer can drop the tab that was selected (or should open on SSO).
    onMethodsChanged: if (!inMethods(method)) method = methods[0]

    tools: ToolBarLayout {
        ToolButton {
            platformInverted: T.isLight
            iconSource: "toolbar-back"
            onClicked: {
                if (page.view === "workspace") Qt.quit();
                else if (page.pairing) page.stopPair();
                else page.run("reset", {});
            }
        }
        ToolButton { platformInverted: T.isLight; iconSource: "toolbar-menu"; onClicked: menu.open() }
    }
    Menu {
        platformInverted: T.isLight
        id: menu
        content: MenuLayout {
            MenuItem { platformInverted: T.isLight; text: "Start over"; onClicked: page.startOver() }
            MenuItem { platformInverted: T.isLight; text: "Connection settings"; onClicked: page.app.openSetup(false) }
            MenuItem { platformInverted: T.isLight; text: "Exit"; onClicked: Qt.quit() }
        }
    }

    function apply(status, d) {
        if (gone) return;
        if (status === 401 && client && client.renewSession(function () { if (!page.gone) page.poll(); })) return;
        if (status !== 200 || !d) {
            error = status === 0 ? (client && client.direct ? "Can't reach Slack. Check the phone's connection." : "Can't reach the relay.")
                  : status === 401 ? "The relay rejected the key."
                  : status === 404 ? "This relay runs in demo mode: there's nothing to sign in to."
                  : (d && d.detail ? String(d.detail) : "The relay answered with an error (" + status + ").");
            return;
        }
        if (d.signed_in) {
            client.start();          // bootstrap flips signedIn; main.qml then goes home
            return;
        }
        st = d.login || {};
        error = st.error ? String(st.message || st.error) : (d.ended ? String(d.ended) : "");
    }
    // Menu > Start over: a page being served must not outlive the sign-in it belonged to.
    function startOver() {
        if (pairing) stopPair();
        run("reset", {});
    }
    function offersSso() { return !!(st.sso || st.sso_required || st.sso_url); }
    // A SAML request works once, so every attempt asks Slack for a new sign-in address.
    // `gen`, when given, is the served page the address is for.
    function freshSso(cb, gen) {
        client.loginStep("sso", {}, function (status, d) {
            if (page.gone || (gen !== undefined && gen !== page.pairGen)) return;
            page.apply(status, d);
            cb(status === 200 && page.st.sso_url ? String(page.st.sso_url) : "");
        });
    }
    function openSso() {
        if (busy) return;
        busy = true;
        freshSso(function (url) {
            page.busy = false;
            if (url !== "") page.app.openLink(url);
        });
    }
    // The sign-in link on the served page was clicked.
    function pairSso() {
        if (!pairing || !client || !client.direct) { nativeApi.pairSsoUrl(""); return; }
        freshSso(function (url) { nativeApi.pairSsoUrl(url); }, pairGen);
    }
    // ---- direct mode: type it on a computer
    function startPair() {
        var u = nativeApi.pairStart(st.team ? String(st.team) : "", offersSso());
        if (u === "") { error = "Couldn't open a page on this phone. Is Wi-Fi on?"; return; }
        error = "";
        pairUrl = u;
        pairGen += 1;
        pairDrop();
        pairing = true;
        nativeApi.pairSetBusy(busy);
    }
    function stopPair() {
        nativeApi.pairStop();
        pairGen += 1;
        pairDrop();
        pairing = false;
        pairUrl = "";
    }
    // The session or SSO address typed on the computer: same path as typing it here.
    function pairStep(kind, a, b) {
        return kind === "token" ? { path: "token", body: { token: a, d: b } }
             : kind === "sso" ? { path: "sso_finish", body: { redirect: a } }
             : null;
    }
    // The page has no code, so anyone on the network could post to it: nothing it receives is
    // used until the owner says yes here. Meanwhile it refuses further submissions.
    // Only in direct mode (the live mode, not what the last status said): in relay mode a pasted
    // session must never be sent anywhere from here.
    function pairGot(kind, a, b) {
        if (!pairing || !client || !client.direct || pairAsking) return;
        var s = pairStep(kind, a, b);
        if (!s) return;
        pairHeld = s;
        pairAsking = true;
        nativeApi.pairSetBusy(true);
    }
    function pairDrop() {
        pairAsking = false;
        pairHeld = undefined;
    }
    function pairAnswer(yes) {
        if (!pairAsking || busy) return;
        var s = pairHeld;
        pairDrop();
        if (yes) run(s.path, s.body);
        if (!busy) nativeApi.pairSetBusy(false);
    }
    function pairEnd(reason) {
        pairGen += 1;
        pairDrop();
        pairing = false;
        pairUrl = "";
        error = "The page timed out. Start it again.";
    }
    Connections {
        target: nativeApi
        onPairReceived: page.pairGot(kind, a, b)
        onPairEnded: page.pairEnd(reason)
        onPairSsoRequested: page.pairSso()
    }
    // Direct mode: the pasted session goes straight to direct.js, never into a setting.
    function useToken() {
        var t = U.trim(tokenField.text), d = U.trim(cookieField.text);
        if (t === "" || d === "") return;
        tokenField.text = "";
        cookieField.text = "";
        run("token", { token: t, d: d });
    }
    function poll() {
        client.loginStatus(function (status, d) { page.apply(status, d); });
    }
    function run(path, body) {
        if (busy) return;
        busy = true;
        error = "";
        client.loginStep(path, body, function (status, d) {
            if (page.gone) return;
            page.busy = false;
            page.apply(status, d);
            if (status === 200) {
                // A new workspace opens on its best way in; a refresh of the same one keeps the tab.
                if (path === "team") page.method = page.ssoOnly ? "sso" : "email";
            } else {
                page.poll();         // the step failed: show where the relay stands now
            }
        });
    }
    onBusyChanged: if (pairing) nativeApi.pairSetBusy(busy || pairAsking)

    onStatusChanged: {
        // Covered (Setup page, signed in and going home): the served page must not stay open.
        if (status === PageStatus.Inactive && pairing) stopPair();
        if (status !== PageStatus.Active || !client) return;
        // Already signed in (another page was on top meanwhile): leave, but not from inside
        // the page stack's own activation of this page.
        if (client.signedIn && client.bootstrapped) { client.later(0, function () { page.app.goHome(); }); return; }
        poll();
    }
    // Waiting on a computer (SSO or token page): ask now and then.
    Timer {
        interval: 3000
        repeat: true
        running: page.status === PageStatus.Active && page.view === "handoff" && Qt.application.active
        onTriggered: page.poll()
    }

    Rectangle { anchors.fill: parent; color: T.bg }

    Flickable {
        anchors.fill: parent
        contentHeight: body.y + body.height + 40
        flickableDirection: Flickable.VerticalFlick

        Rectangle {
            id: band
            width: parent.width
            height: 132
            color: T.aubergine
            Column {
                x: 24
                anchors.bottom: parent.bottom; anchors.bottomMargin: 20
                width: parent.width - 48
                spacing: 4
                Text {
                    width: parent.width
                    textFormat: Text.PlainText
                    text: page.haveTeam ? "Sign in to " + page.st.team : "Sign in to Slack"
                    elide: Text.ElideRight
                    color: "white"
                    font.pixelSize: 26
                    font.bold: true
                }
                Text {
                    width: parent.width
                    textFormat: Text.PlainText
                    text: page.haveTeam ? page.st.domain + ".slack.com" : "Start with your workspace's address."
                    elide: Text.ElideRight
                    color: "#E3CFE3"
                    font.pixelSize: T.fontSmall
                }
            }
        }

        Column {
            id: body
            x: 24
            y: band.height + 24
            width: parent.width - 48
            spacing: 18

            // ---- 1. workspace
            Field {
                id: teamField
                visible: page.view === "workspace"
                label: "Workspace"
                placeholder: "your-team.slack.com"
                hints: Qt.ImhUrlCharactersOnly | Qt.ImhNoPredictiveText | Qt.ImhNoAutoUppercase
                onAccepted: if (U.trim(text) !== "") page.run("team", { domain: U.trim(text) })
            }
            PrimaryButton {
                visible: page.view === "workspace"
                text: page.busy ? "Looking it up…" : "Continue"
                enabled: U.trim(teamField.text) !== "" && !page.busy
                onClicked: page.run("team", { domain: U.trim(teamField.text) })
            }

            // ---- 2. the way in: segmented tabs. A workspace that requires SSO has no email
            // sign-in at all, so it gets no Email tab and opens on SSO.
            Rectangle {
                visible: page.view === "method"
                width: parent.width
                height: 54                      // 3 px margins: 48 px touch targets
                radius: 10
                smooth: true
                color: T.container
                Row {
                    anchors.fill: parent
                    anchors.margins: 3
                    Repeater {
                        model: page.methods
                        delegate: Rectangle {
                            property bool on: page.method === modelData
                            width: (parent.width) / page.methods.length
                            height: parent.height
                            radius: 8
                            smooth: true
                            color: on ? T.elevated : "transparent"
                            Text { anchors.centerIn: parent; textFormat: Text.PlainText; text: page.methodLabel(modelData)
                                   color: parent.on ? T.textBright : T.text2; font.pixelSize: T.fontTiny + 1; font.bold: parent.on }
                            MouseArea { anchors.fill: parent; onClicked: { page.app.tap(); page.method = modelData; page.error = ""; } }
                        }
                    }
                }
            }

            // Email (never offered when the workspace requires SSO)
            Field {
                id: emailField
                visible: page.view === "method" && page.method === "email"
                label: "Email address"
                placeholder: "name@work-email.com"
                text: page.st.email ? page.st.email : ""
                hints: Qt.ImhEmailCharactersOnly | Qt.ImhNoPredictiveText | Qt.ImhNoAutoUppercase
                hint: "Slack emails you a sign-in code."
                onAccepted: if (U.trim(text) !== "") page.run("email", { email: U.trim(text) })
            }
            PrimaryButton {
                visible: page.view === "method" && page.method === "email"
                text: page.busy ? "Sending…" : "Email me a code"
                enabled: U.trim(emailField.text) !== "" && !page.busy
                onClicked: page.run("email", { email: U.trim(emailField.text) })
            }

            // SSO
            Text {
                visible: page.view === "method" && page.method === "sso"
                width: parent.width
                textFormat: Text.PlainText
                text: page.direct ? "Your company's sign-in page opens in the phone's browser. When it is done, copy the address it ends on (ul-slack://…) and paste it here. Or do all of it on a computer."
                      : "Your company's sign-in page needs a full browser. You'll finish on a computer: this phone waits and continues by itself."
                wrapMode: Text.Wrap
                color: T.text
                font.pixelSize: T.fontSmall
            }
            PrimaryButton {
                visible: page.view === "method" && page.method === "sso"
                text: page.busy ? "Starting…" : "Sign in with SSO"
                enabled: !page.busy
                onClicked: page.run("sso", {})
            }
            PrimaryButton {
                visible: page.view === "method" && page.method === "sso" && page.direct
                subtle: true
                text: "Sign in on a computer"
                enabled: !page.busy
                onClicked: page.startPair()
            }

            // Token
            Text {
                visible: page.view === "method" && page.method === "token"
                width: parent.width
                textFormat: Text.PlainText
                text: page.direct ? "Already signed in to Slack in a browser? Open a page from this phone on that computer and paste the xoxc- token and d cookie there: nothing long to type on the phone. They are kept on this phone."
                                  : "Already signed in to Slack in a browser? Paste that session on a computer, into a page the relay serves for a few minutes. Nothing secret is typed on this phone."
                wrapMode: Text.Wrap
                color: T.text
                font.pixelSize: T.fontSmall
            }
            PrimaryButton {
                visible: page.view === "method" && page.method === "token" && page.direct
                text: "Type it on a computer"
                enabled: !page.busy
                onClicked: page.startPair()
            }
            Text {
                visible: page.view === "method" && page.method === "token" && page.direct
                width: parent.width
                textFormat: Text.PlainText
                text: "Or type it here:"
                color: T.text2
                font.pixelSize: T.fontSmall
            }
            Field {
                id: tokenField
                visible: page.view === "method" && page.method === "token" && page.direct
                label: "Token"
                placeholder: "xoxc-…"
                secret: true
            }
            Field {
                id: cookieField
                visible: page.view === "method" && page.method === "token" && page.direct
                label: "d cookie"
                placeholder: "xoxd-…"
                secret: true
                onAccepted: page.useToken()
            }
            PrimaryButton {
                visible: page.view === "method" && page.method === "token"
                text: page.busy ? (page.direct ? "Signing in…" : "Starting…") : (page.direct ? "Sign in with what's typed here" : "Get a one-time page")
                enabled: !page.busy && (!page.direct || (U.trim(tokenField.text) !== "" && U.trim(cookieField.text) !== ""))
                onClicked: page.direct ? page.useToken() : page.run("handoff", {})
            }

            // ---- direct mode SSO: the phone's browser, then paste where it ended
            PrimaryButton {
                visible: page.view === "ssoDirect"
                text: "Open the sign-in page"
                enabled: (page.st.sso_url || "") !== ""
                onClicked: page.openSso()
            }
            Field {
                id: ssoField
                visible: page.view === "ssoDirect"
                label: "Address the browser ended on"
                placeholder: "ul-slack://…"
                hint: "After signing in, the browser can't open this address. Copy it from the address bar."
                onAccepted: if (U.trim(text) !== "") page.run("sso_finish", { redirect: U.trim(text) })
            }
            PrimaryButton {
                visible: page.view === "ssoDirect"
                subtle: true
                text: page.busy ? "Signing in…" : "Sign in"
                enabled: U.trim(ssoField.text) !== "" && !page.busy
                onClicked: page.run("sso_finish", { redirect: U.trim(ssoField.text) })
            }
            PrimaryButton {
                visible: page.view === "ssoDirect"
                subtle: true
                text: "Finish on a computer instead"
                enabled: !page.busy
                onClicked: page.startPair()
            }

            // ---- email sent: paste the code or link
            Text {
                visible: page.view === "code"
                width: parent.width
                textFormat: Text.PlainText
                text: "Check " + (page.st.email ? page.st.email : "your email") + ". Paste the code, or the whole sign-in link."
                wrapMode: Text.Wrap
                color: T.text
                font.pixelSize: T.fontSmall
            }
            Field {
                id: codeField
                visible: page.view === "code"
                label: "Code or link"
                placeholder: "ABC-123 or https://…"
                onAccepted: if (U.trim(text) !== "") { page.lastLink = U.trim(text); page.run("code", { link: page.lastLink }); }
            }
            PrimaryButton {
                visible: page.view === "code"
                text: page.busy ? "Signing in…" : "Sign in"
                enabled: U.trim(codeField.text) !== "" && !page.busy
                onClicked: { page.lastLink = U.trim(codeField.text); page.run("code", { link: page.lastLink }); }
            }
            PrimaryButton {
                visible: page.view === "code"
                subtle: true
                text: "Send another email"
                onClicked: page.run("email", { email: page.st.email })
            }

            // ---- two-factor
            Field {
                id: pinField
                visible: page.view === "pin"
                label: "Two-factor code"
                placeholder: "6 digits from your authenticator"
                hints: Qt.ImhDigitsOnly
                onAccepted: page.run("code", { link: page.lastLink, pin: U.trim(text) })
            }
            PrimaryButton {
                visible: page.view === "pin"
                text: page.busy ? "Checking…" : "Verify"
                enabled: U.trim(pinField.text).length >= 6 && !page.busy
                onClicked: page.run("code", { link: page.lastLink, pin: U.trim(pinField.text) })
            }

            // ---- hand-off: finish on a computer
            Rectangle {
                visible: page.view === "handoff"
                width: parent.width
                height: visible ? handCol.height + 32 : 0
                radius: 10
                smooth: true
                color: T.raised
                border.width: 1
                border.color: T.lineStrong
                Column {
                    id: handCol
                    x: 16; y: 16
                    width: parent.width - 32
                    spacing: 10
                    Text { textFormat: Text.PlainText; text: "On a computer, open"; color: T.text2; font.pixelSize: T.fontTiny }
                    Text {
                        width: parent.width
                        textFormat: Text.PlainText
                        text: page.handoffSite !== "" ? page.handoffSite : "Getting a code…"
                        wrapMode: Text.WrapAnywhere
                        color: T.textBright
                        font.pixelSize: T.fontSmall + 1
                        font.bold: true
                    }
                    Text { textFormat: Text.PlainText; text: "and type this code"; color: T.text2; font.pixelSize: T.fontTiny }
                    Text {
                        width: parent.width
                        textFormat: Text.PlainText
                        text: page.handoffCode
                        horizontalAlignment: Text.AlignHCenter
                        color: T.textBright
                        font.pixelSize: 40
                        font.bold: true
                        font.letterSpacing: 3
                    }
                    Text {
                        width: parent.width
                        textFormat: Text.PlainText
                        // A shared relay (the phone has its own picture key) ends with a code.
                        text: (page.step === "sso" ? "Sign in with your company there. " : "Paste your Slack session there. ")
                              + (page.client && page.client.mediaKey !== "" ? "Then type the code it shows you here."
                                                                            : "This phone carries on by itself.")
                        wrapMode: Text.Wrap
                        color: T.text2
                        font.pixelSize: T.fontTiny
                    }
                    Row {
                        spacing: 10
                        BusyIndicator { platformInverted: T.isLight; width: 22; height: 22; running: page.view === "handoff" }
                        Text { anchors.verticalCenter: parent.verticalCenter; textFormat: Text.PlainText
                               text: "Waiting for the computer…"; color: T.text2; font.pixelSize: T.fontTiny }
                    }
                }
            }
            PrimaryButton {
                visible: page.view === "handoff"
                subtle: true
                text: "New code"
                onClicked: page.run("handoff", {})
            }

            // ---- shared relay: the computer got the session, and shows a number to prove
            // that the person at it is the one holding this phone
            Text {
                visible: page.view === "confirm"
                width: parent.width
                textFormat: Text.PlainText
                text: "Almost there. The computer now shows a 6-digit code. Type it here."
                wrapMode: Text.Wrap
                color: T.text
                font.pixelSize: T.fontSmall
            }
            Field {
                id: confirmField
                visible: page.view === "confirm"
                label: "Code from the computer"
                placeholder: "6 digits"
                hints: Qt.ImhDigitsOnly
                onAccepted: if (U.trim(text) !== "") page.run("confirm", { code: U.trim(text) })
            }
            PrimaryButton {
                visible: page.view === "confirm"
                text: page.busy ? "Checking…" : "Finish sign-in"
                enabled: U.trim(confirmField.text).length >= 6 && !page.busy
                onClicked: page.run("confirm", { code: U.trim(confirmField.text) })
            }

            // ---- pair: the phone serves a one-time page; a computer on the same Wi-Fi opens it
            Rectangle {
                visible: page.view === "pair"
                width: parent.width
                height: visible ? pairCol.height + 32 : 0
                radius: 10
                smooth: true
                color: T.raised
                border.width: 1
                border.color: T.lineStrong
                Column {
                    id: pairCol
                    x: 16; y: 16
                    width: parent.width - 32
                    spacing: 10
                    Text { textFormat: Text.PlainText; text: "On a computer on the same Wi-Fi, open"; color: T.text2; font.pixelSize: T.fontTiny }
                    Text {
                        width: parent.width
                        textFormat: Text.PlainText
                        text: page.pairUrl
                        wrapMode: Text.WrapAnywhere
                        color: T.textBright
                        font.pixelSize: T.fontSmall + 1
                        font.bold: true
                    }
                    Text {
                        width: parent.width
                        textFormat: Text.PlainText
                        text: page.offersSso() ? "Sign in with your company there, or paste a session. The page says how. The phone then asks you to confirm."
                                               : "The page says how to get your Slack token and d cookie. The phone then asks you to confirm."
                        wrapMode: Text.Wrap
                        color: T.text2
                        font.pixelSize: T.fontTiny
                    }
                    Text {
                        width: parent.width
                        textFormat: Text.PlainText
                        text: "The page isn't encrypted: use your home Wi-Fi, not a public network. It closes ten minutes after it opened."
                        wrapMode: Text.Wrap
                        color: T.text3
                        font.pixelSize: T.fontTiny - 1
                    }
                    Text {
                        visible: page.pairAsking
                        width: parent.width
                        textFormat: Text.PlainText
                        text: "A sign-in just arrived from the page. Did you send it?"
                        wrapMode: Text.Wrap
                        color: T.textBright
                        font.pixelSize: T.fontSmall
                        font.bold: true
                    }
                    PrimaryButton {
                        visible: page.pairAsking
                        text: "Yes, sign in"
                        enabled: !page.busy
                        onClicked: page.pairAnswer(true)
                    }
                    PrimaryButton {
                        visible: page.pairAsking
                        subtle: true
                        text: "No, throw it away"
                        onClicked: page.pairAnswer(false)
                    }
                    Row {
                        visible: !page.pairAsking
                        spacing: 10
                        BusyIndicator { platformInverted: T.isLight; width: 22; height: 22; running: page.view === "pair" && !page.pairAsking }
                        Text { anchors.verticalCenter: parent.verticalCenter; textFormat: Text.PlainText
                               text: page.busy ? "Signing in…" : "Waiting for the computer…"; color: T.text2; font.pixelSize: T.fontTiny }
                    }
                }
            }
            PrimaryButton {
                visible: page.view === "pair"
                subtle: true
                text: "Type it on the phone instead"
                onClicked: page.stopPair()
            }

            // ---- errors
            Rectangle {
                visible: page.error !== ""
                width: parent.width
                height: visible ? errText.height + 24 : 0
                radius: 8
                smooth: true
                color: T.badBox
                border.width: 1
                border.color: T.badLine
                Text {
                    id: errText
                    x: 14; y: 12
                    width: parent.width - 28
                    textFormat: Text.PlainText
                    text: page.error
                    wrapMode: Text.Wrap
                    color: T.badText
                    font.pixelSize: T.fontSmall
                }
            }

            Text {
                width: parent.width
                textFormat: Text.PlainText
                text: "This signs in as you, with an unofficial app, which Slack's terms don't allow: your workspace may notice. "
                      + (page.direct ? "The session is stored on this phone; signing out deletes it." : "The session stays on your relay.")
                wrapMode: Text.Wrap
                color: T.text3
                font.pixelSize: T.fontTiny - 1
            }
        }
    }
}
