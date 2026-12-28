// Run the JavaScript in QML methods with small stand-ins for Qt models and services.
// This exercises behavior on the host; it does not load the QML components.
"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const read = (file) => fs.readFileSync(path.join(__dirname, "../qml", file), "utf8");
const lib = (file) => {
    const ctx = vm.createContext({});
    vm.runInContext(read("js/" + file).replace(/^\.pragma library/m, ""), ctx, { filename: file });
    return ctx;
};
const plain = (value) => JSON.parse(JSON.stringify(value));

function methods(file, names, globals) {
    const source = read(file);
    const ctx = vm.createContext(globals);
    // Top-level methods follow the four-space QML indentation, including their closing brace.
    for (const name of names.split(" ")) {
        const method = source.match(new RegExp("^    function " + name + "\\([^\\n]*?\\)(?: \\{[^\\n]*?\\}$| \\{[\\s\\S]*?^    \\})", "m"));
        assert.ok(method, file + ": missing method " + name);
        vm.runInContext(method[0], ctx, { filename: file });
    }
    return ctx;
}

function listModel() {
    const rows = [];
    return {
        rows,
        get count() { return rows.length; },
        get: (i) => rows[i],
        append: (row) => rows.push(row),
        insert: (i, row) => rows.splice(i, 0, row),
        move: (from, to, count) => rows.splice(to, 0, ...rows.splice(from, count)),
        setProperty: (i, key, value) => { rows[i][key] = value; },
        remove: (i) => rows.splice(i, 1),
        clear: () => { rows.length = 0; },
    };
}

const DAY = 86400000;
const NOW = Date.UTC(2026, 0, 20);
const ACCOUNT = "1100000000000000001";
const OTHER = "1100000000000000002";

function clientFixture(initialSettings = {}) {
    const settings = new Map(Object.entries(initialSettings));
    const pings = [];
    const requests = [];
    const S = lib("state.js");
    const chatModel = listModel();
    const ctx = methods("Client.qml",
        "chatOpens noteChatOpen rankChats guildOf chatRow syncChats prefixFor " +
        "handleEvents applyUnread dmTotals updateDmRow moveDmToTop guildTotals " +
        "loadSettings isMuted channelMuted setMuted clearMutes pingAllowedIn react emojiUses noteEmoji syncMutes", {
            S, chatModel, dmModel: listModel(), guildModel: listModel(), channelModel: listModel(),
            Mute: lib("mute.js"), EB: lib("emojibar.js"),
            dmGuild: "0", meId: ACCOUNT, muteRev: 0, chatsDirty: false,
            chatOpenDays: 7, chatOpensMax: 6,
            Date: class extends Date { constructor() { super(NOW); } },
            setting: (key, fallback) => settings.get(key) ?? fallback,
            setSetting: (key, value) => settings.set(key, value),
            ping: (...args) => pings.push(args),
            // D7: setMuted/syncMutes now talk to the relay; the fixture just records it
            request: (method, path, body, cb) => { requests.push([method, path, body]); if (cb) cb(200, method === "GET" ? { guilds: {}, channels: {} } : {}); },
            note: () => {},
        });
    return { ctx, S, settings, chatModel, pings, requests };
}

const unread = (channel, count, mentions, extra = {}) => ({
    type: "unread", channel, unread: count, mentions, has_unread: count > 0, ...extra,
});

test("Chats includes all DMs, recent server opens and mentions, in priority order", () => {
    const { ctx, S, chatModel } = clientFixture({
        ["chatOpens." + ACCOUNT]: JSON.stringify({ edge: NOW - 7 * DAY, expired: NOW - 7 * DAY - 1, recent: NOW - DAY }),
    });
    S.guilds = [{ id: "server", name: "Workshop", icon: "server-icon" }];
    S.order = { 0: ["dm-second", "dm-first", "missing"] };
    S.channels = {
        "dm-first": { guild: "0", name: "Kai", kind: "dm", icon: "dm-icon" },
        "dm-second": { guild: "0", name: "Group", kind: "group" },
        edge: { guild: "server", name: "edge", kind: "text" },
        expired: { guild: "server", name: "expired", kind: "text" },
        recent: { guild: "server", name: "recent", kind: "text" },
        idle: { guild: "server", name: "idle", kind: "text" },
        mentioned: { guild: "server", name: "help", kind: "text" },
    };
    S.unread = { mentioned: unread("mentioned", 1, 1), edge: unread("edge", 2, 0), idle: unread("idle", 4, 0) };

    ctx.syncChats();

    assert.deepEqual(chatModel.rows.map((row) => row.cid), ["mentioned", "edge", "recent", "dm-second", "dm-first"]);
    assert.deepEqual(plain(chatModel.rows[0]), {
        cid: "mentioned", name: "#help", sub: "Workshop", icon: "server-icon",
        unread: 1, mentions: 1, hasUnread: true,
    });
    assert.deepEqual(plain(chatModel.rows.at(-1)), {
        cid: "dm-first", name: "Kai", sub: "", icon: "dm-icon",
        unread: 0, mentions: 0, hasUnread: false,
    });
});

test("a DM activity event moves its row; clearing the only reason for a server row removes it", () => {
    const { ctx, S, chatModel } = clientFixture();
    S.order = { 0: ["a", "b"] };
    S.channels = {
        a: { guild: "0", name: "A", kind: "dm" },
        b: { guild: "0", name: "B", kind: "dm" },
        help: { guild: "server", name: "Help", kind: "text" },
    };
    ctx.syncChats();
    const rowB = chatModel.rows[1];
    ctx.handleEvents([unread("b", 0, 0, { activity: true }), unread("help", 1, 1)]);
    assert.deepEqual(chatModel.rows.map((row) => row.cid), ["help", "b", "a"]);
    assert.equal(chatModel.rows[1], rowB);

    ctx.handleEvents([unread("help", 0, 0), unread("a", 2, 0)]);
    assert.deepEqual(chatModel.rows.map((row) => row.cid), ["a", "b"]);
    assert.equal(chatModel.rows[0].unread, 2);
    assert.equal(chatModel.rows[0].hasUnread, true);
    assert.equal(chatModel.rows[1], rowB);
});

