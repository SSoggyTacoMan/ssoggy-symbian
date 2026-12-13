// node --test 'phone/tests/*.test.mjs'   Direct mode (js/direct.js) against a fake slack.com.
// The workspace and the expectations mirror relay/tests (fake_slack.boot_responses and
// test_bridge.py), so both modes are held to the same answers. Time is virtual: timers
// run only when a test advances the clock.
import { test } from "node:test";
import assert from "node:assert/strict";
import { load } from "./load.mjs";

const R = load("render.js");
const E = load("emoji.js");
R.setEmoji(E);
const plain = (x) => JSON.parse(JSON.stringify(x));

const FAKE_TOKEN = "xoxc-FAKE-TEST-TOKEN-0000000000";     // not a real session
const FAKE_D = "xoxd-FAKE-TEST-COOKIE-0000000000000000";

function bootResponses() {
    return {
        "client.userBoot": {
            self: { id: "U0ME", name: "me", profile: { display_name: "Me", image_72: "https://avatars.slack-edge.com/me_72.png" } },
            team: { id: "T0TEAM", name: "Acme", domain: "acme" },
            prefs: { muted_channels: "C0MUTED" },
        },
        "client.channels": {
            channels: {
                channels: [
                    { id: "C0GENERAL", name: "general", is_member: true, topic: { value: "hi" }, last_read: "100.000000", latest: "105.000000" },
                    { id: "C0DEV", name: "dev", is_member: true, is_private: true },
                    { id: "C0MUTED", name: "noise", is_member: true },
                    { id: "C0GONE", name: "old", is_member: true, is_archived: true },
                    { id: "C0NOTIN", name: "elsewhere", is_member: false },
                ],
                ims: [{ id: "D0AINO", is_im: true, user: "U0AINO", is_open: true, latest: { ts: "110.000000" } },
                      { id: "D0SHUT", is_im: true, user: "U0VILLE", is_open: false }],
                mpims: [{ id: "C0GROUP", is_mpim: true, name: "mpdm-aino--ville--me-1", is_open: true }],
            },
            sections: { channel_sections: [] },
        },
        "users.channelSections.list": { channel_sections: [
            { channel_section_id: "S0STAR", name: "", type: "stars", channel_ids_page: { channel_ids: ["C0DEV"] } },
            { channel_section_id: "S0CUSTOM", name: "Work", type: "standard", channel_ids_page: { channel_ids: ["C0MUTED", "C0UNKNOWN"] } },
            { channel_section_id: "S0CH", name: "", type: "channels", channel_ids_page: { channel_ids: [] } },
        ] },
        "client.dms": { ims: [{ id: "D0AINO", message: { ts: "110.000000", text: "hey *you*", user: "U0AINO" } }] },
        "users.info": (c) => ({ user: { id: c.params.user, name: c.params.user.toLowerCase().replace("u0", ""),
                                        profile: { display_name: { U0AINO: "Aino", U0VILLE: "Ville" }[c.params.user] || "Bob" } } }),
        "client.counts": { channels: [{ id: "C0GENERAL", has_unreads: true, mention_count: 1, last_read: "100.000000", latest: "105.000000" }],
                           ims: [{ id: "D0AINO", has_unreads: true, mention_count: 1, last_read: "100.000000", latest: "110.000000" }],
                           mpims: [], threads: { has_unreads: true, mention_count: 0 } },
        "emoji.list": { emoji: { partyparrot: "https://emoji.slack-edge.com/T0TEAM/partyparrot/abc.gif", shipit: "alias:partyparrot" } },
        "search.autocomplete.topEmojis": { user: ["+1", "joy"], org: ["joy", "partyparrot"] },
        "dnd.info": { dnd_enabled: false, snooze_enabled: false },
    };
}

