const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { test } = require("node:test");
const vm = require("node:vm");

function qmlSource(relativePath) {
    return fs.readFileSync(path.join(__dirname, "../qml", relativePath), "utf8");
}

const queueSource = qmlSource("js/localqueue.js").replace(/^\.pragma library\r?\n/, "");
const storeSource = qmlSource("components/Store.qml");
const localSource = qmlSource("components/LocalMode.qml");
const song = (name, file = name) => ({ name, uri: "file:///" + file + ".mp3", ms: 42000 });

function newQueue() {
    const queue = vm.createContext({ Math: Object.create(Math) });
    queue.Math.random = () => 0;
    vm.runInContext(queueSource, queue, { filename: "localqueue.js" });
    return queue;
}

function order(queue) {
    return Array.from({ length: queue.count() }, (_, i) => queue.at(i).name);
}

// Only functions declared directly in the root Item use this indentation.
// Keep the selected function bodies intact and evaluate them in a fresh scope.
function loadRootFunctions(source, filename, scope, names) {
    for (const name of names) {
        const match = source.match(new RegExp(
            "^    function " + name + "\\([^\\n]*\\) \\{\\r?\\n[\\s\\S]*?^    \\}\\r?$", "m"
        ));
        assert.ok(match, filename + " root function missing: " + name);
        vm.runInContext(match[0], scope, { filename });
    }
}

// Run only Store's plain JavaScript functions. QML bindings, signals and
// timers are outside this harness; the player and relay boundaries are spies.
function newStore(queue, overrides = {}) {
    const calls = [];
    const spy = (name) => (...args) => { calls.push([name, ...args]); };
    const player = {
        position: 0, duration: 0, status: "playing",
        load: spy("load"), stop: spy("stop local audio"), seek: spy("seek"),
        poll: spy("poll"), pause: spy("pause"), play: spy("play"),
    };
    const store = vm.createContext({
        LocalQueue: queue,
        localLoader: { item: player, status: 1 },
        Loader: { Ready: 1 },
        Relay: { command: spy("relay") },
        settings: { setValue: spy("setting") },
        localMode: false, localTrack: null, localPlaying: false, localShuffle: false,
        localRepeat: "off", localErrors: 0, phoneIsPlayer: false, serverPlaying: false,
        positionMs: 0, volume: 80, hasNowPlaying: false,
        localFailSkip: { stop: spy("cancel retry"), restart: spy("retry") },
        nowPlaying: { setPlayback: spy("state"), setTrack: spy("track"), clear: spy("clear") },
        stopAudio: spy("stop relay audio"), flushVolume: spy("flush volume"),
        refreshUpNext: spy("refresh queue"), toast: spy("toast"),
        updatePosition: spy("relay position"), syncAudio: spy("sync relay audio"),
        ...overrides,
    });
    // Store and its LocalMode part share one flat scope here: `host` (the
    // part's way back to Store) and `localPart` (Store's way in) are it.
    store.host = store;
    store.localPart = store;
    loadRootFunctions(storeSource, "Store.qml", store, ["command", "cover", "publishNowPlaying"]);
    loadRootFunctions(localSource, "LocalMode.qml", store, [
        "localPlayer", "playLocal", "localLoad", "localGo", "localNextIndex", "localSkip",
        "localEnded", "localFailed", "localSeek", "updateLocalPosition", "localCommand",
        "localSong", "localEnqueue", "localUpcoming", "localJump", "leaveLocal",
    ]);
    return { store, player, calls };
}

test("empty and cleared queues have no current song or stale lookup", () => {
    const queue = newQueue();
    const a = song("A");
    queue.shuffle();
    queue.shuffleFromStart();
    assert.equal(queue.current(), null);
    queue.set([a], 0);
    queue.enqueue(song("Queued"));
    queue.clear();
    queue.unshuffle();

    assert.equal(queue.count(), 0);
    assert.equal(queue.current(), null);
    assert.equal(queue.at(-1), null);
    assert.equal(queue.at(0), null);
    assert.equal(queue.find(a.uri, 0), -1);
});

