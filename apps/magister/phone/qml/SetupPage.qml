import QtQuick 1.1
import com.nokia.symbian 1.1
import "js/api.js" as Api
import "js/strings.js" as Strings

Page {
    id: setupPage
    objectName: "setup"
    property string title: Strings.setupTitle

    property string notice: ""
    property bool busy: false
    property string error: ""
    property string progress: ""

    // Back to the app when this phone is still paired, else out of it.
    tools: ToolBarLayout {
        ToolButton {
            platformInverted: ui.light
            iconSource: "toolbar-back"
            onClicked: app.leaveSetup()
        }
    }

    Rectangle { anchors.fill: parent; color: ui.page; z: -1 }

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
            Par { width: parent.width; text: Strings.setupIntro; color: ui.sub }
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

            Txt { text: Strings.setupAddress; color: ui.sub; font.pixelSize: ui.small }
            TextField {
                id: urlField
                width: parent.width
                platformInverted: ui.light
                text: app.baseUrl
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
        }
    }
}