// A fake phone (timers, storage, HTTP) around a fresh copy of direct.js.
function phone({ responses = bootResponses(), session = true, status = {}, kv = {} } = {}) {
    const D = load("direct.js");
    const timers = [];
    let t = 1_700_000_000_000;
    const calls = [];
    const store = { ...kv };
    if (session && !("session" in store))
        store.session = JSON.stringify({ token: FAKE_TOKEN, d: FAKE_D, team_id: "T0TEAM", user_id: "U0ME", domain: "acme" });
    const p = {
        D, calls, responses, status, store, headers: null, cookie: "", setCookie: {},
        get now() { return t; },
        of: (m) => calls.filter((c) => c.method === m),
        last: (m) => { const f = calls.filter((c) => c.method === m); assert.ok(f.length, "no call to " + m); return f[f.length - 1]; },
        // Run every timer due within `ms` of virtual time (default: everything pending now).
        run(ms = 0) {
            const until = t + ms;
            for (let guard = 0; guard < 100000; guard++) {
                let best = null;
                for (const h of timers) if (!h.dead && h.at <= until && (!best || h.at < best.at || (h.at === best.at && h.id < best.id))) best = h;
                if (!best) break;
                best.dead = true;
                t = Math.max(t, best.at);
                best.fn();
            }
            t = Math.max(t, until);
        },
        // A protocol request, answered once the clock has run.
        req(method, path, body) {
            let out = null;
            const h = D.request(method, path, body || null, (st, d) => { out = { status: st, data: d }; });
            p.run(5000);
            return out ? plain(out) : { status: -1, handle: h };
        },
    };
    let id = 0;
    D.init({
        now: () => t,
        setTimeout: (fn, ms) => { const h = { at: t + Math.max(0, ms || 0), fn, id: id++, dead: false }; timers.push(h); return h; },
        clearTimeout: (h) => { if (h) h.dead = true; },
        log: () => {},
        http(verb, url, headers, body, cb) {
            const method = url.split("/api/")[1].split("?")[0];
            let params = {};
            let kind = "get";
            if (verb === "GET") {
                const q = url.split("?")[1] || "";
                for (const kvp of q.split("&").filter(Boolean)) {
                    const [k, v] = kvp.split("=");
                    params[decodeURIComponent(k)] = decodeURIComponent(v);
                }
            } else if ((headers["Content-Type"] || "").startsWith("application/json")) {
                params = JSON.parse(body);
                kind = "json";
            } else {
                kind = "form";
                for (const kvp of (body || "").split("&").filter(Boolean)) {
                    const [k, v] = kvp.split("=");
                    params[decodeURIComponent(k)] = decodeURIComponent(v);
                }
            }
            const call = { method, verb, params, kind };
            calls.push(call);
            let st = 200, retry = null;
            const queue = status[method];
            if (queue && queue.length) [st, retry] = queue.shift();
            let r = responses[method];
            if (typeof r === "function") r = r(call);
            if (Array.isArray(r)) r = r.length > 1 ? r.shift() : r[0];
            if (p.setCookie[method]) p.cookie = p.setCookie[method];
            const reply = st === 200 ? JSON.stringify({ ok: true, ...(r || {}) }) : JSON.stringify({ ok: false, error: "x" });
            const h = { at: t + 1, fn: () => cb(st, reply, retry), id: id++, dead: false };
            timers.push(h);
        },
        kvGet: (k) => (k in store ? store[k] : null),
        kvSet: (k, v) => { if (v === null || v === undefined) delete store[k]; else store[k] = String(v); },
        setSession: (token, d) => { p.headers = token ? { token, d } : null; },
        signInCookie: () => p.cookie,
        clearSignInCookie: () => { p.cookie = ""; },
        randomHex: (n) => "ab".repeat(n),
        render: R,
        emoji: E,
        active: () => true,
        apiBase: "https://slack.test/api/",
    });
    p.run(60000);           // boot
    return p;
}

const names = (rows) => rows.map((r) => r.name);
const boot = (p) => p.req("GET", "/bootstrap").data;
const guild = (b, id) => b.guilds.find((g) => g.id === id);
const row = (b, cid) => b.guilds.flatMap((g) => g.channels).find((c) => c.id === cid);

test("quoteCache is bounded and expires", async () => {
    const p = phone();
    const has = (o, k) => Object.prototype.hasOwnProperty.call(o, k);
    const count = () => { let n = 0; for (const k in p.D.quoteCache) if (has(p.D.quoteCache, k)) n++; return n; };
    for (let i = 0; i < p.D.QUOTE_MAX + 100; i++)
        await p.D.resolvePermalink("https://example.com/archives/C0GENERAL/p" + i);
    assert.ok(count() <= p.D.QUOTE_MAX, "quoteCache holds " + count() + " > QUOTE_MAX " + p.D.QUOTE_MAX);
    // a cached hit is served without touching the bridge
    const again = await p.D.resolvePermalink("https://example.com/archives/C0GENERAL/p0");
    assert.equal(again, null);   // cached q was null (no bridge); still a hit, no new entry
    assert.ok(count() <= p.D.QUOTE_MAX);
    // after the TTL passes, writes evict the expired entries
    p.run(601000);              // QUOTE_TTL = 600000
    await p.D.resolvePermalink("https://example.com/fresh/1");
    assert.equal(count(), 1);
});

test("boot calls Slack in the relay's shapes and the session goes to the network layer", () => {
    const p = phone();
    assert.deepEqual(p.headers, { token: FAKE_TOKEN, d: FAKE_D });
    let c = p.last("client.userBoot");
    assert.equal(c.kind, "json");
    assert.deepEqual(c.params, { platform: "android", return_all_relevant_mpdms: true });
    c = p.last("client.channels");
    assert.equal(c.kind, "form");
    assert.deepEqual(c.params, { platform: "android", return_all_relevant_mpdms: "true" });
    assert.equal(p.last("users.channelSections.list").kind, "get");
    assert.deepEqual(p.last("client.dms").params, { count: "200" });
    assert.deepEqual(p.last("client.counts").params, { include_all_unreads: true });
    assert.equal(p.last("emoji.list").kind, "get");
    assert.equal(p.last("dnd.info").kind, "get");
    assert.deepEqual(p.last("search.autocomplete.topEmojis").params, { count: "24" });
    // The token never travels in a URL or a body: the network layer adds the headers.
    for (const call of p.calls) assert.ok(!JSON.stringify(call).includes("xoxc-"), call.method);
    const b = boot(p);
    assert.equal(b.ready, true);
    assert.equal(b.me.name, "Me");
});