test("starting shuffled uses the chosen occurrence, even with duplicate files", () => {
    const queue = newQueue();
    const first = song("first", "same");
    const second = song("second", "same");
    const input = [first, song("middle"), second, song("last")];
    queue.set(input, 2);
    queue.shuffleFromStart();

    assert.strictEqual(queue.current(), second);
    assert.deepEqual(order(queue).sort(), ["first", "last", "middle", "second"]);
    queue.unshuffle();
    assert.strictEqual(queue.current(), second);
    assert.deepEqual(order(queue), ["first", "middle", "second", "last"]);
    assert.deepEqual(input.map((item) => item.name), order(queue));
});

test("shuffle and restore retain history and the FIFO Add to queue block", () => {
    const queue = newQueue();
    queue.set(["A", "B", "C", "D", "E"].map((name) => song(name)), 1);
    queue.enqueue(song("X"));
    queue.enqueue(song("Y"));
    queue.shuffle();

    const shuffled = order(queue);
    assert.deepEqual(shuffled.slice(0, 4), ["A", "B", "X", "Y"]);
    assert.deepEqual(shuffled.slice(4).sort(), ["C", "D", "E"]);
    assert.notDeepEqual(shuffled.slice(4), ["C", "D", "E"]);

    queue.go(2);
    queue.enqueue(song("Z"));
    queue.unshuffle();
    assert.equal(queue.current().name, "X");
    assert.deepEqual(order(queue), ["A", "B", "X", "Y", "Z", "C", "D", "E"]);

    queue.go(6);
    queue.enqueue(song("New"));
    assert.deepEqual(order(queue).slice(5), ["C", "D", "New", "E"]);
});

test("a valid hint can select a duplicate; a stale hint searches only ahead", () => {
    const queue = newQueue();
    const a = song("A");
    queue.set([a, song("B"), song("duplicate A", "A"), song("C")], 1);
    assert.equal(queue.find(a.uri, 0), 0);
    assert.equal(queue.find(a.uri, 1), 2);
    assert.equal(queue.find(a.uri, 99), 2);
    queue.go(3);
    assert.equal(queue.find(a.uri, -1), -1);
});

test("local playback pauses Spotify only if already playing on this phone", () => {
    for (const phoneIsPlayer of [false, true]) {
        const { store, calls } = newStore(newQueue(), { phoneIsPlayer, serverPlaying: true });
        const tracks = [song("A"), song("B")];
        store.playLocal(tracks, 99);

        const relayCalls = calls.filter(([name]) => name === "relay");
        assert.deepEqual(relayCalls.map((call) => call.slice(0, 2)), phoneIsPlayer ? [["relay", "pause"]] : []);
        if (phoneIsPlayer) assert.deepEqual({ ...relayCalls[0][2] }, {});
        assert.equal(store.localMode, true);
        assert.strictEqual(store.localTrack, tracks[1]);
        assert.equal(store.localDurationMs, 42000);
        assert.deepEqual(calls.find(([name]) => name === "load"), ["load", tracks[1].uri, true]);
    }
});

test("empty lists and missing Qt Mobility do not interrupt relay playback", () => {
    const { store, calls } = newStore(newQueue(), {
        localLoader: { item: null, status: 0 }, phoneIsPlayer: true, serverPlaying: true,
    });
    store.playLocal([], 0);
    assert.deepEqual(calls, []);
    store.playLocal([song("A")], 0);
    assert.deepEqual(calls.map(([name]) => name), ["toast"]);
    assert.equal(store.localMode, false);
});

test("repeat one reloads on natural end but manual next still advances", () => {
    const { store } = newStore(newQueue());
    const tracks = [song("A"), song("B")];
    store.playLocal(tracks, 0);
    store.localCommand("repeat", { mode: "track" });
    store.localEnded();
    assert.strictEqual(store.localTrack, tracks[0]);
    assert.equal(store.localPlaying, true);
    store.localSkip(1);
    assert.strictEqual(store.localTrack, tracks[1]);

    store.localCommand("repeat", { mode: "context" });
    store.localEnded();
    assert.strictEqual(store.localTrack, tracks[0]);
    assert.equal(store.localPlaying, true);

    store.localCommand("repeat", { mode: "off" });
    store.localGo(1, true);
    store.localEnded();
    assert.strictEqual(store.localTrack, tracks[0]);
    assert.equal(store.localPlaying, false);
});

