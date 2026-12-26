// Tests for phone/qml/js/direct.js (direct mode's in-app relay), with a fake env:
// fake clock and timers, scripted HTTP, and fake gateway / remote-auth sockets.
//
//   node --test phone/tests/
//
// The render parity test runs the relay's own render.py (relay/.venv) on the same
// inputs and expects identical output; it is skipped if that venv is missing.

"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const { spawnSync } = require("node:child_process");

const ROOT = path.resolve(__dirname, "..", "..");
const SRC = fs.readFileSync(path.join(ROOT, "phone/qml/js/direct.js"), "utf8").replace(/^\.pragma library/m, "");
const EMOJI_SRC = fs.readFileSync(path.join(ROOT, "phone/qml/js/emoji.js"), "utf8").replace(/^\.pragma library/m, "");
const PY = path.join(ROOT, "relay/.venv/bin/python");

const TOKEN = "fake-test-token-part-one.fake-part-two.fake-part-three-not-a-real-token";  // shaped like one, never real
const ME = "100000000000000001";
const GUILD = "200000000000000001";
const GENERAL = "300000000000000001";
const SECRET = "300000000000000002";
const STAFF = "300000000000000003";
const CATEGORY = "300000000000000009";
const DM = "400000000000000001";
const ROLE_STAFF = "500000000000000001";
const ALICE = "100000000000000002";
const BOB = "100000000000000003";

// Snowflake for a time (ms since the Unix epoch) + an increment
function snow(ms, inc) {
    return ((BigInt(ms) - 1420070400000n) << 22n | BigInt(inc || 0)).toString();
}

function load() {
    const emoji = vm.createContext({});
    vm.runInContext(EMOJI_SRC, emoji);
    const ctx = vm.createContext({});
    vm.runInContext(SRC, ctx);
    return { ctx, emoji };
}

function makeEnv(opts) {
    opts = opts || {};
    let nextId = 0;
    const env = {
        t: Date.UTC(2026, 11, 3, 12, 0, 0),
        timers: [],
        kv: Object.assign({}, opts.kv || {}),
        calls: [],               // HTTP requests made
        routes: [],              // [matcher(req) -> [status, body] | undefined]
        gwOpened: [], gwSent: [], gwClosedWith: [],
        raOpened: [], raSent: [], raClosedWith: [],
        qrText: "",
        headers: null,
        logs: [],
        keyReady: !!opts.keyReady,
        prepareCb: null,
    };
    env.now = () => env.t;
    env.setTimeout = (fn, ms) => {
        const h = { fn, at: env.t + Math.max(0, ms | 0), id: ++nextId, cancelled: false };
        env.timers.push(h);
        return h;
    };
    env.clearTimeout = (h) => { if (h) h.cancelled = true; };
    env.log = (s) => env.logs.push(s);
    env.randomHex = opts.randomHex || ((n) => "ab".repeat(n));
    env.kvGet = (k) => (k in env.kv ? env.kv[k] : null);
    env.kvSet = (k, v) => { if (v === null) delete env.kv[k]; else env.kv[k] = String(v); };
    env.setDiscordHeaders = (h) => { env.headers = h; };
    env.setQrText = (t) => { env.qrText = t; };
    env.http = (method, url, headers, body, cb) => {
        const req = { method, url, headers, body: body ? JSON.parse(body) : null, cb };
        env.calls.push(req);
        for (const r of env.routes) {
            const res = r(req);
            if (res) {
                env.setTimeout(() => cb(res[0], typeof res[1] === "string" ? res[1] : JSON.stringify(res[1]), res[2] || null), 1);
                return;
            }
        }
        // unanswered: left pending (tests answer via req.cb)
    };
    env.gw = {
        open: (url, origin) => env.gwOpened.push({ url, origin }),
        send: (text) => env.gwSent.push(JSON.parse(text)),
        close: (code) => env.gwClosedWith.push(code),
    };
    env.ra = {
        open: (url, origin) => env.raOpened.push({ url, origin }),
        send: (text) => env.raSent.push(JSON.parse(text)),
        close: (code) => env.raClosedWith.push(code),
    };
    env.crypto = {
        prepare: () => { env.prepared = (env.prepared || 0) + 1; },
        hasKey: () => env.keyReady,
        publicKey: () => "SPKI==",
        fingerprint: () => "FP_abc",
        decryptB64Url: (b) => (b === "enc-nonce" ? "nonce-proof" : ""),
        decryptText: (b) => ({ "enc-user": "100000000000000002:0:abcd:alice", "enc-token": TOKEN }[b] || ""),
        forget: () => { env.keyReady = false; },
    };
    // Run timers due up to now + ms, in order (callbacks may add more).
    env.advance = (ms) => {
        const end = env.t + (ms || 0);
        for (;;) {
            const due = env.timers.filter((h) => !h.cancelled && h.at <= end).sort((a, b) => a.at - b.at || a.id - b.id);
            if (!due.length) break;
            const h = due[0];
            h.cancelled = true;
            env.t = Math.max(env.t, h.at);
            h.fn();
        }
        env.t = end;
        env.timers = env.timers.filter((h) => !h.cancelled);
    };
    env.flush = () => env.advance(0);
    return env;
}

// A direct core with env, optionally signed in, gateway at READY.
function boot(opts) {
    opts = opts || {};
    const { ctx, emoji } = load();
    const kv = opts.kv || {};
    if (opts.signedIn !== false) kv.token = TOKEN;
    kv.build = "999999";
    kv.build_at = String(Date.UTC(2026, 11, 3, 11, 0, 0));
    const env = makeEnv(Object.assign({}, opts, { kv }));
    env.emoji = emoji;
    if (opts.routes) env.routes.push(...opts.routes);
    ctx.init(env);
    env.flush();
    const d = { ctx, env };
    d.req = (method, p, body, timeout) => {
        const out = { done: false };
        let sync = true;
        out.handle = ctx.request(method, p, body || null, (st, data) => {
            assert.equal(sync, false, "request() must never call back synchronously");
            // JSON round trip, as on the wire (and vm-realm arrays -> this realm's)
            out.done = true; out.status = st; out.data = data === null ? null : JSON.parse(JSON.stringify(data));
        }, timeout);
        sync = false;
        return out;
    };
    d.run = (method, p, body, ms) => {
        const r = d.req(method, p, body);
        env.advance(ms || 50);
        assert.ok(r.done, method + " " + p + " did not finish");
        return r;
    };
    d.gwFrame = (obj) => ctx.gwMessage(JSON.stringify(obj));
    d.dispatch = (t, data, s) => d.gwFrame({ op: 0, t, s: s || 1, d: data });
    if (opts.signedIn !== false && opts.ready !== false) {
        ctx.gwOpened();
        d.gwFrame({ op: 10, d: { heartbeat_interval: 41250 } });
        d.dispatch("READY", readyPayload(opts.readyExtra));
        env.flush();
    }
    return d;
}

function readyPayload(extra) {
    const p = {
        v: 9,
        user: { id: ME, username: "me", global_name: "Me Myself", avatar: null, discriminator: "0" },
        session_id: "sess1",
        resume_gateway_url: "wss://gateway-us-east1-b.discord.gg",
        users: [
            { id: ALICE, username: "alice", global_name: "Alice", avatar: "a1b2", discriminator: "0" },
            { id: BOB, username: "bob", global_name: null, avatar: null, discriminator: "0" },
        ],
        guilds: [{
            id: GUILD,
            properties: { name: "Test Server", icon: "ic0n", owner_id: BOB },
            roles: [
                { id: GUILD, name: "@everyone", permissions: String(1024 | 65536 | 2048), position: 0, color: 0 },
                { id: ROLE_STAFF, name: "Staff", permissions: "0", position: 3, color: 0xf47fff },
            ],
            channels: [
                { id: CATEGORY, type: 4, name: "Text", position: 1 },
                { id: GENERAL, type: 0, name: "general", position: 0, parent_id: CATEGORY, topic: "hi", last_message_id: snow(Date.UTC(2026, 11, 3, 10), 1), permission_overwrites: [] },
                // hidden from @everyone
                { id: SECRET, type: 0, name: "secret", position: 1, parent_id: CATEGORY, permission_overwrites: [{ id: GUILD, type: 0, allow: "0", deny: "1024" }] },
                // hidden from @everyone, allowed for Staff
                { id: STAFF, type: 0, name: "staff", position: 2, parent_id: CATEGORY, permission_overwrites: [{ id: GUILD, type: 0, allow: "0", deny: "1024" }, { id: ROLE_STAFF, type: 0, allow: "1024", deny: "0" }] },
                { id: "300000000000000005", type: 2, name: "Voice", position: 3 },
            ],
        }],
        merged_members: [[{ user_id: ME, roles: [ROLE_STAFF], nick: "Meep" }]],
        private_channels: [
            { id: DM, type: 1, recipient_ids: [ALICE], last_message_id: snow(Date.UTC(2026, 11, 3, 9), 1) },
        ],
        read_state: { entries: [{ id: GENERAL, last_message_id: snow(Date.UTC(2026, 11, 3, 9), 5), mention_count: 0 }] },
    };
    return Object.assign(p, extra || {});
}

function msg(id, channel, author, content, extra) {
    return Object.assign({
        id, channel_id: channel, type: 0, content,
        author: author === ME ? { id: ME, username: "me", global_name: "Me Myself", avatar: null } :
                author === ALICE ? { id: ALICE, username: "alice", global_name: "Alice", avatar: "a1b2" } :
                { id: BOB, username: "bob", global_name: null, avatar: null, discriminator: "0" },
        timestamp: "2026-12-03T12:00:00+00:00", edited_timestamp: null,
        mentions: [], mention_roles: [], mention_everyone: false, attachments: [], embeds: [],
    }, extra || {});
}

// ---------------------------------------------------------------- helpers

test("snowflake helpers", () => {
    const { ctx } = load();
    assert.equal(ctx.sfCmp("9", "10"), -1);
    assert.equal(ctx.sfCmp("175928847299117063", "175928847299117063"), 0);
    assert.equal(ctx.sfCmp("175928847299117064", "175928847299117063"), 1);
    assert.equal(ctx.sfDec("1000"), "999");
    assert.equal(ctx.sfDec("1"), "0");
    assert.equal(ctx.sfDec("175928847299117063"), "175928847299117062");
    assert.equal(ctx.sfTime("175928847299117063"), 1462015105);     // Discord's docs example
    assert.equal(ctx.low32("1099511627775"), 4294967295);
    assert.equal(ctx.low32(String(2 ** 40 + 1024)), 1024);
    const id = "1234567890123456789";
    assert.equal(ctx.sfDiv(id, 4194304).q % 6, Number((BigInt(id) >> 22n) % 6n));
});

test("utf8 + base64 match Buffer", () => {
    const { ctx } = load();
    for (const s of ["", "a", "ab", "abc", "Ääkkönen ☃ 😀 \u{1F469}‍\u{1F4BB}", "https://cdn.discordapp.com/x?y=1&z=2"]) {
        const bytes = Array.from(Buffer.from(s, "utf8"));
        assert.deepEqual(Array.from(ctx.utf8(s)), bytes);
        assert.equal(ctx.base64(ctx.utf8(s), false), Buffer.from(s).toString("base64"));
        assert.equal(ctx.base64(ctx.utf8(s), true), Buffer.from(s).toString("base64url"));
    }
});

test("imageUrl maps relay media paths to the image provider", () => {
    const { ctx } = load();
    const u = "https://cdn.discordapp.com/avatars/1/abc.png?size=64";
    assert.equal(ctx.imageUrl("/media?s=40&u=" + encodeURIComponent(u) + "&shape=circle"),
                 "image://symbiscord/m/40/c/" + Buffer.from(u).toString("base64url"));
    assert.equal(ctx.imageUrl("/media?s=240&u=" + encodeURIComponent(u)),
                 "image://symbiscord/m/240/s/" + Buffer.from(u).toString("base64url"));
    assert.equal(ctx.imageUrl("/avatar?s=48&name=" + encodeURIComponent("Ä B")),
                 "image://symbiscord/l/48/" + Buffer.from("Ä B").toString("base64url"));
    assert.equal(ctx.imageUrl("image://symbiscord/qr/3"), "image://symbiscord/qr/3");
    assert.equal(ctx.imageUrl(""), "");
});

// ---------------------------------------------------------------- render parity

const NAMES = {
    users: { "111": "Aino", "222": "Ville <3" },
    roles: { "333": "Mods" },
    channels: { "444": "general" },
};
const CORPUS = [
    "plain text", "hello <@111> and <@!222> in <#444> for <@&333>, <@999>",
    "**bold** __under__ *it* _it2_ ~~gone~~ ||secret||", "a*b*c snake_case_name 2*3*4",
    "* not italic * and *x* and *a* *b*", "**a** *b* **c**",
    "`code <b>` and ```py\nprint('<hi>')\n```", "```\n\nblock\n\n```after",
    "> quoted\nnot quoted\n>also", "line1\nline2", "<a:party:123> <:ok:456>",
    "@everyone @here @hereby", "see https://example.com/a?b=1&c=<2> ok", "5 < 6 & 7 > 3 \"q\" 'a'",
    "😀 ❤️ ❤ 👩‍💻 🇫🇮 #️⃣ 1️⃣ © plain", "Ääkkönen ☃ snowman", "<t:1796240989:R> and <t:0>",
    "   lots   of\n\n space   here   and a long tail that will be cut off   ", "", "*", "**", "__a__b",
    "_a_ _ b_ _c _ *d *", "x*y* *z*w", "<@111>**bold**", "a\u0000b", "~~a~~~~b~~",
    "a\u00009\u0000b <@111>", "\u0000", "\u000012\u0000 **not-bold** ",
    "# Big\n## Mid\n### Small", "1. one\n2) two\n3. three", "- a\n* b\n+ c", "-# subtext note",
    "## Head\n1. one\n- a\n-# note\nplain tail",
];

test("render matches relay/symrelay/render.py", { skip: !fs.existsSync(PY) && "relay venv missing" }, () => {
    const py = spawnSync(PY, [path.join(__dirname, "render_parity.py")], {
        input: JSON.stringify({ names: NAMES, inputs: CORPUS }), env: Object.assign({}, process.env, { TZ: "UTC" }),
    });
    assert.equal(py.status, 0, String(py.stderr));
    const expected = JSON.parse(String(py.stdout));
    process.env.TZ = "UTC";
    const { ctx, emoji } = load();
    ctx.E = makeEnv();
    ctx.E.emoji = emoji;
    const r = {
        user: (id) => NAMES.users[id] || null,
        role: (id) => NAMES.roles[id] || null,
        channel: (id) => NAMES.channels[id] || null,
    };
    CORPUS.forEach((s, i) => {
        assert.equal(ctx.toText(s, r), expected[i].text, "to_text " + JSON.stringify(s));
        assert.equal(ctx.toHtml(s, r), expected[i].html, "to_html " + JSON.stringify(s));
        assert.equal(ctx.snippet(s, 20), expected[i].snippet, "snippet " + JSON.stringify(s));
        // D5: custom emoji pictures, byte-identical to render.py emoji_view
        // (JSON round-trip: the vm realm's Array prototype differs from this realm's)
        assert.deepEqual(JSON.parse(JSON.stringify(ctx.emojiView(s))), expected[i].emojis,
                         "emoji_view " + JSON.stringify(s));
    });
});

// ---------------------------------------------------------------- gateway + READY

test("identify: super properties, capabilities, browser headers, build number", () => {
    const d = boot({ ready: false });
    const { env, ctx } = d;
    assert.equal(env.gwOpened.length, 1);
    assert.equal(env.gwOpened[0].url, "wss://gateway.discord.gg/?encoding=json&v=9&compress=zlib-stream");
    assert.equal(env.gwOpened[0].origin, "https://discord.com");
    assert.match(env.headers["User-Agent"], /Chrome\/\d+/);
    assert.equal(env.headers["Origin"], "https://discord.com");
    ctx.gwOpened();
    d.gwFrame({ op: 10, d: { heartbeat_interval: 41250 } });
    const id = env.gwSent.find((p) => p.op === 2);
    assert.ok(id, "identify sent");
    assert.equal(id.d.token, TOKEN);
    assert.equal(id.d.capabilities, 22525);
    assert.equal(id.d.properties.client_build_number, 999999);
    assert.equal(id.d.properties.browser, "Chrome");
    assert.equal(id.d.compress, false);
    // heartbeat goes out within one interval, carrying the last seq
    d.dispatch("SOMETHING", {}, 7);
    env.advance(41250);
    const hb = env.gwSent.filter((p) => p.op === 1);
    assert.ok(hb.length >= 1);
    assert.equal(hb[0].d, 7);
});

test("build number is fetched from discord.com when the cache is old", () => {
    const { ctx, emoji } = load();
    const env = makeEnv({ kv: { token: TOKEN } });
    env.emoji = emoji;
    env.routes.push((r) => r.url === "https://discord.com/login" ? [200, '<script src="/assets/sentry.ab12cd.js"></script>'] : undefined);
    env.routes.push((r) => r.url === "https://static.discord.com/assets/sentry.ab12cd.js" ? [200, 'x={buildNumber:"512345",y:1}'] : undefined);
    ctx.init(env);
    assert.equal(env.gwOpened.length, 0, "waits for the build number");
    env.advance(10);
    assert.equal(env.kv.build, "512345");
    assert.equal(env.gwOpened.length, 1);
});