test("conversations decoded like the relay", () => {
    const b = boot(phone());
    const team = guild(b, "T0TEAM").channels;
    assert.deepEqual(names(team).sort(), ["dev", "general", "noise"]);
    const dev = row(b, "C0DEV");
    assert.equal(dev.kind, "private");
    assert.equal(dev.private, true);
    assert.equal(dev.guild, "T0TEAM");
    assert.equal(row(b, "C0MUTED").muted, true);
    const dms = guild(b, "0").channels;
    assert.deepEqual(names(dms), ["Aino", "Aino, ville"]);
    assert.equal(dms[0].kind, "dm");
    assert.equal(dms[0].preview, "hey you");
    assert.equal(dms[0].latest, "110.000000");
});

test("sections, unread merge and bootstrap", () => {
    const b = boot(phone());
    assert.deepEqual(b.sections.map((s) => s.title), ["Starred", "Work", "Channels", "Direct messages"]);
    const [star, work, chans, dms] = b.sections;
    assert.deepEqual(star.channels, ["C0DEV"]);
    assert.deepEqual(work.channels, ["C0MUTED"]);
    assert.deepEqual(chans.channels, ["C0GENERAL"]);
    assert.deepEqual(dms.channels.slice().sort(), ["C0GROUP", "D0AINO"]);
    assert.equal(row(b, "C0DEV").category, "Starred");
    const g = row(b, "C0GENERAL");
    assert.ok(g.unread >= 1 && g.has_unread);
    assert.equal(g.mentions, 1);
    assert.equal(g.last_read, "100.000000");
    assert.equal(b.proto, 2);
    assert.equal(b.team.name, "Acme");
    assert.deepEqual(b.top_emoji.slice(0, 2), ["+1", "joy"]);
});

test("messages: history order, rendering and the cache", () => {
    const p = phone();
    p.responses["conversations.history"] = { messages: [
        { ts: "105.000000", user: "U0AINO", text: "hi <@U0ME>" },
        { ts: "104.000000", user: "U0ME", text: "first" },
    ], has_more: false };
    const r = p.req("GET", "/messages?channel=C0GENERAL&limit=50").data;
    assert.deepEqual(p.last("conversations.history").params, { channel: "C0GENERAL", limit: "50" });
    assert.deepEqual(r.messages.map((m) => m.id), ["104.000000", "105.000000"]);
    assert.equal(r.messages[1].highlight, true);
    assert.equal(r.messages[1].text, "hi @Me");
    assert.equal(r.messages[0].mine, true);
    assert.equal(r.more_before, false);
    // Cached now: a second page comes without asking Slack again.
    const n = p.of("conversations.history").length;
    p.req("GET", "/messages?channel=C0GENERAL&after=104.000000");
    assert.equal(p.of("conversations.history").length, n);
    p.req("GET", "/messages?channel=C0GENERAL&before=104.000000&limit=30");
    assert.deepEqual(p.last("conversations.history").params,
                     { channel: "C0GENERAL", limit: "30", latest: "104.000000", inclusive: "false" });
    assert.equal(p.req("GET", "/messages?channel=CNOPE").status, 404);
    assert.equal(p.req("GET", "/messages?channel=bad").status, 400);
});

test("send: mentions expanded, @channel defused, one message per nonce", () => {
    const p = phone();
    p.responses["conversations.history"] = { messages: [{ ts: "105.000000", user: "U0AINO", text: "hello" }] };
    p.req("GET", "/messages?channel=C0GENERAL");
    p.responses["chat.postMessage"] = (c) => ({ ts: "200.000000", message: { ts: "200.000000", user: "U0ME", text: c.params.text } });
    const r = p.req("POST", "/messages", { channel: "C0GENERAL", content: "@Aino see #dev & @channel <b>", nonce: "n1" });
    assert.equal(r.status, 200);
    const sent = p.last("chat.postMessage").params;
    assert.equal(sent.text, "<@U0AINO> see <#C0DEV> &amp; @​channel &lt;b&gt;");
    assert.equal(r.data.message.nonce, "n1");
    assert.equal(r.data.message.mine, true);
    const again = p.req("POST", "/messages", { channel: "C0GENERAL", content: "@Aino see", nonce: "n1" });
    assert.equal(again.data.message.id, "200.000000");
    assert.equal(p.of("chat.postMessage").length, 1);
    assert.equal(p.req("POST", "/messages", { channel: "C0GENERAL", content: "   " }).data.error, "empty_message");
});

