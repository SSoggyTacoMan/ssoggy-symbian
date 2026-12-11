// The app's single source of truth: the relay connection, the live player
// state (long-polled), commands, and starting/stopping audio on the phone.
// It also plays music files stored on the phone ("local mode"): then the
// track, play state, position, shuffle, repeat and volume below are the
// local player's, and the same controls drive it instead of Spotify.
import QtQuick 1.1
import "../js/relay.js" as Relay
import "../js/util.js" as Util
import "../js/pending.js" as Pending
import "../js/haptic.js" as Haptic
import "../js/localqueue.js" as LocalQueue
import "../js/quality.js" as Quality
import "../js/motion.js" as Motion
import "../js/snapshot.js" as Snapshot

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
    property variant track: localMode ? localTrack : (player.track ? player.track : null)
    property string trackUri: track ? track.uri : ""
    property variant device: player.device ? player.device : null
    // What the relay last said, and what the UI shows: a tap on play/pause
    // shows at once (`wantPlaying`), and the relay's next state confirms it.
    property bool serverPlaying: !!player.playing
    property int wantPlaying: -1            // -1: none, 0: pause, 1: play
    property bool playing: localMode ? localPlaying : (wantPlaying >= 0 ? wantPlaying === 1 : serverPlaying)
    // A skip in flight: +1 next, -1 previous, 0 none (cleared by the new track).
    property int skipDir: 0
    // For the cover carousel: the song before this one, and the next in the queue.
    property variant lastTrack: null
    property variant heldTrack: null
    property variant upNext: null
    property bool shuffle: localMode ? localShuffle : !!player.shuffle
    property string repeat: localMode ? localRepeat : (player.repeat ? player.repeat : "off")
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
    // A problem the relay reports with Spotify (quota, sign-out, a song it
    // can't play): shown once as a toast when it appears (S5).
    property string stateError: player.error ? player.error : ""
    property string shownError: ""
    onStateErrorChanged: {
        if (stateError !== "" && stateError !== shownError)
            toast(Util.errorText(stateError, ""));
        shownError = stateError;
    }
    // One line on Now Playing when the stream from the relay has trouble.
    property string streamHint: Util.streamHint(player.stream, phoneIsPlayer)
    property bool phoneIsPlayer: !!(device && device.is_phone)
    // Sound comes out of this phone: Spotify through the relay, or a file.
    property bool onPhone: localMode || phoneIsPlayer
    property int volume: localMode ? Math.round(localVolume * 100)
                         : device && device.volume !== null && device.volume !== undefined ? device.volume : -1

    // Local clock minus the relay's, so positions from the relay line up.
    property variant clockOffset: 0   // ms-scale; variant, qreal is float32 on ARM
    property int positionMs: 0
    property int durationMs: localMode ? localDurationMs : (track ? track.ms : 0)

    // Counts changes made on the Lyrics sources page, so open lyrics are fetched again.
    property int lyricsSourcesRev: 0

    // Audio on this phone
    // Lite mode (quality plan S4): less motion until the N8's frame numbers
    // say the full effects keep up. On by default; Settings → Lite mode.
    property bool lite: Motion.parseFlag(settings.value("ui/lite", ""), true)
    property bool liteMode: lite   // the name the Lite gating reads (quality plan 4.4)
    onLiteChanged: Motion.setLite(lite)

    function setLite(on) {
        lite = !!on;
        settings.setValue("ui/lite", lite ? "true" : "false");
    }

    // Larger lyrics, for reading in daylight or at a distance (S9). Lists
    // keep Belle's own sizes: their rows have fixed heights.
    property real lyricsScale: settings.value("ui/lyricsLarge", "") === "true" ? 1.25 : 1

    function setLyricsLarge(on) {
        lyricsScale = on ? 1.25 : 1;
        settings.setValue("ui/lyricsLarge", on ? "true" : "false");
    }

    // Streaming quality (js/quality.js): auto | high | low. The older
    // audio/format setting (pcm | mp3) seeds it once.
    property string quality: Quality.fromOldFormat(settings.value("audio/quality", ""),
                                                   settings.value("audio/format", "pcm"))
    // wlan | mobile: how much the relay buffers ahead and how late a stream may fall.
    property string bufferPreset: settings.value("audio/buffer", "wlan") === "mobile" ? "mobile" : "wlan"
    // The phone's own media player can't check the relay's certificate or
    // send the token, so over HTTPS it plays through the app's local proxy.
    property bool proxyReady: streamProxy.local("http://127.0.0.1/v1/stream") !== ""
    property bool mp3Allowed: !secure || proxyReady
    // A test build without PCM (tools/symbuild.py --variant safe) plays MP3 whatever the setting says.
    property bool pcmBuilt: typeof pcmAvailable === "undefined" || pcmAvailable
    property variant streamChoice: Quality.choose(quality, remote, pcmBuilt, mp3Allowed)
    property string playFormat: streamChoice.fmt
    // Neither format playable (no PCM in this build, MP3 not allowed over HTTPS
    // without the proxy): syncAudio stops and says so once, not on every poll.
    property bool audioFormatWarned: false
    // The MP3 player failed to load (this build has no Qt Mobility multimedia):
    // syncAudio says so once per playback attempt, instead of falling back to
    // the idle PCM player.
    property bool mp3LoaderWarned: false
    property bool lastServerPlaying: false
    property string audioStatus: localMode ? (localLoader.item ? localLoader.item.status : "stopped")
                                 : playFormat === "mp3" && mp3Loader.item ? mp3Loader.item.status : pcm.status
    property int audioLatencyMs: localMode || playFormat === "mp3" ? 0 : pcm.bufferedMs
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
    function cover(imageUrl, size) {
        // Covers of music files on the phone are files already.
        if (imageUrl && imageUrl.indexOf("file:") === 0)
            return imageUrl;
        return Util.coverUrl(base, imageUrl, size || 200);
    }
    // The cover's colours as a soft full-screen field (relay art.py, ported
    // from BitChord's ArtworkMeshBackdrop), made at the size it is shown.
    function mesh(imageUrl, w, h) {
        if (!base || !imageUrl || imageUrl.indexOf("file:") === 0)
            return "";
        return base + "/v1/mesh?w=" + w + "&h=" + h + "&u=" + encodeURIComponent(imageUrl);
    }

    // A Home "Top picks" card's picture (relay art.py, from BitChord's TopPicksShelf).
    function pick(imageUrl, w, h) {
        return base && imageUrl ? base + "/v1/pick?w=" + w + "&h=" + h + "&u=" + encodeURIComponent(imageUrl) : "";
    }

    // A page header: the cover at w x h, its foot dissolving into the
    // palette's page colour (relay art.py, from BitChord's DetailScreen).
    function header(imageUrl, w, h) {
        if (!base || !imageUrl || imageUrl.indexOf("file:") === 0)
            return "";
        return base + "/v1/header?w=" + w + "&h=" + h + "&u=" + encodeURIComponent(imageUrl);
    }

    // Plain-data entry points for other components. Anything that needs a
    // callback goes through js/relay.js directly (see the note there).
    // In local mode the player commands go to the local player instead;
    // starting Spotify playback ends local mode.
    function command(op, args) {
        args = args || {};
        if (localMode) {
            if (localCommand(op, args))
                return;
            if (op === "play" || op === "transfer" || op === "skip_to")
                leaveLocal();
        }
        // Counted when sent: the relay records the new position before it
        // answers, so the next report after this is the one that landed.
        if (op === "seek" && !phoneIsPlayer)
            seekCount++;
        Relay.command(op, args);
    }

    function reportError(code, message) {
        toast(Util.errorText(code, message));
    }

    function play(contextUri, offsetUri) {
        leaveLocal();
        var args = {context_uri: contextUri};
        if (offsetUri)
            args.offset_uri = offsetUri;
        command("play", args);
    }

    // An episode, from where you stopped. showUri "" plays it on its own.
    function playEpisode(showUri, e) {
        leaveLocal();
        var args = showUri ? {context_uri: showUri, offset_uri: e.uri} : {uris: [e.uri]};
        var at = Util.resumeFrom(e);
        if (at > 0)
            args.position_ms = at;
        command("play", args);
    }

    function playTracks(uris, index) {
        // Play a list of tracks that has no Spotify context (search results).
        leaveLocal();
        command("play", {uris: uris.slice(index, index + 50)});
    }

    function togglePlay() {
        if (localMode) {
            localCommand(localPlaying ? "pause" : "resume", {});
            return;
        }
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
        if (localMode)
            updateLocalPosition();   // the 500 ms poll stops in the background
        skipDir = dir < 0 && positionMs > 3000 ? 0 : dir;
        skipTimer.restart();
        command(dir < 0 ? "prev" : "next");
    }

    function refreshUpNext() {
        if (localMode) {
            upNext = LocalQueue.at(localNextIndex(false));
            return;
        }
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
        if (localMode)
            lastTrack = LocalQueue.at(LocalQueue.index - 1);
        else if (heldTrack && heldTrack.uri !== trackUri)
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
        case "show":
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
            playTracks([e.uri], 0);
            break;
        case "episode":
            playEpisode("", e);
            break;
        case "local":
            playLocal([localSong(e)], 0);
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
            upgradePin();
            reconnecting = false;
            apply(body);
            // Ask again at once; the relay holds the request until something changes.
            poll(25);
        }, 0));  // timeoutMs 0: the long-poll's own watchdog cuts a hung one
    }

    function apply(state) {
        if (!state)
            return;
        var wasPhonePlaying = phoneIsPlayer && serverPlaying;
        clockOffset = new Date().getTime() - state.server_ms;
        // player first: onRevChanged handlers read the new state.
        player = state;
        rev = state.rev;
        // Spotify started playing on this phone (from another app, say):
        // it gets the speaker, and the music file stops.
        if (localMode && phoneIsPlayer && serverPlaying && !wasPhonePlaying) {
            leaveLocal();
            toast("Spotify is playing on this phone now.");
        }
        if (wantPlaying >= 0 && serverPlaying === (wantPlaying === 1))
            wantPlaying = -1;   // the relay caught up
        updatePosition();
        syncAudio();
        publishNowPlaying();
    }

    // --- the phone's own "now playing" ------------------------------------
    // Home screen widget, background popups and Bluetooth song info (C++,
    // see nowplaying.h). Guarded so QML from a newer checkout still loads in
    // an older shell (developer mode).
    property bool hasNowPlaying: typeof nowPlaying !== "undefined"

    function publishNowPlaying() {
        if (!hasNowPlaying)
            return;
        // Track, play state and position from the same player: the file
        // in local mode, else the relay.
        nowPlaying.setPlayback(localMode ? localPlaying : serverPlaying, positionMs);
        if (track)
            nowPlaying.setTrack(track.uri, track.name || "", track.artists || "",
                                track.album || "", track.ms || 0,
                                track.img ? cover(track.img, 120) : "");
        else
            nowPlaying.clear();
    }

    // A pin from before S9 is the certificate's SHA-1; once the same
    // certificate has answered, keep its SHA-256 instead (no re-pairing).
    function upgradePin() {
        if (relay.pin.length !== 40)
            return;
        var stronger = relay.upgradedPin();
        if (stronger.length === 64) {
            relay.pin = stronger;
            settings.setValue("relay/pin", stronger);
        }
    }

    function handleUnpaired() {
        stop();
        stopAudio();
        if (hasNowPlaying)
            nowPlaying.clear();
        connected = false;
        relay.token = "";
        relay.pin = "";
        certChanged = false;
        settings.remove("relay/token");
        settings.remove("relay/pin");
        Snapshot.clear();   // the saved lists were that account's library
        unpaired();
    }

    // Position extrapolated from the relay's last report, minus what is still
    // buffered on the phone, so the bar matches what you hear.
    function updatePosition() {
        if (localMode || (!player.at_ms && player.at_ms !== 0))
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
        u += "&br=" + streamChoice.kbps;
        // The media player makes its own requests: over HTTPS through the
        // local proxy (which adds the token), on the LAN with the token in
        // the URL.
        if (secure)
            return streamProxy.local(u);
        return u + "&t=" + encodeURIComponent(relay.token);
    }

    function syncAudio() {
        if (mp3Allowed || pcmBuilt)
            audioFormatWarned = false;
        if (serverPlaying && !lastServerPlaying)
            mp3LoaderWarned = false;
        lastServerPlaying = serverPlaying;
        if (soundTest)
            return;
        if (!phoneIsPlayer || !paired || localMode) {
            stopAudio();
            return;
        }
        if (!mp3Allowed && !pcmBuilt) {
            stopAudio();
            if (!audioFormatWarned) {
                audioFormatWarned = true;
                toast("Sound can't play here: this build has no PCM player and MP3 over HTTPS needs the local proxy. Install the full build or use the relay on this WLAN.");
            }
            return;
        }
        if (playFormat === "mp3") {
            pcm.stop();
            if (mp3Loader.item) {
                mp3LoaderWarned = false;
                mp3Loader.item.sync(streamUrl("mp3"), serverPlaying, epoch);
            } else if (mp3Loader.status === Loader.Error && !mp3LoaderWarned) {
                mp3LoaderWarned = true;
                toast("This phone can't play MP3 streams: Qt Mobility's multimedia is missing in this build.");
            }
        } else {
            mp3LoaderWarned = false;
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

    function setQuality(q) {
        if (Quality.QUALITIES.indexOf(q) < 0)
            return;
        stopAudio();
        settings.setValue("audio/quality", q);
        quality = q;
        syncAudio();
    }

    // Relay.attach() has run (Component.onCompleted): before that, Relay.url()
    // returns a bare path, which would post to a local-file URL.
    property bool relayReady: false
    // Sequence of setBufferPreset calls: a failure callback from an older call
    // must not revert a newer selection.
    property int bufferPresetSeq: 0

    // Tell the relay this phone's buffer preset (it keeps lead and drop-after per account).
    function postBufferPreset(onFailure) {
        if (!relayReady || !paired || !base)
            return;
        Relay.post("/v1/quality", Quality.BUFFERS[bufferPreset], function (error) {
            if (error && error.code !== "unpaired") {
                if (onFailure)
                    onFailure();
                else
                    toast("Couldn't change the relay's buffer.");
            }
        });
    }

    function setBufferPreset(preset) {
        var previous = bufferPreset;
        var wanted = preset === "mobile" ? "mobile" : "wlan";
        bufferPreset = wanted;
        settings.setValue("audio/buffer", wanted);
        // Not unpaired: the saved choice is applied when pairing completes.
        // Any other failure restores the preset the relay confirmed — unless a
        // newer selection has superseded this one in the meantime.
        var seq = ++bufferPresetSeq;
        postBufferPreset(function () {
            if (seq !== bufferPresetSeq)
                return;
            bufferPreset = previous;
            settings.setValue("audio/buffer", previous);
            toast("Couldn't change the relay's buffer.");
        });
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

    // --- music files on the phone ------------------------------------------------
    // Songs from localLibrary (the C++ index of the phone's music) play
    // through LocalPlayer.qml, with the queue in js/localqueue.js.
    property bool localMode: false
    property variant localTrack: null
    property bool localPlaying: false        // what we want; the player follows
    property bool localShuffle: false
    property string localRepeat: "off"       // off | context | track, as Spotify's
    property real localVolume: settings.value("local/volume", 80) / 100
    property int localDurationMs: 0
    property int localErrors: 0              // songs in a row that wouldn't play

    // The player, loaded on first use; null if this phone can't play files.
    function localPlayer() {
        if (localLoader.status !== Loader.Ready)
            localLoader.source = "LocalPlayer.qml";
        return localLoader.item;
    }

    // Play `songs` (entries from localLibrary) from `index` on.
    function playLocal(songs, index) {
        if (!songs || !songs.length)
            return;
        if (!localPlayer()) {
            toast("This phone can't play music files: Qt Mobility's multimedia is missing.");
            return;
        }
        // Spotify playing on this phone stops; on another device it carries on.
        if (!localMode && phoneIsPlayer && serverPlaying)
            Relay.command("pause", {});
        stopAudio();
        localErrors = 0;
        LocalQueue.set(songs, Math.max(0, Math.min(index, songs.length - 1)));
        if (localShuffle)
            LocalQueue.shuffleFromStart();
        flushVolume();
        localMode = true;
        shownVolume = volume;
        localLoad(true);
    }

    // Start (or show, paused) the queue's current song.
    function localLoad(play) {
        // A skip planned for the song before (it failed) is for that song.
        localFailSkip.stop();
        var song = LocalQueue.current();
        localDurationMs = song && song.ms ? song.ms : 0;
        positionMs = 0;
        localPlaying = play && song !== null;
        localTrack = song;
        var p = localLoader.item;
        if (p) {
            if (song)
                p.load(song.uri, localPlaying);
            else
                p.stop();
        }
        refreshUpNext();
        publishNowPlaying();
    }

    function localGo(i, play) {
        LocalQueue.go(i);
        localLoad(play);
    }

    // The queue position after this song, or -1 when nothing is left.
    // `ended`: the song played to its end by itself (not a skip), which is
    // when "repeat one" plays it again.
    function localNextIndex(ended) {
        var i = LocalQueue.index;
        var n = LocalQueue.count();
        if (ended && localRepeat === "track")
            return i;
        if (i + 1 < n)
            return i + 1;
        return localRepeat === "context" && n > 0 ? 0 : -1;
    }

    function localSkip(dir) {
        if (dir > 0) {
            var next = localNextIndex(false);
            // Past the last song: back to the first, paused.
            if (next < 0)
                localGo(0, false);
            else
                localGo(next, localPlaying);
            return;
        }
        // Previous: like Spotify, more than 3 s in it starts the song again.
        updateLocalPosition();
        if (positionMs > 3000 || (LocalQueue.index === 0 && localRepeat !== "context")) {
            localSeek(0);
            return;
        }
        localGo(LocalQueue.index > 0 ? LocalQueue.index - 1 : LocalQueue.count() - 1, localPlaying);
    }

    function localEnded() {
        var next = localNextIndex(true);
        if (next < 0)
            localGo(0, false);           // the queue is done
        else if (next === LocalQueue.index)
            localLoad(true);             // repeat one
        else
            localGo(next, true);
    }

    function localFailed(message) {
        localErrors += 1;
        toast("Can't play “" + (localTrack ? localTrack.name : "") + "”: " + message);
        if (localErrors >= 3 || !localPlaying) {
            localPlaying = false;
            return;
        }
        localFailSkip.restart();
    }

    function localSeek(ms) {
        var p = localLoader.item;
        if (p)
            p.seek(ms);
        positionMs = Math.max(0, ms);
        publishNowPlaying();
    }

    function updateLocalPosition() {
        var p = localLoader.item;
        if (!p)
            return;
        p.poll();
        positionMs = p.position;
        if (p.duration > 0)
            localDurationMs = p.duration;
    }

    // Play, pause, skip, seek, shuffle, repeat and volume for local mode.
    // Returns false for anything else (it goes to the relay).
    function localCommand(op, a) {
        var p = localLoader.item;
        switch (op) {
        case "resume":
            if (!localTrack)
                return true;
            localErrors = 0;
            localPlaying = true;
            if (p && (p.status === "stopped" || p.status === "error")) {
                var at = positionMs;
                localLoad(true);
                if (at > 0)
                    localSeek(at);
            } else if (p) {
                p.play();
            }
            return true;
        case "pause":
            localPlaying = false;
            if (p)
                p.pause();
            updateLocalPosition();
            return true;
        case "next":
            localSkip(1);
            return true;
        case "prev":
            localSkip(-1);
            return true;
        case "seek":
            localSeek(a.ms);
            return true;
        case "shuffle":
            localShuffle = !!a.on;
            if (localShuffle)
                LocalQueue.shuffle();
            else
                LocalQueue.unshuffle();
            refreshUpNext();
            return true;
        case "repeat":
            localRepeat = a.mode;
            refreshUpNext();
            return true;
        case "volume":
            localVolume = Math.max(0, Math.min(100, a.pct)) / 100;
            settings.setValue("local/volume", Math.round(localVolume * 100));
            return true;
        }
        return false;
    }

    // A plain copy of a song row: a list's row object goes away with the row.
    function localSong(e) {
        return {kind: "local", uri: e.uri, name: e.name, artists: e.artists, album: e.album || "",
                number: e.number || 0, ms: e.ms || 0, img: e.img || "", artist_id: "", album_id: ""};
    }

    // Add to queue, for a song on the phone.
    function localEnqueue(song) {
        if (!localMode) {
            toast("Play a song from this phone first, then add more to its queue.");
            return false;
        }
        LocalQueue.enqueue(localSong(song));
        refreshUpNext();
        return true;
    }

    // The song playing now and up to `max` after it, for the Queue page:
    // [{song, position}], position -1 for the current song.
    function localUpcoming(max) {
        var out = [];
        var cur = LocalQueue.current();
        if (cur)
            out.push({song: cur, position: -1});
        for (var i = LocalQueue.index + 1; i < LocalQueue.count() && out.length <= max; ++i)
            out.push({song: LocalQueue.at(i), position: i});
        return out;
    }

    // Jump to a song the Queue page showed at `position`. The queue may
    // have changed since (a song ended, one was added, shuffle), so find
    // it again by uri, as the relay does for skip_to. False if it's gone.
    function localJump(position, uri) {
        var i = LocalQueue.find(uri, position);
        if (i < 0)
            return false;
        localGo(i, true);
        return true;
    }

    // Back to Spotify: the file stops, and the relay's state shows again.
    function leaveLocal() {
        if (!localMode)
            return;
        localFailSkip.stop();
        if (localLoader.item)
            localLoader.item.stop();
        flushVolume();
        localMode = false;
        localPlaying = false;
        localTrack = null;
        LocalQueue.clear();
        shownVolume = volume;
        updatePosition();
        syncAudio();
    }

    onLocalTrackChanged: publishNowPlaying()
    onLocalPlayingChanged: publishNowPlaying()

    onLocalVolumeChanged: if (localLoader.item) localLoader.item.volume = localVolume

    Loader {
        id: localLoader
        onLoaded: item.volume = store.localVolume
    }

    Connections {
        target: localLoader.item
        onEnded: store.localEnded()
        onFailed: store.localFailed(message)
        onInterrupted: {
            store.localPlaying = false;
            store.updateLocalPosition();
            store.toast("Paused for a call or alarm.");
        }
        onStatusChanged: if (localLoader.item.status === "playing") store.localErrors = 0
    }

    // A song that won't play: try the next one a moment later.
    Timer {
        id: localFailSkip
        interval: 1000
        onTriggered: {
            if (!store.localMode || !store.localPlaying)
                return;
            var next = store.localNextIndex(false);
            if (next >= 0 && next !== LocalQueue.index)
                store.localGo(next, true);
            else
                store.localPlaying = false;
        }
    }

    Timer {
        interval: 500
        repeat: true
        triggeredOnStart: true
        running: store.localMode && store.localPlaying && Qt.application.active
        onTriggered: store.updateLocalPosition()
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

    Component { id: requestTimer; Timer { repeat: false } }

    // relay.js is a .pragma library and cannot own a Timer: it borrows one from
    // here so every request can time out (a dead relay must not hang a screen).
    function timeout(ms, fn) {
        var t = requestTimer.createObject(store, { interval: ms });
        t.triggered.connect(function () { fn(); t.destroy(); });
        t.start();
        return t;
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
        running: store.serverPlaying && !store.localMode && Qt.application.active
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
        if (!device && !localMode) {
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

    // Send a volume change still waiting in volumeTimer now, to the player
    // it was meant for, before local mode starts or ends.
    function flushVolume() {
        if (!volumeTimer.running)
            return;
        volumeTimer.stop();
        if (volumeDelta !== 0)
            command("volume", {pct: shownVolume});
        volumeDelta = 0;
    }

    // The on-screen volume bar: one command when you let go.
    function setVolume(pct) {
        if (!device && !localMode)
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
        Motion.setLite(lite);
        Relay.attach(store);
        relayReady = true;
        if (paired) {
            start();
            postBufferPreset();
        }
    }

    onPairedChanged: {
        if (paired) {
            start();
            postBufferPreset();
        }
    }
    onBaseChanged: {
        rev = 0;
        if (paired) {
            start();
            postBufferPreset();
        }
    }
}
