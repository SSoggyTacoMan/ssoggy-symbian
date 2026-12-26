import QtQuick 1.1
import "js/api.js" as Api
import "js/strings.js" as Strings

// Signing in to Magister happens on a computer, because this phone can't show Magister's page. This says where, and
// with which code. The long-poll notices when it is done.
Flickable {
    id: signIn
    property bool active: false
    property string code: ""
    property string address: ""
    property string error: ""
    property bool busy: false
    property int asked: 0
    contentWidth: width
    contentHeight: col.height + 32
    clip: true

    function ask() {
        if (!app.configured) return;
        busy = true;
        error = "";
        var mine = asked + 1;
        asked = mine;
        app.postJson(Api.linkUrl(app.baseUrl), {}, function (status, data, err) {
            if (mine !== asked) return;
            busy = false;
            if (status === 200 && data && data.code) {
                code = data.code;
                address = data.url;
                renew.interval = Math.max(20, data.expires_in - 5) * 1000;
                renew.restart();
            } else {
                code = "";
                error = Strings.error(err);
            }
        });
    }

    onActiveChanged: if (active) ask()
    Component.onCompleted: if (active) ask()
    Timer { id: renew; onTriggered: if (signIn.active && app.inFront) signIn.ask() }
    Connections {
        target: app
        onInFrontChanged: if (app.inFront && signIn.active) signIn.ask()
    }

    Column {
        id: col
        x: ui.margin
        y: 12
        width: parent.width - 2 * ui.margin
        spacing: 12

        Par { width: parent.width; text: Strings.signInTitle; font.pixelSize: ui.large; font.bold: true }
        Par { width: parent.width; text: Strings.signInWhy; color: ui.sub }

        Box {
            width: parent.width
            height: where.height + 28
            Column {
                id: where
                x: ui.pad
                y: 14
                width: parent.width - 2 * ui.pad
                spacing: 4
                Par { width: parent.width; text: Strings.signInWhere; color: ui.sub; font.pixelSize: ui.small }
                Par { width: parent.width; text: signIn.address !== "" ? signIn.address : "…"; font.pixelSize: ui.strong; font.bold: true }
            }
        }
        Box {
            width: parent.width
            height: what.height + 28
            color: ui.accentFill
            Column {
                id: what
                x: ui.pad
                y: 14
                width: parent.width - 2 * ui.pad
                spacing: 4
                Par { width: parent.width; text: Strings.signInCode; color: ui.sub; font.pixelSize: ui.small }
                Txt { width: parent.width; text: signIn.code !== "" ? signIn.code : "…"; color: ui.accent; font.pixelSize: 36; font.bold: true }
            }
        }
        Par { width: parent.width; text: Strings.signInThen; color: ui.sub }
        Par { width: parent.width; visible: signIn.error !== ""; text: signIn.error; color: ui.bad }
        Btn { visible: signIn.error !== ""; text: Strings.retry; enabled: !signIn.busy; onClicked: signIn.ask() }
        Par { width: parent.width; text: Strings.signInKeep; color: ui.faint; font.pixelSize: ui.small }
        TextLink { x: -ui.pad; visible: !app.account; text: Strings.ownRelay; onClicked: app.goSetup("", true) }
    }
}