test("send rate limit: the fifth quick message is refused with retry_after", () => {
    const p = phone();
    p.responses["chat.postMessage"] = (c) => ({ ts: String(300 + p.of("chat.postMessage").length) + ".000000" });
    const st = [];
    for (let i = 0; i < 5; i++) p.D.request("POST", "/messages", { channel: "C0DEV", content: "m" + i, nonce: "x" + i }, (s) => st.push(s));
    p.run(10000);
    assert.deepEqual(st.slice().sort(), [200, 200, 200, 200, 429]);
});

test("delete and mute share the send bucket with sends (relay parity)", () => {
    const p = phone();
    p.responses["chat.postMessage"] = (c) => ({ ts: String(300 + p.of("chat.postMessage").length) + ".000000" });
    boot(p);
    p.responses["conversations.history"] = { messages: [{ ts: "104.000000", user: "U0ME", text: "first" }], has_more: false };
    p.req("GET", "/messages?channel=C0GENERAL&limit=50");  // load the history so 104 is known as ours
    // issue everything at the same clock tick: the burst of 4 is spent on sends,
    // so delete and mute are refused before any time passes and the bucket refills
    const st = [];
    const ask = (path, body) => p.D.request("POST", path, body, (s, d) => st.push({ path, status: s, data: d }));
    for (let i = 0; i < 4; i++) ask("/messages", { channel: "C0DEV", content: "m" + i, nonce: "y" + i });
    ask("/delete", { channel: "C0GENERAL", message: "104.000000" });
    ask("/mute", { channel: "C0GENERAL", on: true });
    p.run(10000);
    assert.deepEqual(st.filter((r) => r.path === "/messages").map((r) => r.status), [200, 200, 200, 200]);
    for (const r of st.filter((r) => r.path !== "/messages")) {
        assert.equal(r.status, 429, r.path);
        assert.equal(r.data.error, "rate_limited", r.path);
        assert.ok(r.data.retry_after > 0, r.path);
    }
    assert.equal(p.of("users.prefs.set").length, 0, "a limited mute never reaches Slack");
});

test("events: long-poll wakes on new activity, aborts, resets on a stale epoch", () => {
    const p = phone();
    const b = boot(p);
    let got = null;
    p.D.request("GET", "/events?since=" + b.seq + "&epoch=" + b.epoch + "&timeout=25&channel=C0GENERAL", null,
                (s, d) => { got = d; });
    p.run(1000);
    assert.equal(got, null);
    p.responses["chat.postMessage"] = { ts: "400.000000" };
    p.D.request("POST", "/messages", { channel: "C0GENERAL", content: "yo" }, () => {});
    p.run(3000);
    assert.ok(got, "the long-poll answered");
    assert.ok(got.events.some((e) => e.type === "msg" && e.message.id === "400.000000"));
    assert.ok(got.events.some((e) => e.type === "unread" && e.channel === "C0GENERAL"));
    const stale = p.req("GET", "/events?since=0&epoch=nope&timeout=0").data;
    assert.equal(stale.reset, true);
    // An aborted poll never answers.
    let late = null;
    const h = p.D.request("GET", "/events?since=" + got.seq + "&epoch=" + b.epoch + "&timeout=25", null, (s, d) => { late = d; });
    h.abort();
    p.run(30000);
    assert.equal(late, null);
});

test("polling tier B: a watched channel's new message, edit and delete reach the phone", () => {
    const p = phone();
    p.responses["conversations.history"] = { messages: [{ ts: "105.000000", user: "U0AINO", text: "one" }] };
    const b = boot(p);
    p.req("GET", "/messages?channel=C0GENERAL");
    const events = [];
    let since = b.seq;
    function listen() {
        p.D.request("GET", "/events?since=" + since + "&epoch=" + b.epoch + "&timeout=25&channel=C0GENERAL", null, (s, d) => {
            if (d && d.events) { events.push(...d.events); since = d.seq; }
            listen();
        });
    }
    listen();
    p.responses["conversations.history"] = { messages: [
        { ts: "106.000000", user: "U0AINO", text: "two" },
        { ts: "105.000000", user: "U0AINO", text: "one, edited", edited: { ts: "106.5" } },
    ] };
    p.run(4000);
    assert.ok(events.some((e) => e.type === "msg" && e.message.id === "106.000000"), "new message");
    assert.ok(events.some((e) => e.type === "edit" && e.message.text === "one, edited"), "edit");
    p.responses["conversations.history"] = { messages: [{ ts: "105.000000", user: "U0AINO", text: "one, edited", edited: { ts: "106.5" } }] };
    p.run(4000);
    assert.ok(events.some((e) => e.type === "del" && e.id === "106.000000"), "delete");
    const ping = events.find((e) => e.type === "unread" && e.ping);
    assert.equal(ping.ping.kind, "channel");
});