test("bootstrap: servers, readable channels, DMs, unread from read state", () => {
    const d = boot();
    const b = d.run("GET", "/bootstrap").data;
    assert.equal(b.signed_in, true);
    assert.equal(b.ready, true);
    assert.equal(b.me.name, "Me Myself");
    assert.deepEqual(b.guilds.map((g) => g.id), ["0", GUILD]);
    const dm = b.guilds[0];
    assert.equal(dm.name, "Direct Messages");
    assert.equal(dm.channels[0].name, "Alice");
    assert.equal(dm.channels[0].kind, "dm");
    const g = b.guilds[1];
    assert.equal(g.name, "Test Server");
    assert.match(g.icon, /^\/media\?s=48&u=.*icons.*&shape=circle$/);
    // secret is hidden; staff is visible through the Staff role; voice is not text
    assert.deepEqual(g.channels.map((c) => c.name), ["general", "staff"]);
    assert.equal(g.channels[0].category, "Text");
    assert.equal(g.channels[0].topic, "hi");
    // general: Discord says read up to 09:00, newest message 10:00 -> unread dot
    assert.equal(g.channels[0].has_unread, true);
    assert.equal(g.has_unread, true);
    // first sight of a DM with no read state: everything so far counts as read
    assert.equal(dm.channels[0].has_unread, false);
    // op 37 subscription for the guild
    const sub = d.env.gwSent.find((p) => p.op === 37);
    assert.ok(sub && sub.d.subscriptions[GUILD].typing);
});

test("bootstrap waits for the first READY", () => {
    const d = boot({ ready: false });
    const r = d.req("GET", "/bootstrap", null, 20000);
    d.env.advance(100);
    assert.equal(r.done, false);
    d.ctx.gwOpened();
    d.gwFrame({ op: 10, d: { heartbeat_interval: 41250 } });
    d.dispatch("READY", readyPayload());
    d.env.advance(10);
    assert.equal(r.done, true);
    assert.equal(r.data.guilds.length, 2);
});

test("owner and administrator see every channel", () => {
    const owner = boot({ readyExtra: { guilds: [Object.assign(readyPayload().guilds[0], { properties: { name: "Mine", owner_id: ME } })] } });
    const g = owner.run("GET", "/bootstrap").data.guilds.find((x) => x.id === GUILD);
    assert.deepEqual(g.channels.map((c) => c.name), ["general", "secret", "staff"]);

    const p = readyPayload();
    p.guilds[0].roles[1].permissions = "8";
    const admin = boot({ readyExtra: { guilds: p.guilds } });
    const g2 = admin.run("GET", "/bootstrap").data.guilds.find((x) => x.id === GUILD);
    assert.equal(g2.channels.length, 3);
});

test("member overwrite can deny a channel", () => {
    const p = readyPayload();
    p.guilds[0].channels[1].permission_overwrites = [{ id: ME, type: 1, allow: "0", deny: "1024" }];
    const d = boot({ readyExtra: { guilds: p.guilds } });
    const g = d.run("GET", "/bootstrap").data.guilds.find((x) => x.id === GUILD);
    assert.deepEqual(g.channels.map((c) => c.name), ["staff"]);
});

// ---------------------------------------------------------------- messages + events

test("live message: msg + unread events on the long-poll, ping for a mention", () => {
    const d = boot();
    const b = d.run("GET", "/bootstrap").data;
    const poll = d.req("GET", "/events?since=" + b.seq + "&epoch=" + b.epoch + "&channel=" + GENERAL + "&timeout=25");
    d.env.advance(10);
    assert.equal(poll.done, false, "long-poll waits");
    const id = snow(Date.UTC(2026, 11, 3, 12), 1);
    d.dispatch("MESSAGE_CREATE", msg(id, GENERAL, ALICE, "hey <@" + ME + "> look", {
        guild_id: GUILD, mentions: [{ id: ME, username: "me", global_name: "Me Myself", member: { nick: "Meep", roles: [] } }],
        member: { nick: "Ally", roles: [ROLE_STAFF] },
    }));
    d.env.advance(10);
    assert.equal(poll.done, true);
    const types = poll.data.events.map((e) => e.type);
    assert.deepEqual(types, ["msg", "unread"]);
    const m = poll.data.events[0].message;
    assert.equal(m.author.name, "Ally");
    assert.equal(m.author.color, "#f47fff");
    assert.equal(m.text, "hey @Meep look");
    assert.equal(m.highlight, true);
    assert.equal(m.ts, Math.floor(Date.UTC(2026, 11, 3, 12) / 1000));
    assert.match(m.author.avatar, /^\/media\?s=40&u=.*avatars.*&shape=circle$/);
    const un = poll.data.events[1];
    assert.equal(un.unread, 1);
    assert.equal(un.mentions, 1);
    assert.deepEqual(un.ping, { author: "Ally", text: "hey @Meep look", channel_name: "general", id });
});

test("events for other channels are filtered; typing; reset on a stale epoch", () => {
    const d = boot();
    const b = d.run("GET", "/bootstrap").data;
    const poll = d.req("GET", "/events?since=" + b.seq + "&epoch=" + b.epoch + "&channel=" + STAFF + "&timeout=25");
    d.dispatch("MESSAGE_CREATE", msg(snow(Date.UTC(2026, 11, 3, 12), 2), GENERAL, BOB, "elsewhere", { guild_id: GUILD }));
    d.dispatch("TYPING_START", { channel_id: STAFF, user_id: BOB, guild_id: GUILD, member: { nick: null, roles: [], user: { id: BOB, username: "bob" } } });
    d.env.advance(10);
    assert.deepEqual(poll.data.events.map((e) => e.type), ["unread", "typing"]);
    assert.equal(poll.data.events[1].user, "bob");
    const stale = d.run("GET", "/events?since=1&epoch=nope&timeout=25");
    assert.equal(stale.data.reset, true);
});

test("long-poll times out with no events and can be aborted", () => {
    const d = boot();
    const b = d.run("GET", "/bootstrap").data;
    const poll = d.req("GET", "/events?since=" + b.seq + "&epoch=" + b.epoch + "&timeout=5", null, 32000);
    d.env.advance(5001);
    assert.equal(poll.done, true);
    assert.deepEqual(poll.data.events, []);
    const p2 = d.req("GET", "/events?since=" + b.seq + "&epoch=" + b.epoch + "&timeout=25");
    p2.handle.abort();
    d.dispatch("MESSAGE_CREATE", msg(snow(Date.UTC(2026, 11, 3, 12), 3), GENERAL, BOB, "x", { guild_id: GUILD }));
    d.env.advance(30000);
    assert.equal(p2.done, false, "aborted poll never answers");
});

test("/messages: first page from Discord, then cache, gap, older pages", () => {
    const base = Date.UTC(2026, 11, 3, 11);
    const ids = [];
    for (let i = 0; i < 60; i++) ids.push(snow(base + i * 1000, 0));
    const page = (before, limit) => {
        let list = before ? ids.filter((x) => BigInt(x) < BigInt(before)) : ids.slice();
        list = list.slice(-limit).reverse();             // Discord: newest first
        return list.map((id) => msg(id, GENERAL, BOB, "m" + ids.indexOf(id)));
    };
    const d = boot({ routes: [(r) => {
        const m = /\/channels\/(\d+)\/messages\?limit=(\d+)(?:&before=(\d+))?$/.exec(r.url);
        if (m && r.method === "GET") return [200, page(m[3], +m[2])];
    }] });
    const first = d.run("GET", "/messages?channel=" + GENERAL + "&limit=50").data;
    assert.equal(first.channel, GENERAL);
    assert.equal(first.messages.length, 50);
    assert.equal(first.messages[0].text, "m10");
    assert.equal(first.messages[49].text, "m59");
    assert.equal(first.more_before, true);
    const calls = d.env.calls.length;
    // newer than the newest: nothing, from cache
    const none = d.run("GET", "/messages?channel=" + GENERAL + "&after=" + ids[59]).data;
    assert.deepEqual(none.messages, []);
    // behind the cache floor: gap -> latest page
    const gap = d.run("GET", "/messages?channel=" + GENERAL + "&after=" + ids[2]).data;
    assert.equal(gap.gap, true);
    assert.equal(d.env.calls.length, calls, "served from the cache");
    // older: fetched from Discord
    const older = d.run("GET", "/messages?channel=" + GENERAL + "&before=" + ids[10] + "&limit=40").data;
    assert.equal(older.messages.length, 10);
    assert.equal(older.messages[0].text, "m0");
    assert.equal(older.more_before, false);
    // unknown channel / unreadable channel
    assert.equal(d.run("GET", "/messages?channel=" + SECRET).status, 404);
    assert.equal(d.run("GET", "/messages?channel=abc").status, 400);
    // the open channel's guild gets a channel subscription
    const sub = d.env.gwSent.filter((p) => p.op === 37).pop();
    assert.deepEqual(sub.d.subscriptions[GUILD].channels[GENERAL], [[0, 99]]);
});

test("/messages: a short channel has no older history", () => {
    const base = Date.UTC(2026, 11, 3, 11);
    const ids = [0, 1, 2].map((i) => snow(base + i * 1000, 0));
    const d = boot({ routes: [(r) => {
        if (/\/channels\/\d+\/messages\?limit=\d+$/.test(r.url) && r.method === "GET")
            return [200, ids.slice().reverse().map((id, i) => msg(id, GENERAL, BOB, "m" + (2 - i)))];
    }] });
    const first = d.run("GET", "/messages?channel=" + GENERAL + "&limit=50").data;
    assert.equal(first.messages.length, 3);
    assert.equal(first.more_before, false, "Discord sent a short page: nothing older");
    const calls = d.env.calls.length;
    const again = d.run("GET", "/messages?channel=" + GENERAL + "&limit=50").data;
    assert.equal(again.more_before, false);
    assert.equal(d.env.calls.length, calls, "served from the cache");
});

test("send: mention expansion, allowed_mentions, nonce de-duplication, rate limit", () => {
    let n = 0;
    const d = boot({ routes: [(r) => {
        const m = /\/channels\/(\d+)\/messages$/.exec(r.url);
        if (m && r.method === "POST") {
            n++;
            return [200, msg(snow(Date.UTC(2026, 11, 3, 12), 100 + n), m[1], ME, r.body.content, { nonce: r.body.nonce })];
        }
    }] });
    // Alice spoke in general recently
    d.dispatch("MESSAGE_CREATE", msg(snow(Date.UTC(2026, 11, 3, 11, 59), 1), GENERAL, ALICE, "hi", { guild_id: GUILD }));
    d.env.flush();
    const r1 = d.run("POST", "/messages", { channel: GENERAL, content: "  @alice and @nobody, mail@x  ", nonce: "p1", reply_to: "123" });
    assert.equal(r1.status, 200);
    const sent = d.env.calls.filter((c) => c.method === "POST" && /messages$/.test(c.url));
    assert.equal(sent[0].body.content, "<@" + ALICE + "> and @nobody, mail@x");
    assert.deepEqual(sent[0].body.allowed_mentions, { parse: ["users"], replied_user: false });
    assert.equal(sent[0].body.nonce, "p1");
    assert.equal(sent[0].body.enforce_nonce, true, "a lost response must not post twice");
    assert.deepEqual(sent[0].body.message_reference, { message_id: "123", channel_id: GENERAL, fail_if_not_exists: false });
    assert.equal(r1.data.message.mine, true);
    assert.equal(r1.data.message.nonce, "p1");
    // retry with the same nonce: same message, nothing posted
    const again = d.run("POST", "/messages", { channel: GENERAL, content: "@alice", nonce: "p1" });
    assert.equal(again.data.message.id, r1.data.message.id);
    assert.equal(n, 1);
    // burst of 4, then 429 with retry_after
    for (let i = 2; i <= 4; i++) assert.equal(d.run("POST", "/messages", { channel: GENERAL, content: "x", nonce: "p" + i }).status, 200);
    const limited = d.run("POST", "/messages", { channel: GENERAL, content: "x", nonce: "p5" });
    assert.equal(limited.status, 429);
    assert.ok(limited.data.retry_after > 0 && limited.data.retry_after <= 1.5);
    d.env.advance(1600);
    assert.equal(d.run("POST", "/messages", { channel: GENERAL, content: "x", nonce: "p5" }).status, 200);
    // validation
    assert.equal(d.run("POST", "/messages", { channel: GENERAL, content: "   " }).data.error, "empty_message");
    assert.equal(d.run("POST", "/messages", { channel: GENERAL, content: "x".repeat(2001) }).data.error, "too_long");
});

test("read: marker moves, Discord ack with rotating ack token, read elsewhere", () => {
    const d = boot({ routes: [(r) => /\/ack$/.test(r.url) ? [200, { token: "ackTok" }] : undefined] });
    let b = d.run("GET", "/bootstrap").data;
    assert.equal(b.guilds[1].channels[0].has_unread, true);
    const r = d.run("POST", "/read", { channel: GENERAL });
    assert.deepEqual([r.data.unread, r.data.has_unread], [0, false]);
    const acks = d.env.calls.filter((c) => /\/ack$/.test(c.url));
    assert.equal(acks.length, 1);
    assert.equal(acks[0].body.token, null);
    assert.ok(acks[0].body.last_viewed > 4000);
    d.run("POST", "/read", { channel: GENERAL, message_id: snow(Date.UTC(2026, 11, 3, 11), 0) });
    assert.equal(d.env.calls.filter((c) => /\/ack$/.test(c.url))[1].body.token, "ackTok");
    // a new message, then read on another device
    const id = snow(Date.UTC(2026, 11, 3, 12, 5), 0);
    d.dispatch("MESSAGE_CREATE", msg(id, GENERAL, BOB, "new", { guild_id: GUILD }));
    b = d.run("GET", "/bootstrap").data;
    assert.equal(b.guilds[1].channels[0].unread, 1);
    d.dispatch("MESSAGE_ACK", { channel_id: GENERAL, message_id: id });
    b = d.run("GET", "/bootstrap").data;
    assert.equal(b.guilds[1].channels[0].unread, 0);
    // markers persist (debounced)
    d.env.advance(3100);
    assert.equal(JSON.parse(d.env.kv.rs)[GENERAL], id);
});

test("a DM always counts as a mention; own messages never do", () => {
    const d = boot();
    const initial = d.run("GET", "/bootstrap").data;
    d.dispatch("MESSAGE_CREATE", msg(snow(Date.UTC(2026, 11, 3, 12), 9), DM, ALICE, "psst"));
    d.dispatch("MESSAGE_CREATE", msg(snow(Date.UTC(2026, 11, 3, 12), 10), DM, ME, "yes?"));
    const b = d.run("GET", "/bootstrap").data;
    const dm = b.guilds[0].channels[0];
    assert.equal(dm.unread, 0, "replying marks the conversation read");
    const events = d.run("GET", "/events?since=" + initial.seq + "&epoch=" + initial.epoch + "&timeout=0").data.events;
    assert.deepEqual(events.filter((e) => e.channel === DM).map((e) => [e.type, e.activity, e.has_unread]),
                     [["unread", true, true], ["unread", true, false]]);

});

test("system messages, replies, attachments, embeds", () => {
    const d = boot();
    const b = d.run("GET", "/bootstrap").data;
    const poll = d.req("GET", "/events?since=" + b.seq + "&epoch=" + b.epoch + "&channel=" + GENERAL + "&timeout=25");
    const parent = msg(snow(Date.UTC(2026, 11, 3, 11), 1), GENERAL, ALICE, "original **post** with a long tail");
    d.dispatch("MESSAGE_CREATE", msg(snow(Date.UTC(2026, 11, 3, 12), 20), GENERAL, BOB, "reply", {
        guild_id: GUILD, type: 19, message_reference: { message_id: parent.id }, referenced_message: parent,
        attachments: [{ filename: "cat.jpg", size: 1000, content_type: "image/jpeg", width: 800, height: 600, url: "https://cdn.discordapp.com/a/cat.jpg", proxy_url: "https://media.discordapp.net/a/cat.jpg" },
                      { filename: "notes.txt", size: 20, content_type: "text/plain", url: "https://cdn.discordapp.com/a/notes.txt" }],
        embeds: [{ title: "Title", description: "desc <@" + ALICE + ">", color: 0x5865f2 }, { url: "x" }, { title: "third" }],
    }));
    d.dispatch("MESSAGE_CREATE", msg(snow(Date.UTC(2026, 11, 3, 12), 21), GENERAL, BOB, "", { guild_id: GUILD, type: 7 }));
    d.env.advance(10);
    const msgs = poll.data.events.filter((e) => e.type === "msg").map((e) => e.message);
    const r = msgs[0];
    assert.deepEqual(r.reply, { id: parent.id, author: "Alice", text: "original **post** with a long tail" });
    assert.equal(r.attachments.length, 2);
    assert.equal(r.attachments[0].image, true);
    assert.match(r.attachments[0].thumb, /^\/media\?s=240&u=https%3A%2F%2Fmedia\.discordapp\.net/);
    assert.equal(r.attachments[1].thumb, null);
    assert.deepEqual(r.embeds, [{ title: "Title", text: "desc @Alice", color: "#5865f2", thumb: null }]);
    assert.equal(msgs[1].system, true);
    assert.equal(msgs[1].text, "bob joined the server.");
    assert.equal(msgs[1].html, "<i>bob joined the server.</i>");
});

