// Phone test: answers the first-phone-test questions (phone/TESTING.md)
// without needing Spotify. It checks HTTPS to the relay (S6), plays the
// relay's test tone as PCM, MP3 or AAC and counts dropouts (S1), times a
// skip, counts the volume and headset keys (S3), then sends everything to
// the relay, which saves it for you to read.
import QtQuick 1.1
import com.nokia.symbian 1.1
import "../components"
import "../js/util.js" as Util
import "../js/phonetest.js" as PhoneTest
import "../js/framestats.js" as FrameStats
import "../js/relay.js" as Relay

Page {
    id: page
    property Item store
    property bool showMiniPlayer: false

    // --- results so far (JSON strings: QML 1 copies variant objects) ------------
    property string tlsJson: "null"
    property string runsJson: "[]"
    property string eventsJson: "[]"
    property string framesJson: "null"   // the frame meter's last result (Lite mode section)
    property string statusJson: "null"   // the relay's /v1/status (S5)
    property int keyUp: 0
    property int keyDown: 0
    property int keyPlay: 0
    property int keyNext: 0
    property int keyPrev: 0

    // --- the running sound test --------------------------------------------------
    property string fmt: "pcm"
    property int minutes: 30
    property bool running: false
    property int playedS: 0
    property variant startedAt: 0   // ms; variant, qreal is float32 on ARM
    property int stalls: 0
    property int priorUnderruns: 0
    property variant lastProgressAt: 0   // ms
    property string lastStatus: "stopped"
    property variant skipAt: 0   // ms
    property string skipsJson: "[]"
    property int epochN: 0
    property string audioStatus: fmt === "pcm" ? pcm.status
                                 : (mp3.item ? mp3.item.status : (mp3.status === Loader.Error ? "unavailable" : "stopped"))

    property string busy: ""
    property string message: ""

    // --- frame meter results (plan 4.3) -------------------------------------------
    property bool frameDone: false
    property real frameFps: 0
    property real frameWorstMs: 0

    orientationLock: PageOrientation.LockPortrait

    function now() { return new Date().getTime(); }

    function note(text) {
        var list = JSON.parse(eventsJson);
        if (list.length < 60)
            list.push(Math.round((now() - startedAt) / 1000) + "s " + text);
        eventsJson = JSON.stringify(list);
    }

    function xhr(method, url, body, callback) {
        var req = new XMLHttpRequest();
        var t0 = now();
        req.onreadystatechange = function () {
            if (req.readyState !== XMLHttpRequest.DONE)
                return;
            var data = null;
            try { data = JSON.parse(req.responseText); } catch (e) { data = null; }
            callback(req.status, data, now() - t0);
        };
        req.open(method, url);
        if (body !== null) {
            req.setRequestHeader("Content-Type", "application/json");
            req.send(JSON.stringify(body));
        } else {
            req.send();
        }
    }

    // Before pairing, the relay's self-signed certificate is only accepted
    // from the address being paired: borrow that for the test's requests.
    function allowCert(base) {
        if (!store.paired && base.indexOf("https://") === 0)
            relay.setPairingTarget(base);
    }
    function endCert() {
        if (!store.paired)
            relay.setPairingTarget("");
    }

    // --- S6: HTTPS ------------------------------------------------------------------
    function testTls() {
        if (store.base === "") {
            message = "Set the relay's address in Settings first.";
            return;
        }
        busy = "tls";
        message = "";
        allowCert(store.base);
        xhr("GET", store.base + "/v1/health", null, function (status, health, ms) {
            if (status !== 200 || !health) {
                endCert();
                finishTls({error: "relay not reachable at " + store.base + " (HTTP " + status + ")"});
                return;
            }
            if (store.secure) {
                endCert();
                finishTls({url: store.base, protocol: health.tls ? health.tls.protocol : null,
                           cipher: health.tls ? health.tls.cipher : null, ms: ms,
                           fingerprint: relay.fingerprintFor(store.base)});
                return;
            }
            if (!health.tls_port) {
                finishTls({error: "the relay has HTTPS turned off"});
                return;
            }
            if (!sslSupported) {
                finishTls({error: "this Qt build has no SSL support"});
                return;
            }
            var https = "https://" + Util.hostOf(store.base) + ":" + health.tls_port;
            allowCert(https);
            if (store.paired)
                relay.setPairingTarget(https);  // an http pairing has no pin for this address
            xhr("GET", https + "/v1/health", null, function (s2, h2, ms2) {
                relay.setPairingTarget("");
                if (s2 !== 200 || !h2 || !h2.tls) {
                    finishTls({url: https, error: "HTTPS failed (status " + s2 + "): the phone's TLS can't talk to the relay",
                               fingerprint: relay.fingerprintFor(https)});
                    return;
                }
                finishTls({url: https, protocol: h2.tls.protocol, cipher: h2.tls.cipher, ms: ms2,
                           fingerprint: relay.fingerprintFor(https)});
            });
        });
    }

    function finishTls(result) {
        busy = "";
        tlsJson = JSON.stringify(result);
    }

    function tlsText() {
        var t = JSON.parse(tlsJson);
        if (!t)
            return "Not tested yet.";
        if (t.error)
            return "✗ " + t.error;
        return "✓ " + t.protocol + ", " + t.cipher + " (" + t.ms + " ms)"
                + (t.fingerprint ? "\nRelay key " + Util.shortFp(t.fingerprint) : "");
    }

    // --- S1: sound ------------------------------------------------------------------
    function streamUrl() {
        var u = store.url("/v1/stream?fmt=" + fmt + "&test=tone&minutes=" + minutes);
        if (fmt === "pcm")
            return u;
        // Qt Mobility's player makes its own requests (see Store.streamUrl).
        return store.secure ? streamProxy.local(u) : u + "&t=" + encodeURIComponent(relay.token);
    }

    function startStream() {
        epochN += 1;
        if (fmt === "pcm") {
            pcm.play(streamUrl());
            pcm.setPaused(false);
        } else if (mp3.item) {
            mp3.item.sync(streamUrl(), true, epochN);
        }  // else: starts when the player has loaded (mp3.onLoaded)
    }

    function stopStream() {
        pcm.stop();
        if (mp3.item)
            mp3.item.stop();
    }

    function startSound(newFmt, newMinutes) {
        if (!store.paired) {
            message = "Pair the phone with the relay first (the test tone needs pairing).";
            return;
        }
        if (newFmt !== "pcm" && store.secure && streamProxy.local(store.url("/v1/stream")) === "") {
            message = newFmt.toUpperCase() + " over HTTPS needs the local stream proxy, which isn't running.";
            return;
        }
        if (store.phoneIsPlayer && store.playing) {
            message = "Pause Spotify on this phone first, so the two don't fight over the speaker.";
            return;
        }
        store.stopAudio();
        store.soundTest = true;
        message = "";
        fmt = newFmt;
        minutes = newMinutes;
        playedS = 0;
        stalls = 0;
        priorUnderruns = 0;
        skipAt = 0;
        skipsJson = "[]";
        eventsJson = "[]";
        startedAt = now();
        lastProgressAt = startedAt;
        lastStatus = "stopped";
        running = true;
        if (fmt !== "pcm")
            mp3.source = "../components/Mp3Player.qml";
        startStream();
        note("start " + fmt + " " + minutes + " min");
    }

    function finishSound(reason) {
        if (!running)
            return;
        note("end: " + reason);
        var underruns = fmt === "pcm" ? priorUnderruns + pcm.underruns : null;
        var targetBufferMs = fmt === "pcm" ? pcm.targetBufferMs : null;
        releaseSound();
        var runs = JSON.parse(runsJson);
        runs.push({
            fmt: fmt, minutes: minutes, end: reason, played_s: playedS,
            wall_s: Math.round((now() - startedAt) / 1000), stalls: stalls,
            underruns: underruns, buffer_target_ms: targetBufferMs,
            skips_ms: JSON.parse(skipsJson), events: JSON.parse(eventsJson)
        });
        runsJson = JSON.stringify(runs);
    }

    function releaseSound() {
        running = false;
        stopStream();
        store.soundTest = false;
        store.syncAudio();
    }

    function skip() {
        skipAt = now();
        note("skip");
        if (fmt === "pcm")
            priorUnderruns += pcm.underruns;
        stopStream();
        startStream();
    }

    onAudioStatusChanged: {
        if (!running)
            return;
        var s = audioStatus;
        if (s === "playing")
            lastProgressAt = now();
        if (s === "playing" && skipAt > 0) {
            var skips = JSON.parse(skipsJson);
            skips.push(now() - skipAt);
            skipsJson = JSON.stringify(skips);
            note("skip heard after " + (now() - skipAt) + " ms");
            skipAt = 0;
        } else if (lastStatus === "playing" && s !== "playing" && skipAt === 0) {
            stalls += 1;
            note("stall: " + s + (fmt === "pcm" && pcm.errorString ? " (" + pcm.errorString + ")" : ""));
        } else if (s === "error" || s === "unavailable") {
            note(s);
        }
        lastStatus = s;
    }

    Timer {
        interval: 1000
        repeat: true
        running: page.running
        onTriggered: {
            if (page.audioStatus === "playing") {
                page.playedS += 1;
                page.lastProgressAt = page.now();
            }
            if (page.playedS >= page.minutes * 60)
                page.finishSound("finished");
            // Allow the player to recover, but bound the wait for playback.
            else if (page.now() - page.lastProgressAt >= 120000)
                page.finishSound((page.playedS === 0 ? "never started (" : "no playback for 2 minutes (")
                                 + page.audioStatus + ")");
        }
    }

    Loader {
        id: mp3
        onLoaded: {
            if (page.running && page.fmt !== "pcm")
                page.startStream();
        }
        onStatusChanged: {
            if (status === Loader.Error && page.running)
                page.note("Mp3Player didn't load: no Qt Mobility audio?");
        }
    }

    // --- S3: keys -------------------------------------------------------------------
    Connections {
        target: mediaKeys
        onVolumeUp: page.keyUp += 1
        onVolumeDown: page.keyDown += 1
        onPlayPause: page.keyPlay += 1
        onPlay: page.keyPlay += 1
        onPause: page.keyPlay += 1
        onNext: page.keyNext += 1
        onPrevious: page.keyPrev += 1
    }

    // --- the report -----------------------------------------------------------------
    function report() {
        return {
            app: appVersion, qt: qtVersion, ssl: sslSupported, dev: devMode,
            screen: screen.width + "x" + screen.height,
            relay: store.base, paired: store.paired, secure: store.secure,
            tls: JSON.parse(tlsJson),
            audio: JSON.parse(runsJson),
            frames: JSON.parse(framesJson),
            relay_status: JSON.parse(statusJson),
            keys: {available: mediaKeys.available, volume_up: keyUp, volume_down: keyDown,
                   play_pause: keyPlay, next: keyNext, previous: keyPrev},
            notes: notes.text,
            sent: new Date().toString()
        };
    }

    // The relay's health (S5): tools, Spotify limits, the librespot canary.
    function checkRelay() {
        busy = "status";
        Relay.get("/v1/status", function (err, body) {
            busy = "";
            statusJson = JSON.stringify(err ? {error: Util.errorText(err.code, err.message)} : body);
        });
    }

    function send() {
        if (running)
            finishSound("sent mid-test");
        busy = "send";
        allowCert(store.base);
        xhr("POST", store.base + "/v1/diag", report(), function (status, body) {
            endCert();
            busy = "";
            message = status === 200 ? "Sent. The relay saved it as " + body.saved + "."
                                     : "Couldn't send (HTTP " + status + "). The report is shown below: take a photo of it.";
            reportText.visible = status !== 200;
        });
    }

    Component.onDestruction: {
        if (running)
            releaseSound();
    }

    tools: ToolBarLayout {
        ToolButton {
            iconSource: "toolbar-back"
            onClicked: pageStack.pop()
        }
    }

    Flickable {
        id: flick
        anchors.fill: parent
        contentHeight: column.height + 2 * platformStyle.paddingLarge
        clip: true

        Column {
            id: column
            width: parent.width
            spacing: platformStyle.paddingMedium

            Item {
                width: parent.width
                height: 64
                Text {
                    anchors.left: parent.left
                    anchors.leftMargin: platformStyle.paddingLarge
                    anchors.bottom: parent.bottom
                    color: platformStyle.colorNormalLight
                    font.family: platformStyle.fontFamilyRegular
                    font.pixelSize: 28
                    font.bold: true
                    text: "Phone test"
                }
            }

            Label {
                x: platformStyle.paddingLarge
                width: parent.width - 2 * x
                wrapMode: Text.WordWrap
                visible: page.message !== ""
                color: "#1db954"
                text: page.message
            }

            // One screen to photograph for docs/HARDWARE.md: what was measured, not pass/fail.
            ListHeading {
                width: parent.width
                ListItemText { anchors.fill: parent.paddingItem; role: "Heading"; text: "Summary (photograph this)" }
            }

            Label {
                id: summary
                x: platformStyle.paddingLarge
                width: parent.width - 2 * x
                wrapMode: Text.WordWrap
                font.pixelSize: platformStyle.fontSizeSmall
                text: PhoneTest.summaryLines(page.report()).join("\n")
            }

            ListHeading {
                width: parent.width
                ListItemText { anchors.fill: parent.paddingItem; role: "Heading"; text: "This phone" }
            }

            Label {
                x: platformStyle.paddingLarge
                width: parent.width - 2 * x
                wrapMode: Text.WordWrap
                font.pixelSize: platformStyle.fontSizeSmall
                text: "Symspot " + appVersion + " · Qt " + qtVersion
                      + "\nSSL in Qt: " + (sslSupported ? "yes" : "no")
                      + " · media keys: " + (mediaKeys.available ? "yes" : "no")
                      + "\nRelay: " + (page.store.base || "none") + (page.store.paired ? " (paired)" : " (not paired)")
            }

            ListHeading {
                width: parent.width
                ListItemText { anchors.fill: parent.paddingItem; role: "Heading"; text: "Relay health" }
            }

            Label {
                x: platformStyle.paddingLarge
                width: parent.width - 2 * x
                wrapMode: Text.WordWrap
                font.pixelSize: platformStyle.fontSizeSmall
                text: PhoneTest.relayLines(JSON.parse(page.statusJson)).join("\n")
            }

            Button {
                x: platformStyle.paddingLarge
                width: parent.width - 2 * x
                enabled: page.busy === "" && page.store.paired
                text: page.busy === "status" ? "Checking…" : "Check relay"
                onClicked: page.checkRelay()
            }

            ListHeading {
                width: parent.width
                ListItemText { anchors.fill: parent.paddingItem; role: "Heading"; text: "1 · HTTPS" }
            }

            Label {
                x: platformStyle.paddingLarge
                width: parent.width - 2 * x
                wrapMode: Text.WordWrap
                font.pixelSize: platformStyle.fontSizeSmall
                text: page.tlsText()
            }

            Button {
                x: platformStyle.paddingLarge
                width: parent.width - 2 * x
                enabled: page.busy === ""
                text: page.busy === "tls" ? "Testing…" : "Test HTTPS"
                onClicked: page.testTls()
            }

            ListHeading {
                width: parent.width
                ListItemText { anchors.fill: parent.paddingItem; role: "Heading"; text: "2 · Sound" }
            }

            Label {
                x: platformStyle.paddingLarge
                width: parent.width - 2 * x
                wrapMode: Text.WordWrap
                font.pixelSize: platformStyle.fontSizeSmall
                color: platformStyle.colorNormalMid
                text: "A steady tone that changes chord every 15 s and beeps every minute. Any gap or click is a dropout. Let each 30-minute run finish; the screen may turn off."
            }

            ButtonRow {
                x: platformStyle.paddingLarge
                width: parent.width - 2 * x
                enabled: !page.running
                exclusive: true
                Button { text: "PCM"; checked: page.fmt === "pcm"; onClicked: page.fmt = "pcm" }
                Button { text: "MP3"; checked: page.fmt === "mp3"; onClicked: page.fmt = "mp3" }
                Button { text: "AAC"; checked: page.fmt === "aac"; onClicked: page.fmt = "aac" }
            }

            Row {
                x: platformStyle.paddingLarge
                spacing: platformStyle.paddingMedium
                Button {
                    text: "30 minutes"
                    enabled: !page.running
                    onClicked: page.startSound(page.fmt, 30)
                }
                Button {
                    text: "3 minutes"
                    enabled: !page.running
                    onClicked: page.startSound(page.fmt, 3)
                }
            }

            Row {
                x: platformStyle.paddingLarge
                spacing: platformStyle.paddingMedium
                visible: page.running
                Button {
                    text: "Skip"
                    enabled: page.audioStatus === "playing"
                    onClicked: page.skip()
                }
                Button {
                    text: "Stop"
                    onClicked: page.finishSound("stopped by you")
                }
            }

            Label {
                x: platformStyle.paddingLarge
                width: parent.width - 2 * x
                wrapMode: Text.WordWrap
                visible: page.running
                font.pixelSize: platformStyle.fontSizeSmall
                text: page.fmt.toUpperCase() + ": " + page.audioStatus
                      + " · " + Util.formatTime(page.playedS * 1000) + " of " + page.minutes + ":00"
                      + "\nDropouts: " + page.stalls
                      + (page.fmt === "pcm" ? " · underruns " + (page.priorUnderruns + pcm.underruns) + " · buffer " + pcm.bufferedMs + " ms" : "")
                      + (JSON.parse(page.skipsJson).length ? "\nSkips heard after: " + JSON.parse(page.skipsJson).join(", ") + " ms" : "")
            }

            Repeater {
                model: JSON.parse(page.runsJson)
                Label {
                    x: platformStyle.paddingLarge
                    width: column.width - 2 * x
                    wrapMode: Text.WordWrap
                    font.pixelSize: platformStyle.fontSizeSmall
                    color: modelData.stalls === 0 && modelData.end === "finished" ? "#1db954" : platformStyle.colorNormalLight
                    text: modelData.fmt.toUpperCase() + " " + modelData.minutes + " min: " + modelData.end
                          + ", played " + Util.formatTime(modelData.played_s * 1000)
                          + ", " + modelData.stalls + " dropouts"
                          + (modelData.skips_ms.length ? ", skips " + modelData.skips_ms.join("/") + " ms" : "")
                }
            }

            ListHeading {
                width: parent.width
                ListItemText { anchors.fill: parent.paddingItem; role: "Heading"; text: "3 · Frame meter" }
            }

            Label {
                x: platformStyle.paddingLarge
                width: parent.width - 2 * x
                wrapMode: Text.WordWrap
                font.pixelSize: platformStyle.fontSizeSmall
                color: platformStyle.colorNormalMid
                text: "A bar sweeps the screen for 10 s while a 16 ms timer counts the frames the UI actually drew. Run it while scrolling a long list in another tab for a real number; the row alone is the idle case."
            }

            Button {
                x: platformStyle.paddingLarge
                width: parent.width - 2 * x
                enabled: page.busy === "" && !frameMeter.running
                text: frameMeter.running ? "Measuring…" : "Measure 10 s"
                onClicked: { page.frameDone = false; frameMeter.start() }
            }

            Label {
                x: platformStyle.paddingLarge
                width: parent.width - 2 * x
                wrapMode: Text.WordWrap
                visible: page.frameDone
                font.pixelSize: platformStyle.fontSizeSmall
                color: page.frameFps >= 20 ? "#1db954" : platformStyle.colorNormalLight
                text: page.frameDone
                      ? "Average " + (Math.round(page.frameFps * 10) / 10) + " fps, worst frame "
                        + Math.round(page.frameWorstMs) + " ms"
                      : ""
            }

            ListHeading {
                width: parent.width
                ListItemText { anchors.fill: parent.paddingItem; role: "Heading"; text: "4 · Keys" }
            }

            Label {
                x: platformStyle.paddingLarge
                width: parent.width - 2 * x
                wrapMode: Text.WordWrap
                font.pixelSize: platformStyle.fontSizeSmall
                text: "Press each side volume key, then the headset buttons if you have them.\n"
                      + "Vol + " + page.keyUp + " · Vol − " + page.keyDown
                      + " · Play/pause " + page.keyPlay + " · Next " + page.keyNext + " · Prev " + page.keyPrev
            }

            ListHeading {
                width: parent.width
                ListItemText { anchors.fill: parent.paddingItem; role: "Heading"; text: "4 · Motion" }
            }

            Label {
                x: platformStyle.paddingLarge
                width: parent.width - 2 * x
                wrapMode: Text.WordWrap
                font.pixelSize: platformStyle.fontSizeSmall
                text: "Slides a full-width panel across, as a page change would, and times each frame. "
                      + "Run it once with Lite mode on and once off (Settings). Only the N8's numbers count."
            }

            FrameMeter {
                id: frameMeter
                x: platformStyle.paddingLarge
                width: parent.width - 2 * x
                height: 120
                lite: page.store.lite
                onFinished: page.framesJson = JSON.stringify(stats)
            }

            Button {
                x: platformStyle.paddingLarge
                width: parent.width - 2 * x
                enabled: !frameMeter.measuring
                text: frameMeter.measuring ? "Measuring…" : "Measure motion (3 s)"
                onClicked: frameMeter.start()
            }

            Label {
                x: platformStyle.paddingLarge
                width: parent.width - 2 * x
                wrapMode: Text.WordWrap
                font.pixelSize: platformStyle.fontSizeSmall
                text: FrameStats.verdictText(JSON.parse(page.framesJson))
            }

            ListHeading {
                width: parent.width
                ListItemText { anchors.fill: parent.paddingItem; role: "Heading"; text: "5 · Send" }
            }

            TextField {
                id: notes
                x: platformStyle.paddingLarge
                width: parent.width - 2 * x
                placeholderText: "Notes (what you heard, anything odd)"
            }

            Button {
                x: platformStyle.paddingLarge
                width: parent.width - 2 * x
                enabled: page.busy === "" && page.store.base !== ""
                text: page.busy === "send" ? "Sending…" : "Send report to the relay"
                onClicked: page.send()
            }

            Label {
                id: reportText
                x: platformStyle.paddingLarge
                width: parent.width - 2 * x
                visible: false
                wrapMode: Text.WrapAnywhere
                font.pixelSize: platformStyle.fontSizeSmall
                text: visible ? JSON.stringify(page.report()) : ""
            }
        }
    }

    ScrollDecorator {
        flickableItem: flick
    }
}
