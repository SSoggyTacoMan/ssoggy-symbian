// The lyrics of the song playing now, and which line is being sung.
// Not drawn itself: LyricsView and the one-line strip on Now Playing read it.
//
// Lines come from the relay (GET /v1/lyrics/<id>, which asks LRCLIB and, where its
// owner allows them, word-timed sources). The
// playhead is lyricclock.js, ported from BitChord, steered by the relay's
// dated position reports; see NOTICE.md.
import QtQuick 1.1
import "../js/relay.js" as Relay
import "../js/lyricclock.js" as Clock

Item {
    id: lyrics
    property Item store
    // Somebody is showing lyrics: only then are they fetched and the clock run.
    property bool active: false

    property string trackId: store && store.track && store.track.kind === "track"
                             && !store.track.local && store.track.id ? store.track.id : ""
    // idle | loading | ready | none | instrumental | error
    property string status: "idle"
    property variant lines: []
    property bool synced: false
    property string source: ""
    property string loadedFor: ""
    // Two singers: some lines are drawn on the right (relay wordlyrics.py `sides`).
    property bool duet: false
    // Another choice of sources in Settings means other lyrics.
    property int sourcesRev: store ? store.lyricsSourcesRev : 0
    onSourcesRevChanged: retry()

    // Per-song nudge: positive shows the words later, negative earlier.
    property int offsetMs: 0
    // Where the words are, in song ms, and the line sung there (-1: none yet).
    property int positionMs: 0
    property int index: -1
    // The line the list should be moving to: the next one a moment before
    // it is sung (BitChord's scrollLead), so the list arrives as it starts.
    property int leadIndex: -1
    property string currentText: index >= 0 && index < lines.length && lines[index].x !== undefined
                                 ? lines[index].x : ""
    // 0..1 through the current instrumental break (for its dots).
    property real gapFill: 0

    property variant clock: null

    function load() {
        if (!active || trackId === "" || trackId === loadedFor)
            return;
        var id = trackId;
        loadedFor = id;
        status = "loading";
        lines = [];
        index = -1;
        leadIndex = -1;
        offsetMs = parseInt(settings.value("lyrics/offset/" + id, 0), 10) || 0;
        clock = Clock.create(0);
        Relay.get("/v1/lyrics/" + id, function (err, body) {
            if (id !== lyrics.trackId || id !== lyrics.loadedFor)
                return;   // the song changed (or the load was dropped) while we waited
            if (err && err.status === 404) {
                lyrics.status = "none";   // Spotify doesn't know the song
                return;
            }
            if (err || !body) {
                lyrics.status = "error";
                lyrics.loadedFor = "";   // try again next time
                return;
            }
            lyrics.synced = !!body.synced;
            lyrics.source = body.source || "";
            var got = body.lines || [];
            var sides = 0;
            for (var i = 0; i < got.length; ++i)
                sides |= got[i].right ? 2 : got[i].x ? 1 : 0;
            lyrics.duet = sides === 3;
            lyrics.lines = got;
            lyrics.status = body.instrumental ? "instrumental"
                          : lyrics.lines.length ? "ready" : "none";
            lyrics.tick();
        });
    }

    function retry() {
        loadedFor = "";
        load();
    }

    function setOffset(ms) {
        offsetMs = Math.max(-10000, Math.min(10000, ms));
        if (offsetMs === 0)
            settings.remove("lyrics/offset/" + trackId);
        else
            settings.setValue("lyrics/offset/" + trackId, offsetMs);
        // A deliberate change: let the words jump to it.
        if (clock)
            clock.restart();
        tick();
    }

    // One frame of the clock: read the relay's latest report and move the words.
    function tick() {
        if (!clock || !synced || status !== "ready" || !store.player)
            return;
        var p = store.player;
        // A later offset means the words are drawn as if the song were earlier.
        var pos = (p.pos_ms || 0) - offsetMs;
        // On this phone's speaker the song is heard a buffer's length late.
        if (store.phoneIsPlayer)
            pos -= store.audioLatencyMs;
        var reading = {
            positionMs: pos,
            // at_ms is the relay's clock; ours is clockOffset ahead of it.
            sampledAtMs: p.at_ms ? p.at_ms + store.clockOffset : NaN,
            // Only a skip or seek (a new epoch, a seek sent from here, or a
            // new song) may move the words backwards.
            discontinuity: store.epoch + ":" + store.seekCount + ":" + store.trackUri + ":" + offsetMs,
            isPlaying: store.serverPlaying
        };
        positionMs = clock.frame(new Date().getTime(), reading);
        var i = Clock.currentIndex(lines, positionMs);
        if (i !== index)
            index = i;
        var lead = Clock.currentIndex(lines, positionMs + Clock.scrollLead(lines, i));
        if (lead !== leadIndex)
            leadIndex = lead;
        if (i >= 0 && lines[i].gap) {
            var end = i + 1 < lines.length ? lines[i + 1].t : store.durationMs;
            gapFill = end > lines[i].t ? Math.max(0, Math.min(1, (positionMs - lines[i].t) / (end - lines[i].t))) : 0;
        } else if (gapFill !== 0) {
            gapFill = 0;
        }
    }

    // The line `i`'s stamp, as a position to seek the song to.
    function seekTarget(i) {
        if (i < 0 || i >= lines.length || lines[i].t === undefined)
            return -1;
        return Math.max(0, lines[i].t + offsetMs);
    }

    onActiveChanged: {
        if (active)
            load();
        else if (clock)
            clock.restart();
    }
    onTrackIdChanged: {
        // A new song: whatever was loaded or still loading is for another
        // one, active or not. (The same song again keeps what it has.)
        if (trackId !== loadedFor) {
            status = "idle";
            lines = [];
            index = -1;
            leadIndex = -1;
            loadedFor = "";
        }
        load();
    }

    // Frames while the words are moving; reports when anything else changes.
    Timer {
        interval: 100
        repeat: true
        running: lyrics.active && lyrics.synced && lyrics.status === "ready" && lyrics.store.serverPlaying
        onTriggered: lyrics.tick()
    }

    Connections {
        target: lyrics.store
        onRevChanged: if (lyrics.active) lyrics.tick()
    }
}
