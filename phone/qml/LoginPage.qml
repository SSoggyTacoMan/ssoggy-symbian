// Sign in to Slack. In relay mode the relay holds the session: this page drives its
// sign-in steps and never sees the token or cookie. In direct mode (st.direct) the phone
// itself signs in and keeps the session, so SSO and Token finish here instead.
//   1. Workspace: "acme" or "acme.slack.com" (looked up at Slack).
//   2. A way in, as tabs: Email code (Slack mails a code or link; paste it here, 2FA pin
//      if asked), SSO (relay: finish on a computer via the relay's one-time page; direct:
//      the phone's browser, then paste the ul-slack:// address it ends on), or Token
//      (relay: paste a session on that computer page; direct: paste it here).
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
    Component.onDestruction: gone = true

    property bool direct: st.direct === true
    property string step: st.step ? st.step : "idle"
    property bool haveTeam: st.team !== undefined && st.team !== "" && step !== "idle"
    property string view: !haveTeam ? "workspace"
                        : step === "email_sent" ? "code"
                        : step === "two_factor" ? "pin"
                        : direct && step === "sso" ? "ssoDirect"
                        : (step === "sso" || (st.handoff && st.handoff !== "")) ? "handoff"
                        : "method"
    property string handoffUrl: client && st.handoff ? client.relayUrl + "/auth/" + st.handoff : ""

    tools: ToolBarLayout {
        ToolButton {
            platformInverted: T.isLight
            iconSource: "toolbar-back"
            onClicked: {
                if (page.view === "workspace") Qt.quit();
                else page.run("reset", {});
            }
        }
        ToolButton { platformInverted: T.isLight; iconSource: "toolbar-menu"; onClicked: menu.open() }
    }
    Menu {
        platformInverted: T.isLight
        id: menu
        content: MenuLayout {
            MenuItem { platformInverted: T.isLight; text: "Start over"; onClicked: page.run("reset", {}) }
            MenuItem { platformInverted: T.isLight; text: "Connection settings"; onClicked: page.app.openSetup(false) }
            MenuItem { platformInverted: T.isLight; text: "Exit"; onClicked: Qt.quit() }
        }
    }

    function apply(status, d) {
        if (gone) return;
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
            if (status === 200) page.apply(status, d);
            else {
                page.apply(status, d);
                page.poll();         // the step failed: show where the relay stands now
            }
        });
    }

    onStatusChanged: {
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

            // ---- 2. the way in: segmented tabs
            Rectangle {
                visible: page.view === "method"
                width: parent.width
                height: 44
                radius: 10
                smooth: true
                color: T.container
                Row {
                    anchors.fill: parent
                    anchors.margins: 3
                    Repeater {
                        model: ListModel {
                            ListElement { key: "email"; label: "Email code" }
                            ListElement { key: "sso"; label: "SSO" }
                            ListElement { key: "token"; label: "Token" }
                        }
                        delegate: Rectangle {
                            property bool on: page.method === key
                            width: (parent.width) / 3
                            height: parent.height
                            radius: 8
                            smooth: true
                            color: on ? T.elevated : "transparent"
                            Text { anchors.centerIn: parent; textFormat: Text.PlainText; text: label
                                   color: parent.on ? T.textBright : T.text2; font.pixelSize: T.fontTiny + 1; font.bold: parent.on }
                            MouseArea { anchors.fill: parent; onClicked: { page.app.tap(); page.method = key; page.error = ""; } }
                        }
                    }
                }
            }

            // Email
            Field {
                id: emailField
                visible: page.view === "method" && page.method === "email"
                label: "Email address"
                placeholder: "name@work-email.com"
                text: page.st.email ? page.st.email : ""
                hints: Qt.ImhEmailCharactersOnly | Qt.ImhNoPredictiveText | Qt.ImhNoAutoUppercase
                hint: page.st.sso_required ? "This workspace needs SSO: use the SSO tab." : "Slack emails you a sign-in code."
                onAccepted: if (U.trim(text) !== "") page.run("email", { email: U.trim(text) })
            }
            PrimaryButton {
                visible: page.view === "method" && page.method === "email"
                text: page.busy ? "Sending…" : "Email me a code"
                enabled: U.trim(emailField.text) !== "" && !page.busy && !page.st.sso_required
                onClicked: page.run("email", { email: U.trim(emailField.text) })
            }

            // SSO
            Text {
                visible: page.view === "method" && page.method === "sso"
                width: parent.width
                textFormat: Text.PlainText
                text: !(page.st.sso || page.st.sso_required) ? "This workspace doesn't list single sign-on. Try Email code."
                      : page.direct ? "Your company's sign-in page opens in the phone's browser. When it is done, copy the address it ends on (ul-slack://…) and paste it here."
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

            // Token
            Text {
                visible: page.view === "method" && page.method === "token"
                width: parent.width
                textFormat: Text.PlainText
                text: page.direct ? "Already signed in to Slack in a browser? Paste its xoxc- token and its d cookie. They are kept on this phone."
                                  : "Already signed in to Slack in a browser? Paste that session on a computer, into a page the relay serves for a few minutes. Nothing secret is typed on this phone."
                wrapMode: Text.Wrap
                color: T.text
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
                text: page.busy ? (page.direct ? "Signing in…" : "Starting…") : (page.direct ? "Sign in" : "Get a one-time page")
                enabled: !page.busy && (!page.direct || (U.trim(tokenField.text) !== "" && U.trim(cookieField.text) !== ""))
                onClicked: page.direct ? page.useToken() : page.run("handoff", {})
            }

            // ---- direct mode SSO: the phone's browser, then paste where it ended
            PrimaryButton {
                visible: page.view === "ssoDirect"
                text: "Open the sign-in page"
                enabled: (page.st.sso_url || "") !== ""
                onClicked: page.app.openLink(page.st.sso_url)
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
                        text: page.handoffUrl !== "" ? page.handoffUrl : "Getting a code…"
                        wrapMode: Text.WrapAnywhere
                        color: T.textBright
                        font.pixelSize: T.fontSmall + 1
                        font.bold: true
                    }
                    Text {
                        width: parent.width
                        textFormat: Text.PlainText
                        text: page.step === "sso" ? "Sign in with your company there. This phone carries on by itself."
                                                  : "Paste your Slack session there. This phone carries on by itself."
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