test("reactions, edit and delete of your own messages", () => {
    const p = phone();
    p.responses["conversations.history"] = { messages: [
        { ts: "104.000000", user: "U0ME", text: "mine" },
        { ts: "105.000000", user: "U0AINO", text: "theirs" },
    ] };
    p.req("GET", "/messages?channel=C0GENERAL");
    let r = p.req("POST", "/react", { channel: "C0GENERAL", message: "105.000000", emoji: ":thumbsup:", on: true });
    assert.equal(r.status, 200);
    assert.deepEqual(p.last("reactions.add").params, { channel: "C0GENERAL", timestamp: "105.000000", name: "thumbsup" });
    r = p.req("POST", "/edit", { channel: "C0GENERAL", message: "105.000000", content: "x" });
    assert.equal(r.status, 403);
    p.responses["chat.update"] = { ts: "104.000000", text: "mine, fixed" };
    r = p.req("POST", "/edit", { channel: "C0GENERAL", message: "104.000000", content: "mine, fixed" });
    assert.equal(r.data.message.text, "mine, fixed");
    assert.equal(r.data.message.edited, true);
    r = p.req("POST", "/delete", { channel: "C0GENERAL", message: "104.000000" });
    assert.equal(r.status, 200);
    const left = p.req("GET", "/messages?channel=C0GENERAL").data.messages.map((m) => m.id);
    assert.deepEqual(left, ["105.000000"]);
});

test("read markers: mark read acks Slack and clears the count; persists", () => {
    const p = phone();
    const r = p.req("POST", "/read", { channel: "C0GENERAL", ts: "105.000000" });
    assert.equal(r.data.unread, 0);
    assert.equal(r.data.has_unread, false);
    assert.deepEqual(p.last("conversations.mark").params, { channel: "C0GENERAL", ts: "105.000000" });
    p.run(5000);
    assert.equal(JSON.parse(p.store.rs).C0GENERAL, "105.000000");
    const u = p.req("POST", "/unread-from", { channel: "C0GENERAL", ts: "105.000000" }).data;
    assert.equal(u.last_read, "104.999999");
    assert.equal(u.has_unread, true);
});

test("Slack errors map to the relay's codes, and 429s are retried or reported", () => {
    const p = phone();
    p.responses["pins.list"] = { ok: false, error: "channel_not_found" };
    let r = p.req("GET", "/pins?channel=C0DEV");
    assert.equal(r.status, 404);
    assert.equal(r.data.error, "unknown_channel");
    p.responses["pins.list"] = { ok: false, error: "something_new" };
    r = p.req("GET", "/pins?channel=C0DEV");
    assert.equal(r.status, 502);
    assert.deepEqual(r.data, { error: "slack_error", detail: "something_new" });
    p.status["search.modules"] = [[429, "120"]];
    r = p.req("GET", "/search?q=hello");
    assert.equal(r.status, 429);
    assert.equal(r.data.error, "rate_limited");
    p.status["search.modules"] = [[429, "1"]];
    p.responses["search.modules"] = { items: [], module: "messages" };
    const n = p.of("search.modules").length;
    r = p.req("GET", "/search?q=hello");
    assert.equal(r.status, 200);
    assert.equal(p.of("search.modules").length, n + 2);
});

test("search is rate-limited locally too: 1 per 2 s, mirroring the relay (parity)", () => {
    const p = phone();
    p.responses["search.modules"] = { items: [], module: "messages" };
    const st = [];
    p.D.request("GET", "/search?q=a", null, (s, d) => st.push([s, d && d.error]));
    p.D.request("GET", "/search?q=b", null, (s, d) => st.push([s, d && d.error]));
    p.run(100);  // flush the first answer (the bucket check already ran at issue time)
    assert.deepEqual(st.map((x) => x[0]).sort(), [200, 429]);  // the 429 answers synchronously, so order varies
    assert.equal(st.find((x) => x[0] === 429)[1], "rate_limited");
});

test("an invalid_auth answer ends the session everywhere", () => {
    const p = phone();
    assert.ok(p.store.session);
    p.responses["pins.list"] = { ok: false, error: "invalid_auth" };
    const r = p.req("GET", "/pins?channel=C0DEV");
    assert.equal(r.status, 409);
    assert.equal(r.data.error, "signed_out");
    p.run(1000);
    assert.equal(p.store.session, undefined);
    assert.equal(p.headers, null);
    const st = p.req("GET", "/login").data;
    assert.equal(st.signed_in, false);
    assert.equal(st.ended, "invalid_auth");
    assert.equal(boot(p).guilds.length, 0);
});