test("previous restarts past three seconds and wraps only with repeat context", () => {
    const { store, player, calls } = newStore(newQueue());
    const tracks = [song("A"), song("B")];
    store.playLocal(tracks, 1);
    player.position = 3001;
    store.localSkip(-1);
    assert.strictEqual(store.localTrack, tracks[1]);
    assert.deepEqual(calls.find(([name]) => name === "seek"), ["seek", 0]);

    player.position = 3000;
    store.localSkip(-1);
    assert.strictEqual(store.localTrack, tracks[0]);
    store.localSkip(-1);
    assert.strictEqual(store.localTrack, tracks[0]);
    store.localCommand("repeat", { mode: "context" });
    store.localSkip(-1);
    assert.strictEqual(store.localTrack, tracks[1]);
});

test("jump resolves a stale row after an insertion and ignores missing songs", () => {
    const { store } = newStore(newQueue());
    const tracks = [song("A"), song("B"), song("C")];
    store.playLocal(tracks, 0);
    assert.deepEqual(Array.from(store.localUpcoming(1), ({ song, position }) => [song.name, position]),
        [["A", -1], ["B", 1]]);
    assert.equal(store.localEnqueue(song("Queued")), true);
    assert.equal(store.localJump(1, tracks[1].uri), true);
    assert.strictEqual(store.localTrack, tracks[1]);
    assert.equal(store.localJump(2, "file:///missing.mp3"), false);
    assert.strictEqual(store.localTrack, tracks[1]);
});

test("third consecutive error stops auto skip and resume reloads a failed track", () => {
    const { store, player, calls } = newStore(newQueue());
    store.playLocal([song("A"), song("B"), song("C")], 0);
    for (let i = 0; i < 3; i++) {
        if (i) store.localGo(i, true);
        store.localFailed("invalid media");
    }
    assert.equal(calls.filter(([name]) => name === "retry").length, 2);
    assert.equal(store.localPlaying, false);

    player.status = "error";
    store.positionMs = 1200;
    store.localCommand("resume", {});
    assert.equal(store.localPlaying, true);
    assert.equal(store.localErrors, 0);
    assert.deepEqual(calls.filter(([name]) => name === "load").at(-1),
        ["load", store.localTrack.uri, true]);
    assert.deepEqual(calls.find(([name]) => name === "seek"), ["seek", 1200]);
});

test("a Spotify transfer leaves local mode after flushing pending local volume", () => {
    const queue = newQueue();
    const { store, calls } = newStore(queue);
    store.playLocal([song("A")], 0);
    calls.length = 0;
    store.command("volume", { pct: 150 });
    assert.equal(store.localVolume, 1);
    assert.deepEqual(calls, [["setting", "local/volume", 100]]);

    const target = { device_id: "other" };
    store.command("transfer", target);
    assert.equal(queue.count(), 0);
    assert.equal(store.localMode, false);
    assert.equal(store.localTrack, null);
    assert.deepEqual(calls.slice(1).map(([name]) => name),
        ["cancel retry", "stop local audio", "flush volume", "relay position", "sync relay audio", "relay"]);
    assert.deepEqual(calls.at(-1), ["relay", "transfer", target]);
});

test("now playing publishes local playback and raw file art, and clears with no track", () => {
    const { store, calls } = newStore(newQueue(), { hasNowPlaying: true, track: null });
    store.publishNowPlaying();
    assert.deepEqual(calls.at(-1), ["clear"]);

    const local = { ...song("A"), artists: "Artist", album: "Album", img: "file:///cover.jpg" };
    store.track = local; // Stands in for the QML track binding.
    store.playLocal([local], 0);
    store.localSeek(1800);
    assert.deepEqual(calls.slice(-2), [
        ["state", true, 1800],
        ["track", local.uri, "A", "Artist", "Album", 42000, local.img],
    ]);

    store.localCommand("pause", {});
    store.publishNowPlaying();
    assert.deepEqual(calls.at(-2), ["state", false, 0]);
});

test("older shells can omit the now playing object", () => {
    const { store, calls } = newStore(newQueue(), { hasNowPlaying: false, nowPlaying: undefined });
    store.publishNowPlaying();
    assert.deepEqual(calls, []);
});

