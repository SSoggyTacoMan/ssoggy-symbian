import QtQuick 1.1
import com.nokia.symbian 1.1
import "js/api.js" as Api
import "js/config.js" as Config
import "js/strings.js" as Strings

Page {
    id: setupPage
    objectName: "setup"
    property string title: Strings.setupTitle

    property string notice: ""
    property bool busy: false
    property string error: ""
    property string progress: ""
    property bool own: Config.relay === ""      // a relay of your own: its address and a pairing code

    // Back to the app when this phone is still paired, else out of it.
    tools: ToolBarLayout {
        ToolButton {
            platformInverted: ui.light
            iconSource: "toolbar-back"
            onClicked: app.leaveSetup()
        }
    }

    Rectangle { anchors.fill: parent; color: ui.page; z: -1 }

    // The app starts with the public relay by itself. Not when this page has something to say (uncoupled), and not over
    // an account this phone still has. A timer, because push() sets the page's properties after making it.
    property bool starting: !own && notice === "" && error === "" && !app.configured
    Timer { interval: 50; running: true; onTriggered: if (setupPage.starting && !setupPage.busy) setupPage.join() }

    // The public relay: this phone gets its own account there.
    function join() {
        if (app.configured && app.baseUrl === Config.relay) {       // it still has one; a new one would lose the login
            app.leaveSetup();
            return;
        }
        error = "";
        busy = true;
        app.send({ method: "POST", url: Api.registerUrl(Config.relay), body: { name: "Symmagister" }, timeout: Api.TIMEOUT_MS },
                 function (status, data, err) {
            if (app.pageStack.currentPage !== setupPage) return;        // left meanwhile
            busy = false;
            if (status === 200 && data && data.device_token) app.finishPair(Config.relay, data.device_token);
            else error = Strings.error(err);
        });
    }

    function doPair() {
        error = "";
        progress = "";
        var base = Api.normalizeBase(urlField.text);
        if (!Api.validBase(base)) {
            error = "Vul een geldig relay-adres in.";
            return;
        }
        var code = codeField.text.replace(/\s+/g, "");
        if (!/^[0-9]{6}$/.test(code)) {
            error = Strings.error({ code: "code_invalid" });
            return;
        }
        busy = true;
        progress = Strings.loading;
        app.send({ method: "GET", url: Api.healthUrl(base), timeout: Api.TIMEOUT_MS }, function (s1, d1, e1) {
            if (s1 !== 200 || !d1 || d1.ok !== true) {
                busy = false;
                progress = "";
                error = s1 === 0 ? Strings.error({ code: "network" })
                        : (e1 && e1.message ? Strings.error(e1) : Strings.setupHealthFailed);
                return;
            }
            if (d1.app && d1.app !== "symmagister-relay") {
                busy = false;
                progress = "";
                error = Strings.setupHealthFailed;
                return;
            }
            progress = Strings.setupPairing;
            app.send({ method: "POST", url: Api.pairUrl(base), body: { code: code, name: "Symmagister" },
                       timeout: Api.TIMEOUT_MS }, function (s2, d2, e2) {
                if (app.pageStack.currentPage !== setupPage) return;
                busy = false;
                if (s2 === 200 && d2 && d2.device_token) {
                    urlField.text = base;
                    app.finishPair(base, d2.device_token);
                } else {
                    progress = "";
                    error = Strings.error(e2);
                }
            });
        });
    }

    Flickable {
        anchors.fill: parent
        contentWidth: width
        contentHeight: col.height + 40
        clip: true

        Column {
            id: col
            x: 24
            y: 20
            width: parent.width - 48
            spacing: 12

            Image { source: "icons/logo.png"; width: 64; height: 64 }
            Txt { width: parent.width; text: Strings.setupTitle; font.pixelSize: 30; font.bold: true }
            Par { width: parent.width; text: setupPage.own ? Strings.setupIntro : Strings.welcome; color: ui.sub }
            Box {
                width: parent.width
                height: note.height + 20
                visible: note.text !== ""
                radius: ui.radius
                color: setupPage.error !== "" ? ui.badFill : ui.warnFill
                Par {
                    id: note
                    x: 12
                    y: 10
                    width: parent.width - 24
                    text: setupPage.error !== "" ? setupPage.error : setupPage.notice
                    color: setupPage.error !== "" ? ui.bad : ui.warn
                    font.pixelSize: ui.small
                }
            }

            Column {
                visible: !setupPage.own
                width: parent.width
                spacing: 12
                Item { width: 1; height: 4 }
                Txt { visible: setupPage.starting || setupPage.busy; text: Strings.connecting; font.bold: true }
                Btn {
                    visible: !setupPage.starting && !setupPage.busy
                    primary: true
                    text: setupPage.error !== "" ? Strings.retry : Strings.begin
                    onClicked: setupPage.join()
                }
                Par { width: parent.width; text: Strings.welcomeSmall; color: ui.faint; font.pixelSize: ui.small }
                TextLink { x: -ui.pad; visible: !setupPage.starting && !setupPage.busy; text: Strings.ownRelay; onClicked: { setupPage.error = ""; setupPage.own = true; } }
            }

            Column {
                visible: setupPage.own
                width: parent.width
                spacing: 12
                Txt { text: Strings.setupAddress; color: ui.sub; font.pixelSize: ui.small }
                TextField {
                    id: urlField
                    width: parent.width
                    platformInverted: ui.light
                    text: app.baseUrl !== Config.relay ? app.baseUrl : ""
                    placeholderText: Strings.setupAddressHint
                    inputMethodHints: Qt.ImhNoPredictiveText | Qt.ImhUrlCharactersOnly
                }
                Txt { text: Strings.setupCode; color: ui.sub; font.pixelSize: ui.small }
                TextField {
                    id: codeField
                    width: parent.width
                    platformInverted: ui.light
                    text: ""
                    placeholderText: Strings.setupCodeHint
                    maximumLength: 6
                    inputMethodHints: Qt.ImhDigitsOnly
                }
                Item { width: 1; height: 2 }
                Btn {
                    primary: true
                    enabled: !setupPage.busy && urlField.text !== "" && codeField.text !== ""
                    text: setupPage.busy ? Strings.setupPairing : Strings.setupPair
                    onClicked: setupPage.doPair()
                }
                Par { width: parent.width; text: Strings.setupHelp; color: ui.faint; font.pixelSize: ui.small }
                TextLink {
                    x: -ui.pad
                    visible: Config.relay !== "" && !setupPage.busy
                    text: Strings.publicRelay
                    onClicked: {
                        setupPage.error = "";
                        setupPage.own = false;
                        if (!app.configured || app.baseUrl === Config.relay) setupPage.join();
                    }
                }
            }
        }
    }
}