test("sign-in: workspace, email code with 2FA, session from Set-Cookie", () => {
    const p = phone({ session: false });
    assert.equal(p.req("GET", "/login").data.signed_in, false);
    p.responses["auth.findTeam"] = { team_id: "T0TEAM", team_name: "Acme", sso: false };
    let st = p.req("POST", "/login/team", { domain: "https://acme.slack.com/" }).data;
    assert.deepEqual(p.last("auth.findTeam").params, { domain: "acme" });
    assert.equal(st.login.step, "team");
    assert.equal(st.login.team, "Acme");
    st = p.req("POST", "/login/email", { email: "me@example.com" }).data;
    assert.deepEqual(p.last("auth.emailToken").params, { user: "me@example.com", email: "me@example.com", team: "T0TEAM" });
    assert.equal(st.login.step, "email_sent");
    p.responses["auth.loginMagic"] = [{ ok: false, error: "two_factor_required" },
                                      { token: FAKE_TOKEN, user: "U0ME", team: "T0TEAM" }];
    st = p.req("POST", "/login/code", { link: "https://acme.slack.com/z-app-1-abcdef" }).data;
    assert.equal(st.login.step, "two_factor");
    assert.equal(p.last("auth.loginMagic").params.magic_token, "z-app-1-abcdef");
    p.setCookie["auth.loginMagic"] = FAKE_D;    // Slack's answer carries Set-Cookie: d=...
    st = p.req("POST", "/login/code", { link: "https://acme.slack.com/z-app-1-abcdef", pin: "123 456" }).data;
    assert.equal(p.last("auth.loginMagic").params.two_factor_pin, "123456");
    assert.equal(st.signed_in, true);
    p.run(60000);
    assert.deepEqual(JSON.parse(p.store.session), { token: FAKE_TOKEN, d: FAKE_D, team_id: "T0TEAM", user_id: "U0ME", domain: "acme" });
    assert.equal(boot(p).ready, true);
    // Sign out: Slack is told, the phone forgets the session.
    p.responses["auth.signout"] = {};
    st = p.req("POST", "/logout", { confirm: "yes" }).data;
    assert.equal(st.signed_in, false);
    assert.equal(p.last("auth.signout").params.reason, "symbslack_sign_out");
    assert.equal(p.store.session, undefined);
    assert.equal(p.headers, null);
});

test("sign-in by pasted token checks it with auth.test", () => {
    const p = phone({ session: false });
    let r = p.req("POST", "/login/token", { token: "nope", d: "nope" });
    assert.equal(r.status, 400);
    assert.equal(r.data.error, "bad_token");
    p.responses["auth.test"] = { team_id: "T0TEAM", user_id: "U0ME", team: "Acme", url: "https://acme.slack.com/" };
    r = p.req("POST", "/login/token", { token: FAKE_TOKEN, d: "d=" + FAKE_D });
    assert.equal(r.data.signed_in, true);
    assert.equal(JSON.parse(p.store.session).domain, "acme");
});

test("magic tokens are found in every link shape", () => {
    const m = (s) => load("direct.js").testing.magicTokenFrom(s);
    assert.equal(m("ul-slack://magic-login-sso/abc123"), "abc123");
    assert.equal(m("https://app.slack.com/x/magic-login-sso/tok999"), "tok999");
    assert.equal(m("https://acme.slack.com/?magic_token=q1q1q1"), "q1q1q1");
    assert.equal(m("https://acme.slack.com/#token=f2f2f2"), "f2f2f2");
    assert.equal(m("https://acme.slack.com/z-app-T1-2-xyz"), "z-app-T1-2-xyz");
    assert.equal(m("abcdef"), "abcdef");
    assert.equal(m("abc"), null);
});

test("images: relay paths become image://symbslack ids", () => {
    const p = phone();
    const D = p.D;
    const u = "https://avatars.slack-edge.com/me_72.png";
    assert.equal(D.imageUrl("/media?s=64&u=" + encodeURIComponent(u) + "&shape=circle"),
                 "image://symbslack/m/64/c/" + Buffer.from(u).toString("base64url"));
    assert.match(D.imageUrl("/avatar?s=40&id=U0AINO&name=Aino"), /^image:\/\/symbslack\/l\/40\/[0-9a-f]{6}\/QWlubw$/);
    const party = D.imageUrl("/emoji?name=partyparrot&s=20");
    assert.equal(party, "image://symbslack/e/20/" + Buffer.from("https://emoji.slack-edge.com/T0TEAM/partyparrot/abc.gif").toString("base64url") +
                        "/" + Buffer.from("partyparrot").toString("base64url"));
    const shipit = D.imageUrl("/emoji?name=shipit&s=20").split("/");     // an alias: the same picture
    assert.equal(shipit[5], party.split("/")[5]);
    assert.equal(shipit[6], Buffer.from("shipit").toString("base64url"));
    const thumbs = D.imageUrl("/emoji?name=thumbsup&s=20").split("/");
    assert.equal(Buffer.from(thumbs[5], "base64url").toString(), "https://a.slack-edge.com/production-standard-emoji-assets/14.0/google-medium/1f44d.png");
    assert.equal(D.imageUrl("/emoji?name=notanemoji&s=20").split("/")[5], "-");
    assert.equal(D.testing.b64("ÄÖ✓"), Buffer.from("ÄÖ✓").toString("base64url"));
});

