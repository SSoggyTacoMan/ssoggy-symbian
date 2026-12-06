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
    property bool done: false

    // Linked: a moment of green tick, then on to the chats.
    function finish() {
        if (done)
            return;
        done = true;
        app.accountState = "ready";
        if (config.vibrate)
            platform.vibrate(80);
    }

    Timer {
        interval: 1300
        running: page.done && page.status === PageStatus.Active
        onTriggered: if (page.status === PageStatus.Active) app.linked()
    }

    Connections {
        target: app
        onAccountStateChanged: if (app.accountState === "ready") page.finish()
    }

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
                if (data.state === "ready")
                    page.finish();
                else
                    app.accountState = data.state;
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
                page.finish();
            } else {
                error = Util.friendlyError(status, data);
            }
        });
    }

    onStatusChanged: if (status === PageStatus.Activating && !done) begin()

    Timer {  // watch for the link to complete; QR codes rotate about every 20 s
        running: page.status === PageStatus.Active && platform.active && !page.done
        interval: 3000
        repeat: true
        onTriggered: {
            app.refreshMe(function (state) {
                if (state === "ready")
                    page.finish();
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
                        visible: opacity > 0
                        opacity: status === Image.Ready && app.accountState === "linking" ? 1 : 0
                        Behavior on opacity { NumberAnimation { duration: 300 } }
                        source: app.accountState === "linking" ? config.relayUrl + "/link/qr.png?n=" + page.qrTick : ""
                    }
                    BusyIndicator {
                        anchors.centerIn: parent
                        running: qr.opacity === 0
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
                Label {
                    width: parent.width
                    wrapMode: Text.WordWrap
                    horizontalAlignment: Text.AlignHCenter
                    color: platformStyle.colorNormalMid
                    font.pixelSize: platformStyle.fontSizeSmall
                    text: "Unofficial client: linking it can get a number restricted. Only link a number you're willing to risk."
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

    Rectangle {  // "Linked!": a green tick pops in over everything
        anchors.fill: parent
        color: Qt.rgba(0, 0, 0, 0.82)
        opacity: page.done ? 1 : 0
        visible: opacity > 0
        Behavior on opacity { NumberAnimation { duration: 200 } }
        MouseArea { anchors.fill: parent }  // nothing underneath reacts meanwhile

        Column {
            anchors.centerIn: parent
            spacing: platformStyle.paddingLarge
            Rectangle {
                anchors.horizontalCenter: parent.horizontalCenter
                width: 110
                height: 110
                radius: 55
                smooth: true
                color: app.green
                scale: page.done ? 1 : 0.3
                Behavior on scale { NumberAnimation { duration: 450; easing.type: Easing.OutBack } }
                Item {  // a tick from two bars (the phone's font may not have the glyph)
                    anchors.centerIn: parent
                    width: 56
                    height: 56
                    Rectangle { x: 6; y: 30; width: 22; height: 9; radius: 4; smooth: true; color: "white"; rotation: 45 }
                    Rectangle { x: 17; y: 22; width: 40; height: 9; radius: 4; smooth: true; color: "white"; rotation: -50 }
                }
            }
            Text {
                anchors.horizontalCenter: parent.horizontalCenter
                text: "Linked!"
                color: "white"
                font.family: platformStyle.fontFamilyRegular
                font.pixelSize: platformStyle.fontSizeLarge + 6
                font.bold: true
            }
        }
    }
}