test("edits and deletes reach the open channel", () => {
    const d = boot();
    const b = d.run("GET", "/bootstrap").data;
    const id = snow(Date.UTC(2026, 11, 3, 12), 30);
    d.dispatch("MESSAGE_CREATE", msg(id, GENERAL, BOB, "tpyo", { guild_id: GUILD }));
    d.dispatch("MESSAGE_UPDATE", msg(id, GENERAL, BOB, "typo", { guild_id: GUILD, edited_timestamp: "2026-12-03T12:01:00+00:00" }));
    d.dispatch("MESSAGE_UPDATE", { id, channel_id: GENERAL, embeds: [] });   // embed-only: ignored
    d.dispatch("MESSAGE_DELETE", { id, channel_id: GENERAL });
    const poll = d.run("GET", "/events?since=" + b.seq + "&epoch=" + b.epoch + "&channel=" + GENERAL + "&timeout=25");
    const ev = poll.data.events.filter((e) => e.type !== "unread");
    assert.deepEqual(ev.map((e) => e.type), ["msg", "edit", "del"]);
    assert.equal(ev[1].message.text, "typo");
    assert.equal(ev[1].message.edited, true);
    assert.equal(ev[2].id, id);
});

// ---------------------------------------------------------------- connection life

test("network drop: reconnect with backoff and resume", () => {
    const d = boot();
    const { env, ctx } = d;
    const b = d.run("GET", "/bootstrap").data;
    d.dispatch("X", {}, 42);
    ctx.gwClosed(-1, "network");
    const poll = d.run("GET", "/events?since=" + b.seq + "&epoch=" + b.epoch + "&timeout=0");
    assert.deepEqual(poll.data.events.map((e) => [e.type, e.ready]), [["status", false]]);
    env.advance(900);                     // 1 s backoff (50 ms of it went to the poll above)
    assert.equal(env.gwOpened.length, 1);
    env.advance(100);
    assert.equal(env.gwOpened.length, 2);
    assert.equal(env.gwOpened[1].url, "wss://gateway-us-east1-b.discord.gg/?encoding=json&v=9&compress=zlib-stream");
    ctx.gwOpened();
    d.gwFrame({ op: 10, d: { heartbeat_interval: 41250 } });
    const resume = env.gwSent.filter((p) => p.op === 6).pop();
    assert.deepEqual(resume.d, { token: TOKEN, session_id: "sess1", seq: 42 });
    d.dispatch("RESUMED", {}, 43);
    const p2 = d.run("GET", "/events?since=" + poll.data.seq + "&epoch=" + b.epoch + "&timeout=0");
    assert.deepEqual(p2.data.events.map((e) => e.ready), [true]);
});

test("missed heartbeat ack: zombie connection is dropped", () => {
    const d = boot();
    d.env.advance(41250);                 // first beat (jittered) sent, no ack
    d.env.advance(41250);                 // next beat finds no ack
    assert.deepEqual(d.env.gwClosedWith, [4000]);
    d.ctx.gwClosed(4000, "");
    d.env.advance(600);
    assert.equal(d.env.gwOpened.length, 2);
});

test("1009 (message too big): no timer retries, the next /bootstrap tries once", () => {
    const d = boot({ ready: false });
    const { env, ctx } = d;
    assert.equal(env.gwOpened.length, 1);
    ctx.gwOpened();
    d.gwFrame({ op: 10, d: { heartbeat_interval: 41250 } });
    ctx.gwClosed(1009, "message too big to deliver");   // the READY did not fit
    env.advance(10 * 60 * 1000);
    assert.equal(env.gwOpened.length, 1, "a too-big READY must not loop IDENTIFY on a timer");
    assert.match(d.run("GET", "/health").data.stopped, /too big/, "the phone can say why it stopped");
    const halted = d.run("GET", "/events?since=0&epoch=" + d.run("GET", "/health").data.epoch + "&timeout=0");
    assert.ok(halted.data.events.some((e) => e.type === "status" && /too big/.test(e.stopped || "")));
    d.req("GET", "/bootstrap", null, 20000);
    env.advance(10);
    assert.equal(env.gwOpened.length, 2, "the app asking again reconnects");
    assert.equal(d.run("GET", "/health").data.stopped, "", "a fresh try clears the stopped state");
    ctx.gwOpened();
    d.gwFrame({ op: 10, d: { heartbeat_interval: 41250 } });
    ctx.gwClosed(-1, "network");                        // ordinary drops still back off and retry
    env.advance(1000);
    assert.equal(env.gwOpened.length, 3);
});

test("op 9 (not resumable) -> fresh identify; a new READY resets the phones' event log", () => {
    const d = boot();
    const { env, ctx } = d;
    const b = d.run("GET", "/bootstrap").data;
    let seq = b.seq;
    d.gwFrame({ op: 9, d: false });
    ctx.gwClosed(4000, "");
    env.advance(6000);
    ctx.gwOpened();
    d.gwFrame({ op: 10, d: { heartbeat_interval: 41250 } });
    assert.equal(env.gwSent.filter((p) => p.op === 2).length, 2, "identified again");
    seq = d.run("GET", "/events?since=" + seq + "&epoch=" + b.epoch + "&timeout=0").data.seq;
    const poll = d.req("GET", "/events?since=" + seq + "&epoch=" + b.epoch + "&timeout=25");
    d.dispatch("READY", readyPayload({ session_id: "sess2" }));
    env.advance(10);
    assert.equal(poll.data.reset, true);
});

test("4004: token deleted, signed out", () => {
    const d = boot();
    d.ctx.gwClosed(4004, "Authentication failed");
    assert.equal(d.env.kv.token, undefined);
    const b = d.run("GET", "/bootstrap").data;
    assert.equal(b.signed_in, false);
    assert.deepEqual(b.guilds, []);
    // The login page must offer a retry, not sit on "done".
    const login = d.run("GET", "/login").data;
    assert.equal(login.qr.state, "failed");
    assert.match(login.qr.error, /token/i);
    d.env.advance(60000);
    assert.equal(d.env.gwOpened.length, 1, "no reconnect");
});

test("REST 401: token deleted, signed out", () => {
    const d = boot({ routes: [(r) => /messages\?limit/.test(r.url) ? [401, { message: "401: Unauthorized" }] : undefined] });
    const r = d.run("GET", "/messages?channel=" + GENERAL);
    assert.equal(r.status, 409);
    assert.equal(d.env.kv.token, undefined);
    assert.equal(d.run("GET", "/login").data.qr.state, "failed", "login page can retry");
});

test("READY from another account wipes the cache and read markers", () => {
    const d = boot({ kv: { account_id: "100000000000000099", rs: JSON.stringify({ [GENERAL]: "1" }) } });
    assert.equal(d.env.kv.account_id, ME);
    d.env.advance(3100);
    assert.notEqual(JSON.parse(d.env.kv.rs || "{}")[GENERAL], "1");
});

test("READY with auth_token replaces the stored token", () => {
    const d = boot({ readyExtra: { auth_token: TOKEN + "x" } });
    assert.equal(d.env.kv.token, TOKEN + "x");
});

// ---------------------------------------------------------------- sign-in

test("QR sign-in end to end", () => {
    const d = boot({ signedIn: false, routes: [(r) => r.url === "https://discord.com/api/v9/users/@me/remote-auth/login"
        ? [200, { encrypted_token: "enc-token" }] : undefined] });
    const { env, ctx } = d;
    let s = d.run("GET", "/login").data;
    assert.deepEqual([s.signed_in, s.qr.state], [false, "idle"]);
    s = d.run("POST", "/login/qr", {}).data;
    assert.equal(s.qr.state, "preparing", "makes an RSA key first");
    assert.equal(env.prepared, 1);
    env.keyReady = true;
    ctx.cryptoDone(true, "");
    assert.equal(env.raOpened[0].url, "wss://remote-auth-gateway.discord.gg/?v=2");
    assert.equal(env.raOpened[0].origin, "https://discord.com");
    ctx.raOpened();
    ctx.raMessage(JSON.stringify({ op: "hello", heartbeat_interval: 41250, timeout_ms: 120000 }));
    assert.deepEqual(env.raSent[0], { op: "init", encoded_public_key: "SPKI==" });
    ctx.raMessage(JSON.stringify({ op: "nonce_proof", encrypted_nonce: "enc-nonce" }));
    assert.deepEqual(env.raSent[1], { op: "nonce_proof", nonce: "nonce-proof" });
    ctx.raMessage(JSON.stringify({ op: "pending_remote_init", fingerprint: "FP_abc" }));
    s = d.run("GET", "/login").data;
    assert.equal(s.qr.state, "qr");
    assert.equal(s.qr.expires_in, 120);
    assert.equal(env.qrText, "https://discord.com/ra/FP_abc");
    env.advance(41250);
    assert.deepEqual(env.raSent[2], { op: "heartbeat" });
    ctx.raMessage(JSON.stringify({ op: "pending_ticket", encrypted_user_payload: "enc-user" }));
    s = d.run("GET", "/login").data;
    assert.deepEqual([s.qr.state, s.qr.user], ["scanned", "alice"]);
    assert.equal(env.qrText, "");
    ctx.raMessage(JSON.stringify({ op: "pending_login", ticket: "tkt" }));
    env.advance(10);
    const ex = env.calls.find((c) => /remote-auth\/login$/.test(c.url));
    assert.deepEqual(ex.body, { ticket: "tkt" });
    assert.equal(env.kv.token, TOKEN);
    assert.equal(env.keyReady, false, "key forgotten after use");
    s = d.run("GET", "/login").data;
    assert.equal(s.signed_in, true);
    assert.equal(env.gwOpened.length, 1, "gateway connecting");
    assert.equal(d.run("POST", "/login/qr", {}).status, 409);
});

test("QR code expiry and failure states", () => {
    const d = boot({ signedIn: false, keyReady: true });
    d.run("POST", "/login/qr", {});
    assert.equal(d.run("GET", "/login").data.qr.state, "starting");
    d.ctx.raMessage(JSON.stringify({ op: "pending_remote_init", fingerprint: "other" }));
    assert.equal(d.run("GET", "/login").data.qr.state, "failed");
    d.run("POST", "/login/qr", {});
    d.ctx.raMessage(JSON.stringify({ op: "pending_remote_init", fingerprint: "FP_abc" }));
    d.ctx.raClosed(4003, "");
    const s = d.run("GET", "/login").data;
    assert.deepEqual([s.qr.state, s.qr.error, s.qr.serial], ["expired", undefined, 2]);
    d.run("POST", "/login/qr", {});
    d.ctx.raClosed(-1, "SSL handshake failed");
    assert.match(d.run("GET", "/login").data.qr.error, /SSL handshake failed/);
});

test("token sign-in validates the token", () => {
    const d = boot({ signedIn: false });
    const bad = d.run("POST", "/login/token", { token: "hunter2" });
    assert.equal(bad.status, 400);
    assert.equal(d.env.kv.token, undefined);
    const ok = d.run("POST", "/login/token", { token: "  " + TOKEN + "\n" });
    assert.equal(ok.status, 200);
    assert.equal(d.env.kv.token, TOKEN);
    assert.equal(d.env.gwOpened.length, 1);
});

test("a typed token Discord refuses: /bootstrap and /login say why", () => {
    const d = boot({ signedIn: false });
    assert.equal(d.run("POST", "/login/token", { token: TOKEN }).status, 200);
    const boot1 = d.req("GET", "/bootstrap", null, 20000);   // the phone waits for READY
    d.env.advance(10);
    d.ctx.gwOpened();
    d.gwFrame({ op: 10, d: { heartbeat_interval: 41250 } });
    d.ctx.gwClosed(4004, "Authentication failed");
    d.env.advance(10);
    assert.equal(boot1.done, true, "the waiting bootstrap answers at once");
    assert.equal(boot1.data.signed_in, false);
    const login = d.run("GET", "/login").data;
    assert.equal(login.signed_in, false);
    assert.equal(login.qr.state, "failed");
    assert.match(login.qr.error, /rejected the token/);
    assert.equal(d.env.kv.token, undefined, "the refused token is not kept");
});

test("1009 at launch answers the waiting /bootstrap at once, with the reason", () => {
    const d = boot({ ready: false });
    const { env, ctx } = d;
    const r = d.req("GET", "/bootstrap", null, 20000);
    ctx.gwOpened();
    d.gwFrame({ op: 10, d: { heartbeat_interval: 41250 } });
    ctx.gwClosed(1009, "message too big to deliver");
    env.advance(1);
    assert.ok(r.done, "the launch must not wait out READY_WAIT");
    assert.match(r.data.stopped, /too big/);
});

test("a late build lookup leaves a startup 1009 halted until another /bootstrap", () => {
    const { ctx, emoji } = load();
    const env = makeEnv({ kv: { token: TOKEN } });
    env.emoji = emoji;
    ctx.init(env);
    const lookup = env.calls.find((r) => r.url === "https://discord.com/login");
    assert.ok(lookup, "the build lookup is pending");

    let bootstrap;
    ctx.request("GET", "/bootstrap", null, (status, data) => { bootstrap = data; }, 20000);
    assert.equal(env.gwOpened.length, 1);
    ctx.gwOpened();
    ctx.gwClosed(1009, "message too big to deliver");
    env.flush();
    assert.match(bootstrap.stopped, /too big/);

    lookup.cb(200, '<script src="/assets/sentry.ab12cd.js"></script>');
    env.calls.find((r) => r.url === "https://static.discord.com/assets/sentry.ab12cd.js")
        .cb(200, 'x={buildNumber:"512345",y:1}');
    env.flush();
    assert.equal(env.kv.build, "512345", "the lookup still updates the build number");
    assert.equal(env.gwOpened.length, 1, "the lookup must not reconnect the halted gateway");
    ctx.request("GET", "/health", null, (status, data) => {
        assert.equal(data.stopped, bootstrap.stopped);
    });
    env.flush();

    ctx.request("GET", "/bootstrap", null, () => {}, 20000);
    assert.equal(env.gwOpened.length, 2, "another bootstrap can still retry");
});

test("stopping the gateway when its socket reports closed at once schedules no reconnect", () => {
    const d = boot();
    const { env, ctx } = d;
    env.gw.close = (code) => { env.gwClosedWith.push(code); ctx.gwClosed(code, ""); };
    ctx.gwStop();
    env.advance(10 * 60 * 1000);
    assert.equal(env.gwOpened.length, 1, "a deliberate stop must not reconnect");
});

test("logout: needs confirm, revokes the token at Discord, forgets everything", () => {
    const d = boot();
    assert.equal(d.run("POST", "/logout", {}).status, 400);
    const r = d.run("POST", "/logout", { confirm: "yes" });
    assert.equal(r.data.signed_in, false);
    const call = d.env.calls.find((c) => /auth\/logout$/.test(c.url));
    assert.equal(call.headers.Authorization, TOKEN);
    assert.equal(d.env.kv.token, undefined);
    assert.equal(d.env.kv.account_id, undefined);
    assert.ok(d.env.gwClosedWith.includes(1000));
    assert.equal(d.run("GET", "/bootstrap").data.guilds.length, 0);
});

test("unknown routes and signed-out sends", () => {
    const d = boot({ signedIn: false });
    assert.equal(d.run("GET", "/nope").status, 404);
    assert.equal(d.run("POST", "/messages", { channel: GENERAL, content: "x" }).status, 409);
    const h = d.run("GET", "/health").data;
    assert.equal(h.app, "symrelay");
    assert.equal(h.direct, true);
});

// ---------------------------------------------------------------- review regressions

test("history does not reinsert a message deleted while the fetch was in flight", () => {
    const d = boot();
    const id = snow(Date.UTC(2026, 11, 3, 13), 1);
    const pending = d.req("GET", "/messages?channel=" + GENERAL);
    const call = d.env.calls.find((c) => /\/channels\/\d+\/messages\?limit=50$/.test(c.url));
    assert.ok(call, "history request reached Discord");
    d.dispatch("MESSAGE_DELETE", { channel_id: GENERAL, id: id });
    call.cb(200, JSON.stringify([msg(id, GENERAL, ALICE, "gone before it landed")]));
    d.env.advance(20);
    assert.equal(pending.done, true);
    assert.deepEqual(pending.data.messages, []);
});

test("gateway frames from a stopped session are ignored", () => {
    const d = boot();
    d.ctx.shutdown();
    d.dispatch("READY", readyPayload({ user: { id: "100000000000000099", username: "other" } }));
    assert.equal(d.ctx.me.id, ME, "stale READY did not replace the account");
});

test("logout resets the event log so a stale cursor gets reset, not old messages", () => {
    const d = boot();
    const b = d.run("GET", "/bootstrap").data;
    d.run("POST", "/logout", { confirm: "yes" });
    const poll = d.run("GET", "/events?since=" + b.seq + "&epoch=" + b.epoch + "&timeout=0");
    assert.equal(poll.data.reset, true);
    assert.deepEqual(poll.data.events, []);
});

test("GUILD_CREATE without members fetches our roles before building the tree", () => {
    const gid = "200000000000000099", cid = "300000000000000099";
    const deleted = "300000000000000098";
    let reply;
    const d = boot({ routes: [(r) => {
        if (r.url.endsWith("/users/@me/guilds/" + gid + "/member")) reply = r.cb;
    }] });
    d.dispatch("GUILD_CREATE", {
        id: gid,
        properties: { name: "New Server", owner_id: BOB },
        roles: [
            { id: gid, name: "@everyone", permissions: String(1024 | 65536), position: 0, color: 0 },
            { id: ROLE_STAFF, name: "Staff", permissions: "0", position: 3, color: 0 },
        ],
        channels: [{ id: deleted, type: 0, name: "deleted" }, {
            id: cid, type: 0, name: "staff-only", position: 0,
            permission_overwrites: [
                { id: gid, type: 0, allow: "0", deny: "1024" },
                { id: ROLE_STAFF, type: 0, allow: "1024", deny: "0" },
            ],
        }],
    });
    assert.equal(d.run("GET", "/bootstrap").data.guilds.some((g) => g.id === gid), false,
                 "tree waits for our member/roles");
    assert.ok(reply, "the member request is pending");
    d.dispatch("CHANNEL_DELETE", { id: deleted, guild_id: gid });
    reply(200, JSON.stringify({ user: { id: ME }, roles: [ROLE_STAFF] }));
    const g = d.run("GET", "/bootstrap").data.guilds.find((x) => x.id === gid);
    assert.ok(g, "guild arrives after the role fetch");
    assert.deepEqual(g.channels.map((c) => c.name), ["staff-only"]);
});

