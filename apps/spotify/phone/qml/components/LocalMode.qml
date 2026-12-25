// Music files on the phone ("local mode"), split from Store.qml (S9).
// Songs from localLibrary (the C++ index of the phone's music) play
// through LocalPlayer.qml, with the queue in js/localqueue.js. Store.qml
// keeps the public names (store.localMode, store.playLocal, ...) and
// forwards them here; this part calls back into it through `host`.
import QtQuick 1.1
import "../js/relay.js" as Relay
import "../js/localqueue.js" as LocalQueue

Item {
    id: localPart

    // Store.qml, for its position, volume, toasts and the relay's audio.
    property Item host
    // The local player's status, for Store's audioStatus.
    property string playerStatus: localLoader.item ? localLoader.item.status : "stopped"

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
            host.toast("This phone can't play music files: Qt Mobility's multimedia is missing.");
            return;
        }
        // Spotify playing on this phone stops; on another device it carries on.
        if (!localMode && host.phoneIsPlayer && host.serverPlaying)
            Relay.command("pause", {});
        host.stopAudio();
        localErrors = 0;
        LocalQueue.set(songs, Math.max(0, Math.min(index, songs.length - 1)));
        if (localShuffle)
            LocalQueue.shuffleFromStart();
        host.flushVolume();
        localMode = true;
        host.shownVolume = host.volume;
        localLoad(true);
    }

    // Start (or show, paused) the queue's current song.
    function localLoad(play) {
        // A skip planned for the song before (it failed) is for that song.
        localFailSkip.stop();
        var song = LocalQueue.current();
        localDurationMs = song && song.ms ? song.ms : 0;
        host.positionMs = 0;
        localPlaying = play && song !== null;
        localTrack = song;
        var p = localLoader.item;
        if (p) {
            if (song)
                p.load(song.uri, localPlaying);
            else
                p.stop();
        }
        host.refreshUpNext();
        host.publishNowPlaying();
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
        if (host.positionMs > 3000 || (LocalQueue.index === 0 && localRepeat !== "context")) {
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
        host.toast("Can't play “" + (localTrack ? localTrack.name : "") + "”: " + message);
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
        host.positionMs = Math.max(0, ms);
        host.publishNowPlaying();
    }

    function updateLocalPosition() {
        var p = localLoader.item;
        if (!p)
            return;
        p.poll();
        host.positionMs = p.position;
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
                var at = host.positionMs;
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
            host.refreshUpNext();
            return true;
        case "repeat":
            localRepeat = a.mode;
            host.refreshUpNext();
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
            host.toast("Play a song from this phone first, then add more to its queue.");
            return false;
        }
        LocalQueue.enqueue(localSong(song));
        host.refreshUpNext();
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
        host.flushVolume();
        localMode = false;
        localPlaying = false;
        localTrack = null;
        LocalQueue.clear();
        host.shownVolume = host.volume;
        host.updatePosition();
        host.syncAudio();
    }

    onLocalTrackChanged: if (host) host.publishNowPlaying()
    onLocalPlayingChanged: if (host) host.publishNowPlaying()

    onLocalVolumeChanged: if (localLoader.item) localLoader.item.volume = localVolume

    Loader {
        id: localLoader
        onLoaded: item.volume = localPart.localVolume
    }

    Connections {
        target: localLoader.item
        onEnded: localPart.localEnded()
        onFailed: localPart.localFailed(message)
        onInterrupted: {
            localPart.localPlaying = false;
            localPart.updateLocalPosition();
            host.toast("Paused for a call or alarm.");
        }
        onStatusChanged: if (localLoader.item.status === "playing") localPart.localErrors = 0
    }

    // A song that won't play: try the next one a moment later.
    Timer {
        id: localFailSkip
        interval: 1000
        onTriggered: {
            if (!localPart.localMode || !localPart.localPlaying)
                return;
            var next = localPart.localNextIndex(false);
            if (next >= 0 && next !== LocalQueue.index)
                localPart.localGo(next, true);
            else
                localPart.localPlaying = false;
        }
    }

    Timer {
        interval: 500
        repeat: true
        triggeredOnStart: true
        running: localPart.localMode && localPart.localPlaying && Qt.application.active
        onTriggered: localPart.updateLocalPosition()
    }
}