test("opening channels prunes old and missing entries, caps history and keeps it per account", () => {
    const existing = Object.fromEntries(Array.from({ length: 6 }, (_, i) => ["c" + i, NOW - (i + 1) * DAY]));
    const { ctx, S, settings, chatModel } = clientFixture({
        ["chatOpens." + ACCOUNT]: JSON.stringify({ ...existing, expired: NOW - 8 * DAY, missing: NOW - 1 }),
        ["chatOpens." + OTHER]: "{broken",
    });
    for (const cid of [...Object.keys(existing), "new", "expired"]) {
        S.channels[cid] = { guild: "server", name: cid, kind: "text" };
    }
    S.channels.dm = { guild: "0", name: "DM", kind: "dm" };
    S.order = { 0: ["dm"] };

    ctx.noteChatOpen("new");
    const saved = settings.get("chatOpens." + ACCOUNT);
    assert.deepEqual(JSON.parse(saved), { new: NOW, c0: existing.c0, c1: existing.c1, c2: existing.c2,
        c3: existing.c3, c4: existing.c4 });
    ctx.noteChatOpen("dm");
    assert.equal(settings.get("chatOpens." + ACCOUNT), saved);
    assert.equal(chatModel.rows[0].cid, "dm");

    ctx.meId = OTHER;
    ctx.syncChats();
    assert.deepEqual(chatModel.rows.map((row) => row.cid), ["dm"]);
    ctx.meId = ACCOUNT;
    ctx.syncChats();
    assert.equal(chatModel.count, 7);
});

test("server and channel mutes survive settings reload and silence pings without clearing mentions", () => {
    const { ctx, S, settings, chatModel, pings } = clientFixture({ muted: '{"10":1}' });
    ctx.nativeApi = { setRelayUrl() {}, setRelayUploadTarget() {} };
    S.channels = {
        "11": { guild: "10", name: "help", kind: "text" },
        "12": { guild: "0", name: "Kai", kind: "dm" },
    };
    S.order = { 0: ["12"] };
    ctx.loadSettings();
    assert.equal(ctx.channelMuted("11"), true);
    assert.equal(ctx.isMuted("11"), false);
    assert.equal(ctx.channelMuted("12"), false);

    const ping = { author: "Kai", text: "Hello", channel_name: "help" };
    ctx.handleEvents([unread("11", 1, 1, { ping }), unread("12", 1, 1, { ping: { ...ping, channel_name: "Kai" } })]);
    assert.deepEqual(pings, [["Kai", "Hello", "Kai", "12"]]);
    assert.equal(chatModel.rows.find((row) => row.cid === "11").mentions, 1);

    ctx.setMuted("10", false);
    ctx.setMuted("11", true);
    assert.deepEqual(JSON.parse(settings.get("muted")), { 11: 1 });
    ctx.handleEvents([unread("11", 2, 2, { ping })]);
    assert.equal(pings.length, 1);

    ctx.clearMutes();
    ctx.loadSettings();
    assert.equal(ctx.channelMuted("11"), false);
    ctx.handleEvents([unread("11", 3, 3, { ping })]);
    assert.deepEqual(pings.at(-1), ["Kai", "Hello", "#help", "11"]);
});

test("reaction bar ranks by frequency then recency, fills with defaults and filters foreign server emoji", () => {
    const barModel = listModel();
    const media = [];
    const client = {
        currentGuild: "10",
        emojiUses: () => ({
            "blob:11": { n: 99, t: NOW, g: "20" },
            "blob:12": { n: 8, t: NOW - DAY, g: "10" },
            "🦑": { n: 8, t: NOW },
            "❤": { n: 2, t: NOW },
        }),
        mediaUrl: (url) => { media.push(url); return "proxied:" + url; },
    };
    const chat = { client };
    const ctx = methods("MessageMenu.qml", "rankEmoji emojiSource fillReactBar", {
        EB: lib("emojibar.js"), EP: lib("emojipics.js"), chat, barModel,
        quickReactions: [["❤️"], ["👍"], ["😂"], ["😮"]],
    });
    ctx.fillReactBar(JSON.stringify([{ key: "🦑", me: true }, { key: "👍", me: false }]));

    assert.deepEqual(barModel.rows.map(({ key, picked }) => [key, picked]),
        [["🦑", true], ["blob:12", false], ["❤", false], ["👍", false], ["😂", false]]);
    assert.ok(barModel.rows[0].src.startsWith("proxied:/media?"));
    assert.equal(barModel.rows[2].src, "emoji/2764.png");
    assert.equal(media.length, 2);

    ctx.fillReactBar(null); // Menu opened for an unsent message.
    assert.equal(barModel.count, 0);
    ctx.fillReactBar("{broken");
    assert.equal(barModel.count, 5);
    assert.ok(barModel.rows.every((row) => !row.picked));
});

test("tapping a reaction adds or removes it, but a menu from another chat cannot react", () => {
    const calls = [];
    const msgMenu = { cid: "10", mid: "42", close: () => calls.push("close") };
    const chat = {
        client: { currentChannel: "10", react: (...args) => calls.push(args) },
        app: { tap: () => calls.push("tap") },
    };
    const ctx = methods("MessageMenu.qml", "reactFromBar", { chat, msgMenu });
    ctx.reactFromBar("👍", false);
    ctx.reactFromBar("👍", true);
    chat.client.currentChannel = "20";
    ctx.reactFromBar("👍", false);

    assert.deepEqual(calls, ["close", ["10", "42", "👍", true], "tap",
        "close", ["10", "42", "👍", false], "tap", "close"]);
});