function newLocalPlayer() {
    const calls = [];
    const Audio = { Loading: 1, Buffering: 2, Stalled: 3, Buffered: 4, Loaded: 5 };
    const audio = {
        position: 0, source: "", seekable: true, playing: false, paused: false, status: 5, duration: 0,
        stop() { calls.push("stop"); this.playing = false; },
        play() { calls.push("play"); this.playing = true; this.paused = false; },
        pause() { calls.push("pause"); this.paused = true; },
    };
    const player = vm.createContext({
        Audio, audio, switching: false, wanted: false, errorString: "", position: 0, pendingSeek: -1,
    });
    loadRootFunctions(qmlSource("components/LocalPlayer.qml"), "LocalPlayer.qml", player,
        ["load", "play", "pause", "stop", "seek", "canSeekNow", "applySeek", "poll", "update"]);
    return { player, audio, Audio, calls };
}

test("loading a new file clears the previous error and does not autoplay a paused queue", () => {
    const { player, audio, calls } = newLocalPlayer();
    player.errorString = "bad file";
    player.position = 4000;
    player.load(song("Next").uri, false);
    assert.deepEqual(calls, ["stop"]);
    assert.equal(player.errorString, "");
    assert.equal(player.position, 0);
    assert.equal(player.wanted, false);
    assert.equal(player.switching, false);
    assert.equal(player.status, "paused");
    assert.equal(audio.source, song("Next").uri);

    player.play();
    assert.equal(player.wanted, true);
    assert.equal(player.status, "playing");
    player.pause();
    assert.equal(player.wanted, false);
    assert.equal(player.status, "paused");
    player.stop();
    assert.equal(audio.source, "");
    assert.equal(player.status, "stopped");
});

test("buffering states and errors override normal local playback display", () => {
    const { player, audio, Audio } = newLocalPlayer();
    player.load(song("A").uri, true);
    for (const status of [Audio.Loading, Audio.Buffering, Audio.Stalled]) {
        audio.status = status;
        player.update();
        assert.equal(player.status, "buffering");
    }
    audio.status = Audio.Buffered;
    player.update();
    assert.equal(player.status, "playing");
    player.errorString = "decode failed";
    player.update();
    assert.equal(player.status, "error");
});

test("seek clamps negative positions and leaves nonseekable audio untouched", () => {
    const { player, audio } = newLocalPlayer();
    audio.playing = true;
    audio.position = 600;
    audio.seekable = false;
    player.seek(1500);
    assert.equal(audio.position, 600);
    player.poll();
    assert.equal(player.position, 600);

    audio.seekable = true;
    player.seek(-20);
    assert.equal(audio.position, 0);
    assert.equal(player.position, 0);
});

// Belle: writing Audio.position while loading, stopped or paused can raise -12014 and kill all sound.
test("seek waits until the file is loaded and playing", () => {
    const { player, audio, Audio } = newLocalPlayer();
    audio.position = 0;
    audio.status = Audio.Loading;
    player.seek(30000);
    assert.equal(audio.position, 0, "not written while stopped and loading");
    assert.equal(player.position, 30000, "the bar shows where it will go");
    player.poll();
    assert.equal(player.position, 30000, "polling keeps the waiting position");

    audio.playing = true;
    player.applySeek();
    assert.equal(audio.position, 0, "still loading");

    audio.status = Audio.Buffered;
    audio.paused = true;
    player.applySeek();
    assert.equal(audio.position, 0, "paused");

    audio.paused = false;
    player.applySeek();
    assert.equal(audio.position, 30000);
    assert.equal(player.pendingSeek, -1);
});

test("a new file drops a waiting seek", () => {
    const { player, audio, Audio } = newLocalPlayer();
    audio.status = Audio.Loading;
    player.seek(5000);
    player.load(song("Next").uri, true);
    assert.equal(player.pendingSeek, -1);
    audio.status = Audio.Loaded;
    player.applySeek();
    assert.equal(audio.position, 0);
});

test("seek past the end stays inside the file", () => {
    const { player, audio } = newLocalPlayer();
    audio.playing = true;
    audio.duration = 10000;
    player.seek(99999);
    assert.equal(audio.position, 9999);
});