test("a repeated GUILD_CREATE refreshes known guild metadata and channel permissions", () => {
    const gid = "200000000000000098", one = "300000000000000097", two = "300000000000000096";
    const pending = [];
    const d = boot({ routes: [(r) => {
        if (r.url.endsWith("/users/@me/guilds/" + gid + "/member")) pending.push(r.cb);
    }] });
    const frame = (channels, name, perms) => ({
        id: gid,
        properties: { name },
        roles: [{ id: gid, name: "@everyone", permissions: String(perms), position: 0, color: 0 }],
        channels: channels,
    });
    d.dispatch("GUILD_CREATE", frame([{ id: one, type: 0, name: "one" }], "Known Server", 1024 | 65536));
    assert.equal(pending.length, 1, "roles are fetched for the first create");
    pending.shift()(403, JSON.stringify({ message: "no member" }));
    let g = d.run("GET", "/bootstrap").data.guilds.find((x) => x.id === gid);
    assert.deepEqual(g.channels.map((c) => c.name), ["one"]);

    // The updated role loses View Channel; only the new channel grants it explicitly.
    d.dispatch("GUILD_CREATE", frame([{
        id: two, type: 0, name: "two",
        permission_overwrites: [{ id: gid, type: 0, allow: "1024", deny: "0" }],
    }], "Renamed Server", 65536));
    g = d.run("GET", "/bootstrap").data.guilds.find((x) => x.id === gid);
    assert.deepEqual(g.channels.map((c) => c.name), ["two"], "updated permissions apply before the fetch");
    assert.equal(g.name, "Renamed Server");
    assert.equal(pending.length, 1);
    pending.shift()(403, JSON.stringify({ message: "no member" }));
    g = d.run("GET", "/bootstrap").data.guilds.find((x) => x.id === gid);
    assert.deepEqual(g.channels.map((c) => c.name), ["two"], "updated permissions survive a failed fetch");
});

test("a deleted channel is dropped from the gateway subscription", () => {
    const d = boot();
    d.req("GET", "/messages?channel=" + GENERAL);   // subscribes before the history request
    assert.deepEqual(d.env.gwSent.filter((p) => p.op === 37).pop().d.subscriptions[GUILD].channels[GENERAL],
                     [[0, 99]]);
    d.dispatch("CHANNEL_DELETE", { id: GENERAL, guild_id: GUILD });
    d.dispatch("GUILD_CREATE", {
        id: GUILD,
        properties: { name: "Test Server" },
        roles: readyPayload().guilds[0].roles,
        channels: [],
    });
    const sub = d.env.gwSent.filter((p) => p.op === 37).pop().d.subscriptions[GUILD];
    assert.ok(!sub.channels || !sub.channels[GENERAL], "no subscription for the deleted channel");
});

test("full history pages still indicate older history after a racing delete", () => {
    const d = boot();
    const start = Date.UTC(2026, 11, 3, 13);
    const path = "/messages?channel=" + GENERAL;
    for (const [time, before] of [[start, ""], [start - 1000, "&before=" + snow(start, 0)]]) {
        const page = Array.from({ length: 50 }, (_, i) => msg(snow(time, i), GENERAL, ALICE, "history"));
        const pending = d.req("GET", path + before);
        const call = d.env.calls.at(-1);
        assert.ok(call.url.includes("/messages?limit=50"));
        d.dispatch("MESSAGE_DELETE", { channel_id: GENERAL, id: page[49].id });
        call.cb(200, JSON.stringify(page.reverse()));
        d.env.flush();
        assert.equal(pending.data.messages.length, 49);
        assert.equal(pending.data.messages.some((m) => m.id === snow(time, 49)), false);
        assert.equal(pending.data.more_before, true);
    }
});

test("event epochs work without entropy and gateway identity waits for valid UUIDs", () => {
    let entropy = "";
    const d = boot({ ready: false, randomHex: () => entropy });
    const firstEpoch = d.run("GET", "/health").data.epoch;
    assert.ok(firstEpoch);
    assert.equal(d.env.gwOpened.length, 0);
    entropy = "z".repeat(32);
    d.env.advance(1000);
    assert.equal(d.env.gwOpened.length, 0);
    entropy = "ab".repeat(16);
    d.env.advance(1000);
    assert.equal(d.env.gwOpened.length, 1);
    d.ctx.gwOpened();
    d.gwFrame({ op: 10, d: { heartbeat_interval: 41250 } });
    const identify = d.env.gwSent.find((p) => p.op === 2);
    for (const key of ["client_launch_id", "client_heartbeat_session_id"])
        assert.match(identify.d.properties[key], /^[a-f0-9]{8}-[a-f0-9]{4}-4[a-f0-9]{3}-[89ab][a-f0-9]{3}-[a-f0-9]{12}$/);
    d.dispatch("READY", readyPayload());
    assert.equal(d.run("GET", "/bootstrap").data.epoch, firstEpoch);
    entropy = "";
    d.run("POST", "/logout", { confirm: "yes" });
    const nextEpoch = d.run("GET", "/bootstrap").data.epoch;
    assert.ok(nextEpoch);
    assert.notEqual(nextEpoch, firstEpoch);
});

// ---------------------------------------------------------------- reactions, edit, delete

function withMessages(routes) {
    const theirs = snow(Date.UTC(2026, 11, 3, 11, 58), 1);
    const mine = snow(Date.UTC(2026, 11, 3, 11, 59), 1);
    const raw = [
        msg(mine, GENERAL, ME, "my typo", { guild_id: GUILD }),
        msg(theirs, GENERAL, ALICE, "hello", {
            guild_id: GUILD,
            reactions: [{ emoji: { id: null, name: "\u{1F44D}" }, count: 2, me: false },
                        { emoji: { id: "777", name: "pepe" }, count: 1, me: true }],
        }),
    ];
    const history = (r) => r.method === "GET" && r.url.indexOf("/channels/" + GENERAL + "/messages?") >= 0 ? [200, raw] : undefined;
    const d = boot({ routes: (routes || []).concat([history]) });
    d.run("GET", "/messages?channel=" + GENERAL);   // the channel's history, as when it's opened
    return { d, theirs, mine };
}

function channelEvents(d) {
    return d.run("GET", "/events?since=0&epoch=" + d.run("GET", "/health").data.epoch + "&channel=" + GENERAL + "&timeout=0").data.events;
}

function lastEdit(d, id) {
    const ev = channelEvents(d);
    const edits = ev.filter((e) => e.type === "edit" && e.message.id === id);
    return edits.length ? edits[edits.length - 1].message : null;
}

test("reactions: rendered from Discord, kept in step by gateway events", () => {
    const { d, theirs } = withMessages();
    const first = d.run("GET", "/messages?channel=" + GENERAL).data.messages.find((m) => m.id === theirs);
    assert.deepEqual(first.reactions, [
        { key: "\u{1F44D}", label: ":thumbs_up:", n: 2, me: false },
        { key: "pepe:777", label: ":pepe:", n: 1, me: true },
    ]);
    const ev = (t, user, emoji) => d.dispatch(t, { user_id: user, channel_id: GENERAL, message_id: theirs, guild_id: GUILD, emoji });
    ev("MESSAGE_REACTION_ADD", ME, { id: null, name: "\u{1F44D}" });
    ev("MESSAGE_REACTION_ADD", ME, { id: null, name: "\u{1F44D}" });      // our echo, twice: counted once
    ev("MESSAGE_REACTION_ADD", BOB, { id: null, name: "❤️" });
    let m = lastEdit(d, theirs);
    assert.deepEqual(m.reactions.map((r) => [r.label, r.n, r.me]),
                     [[":thumbs_up:", 3, true], [":pepe:", 1, true], [":red_heart:", 1, false]]);
    assert.equal(m.edited, false, "a reaction is not an edit");
    ev("MESSAGE_REACTION_REMOVE", ME, { id: "777", name: "pepe" });
    d.dispatch("MESSAGE_REACTION_REMOVE_EMOJI", { channel_id: GENERAL, message_id: theirs, emoji: { id: null, name: "❤️" } });
    m = lastEdit(d, theirs);
    assert.deepEqual(m.reactions.map((r) => [r.key, r.n, r.me]), [["\u{1F44D}", 3, true]]);
    d.dispatch("MESSAGE_REACTION_REMOVE_ALL", { channel_id: GENERAL, message_id: theirs });
    assert.deepEqual(lastEdit(d, theirs).reactions, []);
    // a message we don't hold is left alone (no event, no crash)
    d.dispatch("MESSAGE_REACTION_ADD", { user_id: BOB, channel_id: GENERAL, message_id: "1", emoji: { id: null, name: "x" } });
    assert.equal(lastEdit(d, "1"), null);
});