test("only successful reaction additions affect favorites, and favorites follow the account", () => {
    const { ctx, S, settings } = clientFixture();
    S.channels["11"] = { guild: "10" };
    let succeed = true;
    const notices = [];
    const requests = [];
    ctx.client = { notice: (message) => notices.push(message) };
    ctx.messageAction = (route, data, done) => { requests.push([route, plain(data)]); done(succeed, "offline"); };

    ctx.react("11", "12", "blob:13", true);
    ctx.react("11", "12", "blob:13", false);
    succeed = false;
    ctx.react("11", "12", "👍", true);
    assert.deepEqual(requests[0], ["/react", { channel: "11", message: "12", emoji: "blob:13", on: true }]);
    assert.deepEqual(JSON.parse(settings.get("emojiUse." + ACCOUNT)), { "blob:13": { n: 1, t: NOW, g: "10" } });
    assert.equal(notices.length, 1);

    ctx.meId = OTHER;
    assert.deepEqual(plain(ctx.emojiUses()), {});
    ctx.noteEmoji("👍", "10");
    ctx.meId = "";
    ctx.noteEmoji("😂", "10");
    assert.equal(settings.has("emojiUse."), false);
    ctx.meId = ACCOUNT;
    assert.deepEqual(Object.keys(ctx.emojiUses()), ["blob:13"]);
});

test("mention alerts follow the profile and app visibility, with a fallback when profile loading fails", () => {
    const calls = [];
    const DeviceInfo = { SilentProfile: 1, VibProfile: 2 };
    const info = { currentProfile: DeviceInfo.SilentProfile };
    const profile = { status: "ready", item: methods("Profile.qml", "toneAllowed", { info, DeviceInfo }) };
    const Qt = { application: { active: true } };
    const pageStack = { currentPage: { objectName: "chat" } };
    const client = { currentChannel: "10", viewerAtBottom: false, remindMentions: false };
    // D7: pings queue up for the quick-action banner instead of a plain toast
    // main.qml binds the banner to `pingQueue.length > 0 && Qt.application.active`; the mock
    // reproduces that binding with a getter (assigning visible would break the binding in QML).
    const pingState = { pingQueue: [], pingIndex: 0, remindCount: 0 };
    pingState.pingBanner = { get visible() { return pingState.pingQueue.length > 0 && Qt.application.active; } };
    const remindTimer = { running: false, start() { this.running = true; }, stop() { this.running = false; } };
    const ctx = methods("main.qml", "mentioned", {
        profile, Qt, pageStack, client, Loader: { Ready: "ready" },
        pingQueue: pingState.pingQueue, pingIndex: 0, pingBanner: pingState.pingBanner,
        remindTimer, remindCount: 0,
        sound: { status: "ready", item: { ping: () => calls.push("sound") } },
        buzz: () => calls.push("buzz"), tap: () => calls.push("tap"),
        toast: (message) => calls.push(["banner", message]),
        nativeApi: { systemNotify: (...args) => calls.push(["system", ...args]) },
    });

    ctx.mentioned("Kai", "Hello", "#help", "10");
    assert.deepEqual(calls.splice(0), ["buzz"]);
    assert.equal(pingState.pingQueue.length, 1, "ping queued for the quick-action banner");
    assert.equal(pingState.pingQueue[0].text, "Hello");
    assert.equal(pingState.pingBanner.visible, true);

    Qt.application.active = false;
    client.viewerAtBottom = true;
    info.currentProfile = DeviceInfo.VibProfile;
    ctx.mentioned("Kai", "Hello", "Kai", "10");
    assert.deepEqual(calls.splice(0), ["buzz", ["system", "Kai", "Hello", "10"]]);
    assert.equal(remindTimer.running, false, "reminders off by default");
    client.remindMentions = true;
    ctx.mentioned("Kai", "Hello", "Kai", "11");
    assert.deepEqual(calls.splice(0), ["buzz", ["system", "Kai", "Hello", "11"]]);
    assert.equal(remindTimer.running, true, "reminders start when the setting is on");
    assert.equal(pingState.pingQueue.length, 2, "hidden pings also queue for the reminder");

    info.currentProfile = 99;
    ctx.mentioned("Kai", "Hello", "Study group", "10");
    assert.deepEqual(calls.splice(0), ["sound", "buzz", ["system", "Kai in Study group", "Hello", "10"]]);

    profile.status = "error";
    profile.item = null;
    Qt.application.active = true;
    ctx.mentioned("Kai", "Hello", "#help", "20");
    assert.deepEqual(calls.splice(0), ["sound", "buzz"]);
    assert.equal(pingState.pingQueue.length, 4);
    ctx.mentioned("Kai", "Hello", "#help", "10");
    assert.deepEqual(calls, ["tap"]);
});

test("a tapped pop-up comes forward on that chat over Home, but never over sign-in, setup or for an unknown channel", () => {
    const calls = [];
    const stack = [{ objectName: "home" }, { objectName: "channels" }, { objectName: "chat" }];
    const pageStack = {
        get currentPage() { return stack[stack.length - 1]; },
        get depth() { return stack.length; },
        pop: () => stack.pop(),
    };
    const known = new Set(["10", "20", "30"]);
    let osActive = false;   // Qt.application.active, as the OS reports it
    const client = { signedIn: true, currentChannel: "10",
                     get appActive() { return osActive; },   // binding: follows the OS flag
                     hasChannel: (cid) => known.has(cid), restartPoll: () => calls.push("poll") };
    const ctx = methods("main.qml", "openFromPopup", {
        pageStack, client, toast: (message) => calls.push(["banner", message]),
        nativeApi: { bringToForeground: () => { calls.push("front"); osActive = true; } },
        openChat: (cid) => { calls.push(["open", cid]); stack.push({ objectName: "chat" }); client.currentChannel = cid; },
    });

    ctx.openFromPopup("10");                       // already reading it: just come forward
    assert.deepEqual(calls.splice(0), ["front", "poll"]);   // D7: foregrounding resumes polling
    assert.equal(client.appActive, true);          // via the OS flag, not an assignment
    assert.equal(stack.length, 3);

    ctx.openFromPopup("20");                       // another chat: Home underneath, chat on top
    assert.deepEqual(calls.splice(0), ["front", "poll", ["open", "20"]]);
    assert.deepEqual(stack.map((p) => p.objectName), ["home", "chat"]);

    stack.push({ objectName: "pins" });            // unknown channel: pages stay as they are
    ctx.openFromPopup("99");
    assert.deepEqual(calls.splice(0), ["front", "poll", ["banner", "That conversation isn't available."]]);
    assert.deepEqual(stack.map((p) => p.objectName), ["home", "chat", "pins"]);

    stack.splice(0, stack.length, { objectName: "login" });
    ctx.openFromPopup("30");
    assert.deepEqual(calls.splice(0), ["front", "poll"]);
    stack.splice(0, stack.length, { objectName: "setup" });
    ctx.openFromPopup("30");
    assert.deepEqual(calls.splice(0), ["front", "poll"]);

    stack.splice(0, stack.length, { objectName: "home" });
    client.signedIn = false;
    ctx.openFromPopup("30");
    assert.deepEqual(calls.splice(0), ["front", "poll"]);
});