test("threads, activity and search answer in the protocol's shapes", () => {
    const p = phone();
    p.responses["conversations.replies"] = { messages: [
        { ts: "105.000000", thread_ts: "105.000000", user: "U0AINO", text: "root", reply_count: 1, subscribed: true },
        { ts: "106.000000", thread_ts: "105.000000", user: "U0ME", text: "reply" },
    ] };
    const th = p.req("GET", "/thread?channel=C0GENERAL&ts=105.000000").data;
    assert.equal(th.root.id, "105.000000");
    assert.deepEqual(th.messages.map((m) => m.id), ["106.000000"]);
    assert.equal(th.following, true);
    assert.equal(th.where, "#general");
    p.responses["activity.feed"] = { items: [{ key: "k1", feed_ts: "107.000000", is_unread: true,
        item: { type: "at_user", message: { ts: "107.000000", channel: "C0GENERAL", user: "U0AINO", text: "hey <@U0ME>" } } }] };
    p.responses["activity.badgeCounts"] = { has_any_unreads: true, activity_unread_count_by_entry_type: { at_user: 1 } };
    const act = p.req("GET", "/activity").data;
    assert.equal(act.items.length, 1);
    assert.equal(act.items[0].title, "Aino mentioned you");
    assert.equal(act.items[0].where, "#general");
    assert.equal(act.items[0].kind, "mention");
    assert.deepEqual(act.badges, { any: true, by_type: { at_user: 1 } });
    p.responses["search.modules"] = { module: "messages", items: [
        { ts: "105.000000", user: "U0AINO", text: "found it", channel: { id: "C0GENERAL", name: "general" } }],
        pagination: { next_cursor: "c2" } };
    const s = p.req("GET", "/search?q=found").data;
    assert.equal(s.items[0].author, "Aino");
    assert.equal(s.items[0].where, "#general");
    assert.equal(s.more, true);
    assert.equal(p.req("GET", "/search?q=x&module=bogus").status, 400);
    assert.equal(p.req("POST", "/upload", {}).data.error, "not_in_direct");
});

test("ts arithmetic matches ids.py", () => {
    const T = load("direct.js").testing;
    assert.equal(T.tsBefore("105.000000"), "104.999999");
    assert.equal(T.tsBefore("0.000000"), "0.000000");
    assert.equal(T.tsAfter("105.999999"), "106.000000");
    assert.equal(T.tsAfter("1712345678.123456"), "1712345678.123457");
});

// ---- performance on the phone: what polling renders, how often, and how much it keeps

function watchChannel(p, cid = "C0GENERAL") {
    const b = boot(p);
    p.req("GET", "/messages?channel=" + cid);
    const events = [];
    let since = b.seq;
    (function listen() {
        p.D.request("GET", "/events?since=" + since + "&epoch=" + b.epoch + "&timeout=25&channel=" + cid, null, (s, d) => {
            if (d && d.events) { events.push(...d.events); since = d.seq; }
            listen();
        });
    })();
    return events;
}

test("polling: a page that did not change is not rendered again", () => {
    const p = phone();
    p.responses["conversations.history"] = { messages: [
        { ts: "105.000000", user: "U0AINO", text: "one" }, { ts: "104.000000", user: "U0AINO", text: "zero" }] };
    const events = watchChannel(p);
    p.run(4000);                                  // the first poll renders each message once
    const perf = p.D.testing.perf;
    const built = perf.built, users = p.of("users.info").length, polls = p.of("conversations.history").length;
    p.run(9000);
    assert.ok(p.of("conversations.history").length >= polls + 2, "it still polls");
    assert.equal(perf.built, built, "no message was rendered again");
    assert.ok(perf.skipped >= 4, "skipped: " + perf.skipped);
    assert.equal(p.of("users.info").length, users);
    // ...and a change in one message is seen: a reaction, then an edit.
    p.responses["conversations.history"] = { messages: [
        { ts: "105.000000", user: "U0AINO", text: "one", reactions: [{ name: "+1", count: 1, users: ["U0AINO"] }] },
        { ts: "104.000000", user: "U0AINO", text: "zero" }] };
    p.run(4000);
    const react = events.filter((e) => e.type === "edit" && e.message.id === "105.000000").pop();
    assert.ok(react && react.message.reactions.length === 1, "reaction arrived");
    assert.equal(perf.built, built + 1, "only the changed message was rendered");
    p.responses["conversations.history"] = { messages: [
        { ts: "105.000000", user: "U0AINO", text: "one, fixed", edited: { user: "U0AINO", ts: "106.5" }, reactions: [{ name: "+1", count: 1, users: ["U0AINO"] }] },
        { ts: "104.000000", user: "U0AINO", text: "zero" }] };
    p.run(4000);
    assert.ok(events.some((e) => e.type === "edit" && e.message.text === "one, fixed"), "edit arrived");
});

