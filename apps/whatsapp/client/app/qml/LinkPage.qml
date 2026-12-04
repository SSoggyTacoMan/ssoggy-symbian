import QtQuick 1.1
import com.nokia.symbian 1.1
import "js/Util.js" as Util

// Link your WhatsApp account, like other linked-device clients: scan a QR, or type a code.
Page {
    id: page
    objectName: "linkPage"
    orientationLock: PageOrientation.LockPortrait

    property int qrTick: 0
    property string error: ""
    property string code: ""
    property bool codeBusy: false

    tools: ToolBarLayout {
        ToolButton {
            iconSource: "toolbar-back"
            onClicked: pageStack.depth > 1 ? pageStack.pop() : platform.minimize()
        }
        ToolButton {
            iconSource: "toolbar-refresh"
            onClicked: page.begin()
        }
        ToolButton {
            iconSource: "toolbar-settings"
            onClicked: pageStack.push(Qt.resolvedUrl("SettingsPage.qml"))
        }
    }

    function begin() {
        error = "";
        app.request("POST", "/link/start", {}, function (status, data) {
            if (status === 200 && data) {
                app.accountState = data.state;
                if (data.state === "ready")
                    app.linked();
            } else {
                error = Util.friendlyError(status, data);
            }
        });
    }

    function requestCode() {
        code = "";
        error = "";
        codeBusy = true;
        app.request("POST", "/link/code", { phone: phone.text }, function (status, data) {
            codeBusy = false;
            if (status === 200 && data && data.code) {
                code = data.code;
            } else if (status === 200 && data && data.state === "ready") {
                app.linked();
            } else {
                error = Util.friendlyError(status, data);
            }
        });
    }

    onStatusChanged: if (status === PageStatus.Activating) begin()

    Timer {  // watch for the link to complete; QR codes rotate about every 20 s
        running: page.status === PageStatus.Active && platform.active
        interval: 3000
        repeat: true
        onTriggered: {
            app.refreshMe(function (state) {
                if (state === "ready")
                    app.linked();
            });
            if (app.accountState === "linking" && qr.status !== Image.Ready)
                page.qrTick++;  // first QR not there yet: try again
        }
    }

    Timer {
        running: page.status === PageStatus.Active && app.accountState === "linking"
        interval: 15000
        repeat: true
        onTriggered: page.qrTick++
    }

    TabBar {
        id: tabBar
        anchors { left: parent.left; right: parent.right; top: parent.top }
        TabButton { tab: qrTab; text: "QR code" }
        TabButton { tab: phoneTab; text: "Phone number" }
    }

    TabGroup {
        id: tabs
        anchors { left: parent.left; right: parent.right; top: tabBar.bottom; bottom: parent.bottom }

        Item {
            id: qrTab
            Column {
                anchors { left: parent.left; right: parent.right; top: parent.top; margins: platformStyle.paddingLarge }
                spacing: platformStyle.paddingLarge

                Rectangle {  // QR codes need a white quiet zone whatever the theme
                    anchors.horizontalCenter: parent.horizontalCenter
                    width: 300
                    height: 300
                    color: "white"

                    Image {
                        id: qr
                        anchors.centerIn: parent
                        width: 280
                        height: 280
                        smooth: false
                        cache: false
                        fillMode: Image.PreserveAspectFit
                        visible: status === Image.Ready && app.accountState === "linking"
                        source: app.accountState === "linking" ? config.relayUrl + "/link/qr.png?n=" + page.qrTick : ""
                    }
                    BusyIndicator {
                        anchors.centerIn: parent
                        running: !qr.visible
                        visible: running
                        width: 64
                        height: 64
                        platformInverted: true
                    }
                }

                Label {
                    width: parent.width
                    wrapMode: Text.WordWrap
                    horizontalAlignment: Text.AlignHCenter
                    text: app.accountState === "linking"
                          ? "On your other phone open WhatsApp > Settings > Linked devices > Link a device, and scan this code."
                          : (app.accountState === "ready" ? "Linked!" : "Starting WhatsApp on the server... this can take half a minute.")
                }
                Label {
                    width: parent.width
                    visible: page.error !== ""
                    wrapMode: Text.WordWrap
                    horizontalAlignment: Text.AlignHCenter
                    color: "#FF8A80"
                    text: page.error
                }
            }
        }

        Item {
            id: phoneTab
            Column {
                anchors { left: parent.left; right: parent.right; top: parent.top; margins: platformStyle.paddingLarge }
                spacing: platformStyle.paddingLarge

                Label {
                    width: parent.width
                    wrapMode: Text.WordWrap
                    text: "Your WhatsApp number with country code, no + or spaces needed."
                }
                TextField {
                    id: phone
                    width: parent.width
                    placeholderText: "31612345678"
                    inputMethodHints: Qt.ImhDialableCharactersOnly
                }
                Button {
                    width: parent.width
                    text: page.codeBusy ? "Waiting for WhatsApp..." : "Get code"
                    enabled: !page.codeBusy && phone.text.length >= 6
                    onClicked: page.requestCode()
                }
                Text {
                    anchors.horizontalCenter: parent.horizontalCenter
                    visible: page.code !== ""
                    text: page.code
                    color: platformStyle.colorNormalLight
                    font.family: platformStyle.fontFamilyRegular
                    font.pixelSize: 44
                    font.bold: true
                    font.letterSpacing: 4
                }
                Label {
                    width: parent.width
                    visible: page.code !== ""
                    wrapMode: Text.WordWrap
                    text: "On your other phone: WhatsApp > Settings > Linked devices > Link a device > Link with phone number instead. Type this code there."
                }
                Label {
                    width: parent.width
                    visible: page.error !== ""
                    wrapMode: Text.WordWrap
                    color: "#FF8A80"
                    text: page.error
                }
            }
        }
    }
}
