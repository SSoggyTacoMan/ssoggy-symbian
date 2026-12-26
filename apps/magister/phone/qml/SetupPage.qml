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
            iconSource: "toolbar-back"
            onClicked: app.leaveSetup()
        }
    }

    Rectangle { anchors.fill: parent; color: app.pageColor; z: -1 }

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
        contentHeight: col.height + 36
        clip: true

        Column {
            id: col
            x: 16
            y: 16
            width: parent.width - 32
            spacing: 10

            Text {
                width: parent.width
                textFormat: Text.PlainText
                text: Strings.setupTitle
                color: app.textColor
                font.pixelSize: 26
                font.bold: true
            }
            Text {
                width: parent.width
                textFormat: Text.PlainText
                wrapMode: Text.Wrap
                text: Strings.setupIntro
                color: app.subColor
                font.pixelSize: 13
            }

            Rectangle {
                width: parent.width
                height: visible ? noticeText.height + 16 : 0
                visible: setupPage.notice !== ""
                radius: 6
                color: "#3A2B10"
                border.color: app.warnColor
                border.width: 1
                Text {
                    id: noticeText
                    x: 8; y: 8
                    width: parent.width - 16
                    textFormat: Text.PlainText
                    wrapMode: Text.Wrap
                    text: setupPage.notice
                    color: app.warnColor
                    font.pixelSize: 13
                }
            }

            Text {
                textFormat: Text.PlainText
                text: Strings.setupAddress
                color: app.textColor
                font.pixelSize: 13
                font.bold: true
            }
            TextField {
                id: urlField
                width: parent.width
                text: app.baseUrl
                placeholderText: Strings.setupAddressHint
                inputMethodHints: Qt.ImhNoPredictiveText | Qt.ImhUrlCharactersOnly
            }

            Text {
                textFormat: Text.PlainText
                text: Strings.setupCode
                color: app.textColor
                font.pixelSize: 13
                font.bold: true
            }
            TextField {
                id: codeField
                width: parent.width
                text: ""
                placeholderText: Strings.setupCodeHint
                maximumLength: 6
                inputMethodHints: Qt.ImhDigitsOnly
            }

            Row {
                spacing: 8
                height: 44
                Switch {
                    id: demoSwitch
                    anchors.verticalCenter: parent.verticalCenter
                    checked: false
                    onClicked: {
                        if (demoSwitch.checked) codeField.text = "246810";
                    }
                }
                Text {
                    anchors.verticalCenter: parent.verticalCenter
                    textFormat: Text.PlainText
                    text: Strings.setupDemo
                    color: app.textColor
                    font.pixelSize: 13
                }
            }

            Button {
                width: parent.width
                height: 48
                enabled: !setupPage.busy && urlField.text !== "" && codeField.text !== ""
                text: setupPage.busy ? Strings.setupPairing : Strings.setupPair
                onClicked: setupPage.doPair()
            }

            BusyIndicator {
                anchors.horizontalCenter: parent.horizontalCenter
                visible: setupPage.busy
                running: setupPage.busy
            }

            Text {
                width: parent.width
                textFormat: Text.PlainText
                wrapMode: Text.Wrap
                visible: setupPage.error !== ""
                text: setupPage.error
                color: app.testColor
                font.pixelSize: 13
            }
            Text {
                width: parent.width
                textFormat: Text.PlainText
                wrapMode: Text.Wrap
                visible: setupPage.progress !== "" && setupPage.error === ""
                text: setupPage.progress
                color: app.accentLight
                font.pixelSize: 13
            }
            Text {
                width: parent.width
                textFormat: Text.PlainText
                wrapMode: Text.Wrap
                text: Strings.setupHelp
                color: app.subColor
                font.pixelSize: 12
            }
        }
    }
}
