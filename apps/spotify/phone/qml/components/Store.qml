// The app's single source of truth: the relay connection, the live player
// state (long-polled), commands, and starting/stopping audio on the phone.
import QtQuick 1.1
import "../js/relay.js" as Relay
import "../js/util.js" as Util
import "../js/pending.js" as Pending
import "../js/haptic.js" as Haptic

Item {
    id: store

    // --- connection -------------------------------------------------------
    property string base: relay.base
    property bool paired: relay.token !== ""
    property bool secure: base.indexOf("https://") === 0
    // Across the internet (not a LAN address): more delay and jitter.
    property bool remote: base !== "" && !Util.isPrivateHost(Util.hostOf(base))
    property bool certChanged: false        // the relay showed a different certificate
    property bool connected: false          // last state request succeeded
    property bool reconnecting: false       // it failed and we're retrying
    property int failures: 0

    // --- player state (from GET /v1/state) ----------------------------------
    property int rev: 0
    property variant player: ({})
    property variant track: player.track ? player.track : null
    property string trackUri: track ? track.uri : ""
    property variant device: player.device ? player.device : null
    // What the relay last said, and what the UI shows: a tap on play/pause
    // shows at once (`wantPlaying`), and the relay's next state confirms it.
    property bool serverPlaying: !!player.playing
    property int wantPlaying: -1            // -1: none, 0: pause, 1: play
    property bool playing: wantPlaying >= 0 ? wantPlaying === 1 : serverPlaying
    // A skip in flight: +1 next, -1 previous, 0 none (cleared by the new track).
    property int skipDir: 0
    // For the cover carousel: the song before this one, and the next in the queue.
    property variant lastTrack: null
    property variant heldTrack: null
    property variant upNext: null
    property bool shuffle: !!player.shuffle
    property string repeat: player.repeat ? player.repeat : "off"
    property int epoch: player.epoch ? player.epoch : 0
    // Seeks sent from this phone while another device plays. The relay bumps
    // `epoch` only for its own player, so lyrics use this to know the next
    // position report is a jump.
    property int seekCount: 0
    property variant setup: player.setup ? player.setup : ({})
    property variant phone: player.phone ? player.phone : ({status: "off"})
    // The relay's sleep timer: {mode: "timer", minutes, ends_at_ms (relay
    // clock)} or {mode: "track"}; null when none runs.
    property variant sleep: player.sleep ? player.sleep : null
    property bool signedIn: !!(player.setup && player.setup.signed_in)
    property bool phoneIsPlayer: !!(device && device.is_phone)
    property int volume: device && device.volume !== null && device.volume !== undefined ? device.volume : -1

    // Local clock minus the relay's, so positions from the relay line up.
    property real clockOffset: 0
    property int positionMs: 0
    property int durationMs: track ? track.ms : 0

    // Audio on this phone
    property string audioFormat: settings.value("audio/format", "pcm")
    // The phone's own media player can't check the relay's certificate or
    // send the token, so over HTTPS it plays through the app's local proxy.
    property bool proxyReady: streamProxy.local("http://127.0.0.1/v1/stream") !== ""
    property bool mp3Allowed: !secure || proxyReady
    property string playFormat: mp3Allowed ? audioFormat : "pcm"
    property string audioStatus: playFormat === "mp3" && mp3Loader.item ? mp3Loader.item.status : pcm.status
    property int audioLatencyMs: playFormat === "mp3" ? 0 : pcm.bufferedMs
    // The phone test (PhoneTestPage) owns the speaker while it runs.
    property bool soundTest: false

    // Space the mini player takes at the bottom of every page (set by main.qml).
    property int barSpace: 0

    signal toast(string text)
    // A short "it worked" note shown just above the mini player (queue
    // adds); toast() stays for errors and everything else.
    signal notice(string text)
    signal unpaired()
    // Ask main.qml to push a page: navigate("Collection", {uri: ...}).
    signal navigate(string page, variant props)
    // A volume key was pressed (main.qml shows the volume overlay).
    signal volumeKey()

    // --- helpers ----------------------------------------------------------
    function url(path) { return base + path; }
    function cover(imageUrl, size) { return Util.coverUrl(base, imageUrl, size || 200); }
    // The cover's colours as a soft full-screen field (relay art.py, ported
    // from BitChord's ArtworkMeshBackdrop), made at the size it is shown.
    function mesh(imageUrl, w, h) {
        if (!base || !imageUrl)
            return "";
        return base + "/v1/mesh?w=" + w + "&h=" + h + "&u=" + encodeURIComponent(imageUrl);
    }

    // A page header: the cover at w x h, its foot dissolving into the
    // palette's page colour (relay art.py, from BitChord's DetailScreen).
    function header(imageUrl, w, h) {
        if (!base || !imageUrl)
            return "";
        return base + "/v1/header?w=" + w + "&h=" + h + "&u=" + encodeURIComponent(imageUrl);
    }

    // Plain-data entry points for other components. Anything that needs a
    // callback goes through js/relay.js directly (see the note there).
    function command(op, args) {
        // Counted when sent: the relay records the new position before it
        // answers, so the next report after this is the one that landed.
        if (op === "seek" && !phoneIsPlayer)
            seekCount++;
        Relay.command(op, args || {});
    }

    function reportError(code, message) {
        toast(Util.errorText(code, message));
    }

    function play(contextUri, offsetUri) {
        var args = {context_uri: contextUri};
        if (offsetUri)
            args.offset_uri = offsetUri;
        command("play", args);
    }

    function playTracks(uris, index) {
        // Play a list of tracks that has no Spotify context (search results).
        command("play", {uris: uris.slice(index, index + 50)});
    }

    function togglePlay() {
        var want = !playing;
        wantPlaying = want ? 1 : 0;
        optimisticTimer.restart();
        if (!want && phoneIsPlayer)
            pcm.setPaused(true);   // silence now; the relay's state follows
        Relay.command(want ? "resume" : "pause", {}, function (err) {
            if (err)
                store.wantPlaying = -1;
        });
    }

    // Next (dir 1) or previous (dir -1) song. Like Spotify, "previous" more
    // than 3 s into a song starts it again instead.
    function skip(dir) {
        skipDir = dir < 0 && positionMs > 3000 ? 0 : dir;
        skipTimer.restart();
        command(dir < 0 ? "prev" : "next");
    }

    function refreshUpNext() {
        if (!signedIn || !track) {
            upNext = null;
            return;
        }
        var uri = trackUri;
        Relay.get("/v1/queue", function (err, body) {
            if (err || store.trackUri !== uri)
                return;
            upNext = body && body.items && body.items.length ? body.items[0] : null;
        });
    }

    onTrackUriChanged: {
        if (heldTrack && heldTrack.uri !== trackUri)
            lastTrack = heldTrack;
        heldTrack = track;
        skipDir = 0;
        upNext = null;
        upNextTimer.restart();
    }

    // Open whatever a row or tile stands for.
    function open(e) {
        if (!e)
            return;
        var props = {uri: e.uri || "", name: e.name || e.hint || "", img: e.img || ""};
        switch (e.kind) {
        case "album":
        case "playlist":
            props.kind = e.kind;
            navigate("Collection", props);
            break;
        case "liked":
            navigate("Collection", {kind: "liked", uri: "", name: "Liked Songs", img: ""});
            break;
        case "artist":
            navigate("Artist", props);
            break;
        case "track":
        case "episode":
            playTracks([e.uri], 0);
            break;
        }
    }

    // --- long-poll --------------------------------------------------------
    function start() {
        failures = 0;
        poll(0);
    }

    function stop() {
        Pending.abort();
        retryTimer.stop();
        watchdog.stop();
    }

    function poll(waitSeconds) {
        if (!paired || !base)
            return;
        Pending.abort();
        var path = "/v1/state?since=" + rev + "&wait=" + waitSeconds;
        watchdog.restart();
        Pending.set(Relay.request("GET", url(path), null, function (error, body) {
            Pending.clear();
            watchdog.stop();
            if (error) {
                if (error.code === "unpaired") {
                    handleUnpaired();
                    return;
                }
                failures += 1;
                certChanged = error.code === "network" && relay.pinMismatch();
                connected = false;
                reconnecting = true;
                retryTimer.interval = Math.min(10000, 500 * Math.pow(2, Math.min(failures, 5)));
                retryTimer.restart();
                return;
            }
            failures = 0;
            certChanged = false;
            connected = true;
            reconnecting = false;
            apply(body);
            // Ask again at once; the relay holds the request until something changes.
            poll(25);
        }));
    }

    function apply(state) {
        if (!state)
            return;
        clockOffset = new Date().getTime() - state.server_ms;
        // player first: onRevChanged handlers read the new state.
        player = state;
        rev = state.rev;
        if (wantPlaying >= 0 && serverPlaying === (wantPlaying === 1))
            wantPlaying = -1;   // the relay caught up
        updatePosition();
        syncAudio();
    }

    function handleUnpaired() {
        stop();
        stopAudio();
        connected = false;
        relay.token = "";
        relay.pin = "";
        certChanged = false;
        settings.remove("relay/token");
        settings.remove("relay/pin");
        unpaired();
    }

    // Position extrapolated from the relay's last report, minus what is still
    // buffered on the phone, so the bar matches what you hear.
    function updatePosition() {
        if (!player.at_ms && player.at_ms !== 0)
            return;
        var pos = player.pos_ms;
        if (serverPlaying)
            pos += (new Date().getTime() - clockOffset) - player.at_ms;
        if (phoneIsPlayer)
            pos -= audioLatencyMs;
        positionMs = Math.max(0, Math.min(pos, durationMs > 0 ? durationMs : pos));
    }

    // --- audio on the phone -----------------------------------------------------
    function streamUrl(fmt) {
        var u = url("/v1/stream?fmt=" + fmt);
        if (fmt !== "mp3")
            return u;
        // The media player makes its own requests: over HTTPS through the
        // local proxy (which adds the token), on the LAN with the token in
        // the URL.
        if (secure)
            return streamProxy.local(u);
        return u + "&t=" + encodeURIComponent(relay.token);
    }

    function syncAudio() {
        if (soundTest)
            return;
        if (!phoneIsPlayer || !paired) {
            stopAudio();
            return;
        }
        if (playFormat === "mp3") {
            pcm.stop();
            if (mp3Loader.item)
                mp3Loader.item.sync(streamUrl("mp3"), serverPlaying, epoch);
        } else {
            if (mp3Loader.item)
                mp3Loader.item.stop();
            if (serverPlaying || pcm.active) {
                pcm.play(streamUrl("pcm"));
                pcm.expectEpoch(epoch);
                pcm.setPaused(!serverPlaying);
            }
        }
    }

    function stopAudio() {
        pcm.stop();
        if (mp3Loader.item)
            mp3Loader.item.stop();
    }

    function setAudioFormat(fmt) {
        stopAudio();
        settings.setValue("audio/format", fmt);
        audioFormat = fmt;
        syncAudio();
    }

    // Wait longer before starting across the internet; the player adds more
    // by itself after each dropout.
    Binding {
        target: pcm
        property: "startBufferMs"
        value: store.remote ? 1500 : 700
    }

    Loader {
        id: mp3Loader
        // Only loaded when chosen, so a phone without Qt Mobility's
        // multimedia still runs everything else.
        source: store.playFormat === "mp3" ? "Mp3Player.qml" : ""
        onLoaded: store.syncAudio()
    }

    // --- timers -----------------------------------------------------------
    // Optimistic play/pause and skips give up if the relay never confirms.
    Timer {
        id: optimisticTimer
        interval: 4000
        onTriggered: store.wantPlaying = -1
    }
    Timer {
        id: skipTimer
        interval: 4000
        onTriggered: store.skipDir = 0
    }
    // Ask for the next song's cover a moment after a change (the queue
    // settles after the new track starts).
    Timer {
        id: upNextTimer
        interval: 1200
        onTriggered: store.refreshUpNext()
    }

    Timer {
        id: retryTimer
        repeat: false
        onTriggered: store.poll(0)
    }

    // A long-poll that hangs past the relay's 25 s (WLAN gone) is restarted.
    Timer {
        id: watchdog
        interval: 35000
        onTriggered: {
            store.failures += 1;
            store.reconnecting = true;
            store.poll(0);
        }
    }

    Timer {
        interval: 500
        repeat: true
        running: store.serverPlaying && Qt.application.active
        onTriggered: store.updatePosition()
    }

    Connections {
        target: pcm
        onBufferedMsChanged: store.updatePosition()
        onStatusChanged: {
            if (pcm.status === "error" && pcm.errorString)
                store.toast(pcm.errorString);
        }
        // A call or an alarm took the sound: pause, so the song waits for
        // you instead of playing on unheard. Play (or the headset button)
        // goes on afterwards.
        onInterrupted: {
            if (store.phoneIsPlayer && store.serverPlaying) {
                store.command("pause");
                store.toast("Paused for a call or alarm.");
            }
        }
    }

    // --- volume keys ----------------------------------------------------------
    // Key repeats arrive every 150 ms; send at most one volume command per
    // 300 ms with the summed change, and show the new level at once.
    property int volumeDelta: 0
    property int shownVolume: volume

    function stepVolume(delta) {
        if (!device) {
            toast("Nothing is playing.");
            return;
        }
        var from = shownVolume >= 0 ? shownVolume : 50;
        shownVolume = Math.max(0, Math.min(100, from + delta));
        volumeDelta += delta;
        volumeKey();
        if (!volumeTimer.running)
            volumeTimer.start();
    }

    Timer {
        id: volumeTimer
        interval: 300
        onTriggered: {
            if (store.volumeDelta !== 0)
                store.command("volume", {pct: store.shownVolume});
            store.volumeDelta = 0;
        }
    }

    onVolumeChanged: if (!volumeTimer.running) shownVolume = volume

    // The on-screen volume bar: one command when you let go.
    function setVolume(pct) {
        if (!device)
            return;
        volumeTimer.stop();
        volumeDelta = 0;
        shownVolume = Math.max(0, Math.min(100, Math.round(pct)));
        command("volume", {pct: shownVolume});
    }

    Connections {
        target: mediaKeys
        onVolumeUp: store.stepVolume(5)
        onVolumeDown: store.stepVolume(-5)
        onPlayPause: store.togglePlay()
        onPlay: store.command("resume")
        onPause: store.command("pause")
        onStop: store.command("pause")
        onNext: store.skip(1)
        onPrevious: store.skip(-1)
    }

    Component.onCompleted: {
        Relay.attach(store);
        if (paired)
            start();
    }

    onPairedChanged: {
        if (paired)
            start();
    }
    onBaseChanged: {
        rev = 0;
        if (paired)
            start();
    }
}