test("Back on Home hides like Messaging unless backAtHome says quit", () => {
    const calls = [];
    let osActive = true;   // Qt.application.active, as the OS reports it
    const client = { get appActive() { return osActive; } };  // binding: follows the OS flag
    const ctx = methods("main.qml", "backAtHome leaveHome", {
        Qt: { quit: () => calls.push("quit") },
        nativeApi: { sendToBackground: () => { calls.push("hide"); osActive = false; } },
        client,
    });
    ctx.leaveHome();
    assert.deepEqual(calls.splice(0), ["hide"]);
    assert.equal(client.appActive, false, "D7: hiding the app marks it inactive (background cadence)");
    ctx.backAtHome = () => "quit";
    ctx.leaveHome();
    assert.deepEqual(calls, ["quit"]);
});

test("Connect names a changed relay certificate instead of 'can't reach', and restores the saved relay", () => {
    const relays = [];
    let changed = true;
    const ctx = methods("Client.qml", "testRelay", {
        U: { trim: (s) => s.trim() },
        relayUrl: "https://saved:8443",
        nativeApi: { setRelayUrl: (u) => relays.push(u), relayCertChanged: () => changed },
        request: (method, path, body, cb) => cb(0, null),
    });
    const results = [];
    ctx.testRelay("relay.example:8443/", "key", (...args) => results.push(args));
    assert.deepEqual(relays, ["https://relay.example:8443", "https://saved:8443"]);
    assert.equal(results[0][0], false);
    assert.match(results[0][1], /certificate changed/);
    assert.equal(results[0][2], true);

    changed = false;
    ctx.testRelay("relay.example:8443", "key", (...args) => results.push(args));
    assert.match(results[1][1], /^Can't reach https:\/\/relay\.example:8443/);
    assert.equal(results[1][2], false);
});

test("Connect keeps HTTP responses distinct from certificate errors and restores the relay before notifying setup", () => {
    const saved = "https://saved.example";
    const candidate = "https://candidate.example:8443";
    let activeRelay = saved;
    let complete;
    const ctx = methods("Client.qml", "testRelay", {
        U: { trim: (s) => s.trim() },
        relayUrl: saved,
        nativeApi: {
            setRelayUrl: (url) => { activeRelay = url; },
            relayCertChanged: () => true, // A stale mismatch must not override an HTTP response.
        },
        request: (method, route, body, cb, timeout, url, key) => {
            assert.deepEqual([method, route, body, url, key], ["GET", "/health", null, candidate, "key"]);
            assert.equal(activeRelay, candidate);
            complete = cb;
        },
    });

    for (const [status, response, expectedOk, expectedMessage] of [
        [401, { app: "symrelay", authed: false }, false, /wrong relay key/i],
        [200, { app: "symrelay", authed: true, ready: true, me: { id: "1", name: "Kai" } }, true, /connected as Kai/i],
    ]) {
        const results = [];
        ctx.testRelay(candidate, "key", (...args) => {
            assert.equal(activeRelay, saved);
            results.push(args);
        });
        assert.deepEqual(results, []);
        complete(status, response);
        assert.equal(results.length, 1);
        const [[ok, message, certChanged]] = results;
        assert.equal(ok, expectedOk);
        assert.match(message, expectedMessage);
        assert.equal(certChanged, false);
    }
});

test("Reconnect distinguishes a changed certificate, an unreachable relay, and HTTP errors", () => {
    let mismatched = true;
    let retries = 0;
    const ctx = methods("Client.qml", "failConnection", {
        directBroken: false,
        everOnline: false,
        connState: "",
        connDetail: "",
        backoffStep: 0,
        Err: lib("errors.js"),          // D9: failure wording comes from the catalogue
        connLog: [],
        logConn: function () {},         // D9: ring buffer is covered by its own test
        nativeApi: { relayCertChanged: () => mismatched },
        reconnectTimer: { restart: () => { retries++; } },
    });

    ctx.failConnection(0);
    assert.equal(ctx.connState, "offline");
    assert.match(ctx.connDetail, /certificate changed.*Connection settings/i);
    assert.equal(retries, 1);

    ctx.everOnline = true;
    ctx.failConnection(503);
    assert.equal(ctx.connState, "connecting");
    assert.equal(ctx.connDetail, "Discord returned an error (503).");   // D9 catalogue wording
    assert.equal(retries, 2);

    ctx.failConnection(401);
    assert.equal(ctx.connState, "auth");
    assert.match(ctx.connDetail, /key was rejected/i);   // D9 catalogue wording
    assert.equal(retries, 2);

    mismatched = false;
    ctx.failConnection(0);
    assert.equal(ctx.connDetail, "Can't reach the relay. Check the connection or the relay address.");   // D9 catalogue
    assert.equal(retries, 3);
});

// Like methods(), extract only the JavaScript under test. Setup controls follow
// the twelve-space indentation of the form, with bindings one level deeper.
function setupControl(type, label, globals) {
    const blocks = read("SetupPage.qml").match(new RegExp(
        String.raw`^ {12}${type} \{\n[\s\S]*?^ {12}\}`, "gm")) || [];
    const block = blocks.find((source) => source.includes(label));
    assert.ok(block, "SetupPage.qml: missing control " + label);
    const ctx = vm.createContext(globals);
    function evaluate(name) {
        const match = block.match(new RegExp("^ {16}" + name + ": (.+)$", "m"));
        assert.ok(match, label + ": missing " + name);
        // Evaluates a binding copied from this repo's own QML source inside an empty vm context: test-only, no external input.
        return vm.runInContext(match[1], ctx); // NOSONAR
    }
    return { binding: evaluate, click: () => evaluate("onClicked") };
}

function setupActions(globals) {
    const actions = methods("SetupPage.qml", "testConnection forgetCheckedRelayCert", globals);
    globals.page.testConnection = actions.testConnection;
    globals.page.forgetCheckedRelayCert = actions.forgetCheckedRelayCert;
    return globals;
}

test("Setup offers to forget the pin after Connect reports a mismatch and requires a fresh Connect", () => {
    const address = "relay.example:8443";
    const forgotten = [];
    const attempts = [];
    const page = {
        busy: false, gone: false, status: 1, choice: "relay", certChangedUrl: address,
        client: { testRelay: (...args) => attempts.push(args) },
    };
    const globals = setupActions({
        page, PageStatus: { Active: 1 },
        urlField: { text: address }, keyField: { text: "key" },
        nativeApi: { forgetRelayCert: (url) => forgotten.push(url) },
    });
    const connect = setupControl("Button", '"Connect"', globals);
    const forget = setupControl("Button", '"Forget relay certificate"', globals);

    connect.click();
    assert.equal(page.busy, true);
    assert.equal(forget.binding("visible"), false);
    assert.equal(forget.binding("enabled"), false);
    const [[url, key, complete]] = attempts;
    assert.deepEqual([url, key], [address, "key"]);

    complete(false, "Certificate changed", true);
    assert.equal(page.okResult, false);
    assert.equal(forget.binding("visible"), true);
    assert.equal(forget.binding("enabled"), true);
    assert.deepEqual(forgotten, []);

    page.choice = "direct";
    assert.equal(forget.binding("visible"), false);
    page.choice = "relay";
    forget.click();
    assert.deepEqual(forgotten, [address]);
    assert.equal(forget.binding("visible"), false);
    assert.equal(page.okResult, true);
    assert.match(page.result, /tap Connect/i);
    assert.equal(attempts.length, 1);
});

test("Setup does not show Forget for a generic failure or a late reply after leaving", () => {
    let complete;
    const page = {
        busy: false, gone: false, status: 1, certChangedUrl: "",
        client: { testRelay: (url, key, cb) => { complete = cb; } },
    };
    const connect = setupControl("Button", '"Connect"', setupActions({
        page, PageStatus: { Active: 1 },
        urlField: { text: "relay.example" }, keyField: { text: "key" },
    }));

    connect.click();
    complete(false, "Can't reach the relay");
    assert.equal(page.busy, false);
    assert.equal(page.certChangedUrl, "");

    connect.click();
    page.gone = true;
    complete(false, "Certificate changed", true);
    assert.equal(page.certChangedUrl, "");
    assert.equal(page.result, "");
});

test("Setup warns about missing TLS only in direct mode", () => {
    const page = { choice: "direct" };
    let supportsTls = false;
    const warning = setupControl("Text", "Qt has no TLS support", {
        page, nativeApi: { sslSupported: () => supportsTls },
    });

    assert.equal(warning.binding("visible"), true);
    supportsTls = true;
    assert.equal(warning.binding("visible"), false);
    supportsTls = false;
    page.choice = "relay";
    assert.equal(warning.binding("visible"), false);
});

test("The startup error screen is bundled and imports only stock Qt Quick 1.0", () => {
    const manifest = read("../symbiscord.qrc");
    assert.match(manifest, /<file>\s*qml\/LoadError\.qml\s*<\/file>/);
    assert.deepEqual(read("LoadError.qml").match(/^import .+$/gm), ["import QtQuick 1.0"]);
});

test("setup can forget only the relay whose certificate failed the check", () => {
    const first = "https://first.example:8443";
    const second = "https://second.example:8443";
    const forgotten = [];
    const urlField = { text: first };
    const page = { status: 1, client: {} };
    let finish;
    page.client.testRelay = (url, key, callback) => {
        assert.equal(url, first);
        finish = callback;
    };
    const ctx = methods("SetupPage.qml", "testConnection clearCertificateResult forgetCheckedRelayCert", {
        page, urlField, keyField: { text: "key" }, PageStatus: { Active: 1 },
        nativeApi: { forgetRelayCert: (url) => forgotten.push(url) },
    });

    ctx.testConnection();
    urlField.text = second;
    ctx.clearCertificateResult();
    finish(false, "Certificate changed", true);
    ctx.forgetCheckedRelayCert();
    assert.equal(page.busy, false);
    assert.equal(page.result, "");
    assert.deepEqual(forgotten, []);

    urlField.text = first;
    ctx.testConnection();
    finish(false, "Certificate changed", true);
    assert.equal(page.result, "Certificate changed");
    urlField.text = second;
    ctx.forgetCheckedRelayCert(); // The action guards against stale state too.
    assert.deepEqual(forgotten, []);
    ctx.clearCertificateResult();
    assert.equal(page.result, "");
    urlField.text = first;
    ctx.forgetCheckedRelayCert();
    assert.deepEqual(forgotten, []);

    ctx.testConnection();
    finish(false, "Certificate changed", true);
    ctx.forgetCheckedRelayCert();
    assert.deepEqual(forgotten, [first]);
});

// ---------------------------------------------------------------- trust dialog (D2)

test("TrustDialog: opens only with a pending cert; Trust pins and closes, Cancel just closes", () => {
    const trusted = [];
    let pending = "";
    const U = lib("util.js");
    const dlg = { visible: false, infoJson: "" };
    const ctx = methods("TrustDialog.qml", "open close info fingerprint problemText accept reject", {
        U, dlg,
        nativeApi: {
            pendingCertInfo: () => pending,
            trustPendingCert: () => trusted.push(pending),
        },
        trusted: () => {},
        cancelled: () => {},
    });
    ctx.open();
    assert.equal(dlg.visible, false, "nothing pending: dialog stays closed");
    assert.equal(trusted.length, 0);

    pending = JSON.stringify({ host: "relay.example", port: 9443, cn: "relay", issuer: "Me",
                               sha256: "AB".repeat(32), problem: "new" });
    ctx.open();
    assert.equal(dlg.visible, true, "a pending certificate opens the dialog");
    assert.equal(ctx.fingerprint(), Array(16).fill("abab").join(" "));
    assert.match(ctx.problemText(), /hasn't connected/);

    pending = JSON.stringify({ host: "relay.example", port: 9443, cn: "relay", issuer: "Me",
                               sha256: "CD".repeat(32), problem: "changed" });
    ctx.open();
    assert.match(ctx.problemText(), /different from the one this phone pinned/);

    ctx.accept();
    assert.deepEqual(trusted.length, 1, "Trust pins the pending certificate");
    assert.equal(dlg.visible, false, "accept closes the dialog");

    pending = JSON.stringify({ host: "relay.example", port: 9443, sha256: "EF".repeat(32), problem: "new" });
    ctx.open();
    ctx.reject();
    assert.equal(trusted.length, 1, "Cancel never pins");
    assert.equal(dlg.visible, false);
});

test("util.groupHex groups hex in fours and strips non-hex", () => {
    const U = lib("util.js");
    assert.equal(U.groupHex("a1B2c3d4", 4), "a1b2 c3d4");
    assert.equal(U.groupHex("ab".repeat(32), 4), Array(16).fill("abab").join(" "));
    assert.equal(U.groupHex("zz", 4), "");
    assert.equal(U.groupHex("", 4), "");
});

test("D9 error catalogue: one sentence + action per failure kind, no secrets in wording", () => {
    const Err = lib("errors.js");
    const cases = [
        [401, "", "signin"], [403, "", "signin"], [0, "signed_out", "signin"],
        [0, "bad_key", "settings"], [0, "cert_changed", "trust"], [0, "no_tls", "settings"],
        [429, "rate_limited", "retry"], [500, "discord_error", "retry"], [413, "", ""],
        [0, "", "settings"], [404, "", "retry"], [418, "weird", "retry"],
    ];
    for (const [st, code, action] of cases) {
        const d = Err.describe(st, code);
        assert.ok(d.text.length > 10 && d.text.length < 120, "one short sentence: " + d.text);
        assert.equal(d.action, action, `status=${st} code=${code}`);
        assert.ok(!/token|key=|RELAY_KEY/i.test(d.text), "no secrets in wording: " + d.text);
    }
});

test("D9 theme: light palette + font scale apply to the shared pragma vars", () => {
    const T = lib("theme.js");
    assert.equal(T.bgChat, "#000000");
    T.apply(true, 1.15);
    assert.equal(T.bgChat, "#ffffff");
    assert.equal(T.link, "#0969da");
    assert.equal(T.fontNormal, 23);       // 20 * 1.15 rounded
    assert.equal(T.fontTiny, 17);         // 15 * 1.15 rounded
    T.apply(false, 0.9);
    assert.equal(T.bgChat, "#000000");
    assert.equal(T.fontNormal, 18);         // 20 * 0.9 rounded
    assert.equal(T.fontTiny, 14);         // 15 * 0.9 = 13.5 -> 14 (clamp is 13)
    T.apply(false, 7);                   // nonsense scale -> 1
    assert.equal(T.fontNormal, 20);
});

test("D9 outbox counters: waitingCount counts queued/waiting/sending, retryAll requeues failed", () => {
    const S = lib("state.js");
    S.outbox = [
        { nonce: "a", state: "queued" }, { nonce: "b", state: "waiting" },
        { nonce: "c", state: "sending" }, { nonce: "d", state: "failed" },
    ];
    const delivered = [];
    const ctx = methods("Client.qml", "waitingCount retryAll logConn", {
        S,
        deliver: (e) => delivered.push(e.nonce),
        flushOutbox: () => delivered.push("flush"),
        connLog: [],
        Date,
    });
    assert.equal(ctx.waitingCount(), 3);
    ctx.retryAll();
    assert.deepEqual(delivered, ["d", "flush"], "failed entries requeued, then flush");
    assert.equal(S.outbox[3].state, "queued");
    ctx.logConn(429, "rate_limited");
    ctx.logConn(0, "");
    assert.equal(ctx.connLog.length, 2);
    assert.deepEqual(Object.keys(ctx.connLog[0]).sort(), ["code", "status", "t"]);
    assert.ok(!/token/i.test(JSON.stringify(ctx.connLog)), "log holds no tokens");
    for (let i = 0; i < 60; i++) ctx.logConn(0, "x");
    assert.equal(ctx.connLog.length, 50, "ring capped at 50");
});

test("autocomplete ranking: prefix first, then contains (2+ chars), order kept, capped", () => {
    const ctx = methods("ChatPage.qml", "rankPeople rankChannels", {});
    const people = [
        { id: "1", name: "nokia" }, { id: "2", name: "Nokia N8" }, { id: "3", name: "anna" },
        { id: "4", name: "banana" }, { id: "5", name: "Nokia Belle" },
    ];
    // one letter: only prefix matches; "n" is in banana/anna too but contains needs 2+
    const ids = (rows) => plain(rows).map((p) => p.id);  // plain(): vm realm arrays
    assert.deepEqual(ids(ctx.rankPeople(people, "n", 10)), ["1", "2", "5"]);
    // "no" prefixes nokia/Nokia N8/Nokia Belle; nothing contains it from two letters on
    assert.deepEqual(ids(ctx.rankPeople(people, "no", 10)), ["1", "2", "5"]);
    // "na" prefixes nothing; banana and anna contain it, in input order
    assert.deepEqual(ids(ctx.rankPeople(people, "na", 10)), ["3", "4"]);
    // the caller lowercases the query (ChatPage updateSuggestions); max caps the result
    assert.deepEqual(ids(ctx.rankPeople(people, "nok", 2)), ["1", "2"]);
    // channels: same rules, sidebar order preserved inside each group
    const channels = [{ id: "c1", name: "general" }, { id: "c2", name: "off-topic" },
                      { id: "c3", name: "general-chat" }, { id: "c4", name: "memes" }];
    assert.deepEqual(ids(ctx.rankChannels(channels, "ge", 10)), ["c1", "c3"]);
    assert.deepEqual(ids(ctx.rankChannels(channels, "to", 10)), ["c2"]);
    assert.deepEqual(ids(ctx.rankChannels(channels, "", 3)), ["c1", "c2", "c3"]);
    assert.deepEqual(plain(ctx.rankChannels(channels, "zzz", 10)), []);
});

test("trimModel hard-caps the chat at 400 while scrolled up, soft-trims to 100 at the bottom", () => {
    const messageModel = listModel();
    for (let i = 0; i < 450; i++)
        messageModel.append({ ts: String(1700000000 + i), grouped: true, day: "" });
    const ctx = methods("Client.qml", "trimModel", {
        messageModel,
        viewerAtBottom: false,   // scrolled up: the soft trim is paused, the hard cap still applies
        moreBefore: false,
        U: { dayLabel: (ts) => "day-" + ts },
    });
    ctx.trimModel();
    assert.equal(messageModel.count, 400, "hard cap at 400 even when not at the bottom");
    assert.equal(ctx.moreBefore, true);
    assert.equal(messageModel.get(0).ts, "1700000050", "oldest 50 dropped");
    assert.equal(messageModel.get(0).day, "day-1700000050", "first row's day heading fixed up");
    assert.equal(messageModel.get(0).grouped, false);

    messageModel.clear();
    for (let i = 0; i < 160; i++)
        messageModel.append({ ts: String(1700000000 + i), grouped: true, day: "" });
    ctx.viewerAtBottom = true;
    ctx.trimModel();
    assert.equal(messageModel.count, 100, "soft trim to 100 at the bottom");
    assert.equal(messageModel.get(0).ts, "1700000060");
});

test("D9 density and clock: compact flag, 12-hour times", () => {
    const T = lib("theme.js");
    T.apply(false, 1, true);
    assert.equal(T.compact, true);
    T.apply(false, 1);
    assert.equal(T.compact, false);
    const U = lib("util.js");
    const at = (h, m) => new Date(2026, 11, 3, h, m).getTime() / 1000;
    assert.equal(U.clock(at(0, 5)), "00:05");
    U.setClock12(true);
    assert.deepEqual([U.clock(at(0, 5)), U.clock(at(9, 30)), U.clock(at(12, 0)), U.clock(at(23, 59))],
        ["12:05 am", "9:30 am", "12:00 pm", "11:59 pm"]);
});

test("Mark as unread asks the relay, which picks the newest message", () => {
    const calls = [], done = [];
    const ctx = methods("Client.qml", "markUnread", {
        request: (method, path, body, cb) => { calls.push([method, path, body]); cb(200, { unread: 1 }); },
        applyUnread: (d) => calls.push(d.unread),
    });
    ctx.markUnread("10", (ok) => done.push(ok));
    assert.equal(JSON.stringify(calls), '[["POST","/unread-from",{"channel":"10"}],1]');
    assert.deepEqual(done, [true]);
});

test("a message row asks for the file it shows, not the photo before it", () => {
    const U = lib("util.js");
    const row = U.toItem({ id: "1", author: { id: "2", name: "A" }, attachments: [
        { name: "photo.jpg", thumb: "/t", size: 1 }, { name: "notes.pdf", size: 1 }] });
    assert.deepEqual([row.attachName, row.attachIdx], ["notes.pdf", 1]);
});

test("an edit that drops an attachment moves the file's index with it", () => {
    const U = lib("util.js");
    const photo = { name: "photo.jpg", thumb: "/t", size: 1 }, notes = { name: "notes.pdf", size: 1 };
    const model = listModel();
    model.append(U.toItem({ id: "1", author: { id: "2", name: "A" }, attachments: [photo, notes] }));
    const client = methods("Client.qml", "applyEdit", { U, messageModel: model, indexOfMid: () => 0 });
    client.applyEdit({ id: "1", author: { id: "2", name: "A" }, attachments: [notes] });
    assert.deepEqual([model.get(0).attachName, model.get(0).attachIdx], ["notes.pdf", 0]);
});

// ---- a relay several people share: invite codes and sessions -----------------------------------
function connectFixture(answers) {
    const sent = [], relays = [];
    const ctx = methods("Client.qml", "testRelay", {
        U: lib("util.js"), relayUrl: "",
        nativeApi: { setRelayUrl: (u) => relays.push(u), relayCertChanged: () => false },
        request: (method, route, body, cb, timeout, url, key) => {
            sent.push([method, route, body && { ...body }, key]);
            const [status, data] = answers.shift();
            cb(status, data);
        },
    });
    return { ctx, sent, relays };
}

test("Connect trades an invite code for this phone's own session", () => {
    const { ctx, sent, relays } = connectFixture([
        [200, { app: "symrelay", multi: true, authed: false }],
        [200, { session: "s".repeat(43), media_key: "m" }],
    ]);
    const results = [];
    ctx.testRelay("relay.example", " k7qm 2xpd ", (...args) => results.push(args));
    assert.deepEqual(sent[1], ["POST", "/login/session", { invite: "K7QM2XPD" }, ""], "no key header with the code");
    assert.deepEqual([results[0][0], results[0][3]], [true, "s".repeat(43)]);
    assert.equal(relays.at(-1), "", "the saved host is restored only after both requests");
});

test("Connect says what a shared relay needs, and why a code was refused", () => {
    const health = [200, { app: "symrelay", multi: true, authed: false }];
    let { ctx, sent } = connectFixture([health]);
    const results = [];
    ctx.testRelay("relay.example", "", (...args) => results.push(args));
    assert.match(results[0][1], /invite code/);
    assert.equal(sent.length, 1);
    ({ ctx } = connectFixture([health, [400, { error: "bad_invite", detail: "That invite code isn't valid any more." }]]));
    ctx.testRelay("relay.example", "K7QM-2XPD", (...args) => results.push(args));
    assert.deepEqual([results[1][0], results[1][1]], [false, "That invite code isn't valid any more."]);
});

test("pictures use the media key when the relay gives one, never the session", () => {
    const ctx = methods("Client.qml", "mediaUrl pictureKey qrUrl", {
        U: lib("util.js"), relayUrl: "https://r", relayKey: "secret session", mediaKey: "", shared: false, direct: false, gifQuality: 0,
    });
    assert.equal(ctx.mediaUrl("/media?u=x"), "https://r/media?u=x&key=secret%20session");
    ctx.mediaKey = "abc";
    assert.equal(ctx.mediaUrl("/media?u=x"), "https://r/media?u=x&m=abc");
    assert.equal(ctx.qrUrl(2), "https://r/login/qr.png?n=2&m=abc");
    ctx.shared = true;
    ctx.mediaKey = "";
    assert.equal(ctx.mediaUrl("/media?u=x"), "", "no address at all rather than one with the session in it");
    assert.equal(ctx.qrUrl(2), "");
});

for (const [name, status, answer] of [
    ["signing out of a shared relay forgets the session and goes back to setup", 200,
     { signed_in: false, session_ended: true, revoked: false }],
    ["a second try after a lost answer still ends on setup", 401, { error: "unknown_session" }],
]) {
    test(name, () => {
        const seen = [], notes = [], settings = new Map([["lastChannel", "1"]]);
        const ctx = methods("Client.qml", "signOut finishSignOut dropAccount forgetSession", {
            S: lib("state.js"), mode: "relay", connectionId: 1, connGen: 0, pollGen: 0, outboxGen: 0, relayUrl: "https://r",
            shared: true, needsInvite: false,
            reconnectTimer: { stop() {} }, nativeApi: { clearVoiceCache() {} },
            setSetting: (k, v) => settings.set(k, v), clearMutes() {}, stopVoice() {}, meAvatar: "/a",
            guildModel: listModel(), channelModel: listModel(), messageModel: listModel(), dmModel: listModel(),
            chatModel: listModel(),
            saveRelay: (url, key) => seen.push(["saveRelay", url, key]),
            sessionEnded: () => seen.push("setup"), signInNeeded: () => seen.push("login"),
            bootstrap: () => seen.push("bootstrap"), notice: (text) => notes.push(text),
            request: (method, route, body, cb) => cb(status, answer),
        });
        const done = [];
        ctx.signOut((ok) => done.push(ok));
        assert.deepEqual([seen, done], [[["saveRelay", "https://r", ""], "setup"], [true]]);
        assert.deepEqual([ctx.needsInvite, settings.get("needsInvite"), settings.get("lastChannel")], [true, "1", ""]);
        assert.match(notes[0], /password/);
    });
}

test("a sign-out on another phone sends this one to setup, a wrong key does not", () => {
    const seen = [];
    const ctx = methods("Client.qml", "failConnection finishSignOut", {
        S: lib("state.js"), directBroken: false, Err: lib("errors.js"), logConn() {}, connState: "online", connDetail: "",
        dropAccount: () => seen.push("drop"), forgetSession: () => seen.push("setup"), notice() {},
    });
    ctx.failConnection(401, { error: "bad_key" });
    assert.deepEqual([seen, ctx.connState], [[], "auth"]);
    ctx.failConnection(401, { error: "unknown_session" });
    assert.deepEqual(seen, ["drop", "setup"]);
});

test("a shared relay's new address keeps the session out of picture addresses", () => {
    const ctx = methods("Client.qml", "saveRelay", {
        U: lib("util.js"), S: lib("state.js"), relayUrl: "https://old", relayKey: "session", mediaKey: "m",
        shared: true, needsInvite: false, connectionId: 0, outboxGen: 0, loadingMessages: false, loadingOlder: false,
        setSetting() {}, setSendState() {}, nativeApi: { setRelayUrl() {}, setRelayUploadTarget() {} },
    });
    ctx.saveRelay("https://new", "session");
    assert.deepEqual([ctx.shared, ctx.mediaKey], [true, ""]);
    ctx.saveRelay("https://new", "a-single-users-key");
    assert.equal(ctx.shared, false);
});

function leavingFixture(answers) {
    const sent = [], done = [], sql = [];
    const ctx = methods("Client.qml", "wipeAll signOut finishSignOut dropAccount forgetSession failConnection", {
        db: () => ({ transaction: (run) => run({ executeSql: (statement) => sql.push(statement) }) }),
        S: lib("state.js"), mode: "relay", connectionId: 1, connGen: 0, pollGen: 0, outboxGen: 0, relayUrl: "https://r",
        shared: true, needsInvite: false, directBroken: false, meAvatar: "",
        reconnectTimer: { stop() {} }, nativeApi: { clearVoiceCache() {} },
        setSetting() {}, clearMutes() {}, stopVoice() {}, saveRelay() {}, sessionEnded() {}, notice() {}, logConn() {},
        guildModel: listModel(), channelModel: listModel(), messageModel: listModel(), dmModel: listModel(),
        chatModel: listModel(),
        request: (method, route, body, cb) => { sent.push(route); answers(route, cb); },
    });
    return { ctx, sent, done, sql };
}

test("a lost sign-out answer is checked with the relay before it is called a failure", () => {
    for (const [reply, ok] of [[[401, { error: "unknown_session" }], true], [[0, null], false]]) {
        const { ctx, sent, done } = leavingFixture((route, cb) => cb(...(route === "/logout" ? [0, null] : reply)));
        ctx.signOut((x) => done.push(x));
        assert.deepEqual([sent, done], [["/logout", "/bootstrap"], [ok]]);
    }
});

test("the long-poll hearing of a sign-out first still finishes it, once", () => {
    let answer;
    const { ctx, done } = leavingFixture((route, cb) => { answer = cb; });
    ctx.signOut((x) => done.push(x));
    ctx.failConnection(401, { error: "unknown_session" });
    answer(200, { session_ended: true, revoked: true });
    assert.deepEqual(done, [true]);
});

test("Sign out and wipe deletes the settings whichever way the relay is heard from", () => {
    const lost = leavingFixture((route, cb) => cb(...(route === "/logout" ? [0, null] : [401, { error: "unknown_session" }])));
    lost.ctx.wipeAll((ok) => lost.done.push(ok));
    let answer;
    const polled = leavingFixture((route, cb) => { answer = cb; });
    polled.ctx.wipeAll((ok) => polled.done.push(ok));
    polled.ctx.failConnection(401, { error: "unknown_session" });
    answer(200, { session_ended: true, revoked: true });
    for (const { done, sql } of [lost, polled])
        assert.deepEqual([done, sql], [[true], ["DROP TABLE IF EXISTS kv"]]);
});
