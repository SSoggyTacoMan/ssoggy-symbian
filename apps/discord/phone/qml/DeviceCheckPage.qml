// Device check: what this phone can actually do, measured, not assumed. Reachable from
// Setup and from You. Every row is pass / fail / skip with a one-line detail; "Copy
// report" puts the same plain text on the clipboard for pasting into an issue. The
// report never contains the relay key or the token (the rows below never touch them).
import QtQuick 1.1
import com.nokia.symbian 1.1
import "js/theme.js" as T

Page {
    id: page
    objectName: "devicecheck"
    orientationLock: PageOrientation.LockPortrait
    property variant client
    property variant app

    property bool running: false
    ListModel { id: rows }

    function setRow(i, state, detail) {
        rows.setProperty(i, "state", state);
        rows.setProperty(i, "detail", detail || "");
    }

    function run() {
        if (running) return;   // one diagnostic run at a time: a second call would race the first's callbacks
        rows.clear();
        var names = [
            "Qt TLS available", "TLS 1.2 to discord.com", "TLS to gateway.discord.gg",
            "Relay reachable", "Relay version", "Discord gateway connected (direct mode)",
            "WebSocket + zlib (direct mode)", "Settings storage", "Free RAM", "Free disk E:",
            "Audio modules (record/play)", "Phone profile module", "Image pipeline", "Opus decode (voice)"
        ];
        for (var i = 0; i < names.length; i++)
            rows.append({ name: names[i], state: "…", detail: "" });
        running = true;
        var q = [];
        var direct = client.direct;

        q.push(function (next) {
            setRow(0, nativeApi.sslSupported() ? "pass" : "fail",
                   nativeApi.sslSupported() ? "" : "no TLS in this Qt build: direct mode needs the Qt TLS patch (Reborn CFW)");
            next();
        });
        q.push(function (next) {   // TLS 1.2 handshake to discord.com, like direct mode's first step
            client.request("GET", "/api/v10/gateway", null, function (st, d) {
                if (st === 200 && d && d.url) setRow(1, "pass", "handshake ok");
                else if (st === 0) setRow(1, "fail", "no connection (stock Belle does TLS 1.0 only)");
                else setRow(1, "fail", "HTTP " + st);
                next();
            }, 9000, "https://discord.com", "");
        });
        q.push(function (next) {
            client.request("GET", "/?v=9&encoding=json", null, function (st, d) {
                // Any HTTP answer proves the TLS handshake; the JSON url field is REST
                // discovery, a separate concern. Only st 0 (no connection) fails TLS.
                if (st !== 0) setRow(2, "pass", "TLS handshake ok (HTTP " + st + ")");
                else setRow(2, "fail", "no connection");
                next();
            }, 9000, "https://gateway.discord.gg", "");
        });
        q.push(function (next) {   // the relay: reachable, right key, which version
            client.request("GET", "/health", null, function (st, d) {
                if (st === 200 && d && d.app === "symrelay" && d.authed) {
                    setRow(3, "pass", client.relayUrl);
                    setRow(4, "pass", "symrelay " + (d.version || "?") + (d.ready ? ", gateway up" : ", gateway down"));
                } else if (st === 401 || (d && d.authed === false)) {
                    setRow(3, "fail", "wrong relay key");
                    setRow(4, "skip", "");
                } else {
                    setRow(3, "fail", st === 0 ? "unreachable" : "HTTP " + st);
                    setRow(4, "skip", "");
                }
                next();
            }, 9000);
        });
        q.push(function (next) {
            if (!direct) { setRow(5, "skip", "relay mode: the relay holds the gateway"); setRow(6, "skip", "relay mode"); next(); return; }
            setRow(5, client.ready ? "pass" : "fail", client.ready ? "" : (client.stopped || "not connected"));
            setRow(6, (!client.directBroken && client.ready) ? "pass" : (client.directBroken ? "fail" : "skip"),
                   client.directBroken ? "in-app relay failed to load" : "");
            next();
        });
        q.push(function (next) {   // settings storage: write one row, read it back
            var ok = false;
            try {
                var db = client.db();
                db.transaction(function (tx) {
                    tx.executeSql("CREATE TABLE IF NOT EXISTS kv(k TEXT UNIQUE, v TEXT)");
                    tx.executeSql("INSERT OR REPLACE INTO kv VALUES('devicecheck', '1')");
                    var r = tx.executeSql("SELECT v FROM kv WHERE k='devicecheck'");
                    ok = r.rows.length > 0 && r.rows.item(0).v === "1";
                    tx.executeSql("DELETE FROM kv WHERE k='devicecheck'");
                });
            } catch (e) { ok = false; }
            setRow(7, ok ? "pass" : "fail", ok ? "" : "write/read failed");
            next();
        });
        q.push(function (next) {
            var mb = nativeApi.freeRamMb();
            setRow(8, mb >= 0 ? "pass" : "skip", mb >= 0 ? mb + " MB free" : "unknown off-device");
            next();
        });
        q.push(function (next) {
            var mb = nativeApi.freeDiskMb("E:/");
            setRow(9, mb >= 0 ? "pass" : "skip", mb >= 0 ? mb + " MB free" : "unknown off-device");
            next();
        });
        q.push(function (next) {
            setRow(10, page.app.multimediaOk() ? "pass" : "fail",
                   page.app.multimediaOk() ? "" : "QtMultimediaKit/feedback missing: no tone, buzz or voice recording");
            setRow(11, page.app.profileOk() ? "pass" : "skip", page.app.profileOk() ? "" : "tone plays even on Silent");
            next();
        });
        q.push(function (next) {   // image pipeline: one relay image through the provider
            probeImg.source = client.mediaUrl("/avatar?s=64&name=DC");
            probeTimer.restart();
            page.probe.cb = next;
        });
        q.push(function (next) {
            setRow(13, "skip", "not measured: needs the N8 (Opus spike, quality plan D8)");
            next();
        });

        var idx = 0;
        var step = function () {
            if (idx >= q.length) { running = false; return; }
            q[idx++](step);
        };
        step();
    }

    // Plain JS state, not a variant property: assigning a function to a variant property
    // installs a binding in Qt 4.7 and evaluates it immediately.
    property variant probe: ({ cb: null })
    Timer { id: probeTimer; interval: 8000; onTriggered: {
        setRow(12, probeImg.status === Image.Ready ? "pass" : "fail",
               probeImg.status === Image.Ready ? "decoded" : (probeImg.status === Image.Error ? "load failed" : "timeout"));
        var n = page.probe.cb; page.probe.cb = null;
        if (n) n();
    } }
    Image {
        id: probeImg
        visible: false
        sourceSize.width: 64; sourceSize.height: 64
        onStatusChanged: if (status === Image.Ready || status === Image.Error) {
            setRow(12, status === Image.Ready ? "pass" : "fail", status === Image.Ready ? "decoded" : "load failed");
            probeTimer.stop();
            var n = page.probe.cb; page.probe.cb = null;
            if (n) n();
        }
    }

    function report() {
        var out = ["Symbiscord device check", "mode: " + (client.direct ? "direct" : "relay " + client.relayUrl)];
        for (var i = 0; i < rows.count; i++) {
            var r = rows.get(i);
            out.push(r.name + ": " + r.state + (r.detail !== "" ? " (" + r.detail + ")" : ""));
        }
        return out.join("\n");
    }

    tools: ToolBarLayout {
        ToolButton { iconSource: "toolbar-back"; onClicked: pageStack.pop() }
        ToolButton { iconSource: "toolbar-menu"; onClicked: optionsMenu.open() }
    }
    Menu {
        id: optionsMenu
        content: MenuLayout {
            MenuItem { text: "Run again"; onClicked: page.run() }
            MenuItem { text: "Copy report"; onClicked: { page.app.copy(page.report()); page.app.toast("Report copied"); } }
        }
    }

    PageHeader { id: header; title: "Device check"; client: page.client }
    BusyIndicator { anchors.centerIn: parent; running: page.running; visible: running }

    ListView {
        id: list
        anchors { top: header.bottom; left: parent.left; right: parent.right; bottom: parent.bottom }
        clip: true
        model: rows
        delegate: ListItem {
            width: list.width
            height: 64
            Column {
                anchors.left: parent.paddingItem.left; anchors.right: parent.paddingItem.right
                anchors.verticalCenter: parent.verticalCenter
                ListItemText {
                    role: "Title"; width: parent.width; text: name
                    color: state === "fail" ? T.red : state === "pass" ? T.green : platformStyle.colorNormalLight
                }
                ListItemText {
                    role: "SubTitle"; width: parent.width; visible: detail !== ""
                    text: (state === "pass" ? "pass" : state === "fail" ? "FAIL" : state === "skip" ? "skip" : "…") + (detail !== "" ? " — " + detail : "")
                }
            }
        }
    }
    ScrollDecorator { flickableItem: list }

    Component.onCompleted: run()
}