test("rawSig moves with everything the phone shows of a message", () => {
    const T = load("direct.js").testing;
    const base = { ts: "1.0", text: "a", files: [{ id: "F1", name: "x.png", size: 5, mimetype: "image/png", url_private: "https://u/1" }] };
    const sig = (m) => T.rawSig(m, "U0ME");
    assert.equal(sig(base), sig(JSON.parse(JSON.stringify(base))));
    assert.notEqual(sig(base), sig({ ...base, text: "b" }));
    assert.notEqual(sig(base), sig({ ...base, edited: { ts: "2.0" } }));
    assert.notEqual(sig(base), sig({ ...base, reply_count: 2 }));
    assert.notEqual(sig(base), sig({ ...base, latest_reply: "3.0" }));
    assert.notEqual(sig(base), sig({ ...base, files: [{ ...base.files[0], thumb_360: "https://u/t" }] }));   // its thumbnail got ready
    assert.notEqual(sig(base), sig({ ...base, files: [] }));
    const r1 = { ...base, reactions: [{ name: "+1", count: 2, users: ["U0A", "U0B"] }] };
    assert.notEqual(sig(r1), sig({ ...r1, reactions: [{ name: "+1", count: 2, users: ["U0A", "U0ME"] }] }));   // yours
    assert.notEqual(sig(r1), sig({ ...r1, reactions: [{ name: "+1", count: 3, users: ["U0A", "U0B"] }] }));
});

test("polling: a quiet channel is polled less often, and a new message brings the pace back", () => {
    const p = phone();
    p.responses["conversations.history"] = { messages: [{ ts: "105.000000", user: "U0AINO", text: "one" }] };
    const events = watchChannel(p);
    p.run(60000);                                 // quiet for longer than QUIET_AFTER
    const n0 = p.of("conversations.history").length;
    p.run(12000);
    const quiet = p.of("conversations.history").length - n0;
    assert.ok(quiet >= 1 && quiet <= 2, "quiet polls in 12 s: " + quiet);
    p.responses["conversations.history"] = { messages: [
        { ts: "106.000000", user: "U0AINO", text: "two" }, { ts: "105.000000", user: "U0AINO", text: "one" }] };
    p.run(7000);                                  // seen within one quiet interval
    assert.ok(events.some((e) => e.type === "msg" && e.message.id === "106.000000"), "new message");
    const n1 = p.of("conversations.history").length;
    p.run(12000);
    assert.ok(p.of("conversations.history").length - n1 >= 3, "back to the 3 s pace");
});

test("memory: a long channel is cut to its newest rows and idle channels keep a short tail", () => {
    const p = phone();
    const T = p.D.testing;
    const msg = (cid, i) => ({ id: i + ".000000", ts: i + ".000000", channel: cid, guild: "T0TEAM", text: "m" + i, thread_ts: "",
        author: { id: "U0AINO", name: "Aino" }, mine: false, highlight: false, system: false, thread: null, files: [], reactions: [] });
    for (let i = 1000; i < 1500; i++) T.ingest(msg("C0GENERAL", i));
    const n = Object.keys(T.state().store.ch.C0GENERAL.map).length;
    assert.ok(n <= 350 && n >= 300, "rows kept: " + n);
    assert.ok(T.state().store.ch.C0GENERAL.map["1499.000000"], "the newest is kept");
    assert.ok(!T.state().store.ch.C0GENERAL.map["1000.000000"], "the oldest is gone");
    // Opening more than six conversations trims the ones not touched lately.
    const ids = ["C0DEV", "C0MUTED", "D0AINO", "C0GROUP"];
    for (const cid of ids) for (let i = 1000; i < 1100; i++) T.ingest(msg(cid, i));
    p.responses["conversations.history"] = { messages: [] };
    for (const cid of ["C0GENERAL", "C0DEV", "C0MUTED", "D0AINO", "C0GROUP"]) p.req("GET", "/messages?channel=" + cid);
    const sizes = (cid) => Object.keys(T.state().store.ch[cid].map).length;
    assert.ok(sizes("C0GENERAL") > 100, "five open conversations are all kept whole");
    // Fake a long list of channels with cached rows, then open one: the least recent are cut.
    for (let k = 0; k < 6; k++) { const cid = "C0X" + k; for (let i = 1000; i < 1100; i++) T.ingest(msg(cid, i)); }
    p.req("GET", "/messages?channel=C0GENERAL");
    const cut = Object.keys(T.state().store.ch).filter((c) => sizes(c) <= 60);
    assert.ok(cut.length >= 3, "cold conversations trimmed: " + cut.join());
    assert.ok(sizes("C0GENERAL") > 100, "the open one is untouched");
});

test("saving: read markers after 3 s, the users table once and later", () => {
    const p = phone();
    p.run(30000);
    const writes = [];
    p.D.testing.state().store;                    // the store exists
    const rs0 = p.store.rs, users0 = p.store.users;
    p.req("POST", "/read", { channel: "C0GENERAL", ts: "105.000000" });
    p.run(3500);
    assert.equal(JSON.parse(p.store.rs).C0GENERAL, "105.000000", "read marker saved within 3.5 s");
    p.responses["conversations.history"] = { messages: [{ ts: "120.000000", user: "U0NEWBIE", text: "hi" }] };
    p.req("GET", "/messages?channel=C0DEV");
    p.run(5000);
    assert.equal(p.store.users, users0, "users table not written yet");
    p.run(20000);
    assert.ok(JSON.parse(p.store.users).U0NEWBIE, "users table written after the wait");
});