test("react: PUT/DELETE on @me with the emoji encoded, validated", () => {
    const { d, theirs } = withMessages([(r) => /\/reactions\//.test(r.url) ? [204, ""] : undefined]);
    assert.equal(d.run("POST", "/react", { channel: GENERAL, message: theirs, emoji: "\u{1F44D}" }).status, 200);
    assert.equal(d.run("POST", "/react", { channel: GENERAL, message: theirs, emoji: "pepe:777", on: false }).status, 200);
    const calls = d.env.calls.filter((c) => /\/reactions\//.test(c.url));
    assert.equal(calls[0].method, "PUT");
    assert.match(calls[0].url, /\/channels\/300000000000000001\/messages\/\d+\/reactions\/%F0%9F%91%8D\/@me\?/);
    assert.equal(calls[1].method, "DELETE");
    assert.match(calls[1].url, /\/reactions\/pepe%3A777\/@me\?/);
    for (const bad of ["", "../../users/@me", "a/b", "x".repeat(40), "name:notanid", "%2e%2e"])
        assert.equal(d.run("POST", "/react", { channel: GENERAL, message: theirs, emoji: bad }).status, 400, bad);
    assert.equal(d.run("POST", "/react", { channel: GENERAL, message: "1", emoji: "\u{1F44D}" }).status, 404);
    assert.equal(d.env.calls.filter((c) => /\/reactions\//.test(c.url)).length, 2, "refused ones never reach Discord");
});

test("custom reactions match by ID across missing and changed names", () => {
    const { d, theirs } = withMessages();
    const event = (type, name) => d.dispatch(type, {
        user_id: BOB, channel_id: GENERAL, message_id: theirs, emoji: { id: "777", name },
    });
    event("MESSAGE_REACTION_ADD", "renamed");
    assert.deepEqual(lastEdit(d, theirs).reactions[1], { key: "renamed:777", label: ":renamed:", n: 2, me: true });
    event("MESSAGE_REACTION_REMOVE", null);
    assert.deepEqual(lastEdit(d, theirs).reactions[1], { key: "renamed:777", label: ":renamed:", n: 1, me: true });
    event("MESSAGE_REACTION_REMOVE_EMOJI", "another_name");
    assert.deepEqual(lastEdit(d, theirs).reactions.map((r) => r.key), ["👍"]);
});

test("history refreshes overlapping reactions without replaying deltas", () => {
    const d = boot();
    const id = snow(Date.UTC(2026, 11, 3, 13), 1);
    const other = snow(Date.UTC(2026, 11, 3, 13), 2);
    const path = "/messages?channel=" + GENERAL;
    const pending = d.req("GET", path);
    const page = d.env.calls.at(-1);
    const emoji = { id: null, name: "👍" };
    const snapshot = (count) => msg(id, GENERAL, ALICE, "first", { reactions: [{ emoji, count, me: false }] });
    const react = (type) => d.dispatch(type, { channel_id: GENERAL, message_id: id, user_id: BOB, emoji });
    react("MESSAGE_REACTION_ADD");
    // The page already contains the addition.
    page.cb(200, JSON.stringify([msg(other, GENERAL, ALICE, "second"), snapshot(2)]));
    const refresh = d.env.calls.at(-1);
    assert.ok(refresh.url.endsWith("/messages?limit=1&around=" + id));
    react("MESSAGE_REACTION_REMOVE");
    refresh.cb(200, JSON.stringify([snapshot(2)]));
    const retry = d.env.calls.at(-1);
    assert.notEqual(retry, refresh);
    assert.equal(retry.url, refresh.url);
    d.dispatch("MESSAGE_UPDATE", msg(id, GENERAL, ALICE, "edited while loading", { edited_timestamp: "2026-12-03T13:00:10Z" }));
    retry.cb(200, JSON.stringify([snapshot(1)]));
    d.env.flush();
    assert.deepEqual(pending.data.messages.map((m) => [m.id, m.reactions.map((r) => r.n)]), [[id, [1]], [other, []]]);
    assert.equal(pending.data.messages[0].text, "edited while loading");
    assert.deepEqual(d.run("GET", path).data.messages, pending.data.messages);
});

test("fresh READY rejects an around callback; RESUMED preserves it", () => {
    for (const event of ["READY", "RESUMED"]) {
        const d = boot();
        const id = snow(Date.UTC(2026, 11, 3, 13), 1);
        const pending = d.req("GET", "/messages?channel=" + GENERAL);
        const page = d.env.calls.at(-1);
        const raw = msg(id, GENERAL, ALICE, "snapshot");
        d.dispatch("MESSAGE_REACTION_REMOVE_ALL", { channel_id: GENERAL, message_id: id });
        page.cb(200, JSON.stringify([raw]));
        const refresh = d.env.calls.at(-1);
        assert.ok(refresh.url.endsWith("&around=" + id));
        d.dispatch(event, event === "READY" ? readyPayload() : {});
        refresh.cb(200, JSON.stringify([raw]));
        d.env.flush();
        if (event === "READY") {
            assert.equal(pending.data.error, "history_changed");
            assert.equal(d.ctx.store.latest(GENERAL, 50).length, 0);
        } else {
            assert.equal(pending.data.messages[0].id, id);
        }
    }
});


test("edit: only your own message, PATCH with mentions expanded, the phone sees it at once", () => {
    const { d, theirs, mine } = withMessages([(r) => r.method === "PATCH"
        ? [200, msg(mine, GENERAL, ME, r.body.content, { guild_id: GUILD, edited_timestamp: "2026-12-03T12:01:00+00:00" })]
        : undefined]);
    const r = d.run("POST", "/edit", { channel: GENERAL, message: mine, content: " fixed, @alice " });
    assert.equal(r.status, 200);
    const patch = d.env.calls.find((c) => c.method === "PATCH");
    assert.match(patch.url, new RegExp("/channels/" + GENERAL + "/messages/" + mine + "$"));
    assert.equal(patch.body.content, "fixed, <@" + ALICE + ">");
    assert.deepEqual(patch.body.allowed_mentions, { parse: ["users"], replied_user: false });
    assert.equal(r.data.message.edited, true);
    assert.equal(lastEdit(d, mine).text, "fixed, @Alice");
    const other = d.run("POST", "/edit", { channel: GENERAL, message: theirs, content: "x" });
    assert.deepEqual([other.status, other.data.error], [403, "not_yours"]);
    assert.equal(d.run("POST", "/edit", { channel: GENERAL, message: mine, content: "  " }).data.error, "empty_message");
    assert.equal(d.run("POST", "/edit", { channel: GENERAL, content: "x" }).status, 400);
    assert.equal(d.env.calls.filter((c) => c.method === "PATCH").length, 1);
});

test("edit keeps reactions received while the PATCH was pending", () => {
    const { d, mine } = withMessages();
    const pending = d.req("POST", "/edit", { channel: GENERAL, message: mine, content: "fixed" });
    const patch = d.env.calls.at(-1);
    assert.equal(patch.method, "PATCH");
    d.dispatch("MESSAGE_REACTION_ADD", {
        channel_id: GENERAL, message_id: mine, user_id: BOB, emoji: { id: null, name: "👍" },
    });
    patch.cb(200, JSON.stringify(msg(mine, GENERAL, ME, "fixed", { reactions: [] })));
    d.env.flush();
    const updated = lastEdit(d, mine);
    assert.equal(updated.text, "fixed");
    assert.deepEqual(updated.reactions, [{ key: "👍", label: ":thumbs_up:", n: 1, me: false }]);
    assert.deepEqual(pending.data.message, updated);
});

test("delete: only your own message; gone from history and the event log; 404 counts as done", () => {
    let status = 204;
    const { d, theirs, mine } = withMessages([(r) => r.method === "DELETE" ? [status, status === 404 ? { message: "Unknown Message" } : ""] : undefined]);
    assert.equal(d.run("POST", "/delete", { channel: GENERAL, message: theirs }).status, 403);
    assert.equal(d.run("POST", "/delete", { channel: GENERAL, message: mine }).status, 200);
    const del = d.env.calls.find((c) => c.method === "DELETE");
    assert.match(del.url, new RegExp("/messages/" + mine + "$"));
    assert.ok(!d.run("GET", "/messages?channel=" + GENERAL).data.messages.some((m) => m.id === mine));
    assert.ok(channelEvents(d).some((e) => e.type === "del" && e.id === mine));
    // already gone at Discord: still a success here
    const again = withMessages([(r) => r.method === "DELETE" ? [404, { message: "Unknown Message" }] : undefined]);
    assert.equal(again.d.run("POST", "/delete", { channel: GENERAL, message: again.mine }).status, 200);
});

test("send/edit turn :shortcodes: into emoji like the relay; your own messages carry editable raw", { skip: !fs.existsSync(PY) && "relay venv missing" }, () => {
    const d = boot();
    const samples = [":thumbs_up: hi 12:30:45 :nope:", ":red_heart: :keycap_#: :grinning_face: ::", "no colons", ":smiling_face: :family_man_woman_girl:"];
    const py = spawnSync(PY, ["-c", "import sys,json,emoji;print(json.dumps([emoji.emojize(s) for s in json.load(sys.stdin)]))"],
                         { input: JSON.stringify(samples), encoding: "utf8" });
    assert.equal(py.status, 0, py.stderr);
    assert.deepEqual(samples.map((s) => d.ctx.emojize(s)), JSON.parse(py.stdout));
    let posted = null;
    d.env.routes.push((r) => r.method === "POST" && /\/messages$/.test(r.url)
        ? (posted = r.body.content, [200, msg(snow(Date.UTC(2026, 11, 3, 12), 9), GENERAL, ME, r.body.content, { guild_id: GUILD })])
        : undefined);
    const r = d.run("POST", "/messages", { channel: GENERAL, content: ":thumbs_up: <@" + ALICE + "> :red_heart:" });
    assert.equal(posted, "\u{1F44D} <@" + ALICE + "> ❤️");
    assert.equal(r.data.message.raw, ":thumbs_up: <@" + ALICE + "> :red_heart:", "edit box gets the real content");
    const theirs = d.ctx.renderMsg(msg("5", GENERAL, ALICE, "\u{1F44D}", { guild_id: GUILD }));
    assert.equal(theirs.raw, undefined);
});

test("an edit that doesn't carry reactions keeps them; one that does replaces them", () => {
    const { d, theirs } = withMessages();
    const base = msg(theirs, GENERAL, ALICE, "hello (edited)", { guild_id: GUILD, edited_timestamp: "2026-12-03T12:05:00+00:00" });
    delete base.reactions;
    d.dispatch("MESSAGE_UPDATE", base);
    assert.deepEqual(lastEdit(d, theirs).reactions.map((r) => r.key), ["\u{1F44D}", "pepe:777"]);
    d.dispatch("MESSAGE_UPDATE", Object.assign({}, base, { reactions: [] }));
    assert.deepEqual(lastEdit(d, theirs).reactions, []);
});

// ---------------------------------------------------------------- status, mentions, pins

// discord_protos.PreloadedUserSettings with status "dnd" among other fields (made with Python)
const PROTO_DND = "CgIIDjIEYgIIAVofCgUKA2RuZBISCgdicmIg4piVIQCyMvKaAQAAGgIIAWoCCAE=";

test("status: read from the settings proto, set like the official client, synced from other devices", () => {
    const d = boot({ readyExtra: { user_settings_proto: PROTO_DND } });
    const { env, ctx } = d;
    assert.equal(ctx.statusProto("idle"), "WggKBgoEaWRsZQ==");             // == Python's encoding
    assert.equal(ctx.statusFromProto("WggKBgoEaWRsZQ=="), "idle");
    assert.equal(ctx.statusFromProto("not base64 at all!!"), null);
    assert.equal(ctx.statusFromProto(""), null);
    const b = d.run("GET", "/bootstrap").data;
    assert.equal(b.me.status, "dnd");
    env.routes.push((r) => r.method === "PATCH" && r.url.endsWith("/users/@me/settings-proto/1") ? [200, { settings: "" }] : undefined);
    env.gwSent.length = 0;
    const r = d.run("POST", "/status", { status: "idle" });
    assert.equal(r.status, 200);
    assert.equal(r.data.status, "idle");
    const call = env.calls.find((c) => c.method === "PATCH");
    assert.deepEqual(call.body, { settings: "WggKBgoEaWRsZQ==" });
    assert.deepEqual(env.gwSent.filter((f) => f.op === 3).map((f) => f.d.status), ["idle"]);
    assert.equal(d.run("GET", "/health").data.me.status, "idle");
    d.dispatch("USER_SETTINGS_PROTO_UPDATE", { settings: { type: 1, proto: PROTO_DND }, partial: true });
    const ev = d.run("GET", "/events?since=" + b.seq + "&epoch=" + b.epoch + "&timeout=0").data.events;
    assert.deepEqual(ev.filter((e) => e.type === "presence").map((e) => e.status), ["idle", "dnd"]);
    const bad = d.run("POST", "/status", { status: "away" });
    assert.equal(bad.status, 400);
    assert.equal(bad.data.error, "bad_status");
});

test("account status wins whether its update beats or follows the PATCH", () => {
    for (const eventFirst of [true, false]) {
        const d = boot();
        const pending = d.req("POST", "/status", { status: "idle" });
        const patch = d.env.calls.at(-1);
        const update = () => d.dispatch("USER_SETTINGS_PROTO_UPDATE", {
            settings: { type: 1, proto: "Wg0KCwoJaW52aXNpYmxl" },
        });
        if (eventFirst) update();
        patch.cb(200, "{}");
        if (!eventFirst) update();
        d.env.flush();
        assert.equal(pending.data.status, eventFirst ? "invisible" : "idle");
        assert.equal(d.run("GET", "/health").data.me.status, "invisible");
        const sent = d.env.gwSent.filter((f) => f.op === 3).map((f) => f.d.status);
        assert.deepEqual(sent, eventFirst ? ["invisible"] : ["idle", "invisible"]);
    }
});

test("status: a failed save changes nothing", () => {
    const d = boot();
    d.env.routes.push((r) => r.method === "PATCH" ? [500, { message: "nope" }] : undefined);
    d.env.gwSent.length = 0;
    const r = d.run("POST", "/status", { status: "dnd" });
    assert.equal(r.status, 502);
    assert.equal(d.env.gwSent.filter((f) => f.op === 3).length, 0);
    assert.equal(d.run("GET", "/health").data.me.status, "online");
});

test("mentions inbox: only channels we show, with where they were posted", () => {
    const a = snow(Date.UTC(2026, 11, 3, 11), 1), b = snow(Date.UTC(2026, 11, 3, 10), 1), c = snow(Date.UTC(2026, 11, 3, 9), 1);
    const list = [
        msg(a, DM, ALICE, "psst"),
        msg(b, SECRET, BOB, "<@" + ME + "> hidden", { guild_id: GUILD }),
        msg(c, GENERAL, BOB, "<@" + ME + "> hi", { guild_id: GUILD, mentions: [{ id: ME, username: "me" }] }),
    ];
    const d = boot({ routes: [(r) => r.url.indexOf("/users/@me/mentions?") >= 0 ? [200, list] : undefined] });
    const r = d.run("GET", "/mentions?limit=3");
    assert.equal(r.status, 200);
    assert.deepEqual(r.data.messages.map((m) => [m.id, m.where]), [[a, "@Alice"], [c, "#general · Test Server"]]);
    assert.equal(r.data.more, true);
    assert.equal(r.data.next, c);
    assert.equal(r.data.messages[1].highlight, true);
    const url = d.env.calls.find((x) => x.url.indexOf("/mentions?") >= 0).url;
    assert.match(url, /limit=3&roles=true&everyone=true$/);
    d.run("GET", "/mentions?before=" + c + "&limit=500");
    assert.match(d.env.calls[d.env.calls.length - 1].url, new RegExp("limit=50&roles=true&everyone=true&before=" + c + "$"));
    assert.equal(d.run("GET", "/mentions?before=x").status, 400);
});

test("mentions inbox: `next` pages past pings in channels we don't show", () => {
    const a = snow(Date.UTC(2026, 11, 3, 11), 1), b = snow(Date.UTC(2026, 11, 3, 10), 1);
    const list = [msg(a, DM, ALICE, "psst"), msg(b, SECRET, BOB, "<@" + ME + "> hidden", { guild_id: GUILD })];
    const d = boot({ routes: [(r) => r.url.indexOf("/users/@me/mentions?") >= 0 ? [200, list] : undefined] });
    const r = d.run("GET", "/mentions?limit=2");
    assert.deepEqual(r.data.messages.map((m) => m.id), [a]);
    assert.equal(r.data.more, true);
    assert.equal(r.data.next, b);
});

test("pins: rendered newest first; unknown channel refused", () => {
    const p1 = snow(Date.UTC(2026, 11, 2), 1), p2 = snow(Date.UTC(2026, 11, 1), 1);
    const d = boot({ routes: [(r) => r.url.indexOf("/channels/" + GENERAL + "/messages/pins?limit=50") >= 0 ?
        [200, { items: [{ pinned_at: "x", message: msg(p1, GENERAL, BOB, "rules", { guild_id: GUILD }) },
                        { pinned_at: "y", message: msg(p2, GENERAL, ALICE, "faq", { guild_id: GUILD }) }],
                has_more: false }] : undefined] });
    const r = d.run("GET", "/pins?channel=" + GENERAL);
    assert.equal(r.status, 200);
    assert.equal(r.data.channel, GENERAL);
    assert.deepEqual(r.data.messages.map((m) => m.text), ["rules", "faq"]);
    assert.equal(d.run("GET", "/pins?channel=" + SECRET).status, 404);
    assert.equal(d.run("GET", "/pins").status, 400);
});

test("forward: Discord's message reference type 1, nonce de-duplication, refusals", () => {
    let n = 0;
    const d = boot({ routes: [(r) => {
        const m = /\/channels\/(\d+)\/messages$/.exec(r.url);
        if (m && r.method === "POST") {
            n++;
            if (r.body.message_reference.message_id === "999") return [404, { code: 10008, message: "Unknown Message" }];
            return [200, msg(snow(Date.UTC(2026, 11, 3, 12), 200 + n), m[1], ME, "", {
                nonce: r.body.nonce, message_reference: Object.assign({}, r.body.message_reference),
                message_snapshots: [{ message: { content: "hello **there**", attachments: [], embeds: [] } }] })];
        }
    }] });
    const src = snow(Date.UTC(2026, 11, 3, 11), 1);
    const r = d.run("POST", "/forward", { channel: GENERAL, message: src, to: DM, nonce: "f1" });
    assert.equal(r.status, 200);
    const sent = d.env.calls.filter((c) => c.method === "POST" && /messages$/.test(c.url));
    assert.ok(sent[0].url.indexOf("/channels/" + DM + "/messages") >= 0);
    assert.deepEqual(sent[0].body.message_reference,
        { type: 1, message_id: src, channel_id: GENERAL, fail_if_not_exists: true, guild_id: GUILD });
    assert.equal(sent[0].body.content, "");
    assert.equal(sent[0].body.enforce_nonce, true);
    const m = r.data.message;
    assert.equal(m.text, "hello **there**");
    assert.equal(m.html, '<font color="#949ba4"><i>Forwarded</i></font><br>hello <b>there</b>');
    assert.equal(m.raw, undefined, "a forward can't be edited");
    assert.equal(m.reply, null);
    const again = d.run("POST", "/forward", { channel: GENERAL, message: src, to: DM, nonce: "f1" });
    assert.equal(again.data.message.id, m.id);
    assert.equal(n, 1);
    assert.equal(d.run("POST", "/forward", { channel: GENERAL, message: "999", to: DM }).status, 404);
    assert.equal(d.run("POST", "/forward", { channel: GENERAL, message: src, to: SECRET }).status, 404);
    assert.equal(d.run("POST", "/forward", { channel: GENERAL, message: src }).status, 400);
});

test("forward: pending retries share a refusal and can retry with the same nonce", () => {
    const d = boot();
    const source = snow(Date.UTC(2026, 11, 3, 11), 1);
    const body = { channel: DM, message: source, to: GENERAL, nonce: "dm-forward" };
    const request = () => d.req("POST", "/forward", body);
    const posts = () => d.env.calls.filter((r) => r.method === "POST" && r.url.endsWith("/messages"));
    const first = request(), duplicate = request();
    d.env.flush();
    assert.equal(first.done, false);
    assert.equal(duplicate.done, false);
    assert.equal(posts().length, 1);
    assert.deepEqual(posts()[0].body.message_reference,
        { type: 1, message_id: source, channel_id: DM, fail_if_not_exists: true });

    posts()[0].cb(403, JSON.stringify({ message: "Missing permissions" }));
    d.env.flush();
    for (const r of [first, duplicate]) {
        assert.equal(r.status, 403);
        assert.equal(r.data.error, "forbidden");
    }

    const retry = request();
    d.env.flush();
    assert.equal(posts().length, 2);
    const id = snow(d.env.t, 1);
    posts()[1].cb(200, JSON.stringify(msg(id, GENERAL, ME, "", {
        guild_id: GUILD,
        message_reference: posts()[1].body.message_reference,
        message_snapshots: [{ message: { content: "from a DM" } }],
    })));
    d.env.flush();
    assert.equal(retry.status, 200);
    assert.equal(retry.data.message.id, id);
    assert.equal(retry.data.message.text, "from a DM");
});

test("forward: shares the message send budget without charging for nonce replays", () => {
    let sent = 0;
    const d = boot({ routes: [(r) => {
        if (r.method === "POST" && r.url.endsWith("/messages"))
            return [200, msg(snow(Date.UTC(2026, 11, 3, 12), ++sent), GENERAL, ME, r.body.content)];
    }] });
    const body = { channel: DM, message: "123", to: GENERAL, nonce: "forward-limit" };
    const original = d.run("POST", "/forward", body);
    assert.equal(original.status, 200);
    for (let i = 0; i < 3; i++)
        assert.equal(d.run("POST", "/messages", { channel: GENERAL, content: "regular send" }).status, 200);

    const replay = d.run("POST", "/forward", body);
    assert.equal(replay.status, 200);
    assert.deepEqual(replay.data, original.data);
    const limited = d.run("POST", "/forward", { ...body, nonce: "fresh-forward" });
    assert.equal(limited.status, 429);
    assert.equal(limited.data.error, "rate_limited");
    assert.ok(limited.data.retry_after > 0);
    assert.equal(sent, 4);
});

test("typing/react/delete share the send bucket with sends (relay parity)", () => {
    let n = 0;
    const { d, mine, theirs } = withMessages([
        (r) => /\/(typing|reactions)/.test(r.url) ? [204, ""] : undefined,
        (r) => r.method === "POST" && /\/messages$/.test(r.url)
            ? [200, msg(snow(Date.UTC(2026, 11, 3, 12), 100 + (++n)), GENERAL, ME, r.body.content, { nonce: r.body.nonce })]
            : undefined,
        (r) => r.method === "DELETE" && /\/messages\//.test(r.url) ? [204, ""] : undefined,
    ]);
    // spend the burst of 4 on sends
    for (let i = 0; i < 4; i++)
        assert.equal(d.run("POST", "/messages", { channel: GENERAL, content: "x", nonce: "b" + i }).status, 200);
    for (const [path, body] of [
        ["/typing", { channel: GENERAL }],
        ["/react", { channel: GENERAL, message: theirs, emoji: "\u{1F44D}" }],
        ["/delete", { channel: GENERAL, message: mine }],
    ]) {
        const r = d.run("POST", path, body);
        assert.equal(r.status, 429, path);
        assert.equal(r.data.error, "rate_limited", path);
        assert.ok(r.data.retry_after > 0, path);
    }
    // after the bucket refills, they go through again
    d.env.advance(1600);
    assert.equal(d.run("POST", "/typing", { channel: GENERAL }).status, 200);
});

test("forward: renders a GIF-only snapshot with a label and without a reply preview", () => {
    const { ctx } = boot();
    const link = "https://cdn.discordapp.com/attachments/1/2/loop.gif";
    const original = msg(snow(Date.UTC(2026, 11, 3, 11), 1), DM, ALICE, "original");
    const payload = msg(snow(Date.UTC(2026, 11, 3, 12), 1), GENERAL, ME, "outer text", {
        guild_id: GUILD,
        message_reference: { type: 1, message_id: original.id, channel_id: DM },
        referenced_message: original,
        message_snapshots: [{ message: { content: link, embeds: [{ type: "gifv", url: link }] } }],
    });
    // Parse the payload in the VM, as the gateway does, so its arrays belong to that realm.
    const rendered = vm.runInContext("renderMsg(" + JSON.stringify(payload) + ")", ctx);
    assert.equal(rendered.text, "");
    assert.equal(rendered.html, '<font color="#949ba4"><i>Forwarded</i></font>');
    assert.equal(new URL(rendered.gif.src, "http://relay.test").searchParams.get("u"), link);
    assert.equal(rendered.reply, null);
    assert.equal(rendered.raw, undefined);
});

test("forwarded label matches relay/symrelay/render.py forwarded_html", { skip: !fs.existsSync(PY) && "relay venv missing" }, () => {
    const code = "import json,sys; from symrelay.render import forwarded_html; print(json.dumps([forwarded_html(s) for s in json.load(sys.stdin)]))";
    const inputs = ["", "hi <b>x</b>"];
    const py = spawnSync(PY, ["-c", code], { input: JSON.stringify(inputs), cwd: path.join(ROOT, "relay") });
    assert.equal(py.status, 0, String(py.stderr));
    const { ctx } = load();
    assert.deepEqual(inputs.map((s) => ctx.forwardedHtml(s)), JSON.parse(String(py.stdout)));
});

const RAW_EMOJIS = [
    { name: "zeta", id: "900000000000000003", animated: true },
    { name: "Alpha", id: "900000000000000002" },
    { name: "alpha", id: "900000000000000001", available: true },
    { name: "gone", id: "900000000000000004", available: false },
    { name: "bad name", id: "900000000000000005" },
    { name: "\u00e4\u00e4", id: "900000000000000006" },
    { name: "noid" },
    { name: "x".repeat(33), id: "900000000000000007" },
];

test("emojis: the server's own, sorted, DMs empty, unknown channel refused", () => {
    const d = boot({ routes: [(r) => r.url.indexOf("/guilds/" + GUILD + "/emojis") >= 0 ? [200, RAW_EMOJIS] : undefined] });
    const r = d.run("GET", "/emojis?channel=" + GENERAL);
    assert.equal(r.status, 200);
    assert.equal(r.data.channel, GENERAL);
    assert.deepEqual(r.data.emojis.map((e) => e.key), ["Alpha:900000000000000002", "alpha:900000000000000001", "zeta:900000000000000003"]);
    assert.deepEqual(r.data.emojis[2], { key: "zeta:900000000000000003", label: ":zeta:", animated: true });
    assert.deepEqual(d.run("GET", "/emojis?channel=" + DM).data.emojis, []);
    assert.equal(d.run("GET", "/emojis?channel=" + SECRET).status, 404);
    assert.equal(d.run("GET", "/emojis").status, 400);
});

test("emojis: a DM skips the guild lookup and a Discord failure is returned", () => {
    const d = boot({ routes: [(r) => r.url.endsWith("/guilds/" + GUILD + "/emojis")
        ? [503, { message: "Unavailable" }] : undefined] });
    assert.deepEqual(d.run("GET", "/emojis?channel=" + DM).data, { channel: DM, emojis: [] });
    assert.equal(d.env.calls.filter((r) => r.url.endsWith("/emojis")).length, 0);
    const result = d.run("GET", "/emojis?channel=" + GENERAL);
    assert.equal(result.status, 502);
    assert.equal(result.data.error, "discord_error");
});

test("emojis: sorts and filters the full list before applying the 500 item cap", () => {
    const boundary = { name: "A".repeat(32), id: "1".repeat(20), animated: true };
    const raw = Array.from({ length: 501 }, (_, i) => {
        const n = 500 - i;
        return { name: "emoji_" + String(n).padStart(3, "0"), id: n + 1 };
    });
    raw.push(boundary, { name: "A".repeat(33), id: "1" }, { name: "another", id: "1".repeat(21) });
    const d = boot({ routes: [(r) => r.url.endsWith("/guilds/" + GUILD + "/emojis") ? [200, raw] : undefined] });
    const result = d.run("GET", "/emojis?channel=" + GENERAL);
    assert.equal(result.status, 200);
    assert.deepEqual(result.data.emojis[0],
        { key: boundary.name + ":" + boundary.id, label: ":" + boundary.name + ":", animated: true });
    assert.deepEqual(result.data.emojis.slice(1).map((e) => e.key),
        Array.from({ length: 499 }, (_, i) => "emoji_" + String(i).padStart(3, "0") + ":" + (i + 1)));
});

test("emojis match relay/symrelay/render.py emoji_choices", { skip: !fs.existsSync(PY) && "relay venv missing" }, () => {
    const code = "import json,sys; from symrelay.render import emoji_choices; print(json.dumps(emoji_choices(json.load(sys.stdin))))";
    const py = spawnSync(PY, ["-c", code], { input: JSON.stringify(RAW_EMOJIS), cwd: path.join(ROOT, "relay") });
    assert.equal(py.status, 0, String(py.stderr));
    const { ctx } = load();
    assert.deepEqual(JSON.parse(JSON.stringify(vm.runInContext("emojiChoices(" + JSON.stringify(RAW_EMOJIS) + ")", ctx))), JSON.parse(String(py.stdout)));
});

test("photo: multipart create-message with payload_json, nonce de-duplication, refusals", () => {
    const d = boot();
    const { env } = d;
    const uploads = [];
    const id = snow(Date.UTC(2026, 11, 3, 12, 5), 1);
    env.upload = (url, headers, fields, fileField, p, cb) => {
        uploads.push({ url, headers, fields, fileField, path: p, cb });
    };
    const body = { channel: GENERAL, content: "look :fire:", nonce: "n1", reply_to: "123", path: "E:/Images/a.JPG" };
    const r = d.req("POST", "/upload", body);
    const r2 = d.req("POST", "/upload", body);          // a retry while the first is in flight
    env.flush();
    assert.equal(uploads.length, 1, "one upload for one nonce");
    const u = uploads[0];
    assert.equal(u.url, "https://discord.com/api/v9/channels/" + GENERAL + "/messages");
    assert.equal(u.fileField, "files[0]");
    assert.equal(u.path, "E:/Images/a.JPG");
    assert.equal(u.headers.Authorization, TOKEN);
    assert.equal(u.headers["Content-Type"], undefined, "native sets the multipart content type");
    const payload = JSON.parse(u.fields.payload_json);
    assert.equal(payload.content, "look \u{1F525}");
    assert.equal(payload.nonce, "n1");
    assert.equal(payload.enforce_nonce, true);
    assert.deepEqual(payload.attachments, [{ id: "0", filename: "photo.jpg" }]);
    assert.deepEqual(payload.allowed_mentions, { parse: ["users"], replied_user: false });
    assert.equal(payload.message_reference.message_id, "123");
    u.cb(200, JSON.stringify(msg(id, GENERAL, ME, "look \u{1F525}", { guild_id: GUILD, nonce: "n1",
        attachments: [{ id: "9", filename: "photo.jpg", size: 1000, content_type: "image/jpeg", width: 640, height: 480,
                        url: "https://cdn.discordapp.com/attachments/1/9/photo.jpg", proxy_url: "https://media.discordapp.net/attachments/1/9/photo.jpg" }] })), null);
    env.advance(10);
    assert.equal(r.status, 200);
    assert.equal(r.data.message.id, id);
    assert.equal(r.data.message.attachments[0].image, true);
    assert.equal(r2.status, 200);
    assert.equal(r2.data.message.id, id);

    // a picture the phone can't read: a clear error, nothing retried
    const bad = d.req("POST", "/upload", Object.assign({}, body, { nonce: "n2" }));
    env.flush();
    uploads[1].cb(0, '{"error":"bad_photo","detail":"That file isn\'t a JPEG or PNG picture."}', null);
    env.advance(10);
    assert.equal(bad.status, 400);
    assert.equal(bad.data.error, "bad_photo");
    assert.match(bad.data.detail, /JPEG or PNG/);

    assert.equal(d.run("POST", "/upload", Object.assign({}, body, { nonce: "n3", path: "E:/notes.txt" })).data.error, "bad_photo");
    assert.equal(d.run("POST", "/upload", Object.assign({}, body, { nonce: "n4", channel: SECRET })).status, 404);
    assert.equal(uploads.length, 2);
    env.upload = undefined;
    assert.equal(d.run("POST", "/upload", Object.assign({}, body, { nonce: "n5" })).status, 501);
});

test("GIFs: same mapping as relay/symrelay/render.py", { skip: !fs.existsSync(PY) && "relay venv missing" }, () => {
    const { ctx } = load();
    const urls = [
        "https://media.tenor.com/k0X2Lc8gU6EAAAPo/cat-jam.mp4", "https://c.tenor.com/abcdefghijAAAAC/x.gif",
        "https://media1.giphy.com/media/v1.Y2lk/abc123/giphy.mp4", "https://i.giphy.com/media/Zz9/giphy.gif",
        "https://cdn.discordapp.com/attachments/1/2/a.GIF?ex=1", "https://media.discordapp.net/a.png",
        "https://example.com/a.gif", "", null
    ];
    const msgs = [
        { a: [{ filename: "a.gif", content_type: "image/gif", size: 1000, url: "https://cdn.discordapp.com/a.gif", width: 10, height: 5 }], e: [] },
        { a: [{ filename: "a.gif", size: 9e9, url: "https://cdn.discordapp.com/a.gif" }], e: [] },
        { a: [], e: [{ type: "gifv", url: "https://tenor.com/view/x-1", thumbnail: { url: "https://media.tenor.com/abcdefghijkAAAAe/x.png", proxy_url: "https://images-ext-1.discordapp.net/x.png", width: 4, height: 3 }, video: { url: "https://media.tenor.com/abcdefghijkAAAPo/x.mp4" } }] },
        { a: [], e: [{ type: "rich", title: "t" }] }
    ];
    const results = [
        { url: "https://tenor.com/view/x-1", title: "a cat", preview: "https://media.tenor.com/abcdefghijkAAAAe/x.png", src: "https://media.tenor.com/abcdefghijkAAAPo/x.mp4", gif_src: "https://media.tenor.com/abcdefghijkAAAAC/x.gif", width: 220, height: 160 },
        { url: "javascript:alert(1)", src: "x" }
    ];
    const js = {
        urls: urls.map((u) => ctx.gifUrl(u)),
        msgs: msgs.map((m) => ctx.messageGif(m.a, m.e)),
        results: results.map((r) => ctx.gifResult(r))
    };
    const script = [
        "import json, sys",
        "sys.path.insert(0, " + JSON.stringify(path.join(ROOT, "relay")) + ")",
        "from symrelay.render import gif_url, message_gif, gif_result",
        "d = json.load(sys.stdin)",
        "json.dump({'urls': [gif_url(u) for u in d['urls']], 'msgs': [message_gif(m['a'], m['e']) for m in d['msgs']],",
        "           'results': [gif_result(r) for r in d['results']]}, sys.stdout)"
    ].join("\n");
    const py = spawnSync(PY, ["-c", script], { input: JSON.stringify({ urls, msgs, results }), encoding: "utf8" });
    assert.equal(py.status, 0, py.stderr);
    assert.deepEqual(JSON.parse(JSON.stringify(js)), JSON.parse(py.stdout));
    assert.equal(ctx.imageUrl("/gif?s=200&u=" + encodeURIComponent("https://media.tenor.com/aAAAAM/x.gif")), "https://media.tenor.com/aAAAAM/x.gif");
    assert.equal(ctx.imageUrl("/gif?s=200&u=" + encodeURIComponent("https://evil.example/x.gif")), "");
});

test("voice messages: same mapping as relay/symrelay/render.py", { skip: !fs.existsSync(PY) && "relay venv missing" }, () => {
    const { ctx } = load();
    const wave = (bytes) => Buffer.from(bytes).toString("base64");
    const atts = [
        [{ filename: "voice-message.ogg", content_type: "audio/ogg", duration_secs: 2.5, url: "https://cdn.discordapp.com/x/voice-message.ogg", waveform: wave([0, 255, 3, 99, 200]) }],
        [{ filename: "voice-message.ogg", duration_secs: 7.49, url: "https://cdn.discordapp.com/x/v.ogg", waveform: wave(Array.from({ length: 256 }, (_, i) => i)) }],
        [{ filename: "v.m4a", content_type: "audio/mp4", url: "https://cdn.discordapp.com/v.m4a" }],
        [{ filename: "a.png", content_type: "image/png", url: "https://cdn.discordapp.com/a.png" }],
        [{ filename: "x.ogg", content_type: "audio/ogg", duration_secs: 1, url: "https://cdn.discordapp.com/x.ogg", waveform: "!!bad" }]
    ];
    const js = atts.map((a) => ctx.messageVoice(a));
    const script = [
        "import json, sys",
        "sys.path.insert(0, " + JSON.stringify(path.join(ROOT, "relay")) + ")",
        "from symrelay.render import message_voice",
        "json.dump([message_voice(a) for a in json.load(sys.stdin)], sys.stdout)"
    ].join("\n");
    const py = spawnSync(PY, ["-c", script], { input: JSON.stringify(atts), encoding: "utf8" });
    assert.equal(py.status, 0, py.stderr);
    assert.deepEqual(JSON.parse(JSON.stringify(js)), JSON.parse(py.stdout));
});

test("voice: a recording goes out as an audio file on the create-message endpoint", () => {
    const d = boot();
    const { env } = d;
    const uploads = [];
    const id = snow(Date.UTC(2026, 11, 3, 12, 6), 1);
    env.uploadVoice = (url, headers, fields, fileField, p, cb) => uploads.push({ url, fields, fileField, path: p, cb });
    const body = { channel: GENERAL, nonce: "v1", path: "C:/Data/Symbiscord/voice/rec-1.m4a" };
    const r = d.req("POST", "/voice", body);
    d.req("POST", "/voice", body);                       // retry in flight: still one upload
    env.flush();
    assert.equal(uploads.length, 1);
    const payload = JSON.parse(uploads[0].fields.payload_json);
    assert.equal(payload.content, "");
    assert.deepEqual(payload.attachments, [{ id: "0", filename: "voice-message.m4a" }]);
    uploads[0].cb(200, JSON.stringify(msg(id, GENERAL, ME, "", { guild_id: GUILD, nonce: "v1",
        attachments: [{ id: "9", filename: "voice-message.m4a", size: 9000, content_type: "audio/mp4",
                        url: "https://cdn.discordapp.com/attachments/1/9/voice-message.m4a" }] })), null);
    env.advance(10);
    assert.equal(r.status, 200);
    assert.deepEqual(r.data.message.voice, { src: "/voice?u=" + encodeURIComponent("https://cdn.discordapp.com/attachments/1/9/voice-message.m4a"),
                                             secs: 0, wave: "", opus: false });
    assert.equal(d.run("POST", "/voice", { channel: GENERAL, nonce: "v2", path: "E:/notes.txt" }).data.error, "bad_audio");
});

// ---------------------------------------------------------------- D3: poll/sticker parity + unread-from

test("poll and sticker views: same mapping as relay/symrelay/render.py", { skip: !fs.existsSync(PY) && "relay venv missing" }, () => {
    const { ctx } = load();
    const r = { user: function () { return null; }, role: function () { return null; }, channel: function () { return null; } };
    const polls = [
        { question: { text: "Which build?" },
          answers: [{ answer_id: 1, poll_media: { text: "Belle" } }, { answer_id: 2, poll_media: { text: "Anna" } }],
          expiry: "2030-01-01T00:00:00+00:00", allow_multiselect: true,
          results: { answer_counts: [{ id: 1, count: 3, me_voted: true }, { id: 2, count: 1, me_voted: false }] } },
        { question: { text: "<@111> ping?" }, answers: [{ answer_id: 7, poll_media: {} }], results: {} },
        null,
        { question: {}, answers: [] },
        "not an object",
    ];
    const stickers = [
        [{ id: "123", name: "happy", format_type: 1 }, { id: "456", name: "lottie", format_type: 3 },
         { id: "789", name: "gif", format_type: 4 }, { id: "abc", name: "bad" }, { id: "999", name: "fourth" }],
        [{ id: "42", name: "nopng" }],
        null,
    ];
    const js = { polls: polls.map((p) => ctx.pollView(p, r)), stickers: stickers.map((s) => ctx.stickerView(s)) };
    const script = [
        "import json, sys",
        "sys.path.insert(0, " + JSON.stringify(path.join(ROOT, "relay")) + ")",
        "from symrelay.render import Resolvers, poll_view, sticker_view",
        "r = Resolvers(user=lambda i: None, role=lambda i: None, channel=lambda i: None)",
        "d = json.load(sys.stdin)",
        "json.dump({'polls': [poll_view(p, r) for p in d['polls']],",
        "           'stickers': [sticker_view(s) for s in d['stickers']]}, sys.stdout)"
    ].join("\n");
    const py = spawnSync(PY, ["-c", script], { input: JSON.stringify({ polls, stickers }), encoding: "utf8" });
    assert.equal(py.status, 0, py.stderr);
    assert.deepEqual(JSON.parse(JSON.stringify(js)), JSON.parse(py.stdout));
});

test("unread-from: marker rewinds, Discord acked with manual=true, state returned", () => {
    const sfDec = (a) => String(BigInt(a) - 1n);   // snowflakes here are > 0
    const d = boot({ routes: [(r) => /read-states\/ack$/.test(r.url) ? [200, {}] : undefined] });
    let b = d.run("GET", "/bootstrap").data;
    assert.equal(b.guilds[1].channels[0].has_unread, true);
    d.run("POST", "/read", { channel: GENERAL });
    b = d.run("GET", "/bootstrap").data;
    assert.equal(b.guilds[1].channels[0].unread, 0);
    const id = snow(Date.UTC(2026, 11, 3, 12, 5), 0);
    d.dispatch("MESSAGE_CREATE", msg(id, GENERAL, BOB, "new one", { guild_id: GUILD }));
    d.dispatch("MESSAGE_CREATE", msg(snow(Date.UTC(2026, 11, 3, 12, 6), 0), GENERAL, BOB, "new two", { guild_id: GUILD }));
    const r = d.run("POST", "/unread-from", { channel: GENERAL, message_id: id });
    assert.equal(r.status, 200);
    assert.equal(r.data.channel, GENERAL);
    assert.equal(r.data.unread, 2, "unread from `id` on: it and the newer one both count");
    assert.equal(r.data.has_unread, true);
    const acks = d.env.calls.filter((c) => /read-states\/ack$/.test(c.url));
    assert.equal(acks.length, 1);
    assert.equal(acks[0].body.manual, true);
    assert.equal(acks[0].body.message_id, sfDec(id));
    // the marker really moved backwards and persists
    d.env.advance(3100);
    assert.equal(JSON.parse(d.env.kv.rs)[GENERAL], sfDec(id));
    // no message_id: from the newest known message
    const r2 = d.run("POST", "/unread-from", { channel: GENERAL });
    assert.equal(r2.status, 200);
    assert.equal(r2.data.unread, 1);
    // unknown channel
    assert.equal(d.run("POST", "/unread-from", { channel: "424242" }).status, 404);
});

// ---------------------------------------------------------------- D4: threads and forums

test("threadView: same mapping as relay/symrelay/render.py thread_view", { skip: !fs.existsSync(PY) && "relay venv missing" }, () => {
    const { ctx } = load();
    const names = { "960000000000000001": "announcement" };
    const raws = [
        { id: "935000000000000001", name: "N8 leak discussion", type: 11, parent_id: "930000000000000001",
          guild_id: "920000000000000001", message_count: 12, member_count: 5,
          last_message_id: "936000000000000001", applied_tags: [],
          thread_metadata: { archived: false, locked: false, archive_timestamp: "2026-12-01", auto_archive_duration: 10080 } },
        { id: "935000000000000010", name: "Belle FP2 is out", type: 11, parent_id: "930000000000000015",
          guild_id: "920000000000000001", message_count: "8", member_count: "4",
          last_message_id: null, applied_tags: ["960000000000000001", 42],
          thread_metadata: { archived: true, locked: true } },
        null,
        { id: 935000000000000011, name: 7, message_count: "x" },   // junk tolerated
    ];
    const posts = raws.map((r) => !!(r && String(r.parent_id) === "930000000000000015"));
    const js = raws.map((r, i) => ctx.threadView(r, names, posts[i]));
    const script = [
        "import json, sys",
        "sys.path.insert(0, " + JSON.stringify(path.join(ROOT, "relay")) + ")",
        "from symrelay.render import thread_view",
        "d = json.load(sys.stdin)",
        "json.dump([thread_view(r, d['names'], p) for r, p in zip(d['raws'], d['posts'])], sys.stdout)"
    ].join("\n");
    const py = spawnSync(PY, ["-c", script], { input: JSON.stringify({ raws, names, posts }), encoding: "utf8" });
    assert.equal(py.status, 0, py.stderr);
    assert.deepEqual(JSON.parse(JSON.stringify(js)), JSON.parse(py.stdout));
});

test("D4 routes: /threads, /forum, /thread/messages + read rate limit", () => {
    const FORUM = "300000000000000099";
    const T_ACTIVE = { id: "935000000000000001", name: "N8 leak discussion", type: 11,
        parent_id: GENERAL, guild_id: GUILD, message_count: 12, member_count: 5,
        last_message_id: snow(Date.UTC(2026, 11, 3, 12), 0), applied_tags: [],
        thread_metadata: { archived: false, locked: false } };
    const T_ARCHIVED = { id: "935000000000000002", name: "old Belle vs Anna", type: 11,
        parent_id: GENERAL, guild_id: GUILD, message_count: 34, member_count: 9,
        last_message_id: snow(Date.UTC(2026, 11, 1, 12), 0), applied_tags: [],
        thread_metadata: { archived: true, locked: false } };
    const POST = { id: "935000000000000010", name: "Belle FP2 is out", type: 11,
        parent_id: FORUM, guild_id: GUILD, message_count: 8, member_count: 4,
        last_message_id: snow(Date.UTC(2026, 11, 3, 13), 0), applied_tags: ["960000000000000001"],
        thread_metadata: { archived: false, locked: false } };
    const calls = [];
    const d = boot({ routes: [(r) => {
        calls.push(r.url);
        const base = "https://discord.com/api/v9";
        if (r.url === base + "/guilds/" + GUILD + "/threads/active")
            return [200, JSON.stringify({ threads: [T_ACTIVE, T_ARCHIVED] })];
        if (r.url.startsWith(base + "/channels/" + GENERAL + "/threads/active"))
            return [200, JSON.stringify({ threads: [T_ACTIVE] })];
        if (r.url.startsWith(base + "/channels/" + GENERAL + "/threads/archived/public"))
            return [200, JSON.stringify({ threads: [T_ARCHIVED] })];
        if (r.url.startsWith(base + "/channels/" + FORUM + "/threads/search"))
            return [200, JSON.stringify({ threads: [POST], has_more: false, total: 1 })];
        if (r.url.startsWith(base + "/channels/" + T_ACTIVE.id + "/messages"))
            return [200, JSON.stringify([msg(snow(Date.UTC(2026, 11, 3, 12, 1), 0), T_ACTIVE.id, BOB, "in thread", { guild_id: GUILD })])];
        return undefined;
    }] });
    d.dispatch("CHANNEL_CREATE", { id: FORUM, type: 15, name: "releases", guild_id: GUILD, position: 9,
        available_tags: [{ id: "960000000000000001", name: "announcement" }] });
    // the forum channel lists as kind "forum"
    let b = d.run("GET", "/bootstrap").data;
    const g = b.guilds.find((x) => x.id === GUILD);
    assert.ok(g.channels.some((c) => c.id === FORUM && c.kind === "forum"), "forum channel in list");
    // guild threads: active only (archived filtered), unread merged in
    let r = d.run("GET", "/threads?guild=" + GUILD);
    assert.equal(r.status, 200);
    assert.equal(r.data.threads.length, 1, "archived thread not in the active list");
    assert.equal(r.data.threads[0].kind, "thread");
    assert.equal(r.data.threads[0].parent, GENERAL);
    assert.ok("unread" in r.data.threads[0] && "has_unread" in r.data.threads[0]);
    // per-channel active vs archived hit the right Discord endpoints
    d.ctx.readBucket.tokens = 2; d.ctx.readBucket.updated = d.env.now ? d.env.now() : 0;
    r = d.run("GET", "/threads?channel=" + GENERAL);
    assert.equal(r.data.threads.length, 1);
    assert.ok(calls.some((u) => u.endsWith("/channels/" + GENERAL + "/threads/active")));
    d.ctx.readBucket.tokens = 2;
    r = d.run("GET", "/threads?channel=" + GENERAL + "&archived=1");
    assert.equal(r.data.threads[0].name, "old Belle vs Anna");
    assert.ok(calls.some((u) => u.indexOf("/threads/archived/public") >= 0));
    // forum posts: post rows with resolved tag names + tags list
    d.ctx.readBucket.tokens = 2;
    r = d.run("GET", "/forum?channel=" + FORUM);
    assert.equal(r.status, 200);
    assert.equal(r.data.posts.length, 1);
    assert.equal(r.data.posts[0].kind, "forum_post");
    assert.equal(r.data.posts[0].tags[0].name, "announcement");
    assert.deepEqual(r.data.tags, [{ id: "960000000000000001", name: "announcement" }]);
    assert.ok(calls.some((u) => u.indexOf("/channels/" + FORUM + "/threads/search?sort_order=0&limit=25&offset=0") >= 0));
    assert.equal(d.run("GET", "/forum?channel=" + GENERAL).status, 404, "not a forum");
    // /thread/messages answers like /messages for a thread id
    d.ctx.readBucket.tokens = 2;
    r = d.run("GET", "/thread/messages?channel=" + T_ACTIVE.id);
    assert.equal(r.status, 200);
    assert.equal(r.data.channel, T_ACTIVE.id);
    assert.equal(r.data.messages.length, 1);
    assert.equal(r.data.messages[0].text, "in thread");
    // read rate limit: burst 2, then 429 rate_limited
    d.ctx.readBucket.tokens = 2; d.ctx.readBucket.updated = 0;
    assert.equal(d.run("GET", "/threads?guild=" + GUILD).status, 200);
    assert.equal(d.run("GET", "/threads?guild=" + GUILD).status, 200);
    r = d.run("GET", "/threads?guild=" + GUILD);
    assert.equal(r.status, 429);
    assert.equal(r.data.error, "rate_limited");
    assert.ok(r.data.retry_after > 0);
});

// ---------------------------------------------------------------- D5: attachments and media

test("D5 /attachment route: CDN url + name, size cap, allow-list, rate limit, render parity of url field", () => {
    const d = boot();
    const mid = snow(Date.UTC(2026, 11, 3, 12), 40);
    // renderMsg exposes the raw CDN url on every attachment (same field the relay bridge adds)
    const b = d.run("GET", "/bootstrap").data;
    const poll = d.req("GET", "/events?since=" + b.seq + "&epoch=" + b.epoch + "&channel=" + GENERAL + "&timeout=25");
    d.dispatch("MESSAGE_CREATE", msg(mid, GENERAL, BOB, "files", { guild_id: GUILD, attachments: [
        { filename: "changelog.pdf", size: 241000, content_type: "application/pdf",
          url: "https://cdn.discordapp.com/attachments/300/300/changelog.pdf" },
        { filename: "big.zip", size: 30 * 1024 * 1024, content_type: "application/zip",
          url: "https://cdn.discordapp.com/attachments/300/300/big.zip" },
        { filename: "evil.txt", size: 10, content_type: "text/plain", url: "https://evil.example/x.txt" },
    ] }));
    d.env.advance(10);
    assert.ok(poll.done, "events poll did not finish");
    const m = poll.data.events.filter((e) => e.type === "msg")[0].message;
    assert.equal(m.attachments[0].url, "https://cdn.discordapp.com/attachments/300/300/changelog.pdf");
    assert.equal(m.attachments[1].thumb, null, "non-image attachment has no thumb");

    // readBucket caps at 2 tokens, so top it up before each non-limit call
    const att = (p) => { d.ctx.readBucket.tokens = 2; d.ctx.readBucket.updated = 0; return d.run("GET", p); };
    let r = att("/attachment?channel=" + GENERAL + "&msg=" + mid + "&idx=0");
    assert.equal(r.status, 200);
    assert.deepEqual(r.data, { channel: GENERAL, msg: mid, idx: "0",
        url: "https://cdn.discordapp.com/attachments/300/300/changelog.pdf",
        name: "changelog.pdf", size: 241000, content_type: "application/octet-stream" });
    // default idx = 0
    r = att("/attachment?channel=" + GENERAL + "&msg=" + mid);
    assert.equal(r.status, 200);
    assert.equal(r.data.name, "changelog.pdf");
    // unknown message / out-of-range index / unknown channel
    assert.equal(att("/attachment?channel=" + GENERAL + "&msg=424242&idx=0").status, 404);
    assert.equal(att("/attachment?channel=" + GENERAL + "&msg=" + mid + "&idx=9").status, 404);
    assert.equal(att("/attachment?channel=424242&msg=" + mid + "&idx=0").status, 404);
    // declared size over the 25 MiB cap -> 413; off-CDN url -> 400
    assert.equal(att("/attachment?channel=" + GENERAL + "&msg=" + mid + "&idx=1").status, 413);
    assert.equal(att("/attachment?channel=" + GENERAL + "&msg=" + mid + "&idx=2").status, 400);
    // missing params -> 400; then the read rate limit: burst 2, then 429 rate_limited
    assert.equal(att("/attachment?channel=" + GENERAL).status, 400);
    d.ctx.readBucket.tokens = 2; d.ctx.readBucket.updated = 0;
    assert.equal(d.run("GET", "/attachment?channel=" + GENERAL + "&msg=" + mid + "&idx=0").status, 200);
    assert.equal(d.run("GET", "/attachment?channel=" + GENERAL + "&msg=" + mid + "&idx=0").status, 200);
    r = d.run("GET", "/attachment?channel=" + GENERAL + "&msg=" + mid + "&idx=0");
    assert.equal(r.status, 429);
    assert.equal(r.data.error, "rate_limited");
    assert.ok(r.data.retry_after > 0);
});

test("D5 renderMsg exposes custom emoji as static CDN png paths", () => {
    const d = boot();
    const m = d.ctx.renderMsg(msg("77", GENERAL, BOB,
        "ship it <:symbian:940000000000000001> <a:spin:940000000000000002> <:symbian:940000000000000001>",
        { guild_id: GUILD }));
    assert.equal(m.emojis.length, 2, "duplicate emoji dropped");
    assert.equal(m.emojis[0].name, "symbian");
    assert.equal(m.emojis[0].img,
        "/media?s=32&u=" + encodeURIComponent("https://cdn.discordapp.com/emojis/940000000000000001.png"));
    // static PNG even for the animated (a_) emoji (the img path is URL-encoded)
    assert.ok(decodeURIComponent(m.emojis[1].img).indexOf("emojis/940000000000000002.png") > 0);
});

// ---------------------------------------------------------------- D6: search, profile, dm/open

test("D6 /search: cache search, channel/guild scope, author filter, paging, 1-per-2s limit", () => {
    const d = boot();
    const b = d.run("GET", "/bootstrap").data;
    const mid1 = snow(Date.UTC(2026, 11, 3, 12), 50);
    const mid2 = snow(Date.UTC(2026, 11, 3, 12), 51);
    const poll = d.req("GET", "/events?since=" + b.seq + "&epoch=" + b.epoch + "&channel=" + GENERAL + "&timeout=25");
    d.dispatch("MESSAGE_CREATE", msg(mid1, GENERAL, BOB, "nokia n8 nokia", { guild_id: GUILD }));
    d.dispatch("MESSAGE_CREATE", msg(mid2, GENERAL, ALICE, "nothing here", { guild_id: GUILD }));
    d.env.advance(10);
    assert.ok(poll.done, "events poll did not finish");
    const top = (p) => { d.ctx.searchBucket.tokens = 1; d.ctx.searchBucket.updated = 0; return d.run("GET", p); };
    let r = top("/search?q=nokia&channel=" + GENERAL);
    assert.equal(r.status, 200);
    assert.equal(r.data.q, "nokia");
    assert.equal(r.data.channel, GENERAL);
    assert.equal(r.data.total, 1);
    assert.equal(r.data.messages.length, 1);
    assert.equal(r.data.messages[0].id, mid1, "newest first");
    assert.equal(r.data.next, null);
    // guild scope
    r = top("/search?q=here&guild=" + GUILD);
    assert.equal(r.status, 200);
    assert.equal(r.data.guild, GUILD);
    assert.equal(r.data.total, 1);
    assert.equal(r.data.messages[0].author.id, ALICE);
    // author filter
    assert.equal(top("/search?q=nokia&channel=" + GENERAL + "&author=" + ALICE).data.total, 0);
    assert.equal(top("/search?q=nokia&channel=" + GENERAL + "&author=" + BOB).data.total, 1);
    // paging: force two hits, page size 1 via cursor
    d.dispatch("MESSAGE_CREATE", msg(snow(Date.UTC(2026, 11, 3, 12), 52), GENERAL, BOB, "nokia again", { guild_id: GUILD }));
    d.env.advance(10);
    r = top("/search?q=nokia&channel=" + GENERAL + "&cursor=0");
    assert.equal(r.data.total, 2);
    assert.equal(r.data.messages.length, 2, "page holds both hits (page size 25)");
    assert.equal(r.data.next, null, "no more pages: next is null");
    // cursor offsets into the result set
    r = top("/search?q=nokia&channel=" + GENERAL + "&cursor=1");
    assert.equal(r.data.messages.length, 1);
    assert.equal(r.data.messages[0].text, "nokia n8 nokia", "oldest hit at cursor 1");
    // validation: empty q, no scope, unknown channel, bad has
    assert.equal(top("/search?q=&channel=" + GENERAL).status, 400);
    assert.equal(top("/search?q=x").status, 400);
    assert.equal(top("/search?q=x&channel=424242").status, 404);
    assert.equal(top("/search?q=x&channel=" + GENERAL + "&has=bad;rm").status, 400);
    // rate limit: burst 1, then 429 with retry_after (bucket refills only after 2 s)
    d.ctx.searchBucket.tokens = 1; d.ctx.searchBucket.updated = 0;
    assert.equal(d.run("GET", "/search?q=nokia&channel=" + GENERAL).status, 200);
    r = d.run("GET", "/search?q=nokia&channel=" + GENERAL);
    assert.equal(r.status, 429);
    assert.equal(r.data.error, "rate_limited");
    assert.ok(r.data.retry_after > 0);
});

test("D6 /user profile + POST /dm/open: shapes, dm channel row, send-bucket limit", () => {
    const d = boot();
    const b = d.run("GET", "/bootstrap").data;
    const poll = d.req("GET", "/events?since=" + b.seq + "&epoch=" + b.epoch + "&channel=" + GENERAL + "&timeout=25");
    d.dispatch("MESSAGE_CREATE", msg(snow(Date.UTC(2026, 11, 3, 12), 60), GENERAL, BOB, "hi", { guild_id: GUILD }));
    d.env.advance(10);
    assert.ok(poll.done);
    const top = () => { d.ctx.readBucket.tokens = 2; d.ctx.readBucket.updated = 0; };
    // profile of a known user (seen via the message), in the guild scope
    top();
    let r = d.run("GET", "/user?id=" + BOB + "&guild=" + GUILD);
    assert.equal(r.status, 200);
    assert.equal(r.data.id, BOB);
    assert.ok(r.data.name && r.data.name.length > 0, "name present");
    assert.ok(String(r.data.avatar).indexOf("/media?s=80") === 0 || String(r.data.avatar).indexOf("/avatar") === 0,
              "avatar path: " + r.data.avatar);
    assert.equal(r.data.guild, GUILD);
    assert.ok(Array.isArray(r.data.roles) && Array.isArray(r.data.mutual));
    // unknown user / missing id / read rate limit
    top();
    assert.equal(d.run("GET", "/user?id=999999999999999999").status, 404);
    top();
    assert.equal(d.run("GET", "/user").status, 400);
    d.ctx.readBucket.tokens = 2; d.ctx.readBucket.updated = 0;
    assert.equal(d.run("GET", "/user?id=" + BOB).status, 200);
    assert.equal(d.run("GET", "/user?id=" + BOB).status, 200);
    assert.equal(d.run("GET", "/user?id=" + BOB).status, 429);
    // dm/open: mock Discord's POST /users/@me/channels
    d.env.routes.push((req) => req.method === "POST" && req.url.endsWith("/users/@me/channels")
        ? [200, { id: "555000000000000001", type: 1, recipients: [{ id: BOB, username: "bob", avatar: null }] }]
        : undefined);
    d.ctx.bucket.tokens = 5; d.ctx.bucket.updated = 0;
    r = d.run("POST", "/dm/open", { user: BOB });
    assert.equal(r.status, 200, JSON.stringify(r.data));
    assert.equal(r.data.channel.id, "555000000000000001");
    assert.equal(r.data.channel.kind, "dm");
    assert.ok("unread" in r.data.channel && !("last_message_id" in r.data.channel),
              "channel row carries unread state, not raw ids");
    // dm/open counts against the send bucket
    d.ctx.bucket.tokens = 0; d.ctx.bucket.updated = d.env.t;
    r = d.run("POST", "/dm/open", { user: BOB });
    assert.equal(r.status, 429);
    assert.equal(r.data.error, "rate_limited");
    // missing user
    d.ctx.bucket.tokens = 5; d.ctx.bucket.updated = 0;
    assert.equal(d.run("POST", "/dm/open", {}).status, 400);
});

test("D7 /settings/mutes + /settings/mute: per-guild settings, channel overrides, write bucket", () => {
    const d = boot();
    d.env.routes.push((r) => r.method === "GET" && r.url.endsWith("/users/@me/guilds/" + GUILD + "/settings")
        ? [200, { muted: true, mute_config: { end_time: "2026-12-12T00:00:00.000+00:00" },
                  channel_overrides: [{ channel_id: GENERAL, muted: true, mute_config: null }] }]
        : undefined);
    d.ctx.readBucket.tokens = 2; d.ctx.readBucket.updated = 0;
    let r = d.run("GET", "/settings/mutes");
    assert.equal(r.status, 200);
    assert.deepEqual(JSON.parse(JSON.stringify(r.data.guilds[GUILD])),
                     { muted: true, until: "2026-12-12T00:00:00.000+00:00" });
    assert.equal(r.data.channels[GENERAL].muted, true);
    assert.equal(r.data.channels[GENERAL].until, null);
    // write: channel override -> PATCH channel_overrides; guild mute -> PATCH {muted}
    let patchBody = null;
    d.env.routes.push((req) => req.method === "PATCH" && req.url.endsWith("/users/@me/guilds/" + GUILD + "/settings")
        ? (patchBody = req.body, [200, {}]) : undefined);
    d.ctx.bucket.tokens = 5; d.ctx.bucket.updated = 0;
    r = d.run("POST", "/settings/mute", { id: GENERAL, kind: "channel", guild: GUILD, on: true });
    assert.equal(r.status, 200);
    assert.deepEqual(JSON.parse(JSON.stringify(patchBody)),
                     { channel_overrides: [{ channel_id: GENERAL, muted: true }] });
    assert.equal(r.data.kind, "channel");
    assert.equal(r.data.muted, true);
    d.ctx.bucket.tokens = 5; d.ctx.bucket.updated = 0;
    r = d.run("POST", "/settings/mute", { id: GUILD, kind: "guild", on: false });
    assert.equal(r.status, 200);
    assert.deepEqual(JSON.parse(JSON.stringify(patchBody)), { muted: false });
    // validation
    d.ctx.bucket.tokens = 5; d.ctx.bucket.updated = 0;
    assert.equal(d.run("POST", "/settings/mute", { id: GUILD, kind: "weird", on: true }).status, 400);
    assert.equal(d.run("POST", "/settings/mute", { kind: "guild", on: true }).status, 400);
    assert.equal(d.run("POST", "/settings/mute", { id: "424242", kind: "channel", guild: GUILD, on: true }).status, 404);
    // write uses the send bucket
    d.ctx.bucket.tokens = 0; d.ctx.bucket.updated = d.env.t;
    r = d.run("POST", "/settings/mute", { id: GUILD, kind: "guild", on: true });
    assert.equal(r.status, 429);
    assert.equal(r.data.error, "rate_limited");
    // read uses the read bucket (burst 2, then 429)
    d.ctx.readBucket.tokens = 2; d.ctx.readBucket.updated = 0;
    assert.equal(d.run("GET", "/settings/mutes").status, 200);
    assert.equal(d.run("GET", "/settings/mutes").status, 200);
    assert.equal(d.run("GET", "/settings/mutes").status, 429);
});

test("D9 huge account: 200 guilds / 5000 channels / 20k members bootstrap stays bounded (TriCord lesson)", () => {
    const d = boot();
    // 200 guilds x 25 channels, 100 members each — the "too many servers" shape that
    // crashed TriCord on a 3DS. Members are capped in memory (membersCount resets at 3000).
    for (let g = 0; g < 200; g++) {
        const gid = String(500000000000000000n + BigInt(g));
        const channels = [];
        for (let c = 0; c < 25; c++)
            channels.push({ id: String(600000000000000000n + BigInt(g * 100 + c)), type: 0,
                            name: "ch-" + c, position: c, permission_overwrites: [] });
        const members = [{ user: { id: ME, username: "me" }, roles: [], nick: null }];  // self first: addGuild runs
        for (let m = 0; m < 100; m++)
            members.push({ user: { id: String(700000000000000000n + BigInt(g * 100 + m)), username: "u" + m },
                           roles: [], nick: null });
        d.dispatch("GUILD_CREATE", {
            id: gid,
            properties: { name: "Guild " + g },
            roles: [{ id: gid, name: "@everyone", permissions: String(1024 | 65536 | 2048), position: 0, color: 0 }],
            channels, members,
        });
    }
    d.env.advance(2000);
    const b = d.run("GET", "/bootstrap");
    assert.equal(b.status, 200);
    const json = JSON.stringify(b.data);
    // budget: the bootstrap of a huge account must stay small enough for a 64 MB heap phone
    assert.ok(json.length < 3 * 1024 * 1024, "bootstrap JSON too big: " + json.length + " bytes");
    assert.equal(b.data.guilds.length, 202, "DM pseudo-server + test guild + 200");
    assert.ok(b.data.guilds[1].channels.length <= 25);
    // members are capped, not accumulated without bound
    let memberEntries = 0;
    for (const k in d.ctx.members) memberEntries++;
    assert.ok(memberEntries <= 3000, "member map capped: " + memberEntries);
    // a channel deep in the list still resolves (no lazy-drop breakage)
    const g50 = b.data.guilds.find((g) => g.name === "Guild 50");
    const some = g50.channels[10].id;
    assert.ok(d.ctx.channelInfo(some), "channel info works for a huge-account channel");
    // memory rough number for the report (host only): heap delta after the bootstrap
    const heap = process.memoryUsage().heapUsed;
    assert.ok(heap < 512 * 1024 * 1024, "host heap sane: " + heap);
});

test("isHighlight mirrors relay highlight.py policy (Discord defaults)", () => {
    const { ctx } = load();
    const mine = ME;
    const myRoles = { [ROLE_STAFF]: true };
    const base = { text: "hello there", authorId: ALICE, mentionedUserIds: {}, mentionedRoleIds: {},
                   mentionsEveryone: false, replyToMine: false, isMine: false };
    const call = (over, roles, words) =>
        ctx.isHighlight(Object.assign({}, base, over), mine, roles || null, words || null);
    assert.equal(call({ isMine: true, mentionedUserIds: { [ME]: true } }), false, "own message never pings");
    assert.equal(call({ mentionedUserIds: { [ME]: true } }), true, "@you");
    assert.equal(call({ mentionedUserIds: { [BOB]: true } }), false, "someone else");
    assert.equal(call({ replyToMine: true }), true, "reply to my phone message");
    assert.equal(call({ mentionsEveryone: true, text: "@everyone meeting" }), false, "@everyone alone");
    assert.equal(call({ mentionedRoleIds: { [ROLE_STAFF]: true } }, myRoles), true, "role I hold");
    assert.equal(call({ mentionedRoleIds: { "999": true } }, myRoles), false, "role I do not hold");
    assert.equal(call({ text: "DEPLOY is green" }, null, ["deploy"]), true, "whole word, any case");
    assert.equal(call({ text: "deployment went fine" }, null, ["deploy"]), false, "no substring match");
    assert.equal(call({ text: "i like c++ a lot" }, null, ["c++"]), true, "keyword with punctuation");
    assert.equal(call({ text: "nothing" }, null, ["c++"]), false);
});

test("renderMsg highlight policy end-to-end: reply-to-mine and role ping highlight, @everyone does not", () => {
    const d = boot();
    const b = d.run("GET", "/bootstrap").data;
    const poll = d.req("GET", "/events?since=" + b.seq + "&epoch=" + b.epoch + "&channel=" + GENERAL + "&timeout=25");
    const mine = msg(snow(Date.UTC(2026, 11, 3, 11), 1), GENERAL, ME, "my question");
    d.dispatch("MESSAGE_CREATE", mine);  // lands in the store as mine
    d.dispatch("MESSAGE_CREATE", msg(snow(Date.UTC(2026, 11, 3, 12), 1), GENERAL, ALICE, "answer", {
        guild_id: GUILD, type: 19, message_reference: { message_id: mine.id }, referenced_message: mine,
    }));
    d.dispatch("MESSAGE_CREATE", msg(snow(Date.UTC(2026, 11, 3, 12), 2), GENERAL, BOB, "ping <@&" + ROLE_STAFF + ">", {
        guild_id: GUILD, mention_roles: [ROLE_STAFF],
    }));
    d.dispatch("MESSAGE_CREATE", msg(snow(Date.UTC(2026, 11, 3, 12), 3), GENERAL, BOB, "@everyone look", {
        guild_id: GUILD, mention_everyone: true,
    }));
    d.env.advance(10);
    const msgs = poll.data.events.filter((e) => e.type === "msg").map((e) => e.message);
    assert.deepEqual(msgs.map((m) => m.highlight), [false, true, true, false],
                     "own msg never, reply-to-mine yes, role ping on my role yes, @everyone no");
});

test("/thread/new: a forum post and a thread on a message, send-limited and de-duplicated", () => {
    const FORUM = "300000000000000099";
    const posted = [];
    const d = boot({ routes: [(r) => {
        if (r.method !== "POST" || !/\/threads(\?use_nested_fields=true)?$/.test(r.url)) return undefined;
        posted.push(r);
        return [201, JSON.stringify({ id: "93500000000000002" + posted.length, type: 11, name: r.body.name,
            parent_id: r.url.indexOf(FORUM) >= 0 ? FORUM : GENERAL, guild_id: GUILD,
            applied_tags: r.body.applied_tags || [], thread_metadata: { archived: false, locked: false } })];
    }] });
    d.dispatch("CHANNEL_CREATE", { id: FORUM, type: 15, name: "releases", guild_id: GUILD, position: 9,
                                   available_tags: [{ id: "960000000000000002", name: "bug" }] });
    const post = { channel: FORUM, name: "  A   new post ", content: "hello", tag: "960000000000000002", nonce: "p1" };
    let r = d.run("POST", "/thread/new", post);
    assert.equal(r.status, 200);
    assert.equal(r.data.thread.kind, "forum_post");
    assert.equal(r.data.thread.name, "A new post");
    assert.deepEqual(posted[0].body.applied_tags, ["960000000000000002"]);
    assert.equal(posted[0].body.message.content, "hello");
    assert.equal(d.run("POST", "/thread/new", post).data.thread.id, r.data.thread.id);
    assert.equal(posted.length, 1, "a resent request does not post twice");
    assert.equal(d.run("POST", "/thread/new", { channel: FORUM, name: "x", content: " " }).data.error, "empty_message");
    assert.equal(d.run("POST", "/thread/new", { channel: FORUM, content: "x" }).data.error, "missing_param");
    assert.equal(d.run("POST", "/thread/new", { channel: GENERAL, name: "x" }).data.error, "missing_param");
    assert.equal(d.run("POST", "/thread/new", { channel: GENERAL, name: "x", message: "1" }).data.error, "unknown_message");
    assert.equal(d.run("POST", "/thread/new", { channel: DM, name: "x", message: "1" }).data.error, "bad_channel");
    const mid = snow(Date.UTC(2026, 11, 3, 12), 1);
    d.dispatch("MESSAGE_CREATE", msg(mid, GENERAL, BOB, "about pentaband", { guild_id: GUILD }));
    d.ctx.bucket.tokens = 1;
    r = d.run("POST", "/thread/new", { channel: GENERAL, message: mid, name: "Side talk" });
    assert.equal(r.data.thread.kind, "thread");
    assert.ok(posted[1].url.endsWith("/channels/" + GENERAL + "/messages/" + mid + "/threads"));
    d.ctx.bucket.tokens = 0;
    d.ctx.bucket.updated = d.env.now();
    assert.equal(d.run("POST", "/thread/new", { channel: GENERAL, message: mid, name: "More" }).status, 429);
});

test("unread-from holds against the read state Discord still reports", () => {
    const d = boot();
    const id = snow(Date.UTC(2026, 11, 3, 12, 5), 0);
    d.dispatch("MESSAGE_CREATE", msg(id, GENERAL, BOB, "newest", { guild_id: GUILD }));
    d.dispatch("MESSAGE_ACK", { channel_id: GENERAL, message_id: id });
    for (let i = 0; i < 2; i++) {
        assert.equal(d.run("POST", "/unread-from", { channel: GENERAL }).data.has_unread, true);
        assert.equal(d.run("POST", "/read", { channel: GENERAL }).data.has_unread, false);
        d.env.advance(3100);
    }
});

function forumBoot(status) {
    const FORUM = "300000000000000099";
    const posted = [];
    const d = boot({ routes: [(r) => {
        if (r.method !== "POST" || !/\/threads\?use_nested_fields=true$/.test(r.url)) return undefined;
        posted.push(r.body);
        if (status() !== 201) return [status(), "{}"];
        return [201, JSON.stringify({ id: "93500000000000003" + posted.length, type: 11, name: r.body.name,
            parent_id: FORUM, guild_id: GUILD, thread_metadata: {} })];
    }] });
    d.dispatch("CHANNEL_CREATE", { id: FORUM, type: 15, name: "releases", guild_id: GUILD, position: 9 });
    const post = (extra) => {
        d.ctx.bucket.tokens = 3;
        return d.run("POST", "/thread/new", Object.assign({ channel: FORUM, name: "x", content: "y" }, extra));
    };
    return { posted, post, d, FORUM };
}

test("/thread/new: an unanswered post is not made twice, a refused one can be retried", () => {
    for (const [status, code, tries] of [[503, "unconfirmed", 1], [0, "unconfirmed", 1], [400, "discord_error", 2]]) {
        const { posted, post } = forumBoot(() => status);
        assert.equal(post({ nonce: "n" }).data.error, code, String(status));
        assert.equal(post({ nonce: "n" }).data.error, code, String(status));
        assert.equal(posted.length, tries, String(status));
    }
});

test("/thread/new: lengths count characters like the relay, the whole nonce counts, unknown tags are refused", () => {
    const { posted, post, d } = forumBoot(() => 201);
    assert.equal(post({ content: "a".repeat(1999) + "\u{1F600}" }).status, 200);
    assert.equal(post({ content: "a".repeat(2000) + "\u{1F600}" }).data.error, "too_long");
    post({ name: "a".repeat(99) + "\u{1F600}\u{1F600}" });
    assert.equal(posted[1].name, "a".repeat(99) + "\u{1F600}");
    post({ nonce: "n".repeat(25) + "1" });
    post({ nonce: "n".repeat(25) + "2" });
    assert.equal(posted.length, 4);
    assert.equal(post({ tag: "1" }).data.error, "unknown_tag");
    assert.equal(posted.length, 4);
    // a send's nonce is not a thread's
    d.req("POST", "/messages", { channel: GENERAL, content: "hi", nonce: "same" });
    assert.equal(post({ nonce: "same" }).status, 200);
    assert.equal(posted.length, 5);
});

test("/thread/new: a repeated request gets its answer even if the tag has since gone", () => {
    const { posted, post, d, FORUM } = forumBoot(() => 201);
    const channel = { id: FORUM, type: 15, name: "releases", guild_id: GUILD, position: 9 };
    d.dispatch("CHANNEL_UPDATE", Object.assign({ available_tags: [{ id: "5", name: "bug" }] }, channel));
    assert.equal(post({ nonce: "t", tag: "5" }).status, 200);
    d.dispatch("CHANNEL_UPDATE", Object.assign({ available_tags: [] }, channel));
    assert.equal(post({ nonce: "t", tag: "5" }).status, 200);
    assert.equal(posted.length, 1);
});

test("/thread/new: an unconfirmed post stays unconfirmed across a gateway reconnect", () => {
    let status = 503;
    const { posted, post, d } = forumBoot(() => status);
    assert.equal(post({ nonce: "r" }).data.error, "unconfirmed");
    status = 201;
    const forum = d.ctx.channels["300000000000000099"];
    d.dispatch("READY", readyPayload());        // same account, new gateway session
    d.ctx.channels[forum.id] = forum;           // the fake READY doesn't list the forum
    d.env.flush();
    assert.equal(post({ nonce: "r" }).data.error, "unconfirmed");
    assert.equal(posted.length, 1);
});
