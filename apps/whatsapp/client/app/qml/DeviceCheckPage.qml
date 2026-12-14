import QtQuick 1.1
import com.nokia.symbian 1.1

// Settings > Device check: what this phone and its server can do, one row each, and a report to copy.
// The report holds no key and no phone number, so it can be pasted into an issue as it is.
Page {
    id: page
    orientationLock: PageOrientation.LockPortrait
    property bool running: false
    property int started: 0

    tools: ToolBarLayout {
        ToolButton {
            iconSource: "toolbar-back"
            onClicked: pageStack.pop()
        }
    }

    ListModel { id: rows }

    function set(name, value, state) {
        for (var i = 0; i < rows.count; i++) {
            if (rows.get(i).name === name) {
                rows.setProperty(i, "value", value);
                rows.setProperty(i, "state", state);
                return;
            }
        }
        rows.append({ name: name, value: value, state: state });
    }

    function nowMs() {
        return new Date().getTime();
    }

    function run() {
        running = true;
        rows.clear();
        set("App", config.version, "info");
        set("TLS on this phone", config.sslSupported ? "available" : "missing: only plain http servers work", config.sslSupported ? "ok" : "warn");
        var https = config.relayUrl.indexOf("https://") === 0;
        set("Connection", https ? (config.certHint !== "" ? "encrypted, certificate " + config.certHint + "..." : "encrypted, certificate not pinned yet")
                                : (config.signsRequests ? "plain http, requests signed (key not sent)" : "plain http, key sent as a header"),
            https ? (config.certHint !== "" ? "ok" : "warn") : (config.signsRequests ? "ok" : "warn"));
        var free = platform.freeSpaceMb("E:");
        set("Free space on E:", free < 0 ? "unknown" : Math.round(free) + " MB", free < 0 ? "info" : free < 50 ? "warn" : "ok");
        set("Server", "asking...", "wait");
        set("Account", "asking...", "wait");
        var t0 = nowMs();
        app.request("GET", "/health", null, function (status, data) {
            var ms = nowMs() - t0;
            if (status !== 200 || !data || !data.ok) {
                set("Server", status === 0 ? "not reachable" : "answered " + status, "fail");
                set("Account", "skipped", "info");
                running = false;
                return;
            }
            set("Server", "version " + data.version + ", level " + (data.proto || 1) + ", " + ms + " ms", ms > 3000 ? "warn" : "ok");
            if (data.time) {
                var skew = data.time - Math.floor(nowMs() / 1000);
                set("Clock difference", (skew >= 0 ? "+" : "") + skew + " s", Math.abs(skew) > 300 ? "warn" : "ok");
            }
            account();
        });
    }

    function account() {
        app.request("GET", "/me", null, function (status, me) {
            running = false;
            if (status !== 200 || !me) {
                set("Account", status === 401 ? "key not accepted" : "answered " + status, "fail");
                return;
            }
            set("Account", me.state === "ready" ? "linked" : me.state, me.state === "ready" ? "ok" : "warn");
            set("WhatsApp gateway", me.gateway === "down" ? "down" : "up", me.gateway === "down" ? "fail" : "ok");
            if (me.ffmpeg !== undefined)
                set("Voice notes on the server", me.ffmpeg ? "can convert" : "ffmpeg missing", me.ffmpeg ? "ok" : "fail");
        });
    }

    function report() {
        var out = "Symchat device check\n";
        for (var i = 0; i < rows.count; i++)
            out += rows.get(i).name + ": " + rows.get(i).value + " [" + rows.get(i).state + "]\n";
        return out;
    }

    onStatusChanged: if (status === PageStatus.Activating && rows.count === 0) run()

    Rectangle {
        id: header
        anchors { left: parent.left; right: parent.right; top: parent.top }
        height: 52
        color: Qt.rgba(1, 1, 1, 0.06)
        Text {
            anchors { left: parent.left; leftMargin: platformStyle.paddingLarge; verticalCenter: parent.verticalCenter }
            text: "Device check"
            color: platformStyle.colorNormalLight
            font.family: platformStyle.fontFamilyRegular
            font.pixelSize: platformStyle.fontSizeLarge + 4
            font.bold: true
        }
        Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Qt.rgba(1, 1, 1, 0.12) }
    }

    Flickable {
        id: flick
        anchors { left: parent.left; right: parent.right; top: header.bottom; bottom: parent.bottom }
        contentHeight: column.height + platformStyle.paddingLarge
        clip: true

        Column {
            id: column
            width: parent.width

            Repeater {
                model: rows
                delegate: Item {
                    width: column.width
                    height: Math.max(56, valueText.y + valueText.height + 8)
                    Rectangle {  // ok green, warn amber, fail red, info/wait grey
                        id: dot
                        x: platformStyle.paddingLarge
                        y: 14
                        width: 12
                        height: 12
                        radius: 6
                        color: model.state === "ok" ? "#25D366" : model.state === "warn" ? "#F5B400"
                             : model.state === "fail" ? "#FF5252" : "#808080"
                    }
                    Text {
                        id: nameText
                        anchors { left: dot.right; leftMargin: platformStyle.paddingMedium; right: parent.right; rightMargin: platformStyle.paddingLarge }
                        y: 8
                        text: model.name
                        textFormat: Text.PlainText
                        color: platformStyle.colorNormalLight
                        font.pixelSize: platformStyle.fontSizeMedium
                    }
                    Text {
                        id: valueText
                        anchors { left: nameText.left; right: nameText.right; top: nameText.bottom }
                        text: model.value
                        textFormat: Text.PlainText
                        wrapMode: Text.WordWrap
                        color: platformStyle.colorNormalMid
                        font.pixelSize: platformStyle.fontSizeSmall
                    }
                    Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Qt.rgba(1, 1, 1, 0.08) }
                }
            }

            Item { width: 1; height: platformStyle.paddingLarge }

            Column {
                x: platformStyle.paddingLarge
                width: parent.width - 2 * platformStyle.paddingLarge
                spacing: platformStyle.paddingMedium
                Button {
                    width: parent.width
                    text: page.running ? "Checking..." : "Check again"
                    enabled: !page.running
                    onClicked: page.run()
                }
                Button {
                    width: parent.width
                    text: "Test vibration"
                    onClicked: platform.vibrate(300)
                }
                Button {
                    width: parent.width
                    text: "Test notification"
                    onClicked: platform.notify("Symchat", "This is how a new message looks.")
                }
                Button {
                    width: parent.width
                    text: "Copy report"
                    onClicked: {
                        platform.copy(page.report());
                        app.statusMessage("Report copied: no key or phone number in it.");
                    }
                }
            }
        }
    }

    ScrollDecorator { flickableItem: flick }
}
