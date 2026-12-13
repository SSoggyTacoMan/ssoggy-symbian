.pragma library
// Direct mode: the relay, inside the app. The phone talks to slack.com itself and this
// file answers the same paths with the same JSON as relay/slackrelay (docs/PROTOCOL.md),
// so no page knows which mode it runs in.
//
// It is a port, module by module, of the relay:
//   core.py        -> "Relay" (cache glue, unread merge, sends, threads, search, activity)
//   slack_bridge.py-> "Bridge" (Slack's web-client API, polling tier B; no WebSocket yet)
//   slack_http.py  -> slackCall (soft limits, 429 retries, Slack errors)
//   slack_auth.py  -> sign-in (workspace, email code + 2FA, SSO from the phone's browser,
//                     a pasted token and d cookie)
//   hub.py, store.py, unread.py, ratelimit.py, api.py
// Rendering is js/render.js (tested byte for byte against render.py).
//
// The Slack session (xoxc- token + d cookie) lives on the phone in this mode: in the
// app's private settings database and in the network manager, which adds the Cookie,
// Authorization and User-Agent headers to slack.com requests (QML's XMLHttpRequest may
// not set Cookie or User-Agent). docs/DIRECT-MODE.md spells out what that risks.
//
// ES3 only (Qt 4.7): no let/const/arrows, no Object.keys, and no reserved words as
// property names (.catch, .delete, .default).

var VERSION = "1.0.0";
var DM_GUILD = "0";
var TS_RE = /^\d{1,12}(\.\d{1,9})?$/;
var CHANNEL_RE = /^[CDG][A-Z0-9]{2,30}$/;
var EMOJI_NAME_RE = /^[a-z0-9_+'\-]{1,80}(::skin-tone-[2-6])?$/;
var MAX_CONTENT = 4000;
var NONCE_TTL = 600000;
var QUOTE_TTL = 600000;
var QUOTE_WAIT = 1500;
var LONGPOLL_MAX = 30;
// Memory on the phone: the page keeps ~100 rows, so a channel needs few more here. The newest
// WARM_CHANNELS conversations keep KEEP_PER_CHANNEL messages; the rest are cut to COLD_KEEP.
var KEEP_PER_CHANNEL = 300, PRUNE_SLACK = 50;
var WARM_CHANNELS = 6, COLD_KEEP = 60;
// Polling: a watched channel is polled every 3 s while it is busy and every QUIET_EVERY
// seconds once QUIET_AFTER seconds passed without a change (radio + CPU wake-ups cost battery).
var QUIET_AFTER = 45, QUIET_EVERY = 6;
// Anything slower than this (ms) on the phone is logged with what it was doing.
var SLOW_MS = 150;
var SEND_BURST = 4, SEND_INTERVAL = 1500;
var MAX_RETRIES = 2, MAX_WAIT = 30;
var SOFT_LIMITS = {
    "chat.postMessage": 1000, "chat.update": 1000, "chat.delete": 1000,
    "reactions.add": 500, "reactions.remove": 500, "search.modules": 2000,
    "users.info": 50, "conversations.history": 200, "conversations.replies": 200,
    "client.counts": 2000
};
var AUTH_ERRORS = { invalid_auth: 1, token_revoked: 1, account_inactive: 1, not_authed: 1,
                    token_expired: 1, user_removed_from_team: 1, team_disabled: 1 };
var TWO_FACTOR_ERRORS = { two_factor_required: 1, missing_two_factor_pin: 1, two_factor_setup_required: 1 };
var SSO_REDIRECT = "ul-slack://";
var FRIENDLY = {
    team_not_found: "Slack doesn't know that workspace.",
    invalid_email: "That email address doesn't look right.",
    user_not_found: "No account with that email in this workspace.",
    invalid_magic_token: "That sign-in link has expired or was used already. Ask for a new one.",
    expired_magic_token: "That sign-in link has expired. Ask for a new one.",
    invalid_two_factor_pin: "That two-factor code is wrong.",
    ratelimited: "Slack asked to slow down. Wait a minute and try again.",
    network: "Slack can't be reached from this phone.",
    invalid_auth: "Slack didn't accept that token and cookie.",
    not_authed: "Slack didn't accept that token and cookie."
};
var DEFAULT_ACTIVITY_TYPES = [
    "at_user", "at_user_group", "at_channel", "at_everyone", "bot_dm_bundle",
    "external_channel_invite", "external_dm_invite", "internal_channel_invite",
    "quietly_added_to_channel", "keyword", "message_reaction", "list_record_edited",
    "list_user_mentioned", "list_record_assigned", "thread_v2", "saved_reminder",
    "list_todo_notification", "list_approval_request", "list_approval_reviewed", "dm",
    "unjoined_channel_mention", "prejoin_dm_welcome_party_alert"
];
var DEFAULT_VIEWS = [
    { id: "all", title: "All", types: [] },
    { id: "mentions", title: "Mentions", types: ["at_user", "at_user_group", "at_channel", "at_everyone", "keyword"] },
    { id: "threads", title: "Threads", types: ["thread_v2"] },
    { id: "reactions", title: "Reactions", types: ["message_reaction"] },
    { id: "invites", title: "Invites", types: ["internal_channel_invite", "external_channel_invite",
                                               "external_dm_invite", "quietly_added_to_channel"] }
];
var ACTIVITY_LABELS = {
    at_user: "mentioned you", at_user_group: "mentioned your group", at_channel: "mentioned a channel",
    at_everyone: "mentioned everyone", dm: "sent you a message", bot_dm_bundle: "sent you a message",
    thread_v2: "replied in a thread", message_reaction: "reacted to your message",
    keyword: "matched a keyword you follow", internal_channel_invite: "invited you to a channel",
    external_channel_invite: "invited you to a channel", external_dm_invite: "invited you to a DM",
    quietly_added_to_channel: "added you to a channel"
};
var ACTIVITY_KINDS = {
    at_user: "mention", at_user_group: "mention", at_channel: "mention", at_everyone: "mention",
    keyword: "mention", thread_v2: "thread", message_reaction: "reaction", dm: "dm", bot_dm_bundle: "dm"
};

var env = null;      // what DirectBackend.qml (or a test) gives init()
var R = null;        // js/render.js
var gen = 0;         // bumped on shutdown and session changes: late answers are dropped
var stopped = false;

// ======================================================================== small helpers
function own(o, k) { return Object.prototype.hasOwnProperty.call(o, k); }
function keys(o) { var out = []; for (var k in o) if (own(o, k)) out.push(k); return out; }
function str(v) { return typeof v === "string" ? v : ""; }
function isArray(v) { return Object.prototype.toString.call(v) === "[object Array]"; }
function obj(v) { return v && typeof v === "object" && !isArray(v) ? v : null; }
function arr(v) { return isArray(v) ? v : []; }
function copy(o) { var out = {}; for (var k in o) if (own(o, k)) out[k] = o[k]; return out; }
function extend(a, b) { var out = copy(a); for (var k in b) if (own(b, k)) out[k] = b[k]; return out; }
function trim(s) { return String(s).replace(/^\s+|\s+$/g, ""); }
function now() { return env.now(); }
function indexOf(a, v) { for (var i = 0; i < a.length; i++) if (a[i] === v) return i; return -1; }
function intOr(v, d) { var n = parseInt(v, 10); return isNaN(n) ? d : n; }
function isNum(v) { return typeof v === "number" && !isNaN(v); }

function validTs(ts) { return !!ts && typeof ts === "string" && TS_RE.test(ts); }
function tsCmp(a, b) { return R.tsCmp(a, b); }
function tsMax() {
    var best = null;
    for (var i = 0; i < arguments.length; i++) {
        var t = arguments[i];
        if (validTs(t) && (best === null || tsCmp(t, best) > 0)) best = t;
    }
    return best;
}
function tsParts(ts) {
    if (!validTs(ts)) return [0, 0];
    var i = ts.indexOf(".");
    var frac = i < 0 ? "" : ts.substring(i + 1);
    return [parseInt(i < 0 ? ts : ts.substring(0, i), 10), parseInt((frac + "000000000").substring(0, 9), 10)];
}
function tsFmt(sec, ns) {
    var f = String(Math.floor(ns / 1000));
    while (f.length < 6) f = "0" + f;
    return String(sec) + "." + f;
}
function tsBefore(ts) {      // ids.ts_before: one microsecond earlier
    var p = tsParts(ts), sec = p[0], ns = p[1] - 1000;
    if (ns < 0) { sec -= 1; ns += 1000000000; }
    if (sec < 0) return "0.000000";
    return tsFmt(sec, ns);
}
function tsAfter(ts) {       // core.ts_after: one microsecond later
    var p = tsParts(ts), sec = p[0], ns = p[1] + 1000;
    if (ns >= 1000000000) { sec += 1; ns -= 1000000000; }
    return tsFmt(sec, ns);
}
function sortByTs(list, field) {
    list.sort(function (a, b) { return tsCmp(field ? a[field] : a, field ? b[field] : b); });
    return list;
}

// Query strings: "/messages?channel=C1&limit=50" -> {path, q}
function parseQuery(path) {
    var i = path.indexOf("?");
    var out = { path: i < 0 ? path : path.substring(0, i), q: {} };
    if (i < 0) return out;
    var parts = path.substring(i + 1).split("&");
    for (var j = 0; j < parts.length; j++) {
        if (!parts[j]) continue;
        var eq = parts[j].indexOf("=");
        var k = eq < 0 ? parts[j] : parts[j].substring(0, eq);
        var v = eq < 0 ? "" : parts[j].substring(eq + 1);
        try { out.q[decodeURIComponent(k)] = decodeURIComponent(v.replace(/\+/g, " ")); } catch (e) {}
    }
    return out;
}

// slack_http._form: null dropped, booleans as true/false, lists and dicts as JSON.
function formEncode(params) {
    var out = [];
    for (var k in params) {
        if (!own(params, k)) continue;
        var v = params[k];
        if (v === null || v === undefined) continue;
        if (typeof v === "boolean") v = v ? "true" : "false";
        else if (typeof v === "object") v = JSON.stringify(v);
        else v = String(v);
        out.push(encodeURIComponent(k) + "=" + encodeURIComponent(v));
    }
    return out.join("&");
}
function dropNulls(params) {
    var out = {};
    for (var k in params) if (own(params, k) && params[k] !== null && params[k] !== undefined) out[k] = params[k];
    return out;
}

function utf8(s) { return unescape(encodeURIComponent(s)); }
var B64 = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_";
function base64url(bytes) {    // bytes: a string of char codes 0..255
    var out = "";
    for (var i = 0; i < bytes.length; i += 3) {
        var a = bytes.charCodeAt(i), b = bytes.charCodeAt(i + 1), c = bytes.charCodeAt(i + 2);
        var n = (a << 16) | ((b || 0) << 8) | (c || 0);
        out += B64.charAt((n >> 18) & 63) + B64.charAt((n >> 12) & 63);
        if (i + 1 < bytes.length) out += B64.charAt((n >> 6) & 63);
        if (i + 2 < bytes.length) out += B64.charAt(n & 63);
    }
    return out;
}
function b64(s) { return base64url(utf8(String(s))); }

function randomHex(n) {
    if (env.randomHex) { var h = env.randomHex(n); if (h) return h; }
    var s = "";
    for (var i = 0; i < n * 2; i++) s += "0123456789abcdef".charAt(Math.floor(Math.random() * 16));
    return s;
}

// ======================================================================== Task
// A small promise. Handlers run as soon as a task settles (no timer per step: creating
// QML Timers is expensive on the phone). `fail` because .catch is not ES3.
function Task(fn) {
    this.st = 0;          // 0 pending, 1 done, 2 failed
    this.v = undefined;
    this.cbs = [];
    var self = this;
    try {
        fn(function (v) { self.settle(1, v); }, function (e) { self.settle(2, e); });
    } catch (e) {
        self.settle(2, e);
    }
}
Task.prototype.settle = function (st, v) {
    if (this.st || this.locked) return;
    var self = this;
    if (st === 1 && v && typeof v.then === "function") {
        this.locked = true;
        v.then(function (x) { self.locked = false; self.settle(1, x); },
               function (e) { self.locked = false; self.settle(2, e); });
        return;
    }
    this.st = st;
    this.v = v;
    var cbs = this.cbs;
    this.cbs = [];
    for (var i = 0; i < cbs.length; i++) cbs[i]();
};
Task.prototype.then = function (ok, bad) {
    var self = this;
    return new Task(function (resolve, reject) {
        function run() {
            var h = self.st === 1 ? ok : bad;
            if (typeof h !== "function") {
                if (self.st === 1) resolve(self.v); else reject(self.v);
                return;
            }
            try { resolve(h(self.v)); } catch (e) { reject(e); }
        }
        if (self.st) run(); else self.cbs.push(run);
    });
};
Task.prototype.fail = function (bad) { return this.then(null, bad); };
function done(v) { return new Task(function (res) { res(v); }); }
function failed(e) { return new Task(function (res, rej) { rej(e); }); }
function all(tasks) {
    return new Task(function (res, rej) {
        var left = tasks.length, out = [], over = false;
        if (!left) { res(out); return; }
        for (var i = 0; i < tasks.length; i++) (function (i) {
            done(tasks[i]).then(function (v) {
                out[i] = v;
                if (--left === 0 && !over) res(out);
            }, function (e) { if (!over) { over = true; rej(e); } });
        })(i);
    });
}
// Runs fns (each returning a Task) at most `limit` at a time; never fails (errors -> null).
function pool(fns, limit) {
    return new Task(function (res) {
        var next = 0, running = 0, out = [];
        if (!fns.length) { res(out); return; }
        function pump() {
            while (running < limit && next < fns.length) {
                (function (i) {
                    running++;
                    var t;
                    try { t = done(fns[i]()); } catch (e) { t = failed(e); }
                    t.then(function (v) { out[i] = v; }, function () { out[i] = null; })
                     .then(function () {
                         running--;
                         if (next >= fns.length && running === 0) res(out);
                         else pump();
                     });
                })(next++);
            }
        }
        pump();
    });
}
function sleep(ms) {
    if (!(ms > 0)) return done(null);
    return new Task(function (res) { env.setTimeout(function () { res(null); }, ms); });
}
// Each step(prev) returns a value or a Task.
function seq(items, step) {
    var t = done(null);
    for (var i = 0; i < items.length; i++) (function (it) {
        t = t.then(function () { return step(it); });
    })(items[i]);
    return t;
}

// ======================================================================== errors
function BackendError(status, code, detail) {
    this.backend = true; this.status = status; this.code = code; this.detail = detail || "";
}
BackendError.prototype.toString = function () { return "BackendError(" + this.code + ")"; };
function RateLimited(retry) { this.rate = true; this.retry_after = retry; }
function SlackError(error, method, status, retry) {
    this.slack = true; this.error = error; this.method = method || ""; this.status = status || 0;
    this.retry = retry; this.auth = !!AUTH_ERRORS[error];
}
SlackError.prototype.toString = function () { return "SlackError(" + this.error + ")"; };
function AuthFailed(code, message) {
    this.authFailed = true; this.code = code;
    this.message = message || FRIENDLY[code] || "Sign-in failed (" + code + ").";
}

function checkChannel(cid) {
    if (!cid || !CHANNEL_RE.test(String(cid))) throw new BackendError(400, "bad_param", "channel");
    return String(cid);
}
function checkTs(ts, name) {
    if (!ts || !TS_RE.test(String(ts))) throw new BackendError(400, "bad_param", name || "ts");
    return String(ts);
}

function log(s) { if (env && env.log) env.log("direct: " + s); }

// ======================================================================== store (store.py)
// In memory: messages are fetched again after a restart. Read markers and the user cache
// persist in the settings database.
var store;
function newStore() {
    return { ch: {}, read: {}, users: {}, kv: {}, readDirty: false, usersDirty: false };
}
function chan(cid) {
    var c = store.ch[cid];
    // sig: raw-message signature of what the last poll built, so an unchanged message is not
    // rendered again (rawSig). n: rows in map, so pruning needs no key scan.
    if (!c) c = store.ch[cid] = { map: {}, del: {}, list: null, all: null, sig: {}, n: 0 };
    return c;
}
function inChannel(m) {
    var t = m.thread_ts || "";
    return !t || t === m.id || m.subtype === "thread_broadcast";
}
function sPut(m) {
    var c = chan(m.channel);
    if (!own(c.map, m.id)) c.n++;
    c.map[m.id] = m;
    delete c.del[m.id];
    c.list = c.all = null;
}
function sPutMany(ms) {
    for (var i = 0; i < ms.length; i++) sPut(ms[i]);
    if (ms.length) sPruneIfBig(ms[0].channel);
}
function sGet(cid, ts) {
    var c = store.ch[cid];
    if (!c || !own(c.map, ts) || c.del[ts]) return null;
    return c.map[ts];
}
function sMarkDeleted(cid, ts) {
    var c = chan(cid);
    if (own(c.map, ts)) { c.del[ts] = true; c.list = c.all = null; }
}
function sAll(cid) {     // every row (deleted too), oldest first
    var c = chan(cid);
    if (!c.all) c.all = sortByTs(keys(c.map));
    return c.all;
}
function sList(cid) {    // the channel's own history, oldest first
    var c = chan(cid);
    if (!c.list) {
        var out = [], ks = sAll(cid);
        for (var i = 0; i < ks.length; i++) {
            var m = c.map[ks[i]];
            if (!c.del[ks[i]] && inChannel(m)) out.push(m);
        }
        c.list = out;
    }
    return c.list;
}
function sLatest(cid, limit) { var l = sList(cid); return l.slice(Math.max(0, l.length - limit)); }
function sAfter(cid, ts, limit) {
    var l = sList(cid), out = [];
    for (var i = 0; i < l.length && out.length < limit; i++) if (tsCmp(l[i].id, ts) > 0) out.push(l[i]);
    return out;
}
function sBefore(cid, ts, limit) {
    var l = sList(cid), out = [];
    for (var i = l.length - 1; i >= 0 && out.length < limit; i--) if (tsCmp(l[i].id, ts) < 0) out.unshift(l[i]);
    return out;
}
function sNewest(cid) { var l = sList(cid); return l.length ? l[l.length - 1].id : null; }
function sRecentAuthors(cid) {
    var c = chan(cid), ks = sAll(cid), out = {};
    for (var i = ks.length - 1, n = 0; i >= 0 && n < 200; i--, n++) {
        var m = c.map[ks[i]];
        var name = String((m.author && m.author.name) || "").toLowerCase();
        if (name && m.author.id && !own(out, name)) out[name] = m.author.id;
    }
    return out;
}
function sPruneTo(cid, keep) {
    var c = chan(cid), ks = sAll(cid);
    if (ks.length <= keep) { c.n = ks.length; return; }
    for (var i = 0; i < ks.length - keep; i++) { delete c.map[ks[i]]; delete c.del[ks[i]]; delete c.sig[ks[i]]; }
    c.n = keep;
    c.list = c.all = null;
}
function sPrune(cid) { sPruneTo(cid, KEEP_PER_CHANNEL); }
// Cheap to call after every put: a counter says when a sort-and-cut is due.
function sPruneIfBig(cid) {
    var c = store.ch[cid];
    if (c && c.n > KEEP_PER_CHANNEL + PRUNE_SLACK) sPrune(cid);
}
// Conversations other than the few in use keep a short tail only. Never the open ones.
var lastUsed = {};
function trimCold(openCid) {
    lastUsed[openCid] = now();
    var ids = [], k;
    for (k in store.ch) if (own(store.ch, k) && store.ch[k].n > COLD_KEEP) ids.push(k);
    if (ids.length <= WARM_CHANNELS) return;
    ids.sort(function (a, b) { return (lastUsed[b] || 0) - (lastUsed[a] || 0); });
    var open = {}, w = watched(), wt = watchedThreads(), i;
    for (i = 0; i < w.length; i++) open[w[i]] = true;
    for (i = 0; i < wt.length; i++) open[wt[i][0]] = true;
    for (i = WARM_CHANNELS; i < ids.length; i++) if (!open[ids[i]]) sPruneTo(ids[i], COLD_KEEP);
}
function sLastRead(cid) { return own(store.read, cid) ? store.read[cid] : null; }
function sSetLastRead(cid, ts, force) {
    var cur = sLastRead(cid);
    if (cur !== null && !force && tsCmp(ts, cur) <= 0) return false;
    store.read[cid] = ts;
    store.readDirty = true;
    saveSoon();
    return true;
}
function sCountsSince(cid, ts) {
    var l = sList(cid), n = 0, hl = 0;
    for (var i = 0; i < l.length; i++) {
        if (tsCmp(l[i].id, ts) > 0 && !l[i].mine) { n++; if (l[i].highlight) hl++; }
    }
    return [n, hl];
}
function sUser(uid) {
    var u = store.users[uid];
    if (!u || now() - u.t > 7 * 86400000) return null;
    return u.u;
}
function sPutUser(u) { store.users[u.id] = { u: u, t: now() }; store.usersDirty = true; saveUsersSoon(); }
function kvGet(k) { return own(store.kv, k) ? store.kv[k] : null; }
function kvSet(k, v) { store.kv[k] = v; }
function sReset() {
    var keep = store ? store.kv : {};
    store = newStore();
    store.kv = keep;
    store.readDirty = store.usersDirty = true;
    saveSoon();
    saveUsersSoon();
}

// Writes go to the phone's settings database (SQLite, synchronous in QML). Read markers are
// small and saved after 3 s; the users table is ~100 KB, so it waits longer and is written
// in one go (a burst of new people at start-up costs one write, not many).
var saveTimer = null, usersTimer = null;
function saveSoon() {
    if (saveTimer || !env) return;
    saveTimer = env.setTimeout(function () { saveTimer = null; saveReads(); }, 3000);
}
function saveUsersSoon() {
    if (usersTimer || !env) return;
    usersTimer = env.setTimeout(function () { usersTimer = null; saveUsers(); }, 20000);
}
function saveReads() {
    if (!env || !store || !store.readDirty) return;
    store.readDirty = false;
    env.kvSet("rs", JSON.stringify(store.read));
}
function saveUsers() {
    if (!env || !store || !store.usersDirty) return;
    store.usersDirty = false;
    var ids = keys(store.users);
    if (ids.length > 600) {    // keep the newest 600
        ids.sort(function (a, b) { return store.users[b].t - store.users[a].t; });
        var kept = {};
        for (var i = 0; i < 600; i++) kept[ids[i]] = store.users[ids[i]];
        store.users = kept;
    }
    env.kvSet("users", JSON.stringify(store.users));
}
function saveNow() { saveReads(); saveUsers(); }
function loadStore() {
    store = newStore();
    try { store.read = JSON.parse(env.kvGet("rs") || "{}") || {}; } catch (e) { store.read = {}; }
    try { store.users = JSON.parse(env.kvGet("users") || "{}") || {}; } catch (e2) { store.users = {}; }
    store.kv.account_id = env.kvGet("account_id");
}

// ======================================================================== hub (hub.py)
var CHANNEL_SCOPED = { msg: 1, edit: 1, del: 1, typing: 1, thread: 1 };
var WATCH_GRACE = 40000;
var hub;
function newHub() { return { epoch: randomHex(4), seq: 0, log: [], waiters: [], watch: {}, threads: {} }; }

function publish(type, fields) {
    hub.seq += 1;
    var ev = { seq: hub.seq, type: type };
    if (fields) for (var k in fields) if (own(fields, k)) ev[k] = fields[k];
    hub.log.push(ev);
    if (hub.log.length > 2000) hub.log.splice(0, hub.log.length - 2000);
    // Wake the long-polls once the current work is done, as the relay's asyncio hub does:
    // everything one action publishes (msg + unread + thread...) goes out in one answer.
    if (!hub.wake && hub.waiters.length) hub.wake = env.setTimeout(wakeWaiters, 0);
    return ev;
}
function wakeWaiters() {
    hub.wake = null;
    var ws = hub.waiters.slice();
    for (var i = 0; i < ws.length; i++) {
        var evs = collect(ws[i].since, ws[i].channel);
        if (evs.length) finishWaiter(ws[i], evs);
    }
}
function touch(channel, thread) {
    var t = now();
    if (channel) {
        hub.watch[channel] = t;
        if (thread) hub.threads[channel + "|" + thread] = t;
    }
}
function watched() {
    var t = now(), out = [];
    for (var k in hub.watch) {
        if (!own(hub.watch, k)) continue;
        if (t - hub.watch[k] > WATCH_GRACE) delete hub.watch[k]; else out.push(k);
    }
    return out;
}
function watchedThreads() {
    var t = now(), out = [];
    for (var k in hub.threads) {
        if (!own(hub.threads, k)) continue;
        if (t - hub.threads[k] > WATCH_GRACE) delete hub.threads[k];
        else out.push(k.split("|"));
    }
    return out;
}
function hubIdle() { return hub.waiters.length === 0 && watched().length === 0; }
function collect(since, channel) {
    var out = [];
    for (var i = 0; i < hub.log.length; i++) {
        var ev = hub.log[i];
        if (ev.seq <= since) continue;
        if (CHANNEL_SCOPED[ev.type] && ev.channel !== channel) continue;
        out.push(ev);
    }
    return out;
}
function finishWaiter(w, evs) {
    if (w.over) return;
    w.over = true;
    env.clearTimeout(w.timer);
    var i = indexOf(hub.waiters, w);
    if (i >= 0) hub.waiters.splice(i, 1);
    touch(w.channel, w.thread);
    w.cb({ epoch: hub.epoch, seq: evs.length ? evs[evs.length - 1].seq : hub.seq, events: evs });
}
function hubWait(since, epoch, channel, timeoutS, thread, cb) {
    touch(channel, thread);
    var oldest = hub.log.length ? hub.log[0].seq : hub.seq + 1;
    if (epoch !== hub.epoch || since > hub.seq || (since < oldest - 1 && hub.log.length)) {
        cb({ epoch: hub.epoch, seq: hub.seq, reset: true, events: [] });
        return null;
    }
    var evs = collect(since, channel);
    if (evs.length || timeoutS <= 0) {
        cb({ epoch: hub.epoch, seq: evs.length ? evs[evs.length - 1].seq : hub.seq, events: evs });
        return null;
    }
    var w = { since: hub.seq, channel: channel, thread: thread, cb: cb, over: false, timer: null };
    hub.waiters.push(w);
    w.timer = env.setTimeout(function () { finishWaiter(w, []); }, timeoutS * 1000);
    return w;
}

// ======================================================================== Slack HTTP (slack_http.py)
var softLast = {};
function softDelay(method) {
    var gap = SOFT_LIMITS[method] || 0, t = now();
    var slot = Math.max(t, (own(softLast, method) ? softLast[method] : -1e12) + gap);
    softLast[method] = slot;
    return slot - t;
}
function apiBase() { return env.apiBase || "https://slack.com/api/"; }

// mode: get | form | json. Resolves to Slack's JSON body; fails with a SlackError.
function slackCall(method, params, mode) {
    params = params || {};
    mode = mode || "form";
    var g = gen;
    return sleep(softDelay(method)).then(function () { return attempt(0); });

    function attempt(n) {
        return new Task(function (resolve, reject) {
            if (g !== gen) { reject(new SlackError("cancelled", method, 0)); return; }
            var url = apiBase() + method, body = null, headers = {};
            if (mode === "get") {
                var q = formEncode(params);
                if (q) url += "?" + q;
            } else if (mode === "json") {
                headers["Content-Type"] = "application/json; charset=utf-8";
                body = JSON.stringify(dropNulls(params));
            } else {
                headers["Content-Type"] = "application/x-www-form-urlencoded";
                body = formEncode(params);
            }
            env.http(mode === "get" ? "GET" : "POST", url, headers, body, function (status, text, retryHeader) {
                if (g !== gen) { reject(new SlackError("cancelled", method, 0)); return; }
                if (status === 429) {
                    var delay = parseFloat(retryHeader);
                    if (!(delay >= 0)) delay = 1;
                    if (n < MAX_RETRIES && delay <= MAX_WAIT) {
                        log(method + " rate limited by Slack; retrying in " + delay + "s");
                        resolve(sleep(delay * 1000).then(function () { return attempt(n + 1); }));
                    } else {
                        reject(new SlackError("ratelimited", method, 429, delay));
                    }
                    return;
                }
                if (status === 0) { reject(new SlackError("network", method, 0)); return; }
                var data = null;
                try { data = JSON.parse(text); } catch (e) { data = null; }
                if (!obj(data)) { reject(new SlackError("bad_response", method, status)); return; }
                if (status >= 500) { reject(new SlackError("slack_unavailable", method, status)); return; }
                if (!data.ok) { reject(new SlackError(String(data.error || "unknown_error"), method, status)); return; }
                resolve(data);
            });
        });
    }
}

// ======================================================================== the Slack session
var session = null;    // {token, d, team_id, user_id, domain}
var account = { signedIn: false, ended: "", login: null };

function newLogin() {
    return { step: "idle", domain: "", team_id: "", team_name: "", sso: false, sso_required: false,
             email: "", error: "", message: "", sso_url: "", magic: "" };
}
function loginPublic() {
    var st = account.login;
    return { step: st.step, domain: st.domain, team: st.team_name, team_id: st.team_id, sso: st.sso,
             sso_required: st.sso_required, email: st.email, error: st.error, message: st.message,
             handoff: "", handoff_expires: 0, sso_url: st.sso_url, direct: true };
}
function accountStatus() {
    return {
        signed_in: account.signedIn,
        ready: !!(bridge && bridge.ready),
        user: account.signedIn && bridge ? bridge.me.name : null,
        team: account.signedIn && bridge ? bridge.team.name : null,
        ended: account.ended,
        login: loginPublic()
    };
}
function applySession(s) {
    session = s;
    if (env.setSession) env.setSession(s ? s.token : "", s ? s.d : "");
}
function saveSession(s) {
    env.kvSet("session", s ? JSON.stringify({ token: s.token, d: s.d, team_id: s.team_id || "",
                                                user_id: s.user_id || "", domain: s.domain || "" }) : null);
}

// Like the relay, but the answer doesn't wait for the boot (a big workspace on 3G takes
// longer than the phone's sign-in request may): bootstrap says ready=false until it's done,
// then "status" and "tree" events follow.
function signIn(creds) {
    saveSession(creds);
    account.ended = "";
    startBridge(creds);
    return done(null);
}
function signOut(revoke) {
    var old = session;
    saveSession(null);
    stopBridge();
    account.signedIn = false;
    sReset();
    kvSet("account_id", null);
    env.kvSet("account_id", null);
    account.login = newLogin();
    var t = done(null);
    if (revoke && old) {
        // auth.signout ends the session at Slack too (best effort), still with its headers.
        t = slackCall("auth.signout", { token: old.token, reason: "symbslack_sign_out" })
            .fail(function (e) { log("Slack sign-out call failed (" + (e.error || e) + ")"); });
    }
    return t.then(function () { applySession(null); publish("tree"); });
}
function sessionDied(reason, b) {
    if (b !== bridge) return;
    log("Slack session ended (" + reason + "); signing out");
    account.ended = reason;
    signOut(false);
}

function looksLikeSession(token, d) {
    token = trim(token); d = trim(d);
    return token.indexOf("xoxc-") === 0 && token.length > 20 && d.length > 20 && (token + d).indexOf(" ") < 0;
}

// slack_auth.magic_token_from
function magicTokenFrom(raw) {
    raw = trim(raw || "");
    if (!raw) return null;
    if (raw.indexOf("://") < 0 && raw.indexOf("/") < 0 && raw.indexOf("?") < 0) return raw.length >= 6 ? raw : null;
    var m = /^([a-z][a-z0-9+.\-]*):\/\/([^\/?#]*)([^?#]*)(\?[^#]*)?(#.*)?$/i.exec(raw);
    if (!m) return null;
    var host = m[2] || "", segs = [], ps = (m[3] || "").split("/"), i;
    for (i = 0; i < ps.length; i++) if (ps[i]) segs.push(ps[i]);
    if (host === "magic-login-sso" && segs.length) return segs[0];
    i = indexOf(segs, "magic-login-sso");
    if (i >= 0 && i + 1 < segs.length && segs[i + 1]) return segs[i + 1];
    var q = parseQuery("?" + (m[4] || "").replace(/^\?/, "")).q;
    if (q.magic_token) return q.magic_token;
    if (q.token) return q.token;
    var f = parseQuery("?" + (m[5] || "").replace(/^#/, "")).q;
    if (f.magic_token) return f.magic_token;
    if (f.token) return f.token;
    for (i = segs.length - 1; i >= 0; i--) if (segs[i].indexOf("z-") === 0) return segs[i];
    return null;
}

function loginFail(e) {
    var err = e && e.authFailed ? e : new AuthFailed(e && e.slack ? e.error : String(e));
    account.login.error = err.code;
    account.login.message = err.message;
    log("sign-in step failed: " + err.code);
    return failed(err);
}
function needTeam() { if (!account.login.team_id) throw new AuthFailed("no_team", "Choose a workspace first."); }
function needSignedOut() { if (account.signedIn) throw new BackendError(409, "already_signed_in"); }

function loginTeam(domain) {
    domain = trim(domain).toLowerCase().replace(/^https?:\/\//, "").split("/")[0];
    var sfx = [".enterprise.slack.com", ".slack.com"];
    for (var i = 0; i < sfx.length; i++) {
        var at = domain.length - sfx[i].length;
        if (at > 0 && domain.substring(at) === sfx[i]) { domain = domain.substring(0, at); break; }
    }
    if (!domain || domain.length > 80)
        return loginFail(new AuthFailed("bad_domain", "Type your workspace's address, like acme for acme.slack.com."));
    return slackCall("auth.findTeam", { domain: domain }).then(function (data) {
        if (!data.team_id) return loginFail(new AuthFailed("team_not_found"));
        var st = account.login = newLogin();
        st.step = "team"; st.domain = domain; st.team_id = String(data.team_id);
        st.team_name = str(data.team_name) || domain; st.sso = !!data.sso;
        st.sso_required = indexOf(["true", "1", "all", "required"], String(data.sso_required || "").toLowerCase()) >= 0;
        return null;
    }, loginFail);
}
function loginEmail(email) {
    needTeam();
    email = trim(email);
    if (email.indexOf("@") < 0 || email.length > 200) return loginFail(new AuthFailed("invalid_email"));
    return slackCall("auth.emailToken", { user: email, email: email, team: account.login.team_id }).then(function () {
        var st = account.login;
        st.step = "email_sent"; st.email = email; st.error = ""; st.message = "";
        return null;
    }, loginFail);
}
function loginCode(link, pin) {
    needTeam();
    var st = account.login;
    var token = link ? magicTokenFrom(link) : st.magic;
    if (!token) return loginFail(new AuthFailed("bad_link", "Paste the whole sign-in link from Slack's email."));
    var params = { team: st.team_id, magic_token: token };
    if (pin) { params.two_factor_pin = trim(pin).replace(/ /g, ""); params.two_factor_native_supported = "false"; }
    if (env.clearSignInCookie) env.clearSignInCookie();
    return slackCall("auth.loginMagic", params).then(function (data) {
        if (!data.token)
            return loginFail(new AuthFailed("another_step", "Slack wants another step this app can't do (" +
                                                             (data.reason || "redir") + ")."));
        return complete(data);
    }, function (e) {
        if (e && e.slack && TWO_FACTOR_ERRORS[e.error]) {
            st.step = "two_factor"; st.magic = token; st.error = "";
            st.message = "Type the code from your authenticator app.";
            return null;
        }
        return loginFail(e);
    });
}
function loginSsoStart() {
    needTeam();
    return slackCall("auth.sso", { team: account.login.team_id, redir: SSO_REDIRECT, v2: "true" }).then(function (data) {
        if (!data.url) return loginFail(new AuthFailed("no_sso_url", "Slack did not return an SSO address."));
        account.login.step = "sso";
        account.login.sso_url = String(data.url);
        return null;
    }, loginFail);
}
function loginSsoFinish(redirect) {
    needTeam();
    var token = magicTokenFrom(redirect);
    if (!token) return loginFail(new AuthFailed("bad_link", "Paste the address the browser ended on (it starts with ul-slack://)."));
    if (env.clearSignInCookie) env.clearSignInCookie();
    return slackCall("auth.loginMagicSSO", { team: account.login.team_id, magic_token: token })
        .then(complete, loginFail);
}
function loginToken(token, d) {
    token = trim(token || ""); d = trim(d || "");
    if (d.indexOf("d=") === 0) d = d.substring(2);
    if (!looksLikeSession(token, d)) return loginFail(new AuthFailed("bad_token", "That isn't an xoxc- token and d cookie."));
    applySession({ token: token, d: d });       // auth.test needs the headers
    return slackCall("auth.test", {}).then(function (data) {
        var url = str(data.url).replace(/^https?:\/\//, "");
        var creds = { token: token, d: d, team_id: str(data.team_id), user_id: str(data.user_id),
                      domain: url.split(".")[0] };
        return signIn(creds).then(function () {
            account.login = newLogin();
            account.login.step = "done"; account.login.team_id = creds.team_id; account.login.team_name = str(data.team);
            return null;
        });
    }, function (e) {
        applySession(null);
        return loginFail(e);
    });
}
function complete(data) {
    var st = account.login;
    var token = data.token, user = data.user, team = data.team;
    if (typeof user === "object" && user) user = user.id;
    if (typeof team === "object" && team) team = team.id;
    if (!token || !user || !team) return loginFail(new AuthFailed("incomplete", "Slack returned no session."));
    var d = env.signInCookie ? env.signInCookie() : "";
    if (!d) return loginFail(new AuthFailed("no_cookie", "Slack returned no session cookie."));
    st.magic = "";
    var creds = { token: String(token), d: String(d), team_id: String(team), user_id: String(user), domain: st.domain };
    applySession(creds);
    return signIn(creds).then(function () {
        var name = st.team_name, domain = st.domain;
        account.login = newLogin();
        account.login.step = "done"; account.login.domain = domain;
        account.login.team_id = creds.team_id; account.login.team_name = name;
        return null;
    });
}

// ======================================================================== unread merge (unread.py)
var EXACT = "exact", DERIVED = "derived";
function unreadInfo(kind) {
    return { kind: kind || "text", unread: 0, mentions: 0, confidence: DERIVED, last_read: null, latest: null };
}
function sameInfo(a, b) {
    return a.kind === b.kind && a.unread === b.unread && a.mentions === b.mentions &&
           a.confidence === b.confidence && a.last_read === b.last_read && a.latest === b.latest;
}
function mergeUnread(stored, row) {
    var latest = row.latest || null, lastRead = row.last_read || null, has = row.has_unreads;
    var stale = (latest !== null && stored.latest !== null && tsCmp(latest, stored.latest) < 0) ||
                (lastRead !== null && stored.last_read !== null && tsCmp(lastRead, stored.last_read) < 0);
    var sameWindow = latest !== null && lastRead !== null && latest === stored.latest && lastRead === stored.last_read;
    var direct = stored.kind === "dm" || stored.kind === "group";
    var keepExact = direct && stored.confidence === EXACT && stored.unread > 0 && sameWindow && has !== false;
    var count;
    if (stale) count = stored.unread;
    else if (has === false) count = 0;
    else if (keepExact) count = stored.unread;
    else if (has === true) count = sameWindow ? Math.max(1, stored.unread) : 1;
    else if (sameWindow) count = stored.unread;
    else count = Math.min(stored.unread, 1);
    var mentions = stored.mentions;
    if (!stale && row.mention_count !== undefined && row.mention_count !== null)
        mentions = Math.max(0, intOr(row.mention_count, 0));
    var confidence = stale ? stored.confidence : (has === false || keepExact) ? EXACT : DERIVED;
    var out = copy(stored);
    out.unread = count; out.mentions = mentions; out.confidence = confidence;
    out.last_read = stale ? stored.last_read : (lastRead || stored.last_read);
    out.latest = stale ? stored.latest : (latest || stored.latest);
    return out;
}

// ======================================================================== Bridge (slack_bridge.py)
var bridge = null;
var ROSTER_EVENTS = {};       // (WebSocket tier A is not built in direct mode yet)

function newBridge(creds) {
    return {
        creds: creds, ready: false, gen: gen,
        me: { id: creds.user_id || null, name: "", avatar: null, status: "active" },
        team: { id: creds.team_id || "T0", name: creds.domain || "Slack", domain: creds.domain || "", icon: null },
        convs: {}, unread: {}, users: {}, groupRaw: {}, sections: [], emoji: {}, top: [],
        dnd: { active: false, until: "", snoozed: false },
        subs: {}, presence: {}, muted: {}, nonces: {}, nonceOrder: [], views: null,
        threadBadges: { unread: false, mentions: 0 }, pollTimer: null, tick: 0, polling: false, active: {},
        retryTimer: null, bootAttempt: 0
    };
}

function call(method, params, mode) {
    var b = bridge;
    return slackCall(method, params, mode).fail(function (e) {
        if (!e || !e.slack) throw e;
        if (e.auth) {
            sessionDied(e.error, b);
            throw new BackendError(409, "signed_out", "Slack ended the session");
        }
        if (e.error === "ratelimited") throw new BackendError(429, "slack_rate_limited", "Slack asked to slow down");
        if (e.error === "channel_not_found" || e.error === "not_in_channel" || e.error === "is_archived")
            throw new BackendError(404, "unknown_channel", e.error);
        if (e.error === "message_not_found" || e.error === "thread_not_found")
            throw new BackendError(404, "unknown_message", e.error);
        if (e.error === "cant_update_message" || e.error === "cant_delete_message" || e.error === "edit_window_closed")
            throw new BackendError(403, "not_yours", e.error);
        if (e.error === "network") throw new BackendError(503, "slack_unreachable", "Slack can't be reached");
        throw new BackendError(502, "slack_error", e.error);
    });
}
// Extras that must not stop the sign-in when one fails (emoji, DND, top emoji).
function optional(t) {
    return t.fail(function (e) {
        if (e && e.slack && e.auth) throw e;
        log("optional Slack call failed: " + (e && (e.error || e.code) || e));
    });
}

function startBridge(creds) {
    stopBridge();
    applySession(creds);
    bridge = newBridge(creds);
    account.signedIn = true;
    var b = bridge;
    return boot(b).then(function () {
        startPolling(b);
        return null;
    }, function (e) {
        if (b !== bridge) return null;
        if (e && e.slack && e.auth) { sessionDied(e.error, b); return null; }
        log("Slack boot failed (" + (e && (e.error || e.code) || e) + "); retrying");
        retryBoot(b);
        return null;
    });
}
function retryBoot(b) {
    var wait = Math.min(120000, 2000 * Math.pow(2, b.bootAttempt)) * (0.5 + Math.random() / 2);
    b.bootAttempt++;
    b.retryTimer = env.setTimeout(function () {
        b.retryTimer = null;
        if (b !== bridge) return;
        boot(b).then(function () {
            startPolling(b);
            publish("tree");
        }, function (e) {
            if (b !== bridge) return;
            if (e && e.slack && e.auth) { sessionDied(e.error, b); return; }
            retryBoot(b);
        });
    }, wait);
}
function stopBridge() {
    if (!bridge) return;
    if (bridge.pollTimer) env.clearTimeout(bridge.pollTimer);
    if (bridge.retryTimer) env.clearTimeout(bridge.retryTimer);
    bridge.pollTimer = bridge.retryTimer = null;
    bridge.ready = false;
    bridge = null;
    gen++;
    sentCache = {};
    quoteCache = {};
    synced = {};
    floors = {};
}

function accountSeen(uid) {
    var prev = kvGet("account_id");
    if (prev !== null && prev !== undefined && prev !== uid) {
        log("a different account signed in; clearing the message cache");
        sReset();
        synced = {}; floors = {};
    }
    kvSet("account_id", uid);
    env.kvSet("account_id", uid);
}

function boot(b) {
    var userBoot;
    return slackCall("client.userBoot", { platform: "android", return_all_relevant_mpdms: true }, "json").then(function (boot) {
        if (b !== bridge) throw new SlackError("cancelled");
        userBoot = boot;
        var me = obj(boot.self) || {}, team = obj(boot.team) || {}, prefs = obj(boot.prefs) || {};
        applyMe(b, me);
        var icon = obj(team.icon) || {};
        b.team = {
            id: str(team.id) || b.team.id, name: str(team.name) || b.team.name,
            domain: str(team.domain) || b.team.domain,
            icon: icon.image_68 ? R.mediaPath(icon.image_68, 40) : null
        };
        b.muted = {};
        var mc = str(prefs.muted_channels).split(",");
        for (var i = 0; i < mc.length; i++) if (mc[i]) b.muted[mc[i]] = true;
        if (me.id) accountSeen(String(me.id));
        return slackCall("client.channels", { platform: "android", return_all_relevant_mpdms: true });
    }).then(function (chans) {
        loadRoster(b, chans, userBoot);
        return loadSections(b, (obj(chans.sections) || {}).channel_sections);
    }).then(function () {
        return loadDmPreviews(b);
    }).then(function () {
        var ids = [];
        for (var k in b.convs) if (own(b.convs, k) && b.convs[k].user) ids.push(b.convs[k].user);
        return ensureUsers(b, ids);
    }).then(function () {
        for (var k in b.convs) if (own(b.convs, k)) nameDm(b, b.convs[k]);
        return refreshCounts(b);
    }).then(function () { return optional(loadEmoji(b)); })
      .then(function () { return optional(loadTopEmoji(b)); })
      .then(function () { return optional(loadDnd(b)); })
      .then(function () {
        if (b !== bridge) throw new SlackError("cancelled");
        b.ready = true;
        publish("status", { ready: true });
        publish("tree");
        return null;
    });
}

function loadRoster(b, chans, userBoot) {
    var body = obj(chans.channels) || {};
    var raw = arr(body.channels).concat(arr(body.ims), arr(body.mpims));
    if (!raw.length && userBoot) raw = arr(userBoot.channels).concat(arr(userBoot.ims), arr(userBoot.mpims));
    var openList = arr(body.is_open).length ? arr(body.is_open) : arr(userBoot ? userBoot.is_open : null);
    var isOpen = {}, i;
    for (i = 0; i < openList.length; i++) isOpen[openList[i]] = true;
    var old = b.convs;
    b.convs = {};
    for (i = 0; i < raw.length; i++) {
        var conv = decodeConversation(b, raw[i], isOpen, openList.length > 0);
        if (!conv) continue;
        var prev = old[conv.id];
        if (prev && !userBoot) { conv.preview = prev.preview || ""; conv.preview_ts = prev.preview_ts || conv.preview_ts; }
        b.convs[conv.id] = conv;
    }
}

function applyMe(b, me) {
    if (!obj(me)) return;
    var uid = str(me.id) || b.me.id;
    b.users[uid] = me;
    var prof = obj(me.profile) || {};
    var name = R.userName(me) || str(me.name);
    var img = prof.image_72;
    b.me.id = uid;
    b.me.name = name;
    b.me.avatar = img ? R.mediaPath(img, 64, true) : R.letterAvatarPath(uid, name, 64);
    b.me.status = me.manual_presence === "away" ? "away" : "active";
}

function decodeConversation(b, c, isOpen, haveOpen) {
    var cid = str(c.id);
    if (!cid) return null;
    var kind = c.is_im ? "dm" : c.is_mpim ? "group" : (c.is_private || c.is_group) ? "private" : "text";
    var archived = !!c.is_archived;
    if ((kind === "text" || kind === "private") && (archived || c.is_member === false)) return null;
    var open = c.is_open;
    if (open === undefined || open === null) open = haveOpen ? !!isOpen[cid] : true;
    if ((kind === "dm" || kind === "group") && !open) return null;
    var counterpart = str(c.user) || str(c.target_user_id);
    var latest = c.latest;
    var latestTs = str(c.latest_ts) || (obj(latest) ? str(latest.ts) : str(latest));
    var name = str(c.name) || counterpart;
    if (kind === "group") b.groupRaw[cid] = name;
    var conv = {
        id: cid,
        name: kind === "group" ? R.mpimName(name) : name,
        kind: kind,
        guild: kind === "dm" || kind === "group" ? DM_GUILD : b.team.id,
        "private": kind !== "text",
        muted: !!b.muted[cid],
        topic: R.snippet(R.plain(str((obj(c.topic) || {}).value)), 200),
        purpose: R.snippet(R.plain(str((obj(c.purpose) || {}).value)), 200),
        member_count: intOr(c.num_members, 0),
        user: kind === "dm" ? counterpart : "",
        icon: null, section: "", category: "", position: 0, preview: "",
        preview_ts: latestTs || "",
        last_read: str(c.last_read) || null,
        latest: latestTs || null
    };
    var info = unreadInfo(kind);
    info.last_read = conv.last_read;
    info.latest = conv.latest;
    if (isNum(c.unread_count_display)) { info.unread = Math.max(0, c.unread_count_display); info.confidence = EXACT; }
    b.unread[cid] = info;
    return conv;
}

function nameDm(b, c) {
    if (c.kind === "group") {
        // Slack titles a group DM with the others' display names; the mpdm name only has handles.
        var raw = b.groupRaw[c.id];
        if (raw) {
            var handles = {};
            for (var uid in b.users) {
                if (own(b.users, uid) && str(b.users[uid].name)) handles[str(b.users[uid].name)] = R.userName(b.users[uid]);
            }
            c.name = R.groupName(raw, handles, str((b.users[b.me.id] || {}).name));
        }
        return;
    }
    if (c.kind !== "dm") return;
    var u = b.users[c.user];
    var name = u ? R.userName(u) : c.user;
    if (c.user === b.me.id) name = (name || "you") + " (you)";
    c.name = name;
    var prof = (u && obj(u.profile)) || {};
    c.icon = prof.image_72 ? R.mediaPath(prof.image_72, 40, true) : R.letterAvatarPath(c.user, name, 40);
    c.presence = b.presence[c.user] || "";
}

function loadSections(b, inline) {
    return slackCall("users.channelSections.list", {}, "get").then(function (data) {
        return data.channel_sections;
    }, function (e) {
        if (e && e.slack && e.auth) throw e;
        return null;
    }).then(function (rows) {
        if (!arr(rows).length) rows = arr(inline);
        var sections = [], placed = {}, i, j;
        var TITLES = { stars: "Starred", channels: "Channels", direct_messages: "Direct messages" };
        for (i = 0; i < rows.length; i++) {
            var s = obj(rows[i]);
            if (!s) continue;
            var sid = str(s.channel_section_id) || str(s.id);
            var stype = str(s.type) || "standard";
            var title = str(s.name) || TITLES[stype] || "";
            var raw = arr((obj(s.channel_ids_page) || {}).channel_ids);
            if (!raw.length) raw = arr(s.channel_ids);
            var ids = [];
            for (j = 0; j < raw.length; j++) if (own(b.convs, raw[j]) && !placed[raw[j]] && indexOf(ids, raw[j]) < 0) ids.push(raw[j]);
            if (!title || stype === "recent_apps" || stype === "salesforce_records" || stype === "slack_connect") continue;
            for (j = 0; j < ids.length; j++) placed[ids[j]] = true;
            sections.push({ id: sid || stype, title: title, type: stype, hidden: !!(s.is_redacted || s.is_hidden), channels: ids });
        }
        function find(t) { for (var k = 0; k < sections.length; k++) if (sections[k].type === t) return sections[k]; return null; }
        if (!find("channels")) sections.push({ id: "channels", title: "Channels", type: "channels", hidden: false, channels: [] });
        if (!find("direct_messages"))
            sections.push({ id: "direct_messages", title: "Direct messages", type: "direct_messages", hidden: false, channels: [] });
        var defCh = find("channels"), defDm = find("direct_messages");
        var restCh = [], restDm = [];
        for (var cid in b.convs) {
            if (!own(b.convs, cid) || placed[cid]) continue;
            var c = b.convs[cid];
            if (c.kind === "text" || c.kind === "private") restCh.push(c); else restDm.push(c);
        }
        restCh.sort(function (x, y) { var a = x.name.toLowerCase(), z = y.name.toLowerCase(); return a < z ? -1 : a > z ? 1 : 0; });
        restDm.sort(function (x, y) { return tsCmp(y.latest || "", x.latest || ""); });
        for (i = 0; i < restCh.length; i++) defCh.channels.push(restCh[i].id);
        for (i = 0; i < restDm.length; i++) defDm.channels.push(restDm[i].id);
        var ordered = [];
        for (i = 0; i < sections.length; i++) if (sections[i].type !== "direct_messages") ordered.push(sections[i]);
        ordered.push(defDm);
        var pos = 0;
        for (i = 0; i < ordered.length; i++) {
            for (j = 0; j < ordered[i].channels.length; j++) {
                var cv = b.convs[ordered[i].channels[j]];
                cv.section = ordered[i].id; cv.category = ordered[i].title; cv.position = pos++;
            }
        }
        b.sections = ordered;
        return null;
    });
}

function loadDmPreviews(b) {
    return slackCall("client.dms", { count: 200 }).then(function (data) {
        var ks = ["ims", "mpims", "channels"];
        for (var i = 0; i < ks.length; i++) {
            var rows = arr(data[ks[i]]);
            for (var j = 0; j < rows.length; j++) {
                var row = obj(rows[j]);
                if (!row) continue;
                var cid = str(row.id) || (obj(row.channel) ? str(row.channel.id) : "");
                var msg = obj(row.message) || obj(row.latest);
                if (!own(b.convs, cid) || !msg) continue;
                var c = b.convs[cid];
                c.preview = R.snippet(R.plain(str(msg.text), names(b)), 80) || str((arr(msg.files)[0] || {}).name);
                c.preview_ts = str(msg.ts) || c.preview_ts;
                c.latest = tsMax(c.latest, c.preview_ts);
            }
        }
        return null;
    }, function (e) {
        if (e && e.slack && e.auth) throw e;
        return null;
    });
}

function loadEmoji(b) {
    return slackCall("emoji.list", {}, "get").then(function (data) {
        var e = obj(data.emoji) || {};
        b.emoji = {};
        for (var k in e) if (own(e, k) && typeof e[k] === "string") b.emoji[k] = e[k];
        return null;
    });
}
function loadTopEmoji(b) {
    return slackCall("search.autocomplete.topEmojis", { count: 24 }).then(function (data) {
        var list = arr(data.user).concat(arr(data.org)), seen = {}, out = [];
        for (var i = 0; i < list.length; i++) {
            var n = String(list[i]).replace(/^:+|:+$/g, "");
            if (n && !seen[n]) { seen[n] = true; out.push(n); }
        }
        b.top = out.slice(0, 24);
        return null;
    });
}
function loadDnd(b) {
    return slackCall("dnd.info", {}, "get").then(function (d) { b.dnd = dndFrom(d); return null; });
}
function dndFrom(d) {
    var snooze = !!d.snooze_enabled;
    var until = snooze ? intOr(d.snooze_endtime, 0) : 0;
    var t = Math.floor(now() / 1000);
    var start = intOr(d.next_dnd_start_ts, 0), end = intOr(d.next_dnd_end_ts, 0);
    var scheduled = !!d.dnd_enabled && start && end && start <= t && t < end;
    var snoozing = snooze && until > t;
    var active = snoozing || !!scheduled;
    if (scheduled && !snoozing) until = end;
    return { active: !!active, until: active ? String(until) : "", snoozed: snoozing };
}

function names(b) {
    return {
        me: b.me.id || "",
        user: function (uid) { var u = b.users[uid]; return u ? R.userName(u) : null; },
        channel: function (cid) { var c = b.convs[cid]; return c ? c.name : null; },
        emoji: function (n) { return !!b.emoji && own(b.emoji, n); }
    };
}

function ensureUsers(b, ids) {
    var missing = [], seen = {};
    for (var i = 0; i < ids.length; i++) {
        var uid = ids[i];
        if (!uid || typeof uid !== "string" || seen[uid]) continue;
        seen[uid] = true;
        if (own(b.users, uid)) continue;
        var cached = sUser(uid);
        if (cached) b.users[uid] = cached; else missing.push(uid);
    }
    if (!missing.length) return done(null);
    var fns = [], authErr = null;
    for (i = 0; i < missing.length && i < 100; i++) (function (uid) {
        fns.push(function () {
            return slackCall("users.info", { user: uid }, "get").then(function (data) {
                var u = obj(data.user);
                if (!u || !u.id) return;
                var p = obj(u.profile) || {};
                var slim = { id: u.id, name: u.name, real_name: u.real_name, is_bot: !!u.is_bot, deleted: !!u.deleted,
                             profile: { display_name: p.display_name, real_name: p.real_name, image_48: p.image_48,
                                        image_72: p.image_72, status_text: p.status_text } };
                b.users[u.id] = slim;
                sPutUser(slim);
            }, function (e) { if (e && e.slack && e.auth) authErr = e; });
        });
    })(missing[i]);
    return pool(fns, 4).then(function () { if (authErr) throw authErr; return null; });
}

var MENTION_ID_RE = /<@([UW][A-Z0-9]+)/g;
function idsIn(raws) {
    var ids = [];
    for (var i = 0; i < raws.length; i++) {
        var r = raws[i];
        ids.push(str(r.user));
        ids = ids.concat(arr(r.reply_users));
        var t = str(r.text), m;
        MENTION_ID_RE.lastIndex = 0;
        while ((m = MENTION_ID_RE.exec(t)) !== null) ids.push(m[1]);
        var rs = arr(r.reactions);
        for (var j = 0; j < rs.length; j++) ids = ids.concat(arr(rs[j] && rs[j].users).slice(0, 3));
    }
    return ids;
}

function ctxFor(b, cid) {
    var c = b.convs[cid] || {};
    return { channel: cid, guild: c.guild || b.team.id, me: b.me.id || "", names: names(b),
             users: function (uid) { return own(b.users, uid) ? b.users[uid] : null; },
             words: env.highlightWords || [] };
}
function build(b, cid, raw) {
    if (raw.subscribed && raw.ts) b.subs[cid + "|" + (raw.thread_ts || raw.ts)] = true;
    var msg = R.buildMessage(raw, ctxFor(b, cid));
    if (own(b.nonces, msg.id)) msg.nonce = b.nonces[msg.id];
    return msg;
}
// What the phone has spent, for the hardware run: stats() is on the exported object, and
// anything slower than SLOW_MS is logged. built/skipped show how much polling re-rendered.
var perf = { polls: 0, pollMs: 0, maxPollMs: 0, built: 0, buildMs: 0, maxBuildMs: 0, skipped: 0, slow: 0 };
function buildMany(b, cid, raws) {
    return ensureUsers(b, idsIn(raws)).then(function () {
        var t0 = now(), out = [];
        for (var i = 0; i < raws.length; i++) if (raws[i].ts) out.push(build(b, cid, raws[i]));
        var dt = now() - t0;
        perf.built += out.length; perf.buildMs += dt;
        if (dt > perf.maxBuildMs) perf.maxBuildMs = dt;
        if (dt > SLOW_MS) { perf.slow++; log("slow render: " + out.length + " messages, " + dt + " ms"); }
        return out;
    });
}
// A string that changes whenever a poll would see a different message: the fields that
// changedMsg compares (text, edited, reactions, files, thread counts) as Slack sends them.
// Equal signature = same rendered result, so the message is not rendered again.
function rawSig(r, meId) {
    var parts = [str(r.text), r.edited ? str(obj(r.edited) ? r.edited.ts : "1") : "",
                 String(intOr(r.reply_count, 0)), str(r.latest_reply)], i;
    var rs = arr(r.reactions);
    for (i = 0; i < rs.length; i++) {
        var x = obj(rs[i]);
        if (!x) continue;
        var us = arr(x.users);
        parts.push(str(x.name) + ":" + intOr(x.count, 0) + ":" + us.slice(0, 3).join(",") + (indexOf(us, meId) >= 0 ? "!" : ""));
    }
    var fs = arr(r.files);
    for (i = 0; i < fs.length; i++) {
        var f = obj(fs[i]);
        if (!f) continue;
        parts.push(str(f.id) + "|" + str(f.name) + "|" + intOr(f.size, 0) + "|" + str(f.mode) + "|" + str(f.mimetype) + "|" +
                   str(f.thumb_360 || f.thumb_480) + "|" + str(f.thumb_720 || f.thumb_1024 || f.url_private) + "|" +
                   str(f.thumb_360_w || f.original_w) + "|" + str(f.thumb_360_h || f.original_h));
    }
    return parts.join("\u0001");
}
// Splits a polled page into the messages that need rendering (new, or whose signature
// moved) and the rest. `sigs` maps ts -> signature for every message with a ts.
function splitFresh(b, cid, raws, skipTs) {
    var c = chan(cid), meId = b.me.id || "", fresh = [], sigs = {}, n = 0;
    for (var i = 0; i < raws.length; i++) {
        var r = raws[i];
        if (!r.ts) continue;
        n++;
        if (skipTs && r.ts === skipTs) continue;
        var sig = sigs[r.ts] = rawSig(r, meId);
        if (sGet(cid, r.ts) && own(c.sig, r.ts) && c.sig[r.ts] === sig) { perf.skipped++; continue; }
        fresh.push(r);
    }
    return { fresh: fresh, sigs: sigs, n: n };
}
function rememberNonce(b, ts, nonce) {
    b.nonces[ts] = nonce;
    b.nonceOrder.push(ts);
    if (b.nonceOrder.length > 500) {
        var gone = b.nonceOrder.splice(0, 250);
        for (var i = 0; i < gone.length; i++) delete b.nonces[gone[i]];
    }
}

// ---- Backend: state
function bGuilds(b) {
    if (!b || (!b.ready && !keys(b.convs).length)) return [];
    return [{ id: b.team.id, name: b.team.name, icon: b.team.icon },
            { id: DM_GUILD, name: "Direct messages", icon: null }];
}
function bRow(b, c) {
    var u = b.unread[c.id] || unreadInfo();
    var row = copy(c);
    row.unread = u.unread; row.mentions = u.mentions; row.confidence = u.confidence;
    row.last_read = u.last_read || c.last_read;
    row.latest = tsMax(u.latest, c.latest);
    if (c.kind === "dm") row.presence = b.presence[c.user] || "";
    return row;
}
function bChannels(b, gid) {
    if (!b) return [];
    var rows = [];
    for (var k in b.convs) if (own(b.convs, k) && b.convs[k].guild === gid) rows.push(bRow(b, b.convs[k]));
    if (gid === DM_GUILD) {
        rows.sort(function (x, y) { return tsCmp(y.latest || y.preview_ts || "", x.latest || x.preview_ts || ""); });
    } else {
        rows.sort(function (x, y) {
            if (x.position !== y.position) return x.position - y.position;
            var a = x.name.toLowerCase(), z = y.name.toLowerCase();
            return a < z ? -1 : a > z ? 1 : 0;
        });
    }
    return rows;
}
function bInfo(cid) { return bridge && own(bridge.convs, cid) ? bRow(bridge, bridge.convs[cid]) : null; }
function bDnd(b) {
    if (!b) return { active: false, until: "", snoozed: false };
    var st = copy(b.dnd);
    if (st.active && st.until && intOr(st.until, 0) <= Math.floor(now() / 1000)) {
        st = { active: false, until: "", snoozed: false };
        b.dnd = st;
    }
    return st;
}
function following(cid, tts) { return !!(bridge && bridge.subs[cid + "|" + tts]); }
function emojiUrl(name) {
    if (!bridge) return null;
    var v = bridge.emoji[name], seen = 0;
    while (v && v.indexOf("alias:") === 0 && seen < 5) { v = bridge.emoji[v.substring(6)]; seen++; }
    return v && v.indexOf("https://") === 0 ? v : null;
}
function me() {
    if (!bridge) return { id: null, name: "(signed out)", avatar: null, status: "away" };
    return copy(bridge.me);
}
function team() {
    if (!bridge) return { id: "", name: "", domain: "", icon: null };
    return copy(bridge.team);
}
function live() {
    if (!bridge) throw new BackendError(409, "signed_out", "Not signed in to Slack");
    return bridge;
}

// ---- Backend: reading
function historyRaw(params) {
    return call("conversations.history", params, "get").then(function (data) {
        var raws = [], ms = arr(data.messages);
        for (var i = 0; i < ms.length; i++) if (obj(ms[i])) raws.push(ms[i]);
        sortByTs(raws, "ts");
        return raws;
    });
}
function history(cid, limit, before, after) {
    var b = live();
    var params = { channel: cid, limit: Math.max(1, Math.min(100, limit)) };
    if (before) { params.latest = before; params.inclusive = false; }
    if (after) { params.oldest = after; params.inclusive = false; }
    return historyRaw(params).then(function (raws) {
        return buildMany(b, cid, raws);
    }).then(function (msgs) {
        var c = b.convs[cid];
        if (msgs.length && c && !before) c.latest = tsMax(c.latest, msgs[msgs.length - 1].id);
        return msgs;
    });
}
function repliesRaw(b, cid, tts, cursor) {
    return call("conversations.replies", { channel: cid, ts: tts, limit: 50, cursor: cursor || null }, "get").then(function (data) {
        var raws = [], ms = arr(data.messages);
        for (var i = 0; i < ms.length; i++) if (obj(ms[i])) raws.push(ms[i]);
        sortByTs(raws, "ts");
        for (i = 0; i < raws.length; i++) if (raws[i].ts === tts && raws[i].subscribed) b.subs[cid + "|" + tts] = true;
        var n = str((obj(data.response_metadata) || {}).next_cursor);
        return { raws: raws, cursor: data.has_more || n ? n : "" };
    });
}
function replies(cid, tts, cursor) {
    var b = live(), nxt = "";
    return repliesRaw(b, cid, tts, cursor).then(function (pg) {
        nxt = pg.cursor;
        return buildMany(b, cid, pg.raws);
    }).then(function (msgs) { return { messages: msgs, cursor: nxt }; });
}
function lookup(cid, ts, tts) {
    var b = live();
    if (tts && tts !== ts) {
        return replies(cid, tts, null).then(function (page) {
            for (var i = 0; i < page.messages.length; i++) if (page.messages[i].id === ts) return page.messages[i];
            return null;
        });
    }
    return call("conversations.history", { channel: cid, latest: ts, inclusive: true, limit: 1 }, "get").then(function (data) {
        var raws = [], ms = arr(data.messages);
        for (var i = 0; i < ms.length; i++) if (obj(ms[i]) && ms[i].ts === ts) raws.push(ms[i]);
        return buildMany(b, cid, raws);
    }).then(function (msgs) { return msgs.length ? msgs[0] : null; });
}
function bPins(cid) {
    var b = live();
    return call("pins.list", { channel: cid }, "get").then(function (data) {
        var raws = [], items = arr(data.items);
        for (var i = 0; i < items.length; i++) if (obj(items[i]) && obj(items[i].message)) raws.push(items[i].message);
        return buildMany(b, cid, raws);
    });
}

// ---- Backend: writing
function bSend(cid, text, nonce, tts, broadcast) {
    var b = live();
    return call("chat.postMessage", { channel: cid, text: text, thread_ts: tts || null,
                                      reply_broadcast: broadcast ? true : null }).then(function (data) {
        var raw = copy(obj(data.message) || {});
        if (!raw.ts) raw.ts = data.ts;
        if (!raw.user) raw.user = b.me.id;
        if (raw.text === undefined) raw.text = text;
        if (tts) {
            if (!raw.thread_ts) raw.thread_ts = tts;
            b.subs[cid + "|" + tts] = true;
        }
        if (broadcast && !raw.subtype) raw.subtype = "thread_broadcast";
        if (nonce && raw.ts) rememberNonce(b, raw.ts, nonce);
        return buildMany(b, cid, [raw]);
    }).then(function (msgs) {
        var msg = msgs[0];
        if (nonce) msg.nonce = nonce;
        if (b === bridge) ingest(msg);
        return msg;
    });
}
function bEdit(cid, ts, text) {
    var b = live();
    return call("chat.update", { channel: cid, ts: ts, text: text }).then(function (data) {
        var raw = copy(obj(data.message) || {});
        if (!raw.ts) raw.ts = ts;
        if (!raw.user) raw.user = b.me.id;
        if (raw.text === undefined) raw.text = data.text || text;
        if (!raw.edited) raw.edited = { user: b.me.id, ts: String(now() / 1000) };
        return buildMany(b, cid, [raw]);
    }).then(function (msgs) { return msgs[0]; });
}
function bDelete(cid, ts) {
    return call("chat.delete", { channel: cid, ts: ts }).fail(function (e) {
        if (!(e && e.code === "unknown_message")) throw e;   // already gone counts as done
    });
}
function bReact(cid, ts, name, on) {
    return call(on ? "reactions.add" : "reactions.remove", { channel: cid, timestamp: ts, name: name }).fail(function (e) {
        if (e && (e.detail === "already_reacted" || e.detail === "no_reaction")) return;
        if (e && e.detail === "invalid_name") throw new BackendError(400, "bad_emoji", "Slack doesn't know that emoji");
        throw e;
    });
}
function bAck(cid, ts) {
    var b = live();
    return call("conversations.mark", { channel: cid, ts: ts }).then(function () {
        var u = b.unread[cid];
        if (u) {
            u.last_read = ts;
            if (!u.latest || tsCmp(ts, u.latest) >= 0) { u.unread = 0; u.mentions = 0; u.confidence = EXACT; }
        }
        return null;
    });
}
function bSetPresence(p) {
    var b = live();
    return call("users.setPresence", { presence: p === "active" ? "auto" : "away" }).then(function () {
        b.me.status = p;
        return null;
    });
}
function bCloseDm(cid) {
    var b = live();
    return call("conversations.close", { channel: cid }).then(function () {
        delete b.convs[cid];
        for (var i = 0; i < b.sections.length; i++) {
            var at = indexOf(b.sections[i].channels, cid);
            if (at >= 0) b.sections[i].channels.splice(at, 1);
        }
        return null;
    });
}
function bSetMuted(cid, muted) {
    var b = live();
    var next = copy(b.muted);
    if (muted) next[cid] = true; else delete next[cid];
    var list = keys(next).sort();
    return call("users.prefs.set", { name: "muted_channels", value: list.join(",") }).then(function () {
        b.muted = next;
        if (own(b.convs, cid)) b.convs[cid].muted = muted;
        return null;
    });
}

// ---- threads inbox
function bThreads(cursor) {
    var b = live(), rows = [];
    return call("subscriptions.thread.getView", { current_ts: cursor || null, limit: 25, fetch_threads_state: true,
                                                  priority_mode: "all" }).then(function (data) {
        var all = arr(data.threads), raws = [], i;
        for (i = 0; i < all.length; i++) if (obj(all[i]) && obj(all[i].root_msg)) rows.push(all[i]);
        for (i = 0; i < rows.length; i++) raws = raws.concat([rows[i].root_msg], arr(rows[i].latest_replies));
        return ensureUsers(b, idsIn(raws)).then(function () { return data; });
    }).then(function (data) {
        var items = [], seen = {};
        for (var i = 0; i < rows.length; i++) {
            var r = rows[i], root = r.root_msg;
            var cid = str(root.channel), tts = str(root.thread_ts) || str(root.ts);
            if (!cid || !tts || seen[cid + "|" + tts] || !own(b.convs, cid)) continue;
            seen[cid + "|" + tts] = true;
            b.subs[cid + "|" + tts] = true;
            var unread = [], latest = [], j, ur = arr(r.unread_replies), lr = arr(r.latest_replies);
            for (j = 0; j < ur.length; j++) if (obj(ur[j])) unread.push(ur[j]);
            for (j = 0; j < lr.length; j++) if (obj(lr[j])) latest.push(lr[j]);
            var reps = [], tail = latest.slice(Math.max(0, latest.length - 2));
            for (j = 0; j < tail.length; j++) reps.push(build(b, cid, tail[j]));
            items.push({ channel: cid, ts: tts, root: build(b, cid, root), replies: reps, unread: unread.length,
                         latest: str(root.latest_reply) || (latest.length ? latest[latest.length - 1].ts : tts) });
        }
        var nxt = "";
        if (data.has_more && rows.length) {
            var last = rows[rows.length - 1];
            var ul = arr(last.unread_replies), ll = arr(last.latest_replies);
            nxt = str(last.root_msg.latest_reply) || str((ul[ul.length - 1] || {}).ts) ||
                  str((ll[ll.length - 1] || {}).ts) || str(last.root_msg.ts);
            if (nxt === cursor) nxt = "";
        }
        return { items: items, more: !!nxt, next: nxt };
    });
}
function bThreadMark(cid, tts, ts) {
    return call("subscriptions.thread.mark", { channel: cid, thread_ts: tts, ts: ts, read: true });
}
function bThreadFollow(cid, tts, on) {
    var b = live();
    return call(on ? "subscriptions.thread.add" : "subscriptions.thread.remove", { channel: cid, thread_ts: tts }).then(function () {
        if (on) b.subs[cid + "|" + tts] = true; else delete b.subs[cid + "|" + tts];
        return null;
    });
}

// ---- activity
function bActivityViews() {
    var b = live();
    if (b.views) return done(cloneViews(b.views));
    return call("activity.views", {}, "json").then(function (data) {
        var views = [], vs = arr(data.views);
        for (var i = 0; i < vs.length; i++) {
            var vid = str(vs[i] && vs[i].id);
            if (vid) views.push({ id: vid, title: str(vs[i].name) || vid,
                                  types: arr((obj(vs[i].filters) || {}).entry_types).slice(0) });
        }
        return views;
    }, function (e) {
        if (e && e.code === "signed_out") throw e;
        return [];
    }).then(function (views) {
        b.views = views.length ? views : cloneViews(DEFAULT_VIEWS);
        return cloneViews(b.views);
    });
}
function cloneViews(vs) {
    var out = [];
    for (var i = 0; i < vs.length; i++) out.push({ id: vs[i].id, title: vs[i].title, types: vs[i].types.slice(0) });
    return out;
}
function bActivity(cursor, view) {
    var b = live();
    var typesT = done(DEFAULT_ACTIVITY_TYPES);
    if (view && view !== "all") {
        typesT = bActivityViews().then(function (vs) {
            vs = vs.concat(DEFAULT_VIEWS);
            for (var i = 0; i < vs.length; i++)
                if (vs[i].id === view) return vs[i].types.length ? vs[i].types : DEFAULT_ACTIVITY_TYPES;
            throw new BackendError(400, "bad_param", "view");
        });
    }
    var decoded = [], nxt = "";
    return typesT.then(function (types) {
        return call("activity.feed", { mode: "chrono_v1", unread_only: false, limit: 30, is_activity_inbox: true,
                                       include_badge_counts: true, types: types, cursor: cursor || null,
                                       archive_only: false, priority_only: false });
    }).then(function (data) {
        var rows = arr(data.items);
        for (var i = 0; i < rows.length; i++) {
            var d = obj(rows[i]) ? decodeActivity(b, rows[i]) : null;
            if (d) decoded.push(d);
        }
        nxt = str((obj(data.response_metadata) || {}).next_cursor);
        var ids = [];
        for (i = 0; i < decoded.length; i++) ids.push(decoded[i].author_id);
        return ensureUsers(b, ids);
    }).then(function () {
        var items = [];
        for (var i = 0; i < decoded.length; i++) {
            var d = decoded[i], uid = d.author_id;
            delete d.author_id;
            var u = b.users[uid], name = u ? R.userName(u) : "";
            if (!name && own(b.convs, d.channel) && b.convs[d.channel].kind === "dm") name = b.convs[d.channel].name;
            var prof = (u && obj(u.profile)) || {};
            d.author = { id: uid, name: name || "Slack",
                         avatar: prof.image_72 ? R.mediaPath(prof.image_72, 36, true) : R.letterAvatarPath(uid, name || "S", 36) };
            d.title = (name || "Someone") + " " + d.label;
            items.push(d);
        }
        return call("activity.badgeCounts", { include_has_any_unreads: true }).then(function (bc) {
            var by = {}, raw = obj(bc.activity_unread_count_by_entry_type) || {};
            for (var k in raw) if (own(raw, k) && isNum(raw[k])) by[k] = Math.floor(raw[k]);
            return { any: !!bc.has_any_unreads, by_type: by };
        }, function (e) {
            if (e && e.code === "signed_out") throw e;
            return {};
        }).then(function (badges) { return { items: items, cursor: nxt, badges: badges }; });
    });
}
function decodeActivity(b, row) {
    var item = obj(row.item);
    if (!item) return null;
    var typ = str(item.type), feedTs = str(row.feed_ts);
    if (!typ || !feedTs) return null;
    var bundle = obj(item.bundle_info) || {}, payload = obj(bundle.payload) || {};
    var thread = obj(payload.thread_entry) || {}, chanEntry = obj(payload.channel_entry) || {};
    var message = obj(item.message) || obj(payload.message) || obj((obj(payload.dm_entry) || {}).latest_message) ||
                  obj(chanEntry.latest_message) || {};
    function convOf(o) {
        var ch = o.channel;
        return str(o.channel) || str(o.channel_id) || (obj(ch) ? str(ch.id) : "");
    }
    var cid = str(thread.channel_id) || convOf(message) || convOf(item);
    var messageTs = str(message.ts) || str(thread.latest_ts);
    var threadTs = str(thread.thread_ts) || str(message.thread_ts);
    var count = thread.unread_msg_count || chanEntry.unread_msg_count || bundle.unread_count || 1;
    var reaction = obj(item.reaction) || {};
    var key = str(row.key);
    return {
        id: key || [typ, cid, threadTs, feedTs].join(":"),
        key: key, type: typ,
        kind: ACTIVITY_KINDS[typ] || (typ.indexOf("invite") >= 0 || typ === "quietly_added_to_channel" ? "invite" : "other"),
        label: ACTIVITY_LABELS[typ] || "new activity",
        feed_ts: feedTs, channel: cid, message_ts: messageTs, thread_ts: threadTs,
        reaction: str(reaction.name),
        reaction_img: reaction.name ? R.emojiImg(str(reaction.name)) : "",
        text: R.snippet(R.plain(str(message.text), names(b)), 120),
        unread: !!row.is_unread,
        count: isNum(count) ? Math.max(1, Math.floor(count)) : 1,
        author_id: str(reaction.user) || str(message.user)
    };
}
function bActivityMark(entries, read) {
    return call(read ? "activity.markRead" : "activity.markUnread", { entries: entries }, "json");
}

// ---- search
var SEARCH_KINDS = { messages: "message", message: "message", channels: "channel", channel: "channel",
                     people: "person", person: "person", users: "person", user: "person", files: "file", file: "file" };
function bSearch(query, module, sort, cursor) {
    var b = live(), rows = [];
    function flatten(kind, raw) {
        var list = isArray(raw) ? raw : obj(raw) ? [raw] : [];
        for (var i = 0; i < list.length; i++) {
            var r = obj(list[i]);
            if (!r) continue;
            if (kind === "message" && r.messages && obj(r.channel)) {
                var ms = arr(r.messages);
                for (var j = 0; j < ms.length; j++) if (obj(ms[j])) { var m = copy(ms[j]); m.channel = r.channel; rows.push([kind, m]); }
            } else {
                rows.push([kind, r]);
            }
        }
    }
    var data;
    return call("search.modules", { module: module, query: query, count: 20, cursor: cursor || null, sort: sort,
                                    sort_dir: "desc", extra_message_data: true }, "json").then(function (d) {
        data = d;
        if (d.mixed_results) {
            var mixed = arr(d.mixed_results);
            for (var i = 0; i < mixed.length; i++) {
                var k = SEARCH_KINDS[str(mixed[i].module_type)];
                if (k) flatten(k, mixed[i].results);
            }
        } else {
            var k2 = SEARCH_KINDS[str(d.module)] || SEARCH_KINDS[module];
            if (k2) flatten(k2, d.items);
        }
        var ids = [];
        for (var x = 0; x < rows.length; x++) if (rows[x][0] === "message") ids.push(str(rows[x][1].user));
        return ensureUsers(b, ids);
    }).then(function () {
        var items = [];
        for (var i = 0; i < rows.length; i++) {
            var kind = rows[i][0], r = rows[i][1];
            if (kind === "message") {
                var ch = r.channel || {};
                var cid = obj(ch) ? str(ch.id) : str(ch), ts = str(r.ts);
                if (!cid || !ts) continue;
                var uid = str(r.user);
                var name = str(r.username) || (own(b.users, uid) ? R.userName(b.users[uid]) : "") || uid;
                var aprof = (own(b.users, uid) && obj(b.users[uid].profile)) || {};
                items.push({ kind: "message", channel: cid, ts: ts,
                             thread_ts: str(r.thread_ts) !== ts ? str(r.thread_ts) : "",
                             where: obj(ch) && ch.name ? "#" + str(ch.name) : "",
                             author: name, user: uid,
                             avatar: aprof.image_72 ? R.mediaPath(aprof.image_72, 36, true)
                                                    : R.letterAvatarPath(uid || name, name, 36),
                             text: R.snippet(R.plain(str(r.text), names(b)), 160) });
            } else if (kind === "channel") {
                var id = str(r.id);
                if (id) items.push({ kind: "channel", channel: id, name: "#" + (str(r.name) || id),
                                     member: own(b.convs, id),
                                     text: R.snippet(R.plain(obj(r.purpose) ? str(r.purpose.value) : ""), 80) });
            } else if (kind === "person") {
                var pid = str(r.id);
                if (!pid) continue;
                var pname = R.userName(r) || pid, prof = obj(r.profile) || {}, dm = "";
                for (var c in b.convs) if (own(b.convs, c) && b.convs[c].kind === "dm" && b.convs[c].user === pid) { dm = c; break; }
                items.push({ kind: "person", user: pid, name: pname, dm: dm,
                             avatar: prof.image_72 ? R.mediaPath(prof.image_72, 36, true) : R.letterAvatarPath(pid, pname, 36),
                             text: str(prof.title) || str(prof.real_name) });
            } else {
                var fid = str(r.id);
                if (fid) items.push({ kind: "file", id: fid, name: str(r.name) || str(r.title) || fid,
                                      size: intOr(r.size, 0), text: str(r.filetype) });
            }
        }
        return { items: items, cursor: str((obj(data.pagination) || {}).next_cursor) };
    });
}

// ---- emoji, dnd
function bEmojiList() {
    var b = live(), ks = keys(b.emoji).sort(), out = [];
    for (var i = 0; i < ks.length; i++) {
        var v = b.emoji[ks[i]];
        out.push({ name: ks[i], custom: true, alias_for: v.indexOf("alias:") === 0 ? v.substring(6) : "",
                   img: R.emojiImg(ks[i], 32) });
    }
    return done(out);
}
function bSetDnd(minutes) {
    var b = live();
    var t = minutes === null
        ? call("dnd.endSnooze", {}).fail(function (e) { if (!(e && e.detail === "snooze_not_active")) throw e; })
        : call("dnd.setSnooze", { num_minutes: minutes });
    return t.then(function () { return call("dnd.info", {}, "get"); }).then(function (d) {
        b.dnd = dndFrom(d);
        return bDnd(b);
    });
}

// ---- unread counts, roster
function refreshCounts(b) {
    return slackCall("client.counts", { include_all_unreads: true }, "json").then(function (data) {
        var changed = [], unknown = false, ks = ["channels", "ims", "mpims"];
        for (var i = 0; i < ks.length; i++) {
            var rows = arr(data[ks[i]]);
            for (var j = 0; j < rows.length; j++) {
                var row = obj(rows[j]);
                var cid = row ? str(row.id) : "";
                if (!cid) continue;
                if (!own(b.convs, cid)) { unknown = unknown || !!row.has_unreads; continue; }
                var old = b.unread[cid] || unreadInfo(b.convs[cid].kind);
                var nu = mergeUnread(old, row);
                if (!sameInfo(nu, old)) { b.unread[cid] = nu; changed.push(cid); }
            }
        }
        var th = obj(data.threads) || {};
        b.threadBadges = { unread: !!th.has_unreads, mentions: intOr(th.mention_count, 0) };
        if (unknown && b.ready) refreshRoster(b).fail(function (e) { log("roster refresh failed: " + (e.code || e.error || e)); });
        return changed;
    });
}
function refreshRoster(b) {
    return slackCall("client.channels", { platform: "android", return_all_relevant_mpdms: true }).then(function (chans) {
        if (b !== bridge) return null;
        loadRoster(b, chans, null);
        return loadSections(b, (obj(chans.sections) || {}).channel_sections).then(function () {
            var ids = [];
            for (var k in b.convs) if (own(b.convs, k) && b.convs[k].user) ids.push(b.convs[k].user);
            return ensureUsers(b, ids);
        }).then(function () {
            for (var k in b.convs) if (own(b.convs, k)) nameDm(b, b.convs[k]);
            publish("tree");
            return null;
        });
    });
}

// ---- live: tier B (polling). The WebSocket (tier A) is not built in direct mode.
function noteLatest(b, msg) {
    var c = b.convs[msg.channel];
    if (!c || (msg.thread_ts && !msg.broadcast)) return;
    c.latest = tsMax(c.latest, msg.id);
    c.preview = R.snippet(msg.text, 80);
    c.preview_ts = msg.id;
    var u = b.unread[msg.channel];
    if (u) {
        u.latest = tsMax(u.latest, msg.id);
        if (msg.mine) { u.last_read = msg.id; u.unread = 0; u.mentions = 0; }
    }
}
function changedMsg(a, b2) {
    var ks = ["text", "edited", "reactions", "files"];
    for (var i = 0; i < ks.length; i++) if (JSON.stringify(a[ks[i]]) !== JSON.stringify(b2[ks[i]])) return true;
    var x = a.thread || {}, y = b2.thread || {};
    return x.replies !== y.replies || x.latest !== y.latest;
}
function pollChannel(b, cid) {
    return historyRaw({ channel: cid, limit: 30 }).then(function (raws) {
        if (b !== bridge) return null;
        var sp = splitFresh(b, cid, raws, null), c = chan(cid);
        var newestCached = sNewest(cid);
        var windowTs = null, i;
        for (i = 0; i < raws.length; i++) if (raws[i].ts) { windowTs = raws[i].ts; break; }
        var inCtx = b.convs[cid];
        if (inCtx && sp.n) {
            var last = raws[raws.length - 1].ts;
            if (last) inCtx.latest = tsMax(inCtx.latest, last);
        }
        var seen = {};
        for (i = 0; i < raws.length; i++) if (raws[i].ts) seen[raws[i].ts] = true;
        function apply(recent) {
            for (var j = 0; j < recent.length; j++) {
                var m = recent[j];
                c.sig[m.id] = sp.sigs[m.id];
                var old = sGet(cid, m.id);
                if (!old) {
                    if (newestCached === null || tsCmp(m.id, newestCached) > 0) { noteLatest(b, m); ingest(m); }
                } else if (changedMsg(old, m)) {
                    ingestEdit(m);
                }
            }
            var olds = windowTs && sp.n >= 30 ? sAfter(cid, windowTs, 100) : windowTs ? sLatest(cid, 30) : [];
            for (var k = 0; k < olds.length; k++) {
                if (!seen[olds[k].id] && (sp.n >= 30 || tsCmp(olds[k].id, windowTs) >= 0)) ingestDelete(cid, olds[k].id);
            }
            return null;
        }
        // Nothing new and nothing changed: no users lookup, no rendering, no JSON building.
        if (!sp.fresh.length) return apply([]);
        return buildMany(b, cid, sp.fresh).then(function (recent) {
            if (b !== bridge) return null;
            return apply(recent);
        });
    });
}
function pollThread(b, cid, tts) {
    return repliesRaw(b, cid, tts, null).then(function (pg) {
        if (b !== bridge) return null;
        var sp = splitFresh(b, cid, pg.raws, tts), c = chan(cid);
        if (!sp.fresh.length) return null;
        return buildMany(b, cid, sp.fresh).then(function (msgs) {
            if (b !== bridge) return null;
            for (var i = 0; i < msgs.length; i++) {
                var m = msgs[i];
                c.sig[m.id] = sp.sigs[m.id];
                if (m.id === tts) continue;
                var old = sGet(cid, m.id);
                if (!old) ingest(m); else if (changedMsg(old, m)) ingestEdit(m);
            }
            return null;
        });
    });
}
function countsTick(b) {
    return refreshCounts(b).then(function (changed) {
        for (var i = 0; i < changed.length; i++) countsChanged(changed[i]);
        return null;
    }, function (e) {
        if (e && e.slack && e.auth) sessionDied(e.error, b);
        return null;
    });
}
function startPolling(b) {
    if (b !== bridge || b.pollTimer) return;
    b.tick = 0;
    schedulePoll(b);
}
function schedulePoll(b) {
    b.pollTimer = env.setTimeout(function () {
        b.pollTimer = null;
        if (b !== bridge || stopped) return;
        pollOnce(b).then(function () { if (b === bridge) schedulePoll(b); });
    }, 1000);
}
// One second of slack_bridge._poll_loop. Everything runs, as with SLACK_LIVE=poll.
function pollOnce(b) {
    var t0 = now();
    return pollWork(b).then(function (r) {
        var dt = now() - t0;
        perf.polls++; perf.pollMs += dt;
        if (dt > perf.maxPollMs) perf.maxPollMs = dt;
        if (dt > SLOW_MS) { perf.slow++; log("slow poll tick: " + dt + " ms (includes waiting for Slack)"); }
        return r;
    });
}
function pollWork(b) {
    b.tick++;
    var tick = b.tick, idle = hubIdle();
    var work = [];
    var paused = env.active && !env.active() && hub.waiters.length === 0;
    if (paused && tick % 30 !== 0) return done(null);   // in the background and nobody waiting: slow down
    if (tick % (idle ? 15 : 8) === 0) work.push(function () { return countsTick(b); });
    if (tick % 3 === 0) {
        var w = watched();
        for (var i = 0; i < w.length; i++) if (own(b.convs, w[i])) (function (cid) {
            // A channel that has been quiet for a while is polled less often; any message,
            // edit, delete or reaction (markActive) brings back the 3 s rhythm.
            if (!own(b.active, cid)) b.active[cid] = tick;
            if (tick - b.active[cid] > QUIET_AFTER && tick % QUIET_EVERY !== 0) return;
            work.push(function () { return pollChannel(b, cid); });
        })(w[i]);
    }
    if (tick % 4 === 0) {
        var wt = watchedThreads();
        for (var j = 0; j < wt.length; j++) if (own(b.convs, wt[j][0])) (function (cid, tts) {
            work.push(function () { return pollThread(b, cid, tts); });
        })(wt[j][0], wt[j][1]);
    }
    if (tick % 20 === 0 && !idle) work.push(function () {
        return call("activity.badgeCounts", { include_has_any_unreads: true }).then(function (bc) {
            publish("activity", { any: !!bc.has_any_unreads });
        });
    });
    if (tick % 60 === 0) work.push(function () { return optional(loadDnd(b)); });
    return seq(work, function (fn) {
        if (b !== bridge) return null;
        return fn().fail(function (e) {
            if (e && e.code === "signed_out") return null;
            log("poll failed: " + (e && (e.code || e.error) || e));
            return null;
        });
    }).fail(function () { return null; });
}

// ======================================================================== Relay (core.py)
var synced = {};       // channels whose latest page was fetched this run
var floors = {};       // oldest ts from which the cache is gap-free ("" = none)
var sentCache = {};    // nonce -> {t, task}
var quoteCache = {};   // url -> {t, q}; bounded (QUOTE_MAX), expired evicted on write
var QUOTE_MAX = 200;
var bucket = { tokens: SEND_BURST, updated: 0 };

function bucketTake() {
    var t = now();
    bucket.tokens = Math.min(SEND_BURST, bucket.tokens + (t - bucket.updated) / SEND_INTERVAL);
    bucket.updated = t;
    if (bucket.tokens >= 1) { bucket.tokens -= 1; return 0; }
    return Math.round((1 - bucket.tokens) * SEND_INTERVAL / 10) / 100;
}

// Search limiter, mirroring Relay.search_bucket: 1 per 2 s, no burst — search is the
// most scraper-like call the app makes.
var searchBucket = { tokens: 1, updated: 0 };
function searchBucketTake() {
    var t = now();
    searchBucket.tokens = Math.min(1, searchBucket.tokens + (t - searchBucket.updated) / 2000);
    searchBucket.updated = t;
    if (searchBucket.tokens >= 1) { searchBucket.tokens -= 1; return 0; }
    return Math.round((1 - searchBucket.tokens) * 20) / 10;
}

function where(ch) {
    if (ch.kind === "dm") return "@" + ch.name;
    if (ch.kind === "group") return ch.name;
    return "#" + ch.name;
}
function info(cid) {
    var i = bInfo(cid);
    if (!i) throw new BackendError(404, "unknown_channel");
    return i;
}

function pingKind(msg, inf) {
    if (msg.mine || msg.system) return null;
    var kind;
    if (inf.kind === "dm" || inf.kind === "group") kind = "dm";
    else if (msg.highlight) kind = "mention";
    else if (msg.thread_ts && following(msg.channel, msg.thread_ts)) kind = "thread";
    else kind = "channel";
    if (inf.muted && kind === "channel") return null;
    if (bDnd(bridge).active) return null;
    return kind;
}
function markActive(cid) { if (bridge) bridge.active[cid] = bridge.tick; }
function ingest(msg) {
    var cid = msg.channel;
    markActive(cid);
    var inf = bInfo(cid) || {};
    if (sLastRead(cid) === null) sSetLastRead(cid, tsMax(inf.last_read) || tsBefore(msg.id));
    sPut(msg);
    var tts = msg.thread_ts || "";
    if (tts) {
        bumpThreadRoot(cid, tts, msg);
        publish("thread", { channel: cid, ts: tts, message: msg });
    }
    if (!tts || msg.broadcast) {
        publish("msg", { channel: cid, message: msg });
        if (msg.mine) sSetLastRead(cid, msg.id);
    }
    var kind = pingKind(msg, inf);
    if (tts && !msg.broadcast && kind === "channel") kind = null;
    publishUnread(cid, kind ? msg : null, kind);
    if (msg.permalinks && msg.permalinks.length) quoteLive(msg);
    sPruneIfBig(cid);
}
function bumpThreadRoot(cid, tts, reply) {
    var root = sGet(cid, tts);
    if (!root) return;
    var th = copy(root.thread || { ts: tts, replies: 0, latest: "", following: false, unread: false, users: [] });
    th.replies = intOr(th.replies, 0) + 1;
    th.latest = tsMax(th.latest, reply.id) || reply.id;
    if (reply.mine) th.following = true;
    else if (th.following) th.unread = true;
    var users = arr(th.users).slice(0);
    if (reply.author.id && indexOf(users, reply.author.id) < 0) users = users.concat([reply.author.id]).slice(-5);
    th.users = users;
    root = copy(root);
    root.thread = th;
    ingestEdit(root);
}
function ingestEdit(msg) {
    markActive(msg.channel);
    var old = sGet(msg.channel, msg.id);
    if (old) {
        if ((msg.thread === null || msg.thread === undefined) && old.thread) msg.thread = old.thread;
        if ((msg.quote === null || msg.quote === undefined) && old.quote) msg.quote = old.quote;
    }
    sPut(msg);
    publish("edit", { channel: msg.channel, message: msg });
    if (msg.thread_ts) publish("thread", { channel: msg.channel, ts: msg.thread_ts, message: msg, edit: true });
}
function ingestDelete(cid, ts) {
    markActive(cid);
    var old = sGet(cid, ts);
    sMarkDeleted(cid, ts);
    publish("del", { channel: cid, id: ts });
    if (old && old.thread_ts) publish("thread", { channel: cid, ts: old.thread_ts, deleted: ts });
    publishUnread(cid);
}
function ingestReaction(cid, ts, name, delta, mine) {
    var msg = sGet(cid, ts);
    if (!msg || !EMOJI_NAME_RE.test(name || "")) return;
    msg = copy(msg);
    msg.reactions = R.applyReaction(msg.reactions, name, delta, mine);
    ingestEdit(msg);
}
function countsChanged(cid) { publishUnread(cid); }

function unreadState(cid, inf) {
    inf = inf || bInfo(cid) || {};
    var slackRead = inf.last_read || null;
    var latest = tsMax(inf.latest, sNewest(cid));
    var lastRead = sLastRead(cid);
    if (slackRead && (lastRead === null || tsCmp(slackRead, lastRead) > 0)) {
        sSetLastRead(cid, slackRead);
        lastRead = slackRead;
    }
    if (lastRead === null) {
        lastRead = latest || "0";
        sSetLastRead(cid, lastRead);
    }
    var c = sCountsSince(cid, lastRead);
    var sameWindow = !slackRead || slackRead === lastRead;
    var slackUnread = sameWindow ? intOr(inf.unread, 0) : 0;
    var slackMentions = sameWindow ? intOr(inf.mentions, 0) : 0;
    var unread = Math.max(c[0], slackUnread);
    var has = unread > 0 || (latest !== null && tsCmp(latest, lastRead) > 0);
    if (has && unread === 0) unread = 1;
    return { unread: unread, mentions: Math.max(c[1], slackMentions), has_unread: has, last_read: lastRead,
             confidence: inf.confidence || (c[0] >= slackUnread ? "exact" : "derived") };
}
function publishUnread(cid, ping, kind) {
    var inf = bInfo(cid) || {};
    var st = unreadState(cid, inf);
    var fields = { channel: cid, guild: inf.guild };
    for (var k in st) if (own(st, k)) fields[k] = st[k];
    if (ping && kind) {
        fields.ping = { author: ping.author.name, text: R.snippet(ping.text, 80),
                        channel_name: inf.name ? where(inf) : "", id: ping.id,
                        thread_ts: ping.thread_ts || "", kind: kind };
    }
    publish("unread", fields);
}
function markRead(cid, ts) {
    var inf = info(cid);
    if (!ts) ts = tsMax(inf.latest, sNewest(cid));
    if (ts) {
        sSetLastRead(cid, ts);
        bAck(cid, ts).fail(function (e) { log("mark failed: " + (e.code || e)); });
    }
    publishUnread(cid);
    return unreadState(cid);
}
function unreadFrom(cid, ts) {
    info(cid);
    checkTs(ts);
    var marker = tsBefore(ts);
    sSetLastRead(cid, marker, true);
    return bAck(cid, marker).then(function () {
        var inf = copy(bInfo(cid) || {});
        inf.last_read = marker;
        inf.unread = Math.max(1, intOr(inf.unread, 0));
        var st = unreadState(cid, inf);
        var fields = { channel: cid, guild: inf.guild };
        for (var k in st) if (own(st, k)) fields[k] = st[k];
        publish("unread", fields);
        return st;
    });
}

function channelRow(c) {
    var st = unreadState(c.id, c), row = {};
    for (var k in c) if (own(c, k) && k !== "unread" && k !== "mentions" && k !== "confidence") row[k] = c[k];
    for (k in st) if (own(st, k)) row[k] = st[k];
    return row;
}
function channelList(gid) {
    var rows = bChannels(bridge, gid), out = [];
    for (var i = 0; i < rows.length; i++) out.push(channelRow(rows[i]));
    return out;
}
function guildRow(g, withChannels) {
    var rows = channelList(g.id), out = copy(g), unread = 0, mentions = 0, has = false;
    for (var i = 0; i < rows.length; i++) {
        if (!rows[i].muted) { unread += rows[i].unread; if (rows[i].has_unread) has = true; }
        mentions += rows[i].mentions;
    }
    out.unread = unread; out.mentions = mentions; out.has_unread = has;
    if (withChannels) out.channels = rows;
    return out;
}
function guildList() {
    var gs = bGuilds(bridge), out = [];
    for (var i = 0; i < gs.length; i++) out.push(guildRow(gs[i], false));
    return out;
}
function bootstrap() {
    var gs = bGuilds(bridge), guilds = [];
    for (var i = 0; i < gs.length; i++) guilds.push(guildRow(gs[i], true));
    var m = me();
    return {
        proto: 2, epoch: hub.epoch, seq: hub.seq, ready: !!(bridge && bridge.ready), signed_in: account.signedIn,
        me: m, team: team(), presence: m.status || "active", dnd: bDnd(bridge),
        sections: bridge ? cloneSections(bridge.sections) : [], top_emoji: bridge ? bridge.top.slice(0) : [],
        dm_guild: DM_GUILD, guilds: guilds, direct: true
    };
}
function cloneSections(ss) {
    var out = [];
    for (var i = 0; i < ss.length; i++) { var s = copy(ss[i]); s.channels = ss[i].channels.slice(0); out.push(s); }
    return out;
}

function stats() {
    var o = {};
    for (var k in perf) if (own(perf, k)) o[k] = perf[k];
    o.avgBuildMs = perf.built ? Math.round(perf.buildMs * 10 / perf.built) / 10 : 0;
    return o;
}
function messages(cid, after, before, limit) {
    info(cid);
    trimCold(cid);
    limit = Math.max(1, Math.min(100, limit));
    var first = done(null);
    if (!synced[cid]) {
        first = history(cid, 50).then(function (page) {
            sPutMany(page);
            synced[cid] = true;
            floors[cid] = page.length < 50 ? "" : page[0].id;
            return null;
        });
    }
    return first.then(function () {
        var floor = floors[cid] || "";
        if (before) {
            var local = sBefore(cid, before, limit);
            if (local.length === limit && (!floor || tsCmp(local[0].id, floor) >= 0))
                return quoted(local).then(function (ms) { return { messages: ms, more_before: true }; });
            return history(cid, limit, before).then(function (page) {
                sPutMany(page);
                if (floor && tsCmp(before, floor) >= 0) floors[cid] = page.length < limit ? "" : page[0].id;
                return quoted(page).then(function (ms) { return { messages: ms, more_before: page.length === limit }; });
            });
        }
        if (after) {
            if (floor && tsCmp(after, floor) < 0)
                return quoted(sLatest(cid, limit)).then(function (ms) { return { messages: ms, gap: true }; });
            var newer = sAfter(cid, after, limit + 1);
            if (newer.length > limit)
                return quoted(sLatest(cid, limit)).then(function (ms) { return { messages: ms, gap: true }; });
            return quoted(newer).then(function (ms) { return { messages: ms }; });
        }
        var latest = sLatest(cid, limit);
        var more = latest.length === limit || (floor !== "" && (!latest.length || tsCmp(latest[0].id, floor) >= 0));
        return quoted(latest).then(function (ms) {
            return { messages: ms, more_before: more, last_read: sLastRead(cid) || "" };
        });
    });
}
function around(cid, ts, limit) {
    info(cid);
    checkTs(ts);
    var half = Math.max(5, Math.floor(limit / 2)), older;
    return history(cid, half, tsAfter(ts)).then(function (o) {
        older = o;
        return history(cid, half, null, ts);
    }).then(function (newer) {
        var seen = {}, page = [], both = older.concat(newer);
        for (var i = 0; i < both.length; i++) if (!seen[both[i].id]) { seen[both[i].id] = true; page.push(both[i]); }
        sortByTs(page, "id");
        sPutMany(page);
        return quoted(page).then(function (ms) {
            return { messages: ms, more_before: older.length >= half, more_after: newer.length >= half, focus: ts };
        });
    });
}
function thread(cid, tts, cursor) {
    var inf = info(cid);
    checkTs(tts, "ts");
    return replies(cid, tts, cursor).then(function (page) {
        var msgs = page.messages || [];
        sPutMany(msgs);
        var root = null, reps = [];
        for (var i = 0; i < msgs.length; i++) { if (msgs[i].id === tts) root = msgs[i]; else reps.push(msgs[i]); }
        if (!root) root = sGet(cid, tts);
        return quoted(root ? [root] : []).then(function (rq) {
            return quoted(reps).then(function (rs) {
                return { channel: cid, ts: tts, where: where(inf), root: rq.length ? rq[0] : null, messages: rs,
                         more: !!page.cursor, cursor: page.cursor || "", following: following(cid, tts) };
            });
        });
    });
}

// ---- permalink quotes
function quoteCached(url) {
    var hit = own(quoteCache, url) ? quoteCache[url] : null;
    if (hit && now() - hit.t < QUOTE_TTL) return [true, hit.q];
    return [false, null];
}
function resolvePermalink(url) {
    var k = quoteCached(url);
    if (k[0]) return done(k[1]);
    var links = R.findPermalinks(url), t = done(null);
    if (links.length && bridge) {
        var p = links[0], inf = bInfo(p.channel);
        if (inf) {
            t = lookup(p.channel, p.ts, p.thread_ts).then(function (found) {
                if (!found) return null;
                var q = R.quoteOf(found, where(inf));
                if (p.thread_ts) q.thread_ts = p.thread_ts;
                return q;
            }, function (e) { if (e && e.backend) return null; throw e; });
        }
    }
    return t.then(function (q) {
        var t2 = now(), k;
        for (k in quoteCache) if (own(quoteCache, k) && t2 - quoteCache[k].t >= QUOTE_TTL) delete quoteCache[k];
        var n = 0;
        for (k in quoteCache) if (own(quoteCache, k)) n++;
        if (n >= QUOTE_MAX) {  // evict the oldest until there is room
            var ages = [];
            for (k in quoteCache) if (own(quoteCache, k)) ages.push([quoteCache[k].t, k]);
            ages.sort(function (a, b) { return a[0] - b[0]; });
            for (var i = 0; i < ages.length && n >= QUOTE_MAX; i++, n--) delete quoteCache[ages[i][1]];
        }
        quoteCache[url] = { t: t2, q: q };
        return q;
    });
}
function quoted(msgs) {
    var todo = [], seen = {}, i;
    for (i = 0; i < msgs.length; i++) {
        var u = (msgs[i].permalinks || [])[0];
        if (u && !seen[u] && !quoteCached(u)[0]) { seen[u] = true; todo.push(u); }
    }
    var wait = done(null);
    if (todo.length) {
        wait = new Task(function (res) {
            var left = todo.length, over = false;
            var timer = env.setTimeout(function () { if (!over) { over = true; res(null); } }, QUOTE_WAIT);
            for (var j = 0; j < todo.length; j++) {
                resolvePermalink(todo[j]).then(null, function () { return null; }).then(function () {
                    if (--left === 0 && !over) { over = true; env.clearTimeout(timer); res(null); }
                });
            }
        });
    }
    return wait.then(function () {
        var out = [];
        for (var i = 0; i < msgs.length; i++) {
            var m = msgs[i], links = m.permalinks || [];
            if (links.length && (m.quote === null || m.quote === undefined)) {
                var k = quoteCached(links[0]);
                if (k[0] && k[1]) { m = copy(m); m.quote = k[1]; }
            }
            out.push(m);
        }
        return out;
    });
}
function quoteLive(msg) {
    resolvePermalink(msg.permalinks[0]).then(function (q) {
        if (!q) return;
        var cur = copy(sGet(msg.channel, msg.id) || msg);
        cur.quote = q;
        ingestEdit(cur);
    }, function () {});
}

// ---- actions
function wordBefore(s, offset, extra) {
    if (offset <= 0) return false;
    var ch = s.charAt(offset - 1);
    return R.isWord(ch) || extra.indexOf(ch) >= 0;
}
function reEscape(s) { return s.replace(/[.*+?^${}()|[\]\\\/]/g, "\\$&"); }
function expandMentions(cid, content) {
    content = content.replace(/@(here|channel|everyone)\b/g, function (m, w, offset, s) {
        return wordBefore(s, offset, "<") ? m : "@​" + w;
    });
    var authors = sRecentAuthors(cid), spaced = [], n;
    for (n in authors) if (own(authors, n) && n.indexOf(" ") >= 0) spaced.push(n);
    spaced.sort(function (a, b) { return b.length - a.length; });
    for (var i = 0; i < spaced.length; i++) {
        var re = new RegExp("@" + reEscape(spaced[i]) + "(?![0-9A-Za-z_\\u00C0-\\uFFFF])", "gi");
        content = content.replace(re, function (m) {
            var offset = arguments[arguments.length - 2], s = arguments[arguments.length - 1];
            return wordBefore(s, offset, "<") ? m : "<@" + authors[spaced[i]] + ">";
        });
    }
    if (keys(authors).length) {
        content = content.replace(/@([^\s@<>:,.!?]+)/g, function (m, name, offset, s) {
            if (wordBefore(s, offset, "<")) return m;
            var uid = authors[name.toLowerCase()];
            return uid ? "<@" + uid + ">" : m;
        });
    }
    var chans = {};
    var gs = bGuilds(bridge);
    for (var g = 0; g < gs.length; g++) {
        var rows = bChannels(bridge, gs[g].id);
        for (var r = 0; r < rows.length; r++) {
            var c = rows[r];
            if ((c.kind === "text" || c.kind === "private") && c.name && !own(chans, c.name.toLowerCase()))
                chans[c.name.toLowerCase()] = c.id;
        }
    }
    if (keys(chans).length) {
        content = content.replace(/#([a-z0-9_\-]+)/gi, function (m, name, offset, s) {
            if (wordBefore(s, offset, "<&#")) return m;
            var id = chans[name.toLowerCase()];
            return id ? "<#" + id + ">" : m;
        });
    }
    return content;
}
function escapeText(s) { return s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;"); }
function codePoints(s) { var n = 0; for (var i = 0; i < s.length; i++) { var c = s.charCodeAt(i); if (c < 0xDC00 || c > 0xDFFF) n++; } return n; }
function prepare(cid, content, allowEmpty) {
    content = trim(content || "");
    if (!content && !allowEmpty) throw new BackendError(400, "empty_message");
    if (codePoints(content) > MAX_CONTENT) throw new BackendError(400, "too_long", "max " + MAX_CONTENT + " characters");
    return expandMentions(cid, escapeText(content));
}
function send(cid, content, nonce, tts, broadcast) {
    info(cid);
    if (tts) checkTs(tts, "thread_ts");
    var text = prepare(cid, content);
    return once(nonce, function () { return bSend(cid, text, nonce, tts || null, !!(broadcast && tts)); });
}
// core._once: one send per nonce; a retry gets the first answer instead of a second message.
function once(nonce, post) {
    var t = now();
    for (var k in sentCache) if (own(sentCache, k) && t - sentCache[k].t > NONCE_TTL) delete sentCache[k];
    if (nonce && own(sentCache, nonce)) return sentCache[nonce].task;
    var wait = bucketTake();
    if (wait) throw new RateLimited(wait);
    var task = post().then(function (msg) {
        if (nonce) { msg = copy(msg); msg.nonce = nonce; }
        return msg;
    }, function (e) {
        if (nonce) delete sentCache[nonce];
        throw e;
    });
    if (nonce && task.st !== 2) sentCache[nonce] = { t: t, task: task };
    return task;
}
function ownMessage(cid, ts) {
    info(cid);
    checkTs(ts, "message");
    var msg = sGet(cid, ts);
    if (!msg) throw new BackendError(404, "unknown_message");
    if (!msg.mine) throw new BackendError(403, "not_yours", "you can only change your own messages");
    return msg;
}
function edit(cid, ts, content) {
    var old = ownMessage(cid, ts);
    var text = prepare(cid, content);
    var wait = bucketTake();
    if (wait) throw new RateLimited(wait);
    return bEdit(cid, ts, text).then(function (msg) {
        var ks = ["thread", "quote", "reactions", "files", "attachments"];
        for (var i = 0; i < ks.length; i++) {
            var empty = !msg[ks[i]] || (isArray(msg[ks[i]]) && !msg[ks[i]].length);
            var has = old[ks[i]] && !(isArray(old[ks[i]]) && !old[ks[i]].length);
            if (empty && has) msg[ks[i]] = old[ks[i]];
        }
        ingestEdit(msg);
        return msg;
    });
}
function remove(cid, ts) {
    ownMessage(cid, ts);
    var wait = bucketTake();   // the relay counts deletes against the send bucket too
    if (wait) throw new RateLimited(wait);
    return bDelete(cid, ts).then(function () { ingestDelete(cid, ts); return null; });
}
function react(cid, ts, name, on) {
    name = String(name || "").replace(/^:+|:+$/g, "");
    if (!EMOJI_NAME_RE.test(name)) throw new BackendError(400, "bad_emoji");
    info(cid);
    checkTs(ts, "message");
    var wait = bucketTake();
    if (wait) throw new RateLimited(wait);
    return bReact(cid, ts, name, on).then(function () {
        ingestReaction(cid, ts, name, on ? 1 : -1, true);
        return null;
    });
}
function setStatus(status) {
    if (status !== "active" && status !== "away") throw new BackendError(400, "bad_status", "one of active, away");
    return bSetPresence(status).then(function () { publish("presence", { status: status }); return status; });
}
function threadRead(cid, tts, ts) {
    info(cid);
    checkTs(tts, "thread_ts");
    return bThreadMark(cid, tts, ts ? checkTs(ts) : tts).then(function () {
        var root = sGet(cid, tts);
        if (root && root.thread && root.thread.unread) {
            root = copy(root); root.thread = copy(root.thread); root.thread.unread = false;
            ingestEdit(root);
        }
        return null;
    });
}
function threadFollow(cid, tts, on) {
    info(cid);
    checkTs(tts, "thread_ts");
    return bThreadFollow(cid, tts, on).then(function () {
        var root = sGet(cid, tts);
        if (root && root.thread) {
            root = copy(root); root.thread = copy(root.thread);
            root.thread.following = on;
            root.thread.unread = !!(root.thread.unread && on);
            ingestEdit(root);
        }
        return null;
    });
}
function activity(cursor, view) {
    return bActivity(cursor, view).then(function (page) {
        var items = [];
        for (var i = 0; i < page.items.length; i++) {
            var it = page.items[i], inf = it.channel ? bInfo(it.channel) : null;
            if (!inf && it.channel) continue;
            it = copy(it);
            it.where = inf ? where(inf) : "";
            items.push(it);
        }
        return { items: items, more: !!page.cursor, next: page.cursor || "", badges: page.badges || {} };
    });
}
function activityMark(entries, read) {
    var clean = [];
    for (var i = 0; i < entries.length && i < 50; i++) {
        var e = obj(entries[i]);
        if (!e) continue;
        var key = String(e.key || ""), typ = String(e.type || ""), feed = String(e.feed_ts || "");
        if (!key || !typ || !TS_RE.test(feed)) throw new BackendError(400, "bad_param", "entries");
        clean.push({ key: key.substring(0, 200), type: typ.substring(0, 64), feed_ts: feed });
    }
    if (!clean.length) throw new BackendError(400, "missing_param", "entries");
    return bActivityMark(clean, read).then(function () { return null; });
}
function search(query, module, sort, cursor) {
    query = trim(query || "");
    if (!query) throw new BackendError(400, "missing_param", "q");
    if (indexOf(["messages", "people", "channels", "files"], module) < 0) throw new BackendError(400, "bad_param", "module");
    if (sort !== "score" && sort !== "timestamp") throw new BackendError(400, "bad_param", "sort");
    var wait = searchBucketTake();
    if (wait) throw new RateLimited(wait);
    return bSearch(query.substring(0, 200), module, sort, cursor).then(function (page) {
        var items = [];
        for (var i = 0; i < page.items.length; i++) {
            var it = page.items[i];
            if (it.channel) {
                var inf = bInfo(it.channel);
                if (inf) { it = copy(it); it.where = where(inf); }
                else if (module === "messages") { it = copy(it); it.where = it.where || ""; it.openable = false; }
            }
            items.push(it);
        }
        return { module: module, items: items, more: !!page.cursor, next: page.cursor || "" };
    });
}
function setDnd(minutes) {
    if (minutes !== null && !(minutes >= 1 && minutes <= 24 * 60)) throw new BackendError(400, "bad_param", "minutes");
    return bSetDnd(minutes).then(function (st) { publish("dnd", st); return st; });
}

// ======================================================================== the API (api.py)
function bool(v, d) {
    if (v === undefined || v === null || v === "") return d;
    if (typeof v === "boolean") return v;
    return indexOf(["false", "0", "no", "off"], trim(String(v)).toLowerCase()) < 0;
}
function qp(q, name, required, limit) {
    var v = q[name];
    if (v === undefined || v === null || v === "") {
        if (required) throw new BackendError(400, "missing_param", name);
        return null;
    }
    return String(v).substring(0, limit || 200);
}
function qint(q, name, d) {
    var v = q[name];
    if (v === undefined || v === null || v === "") return d;
    var n = parseInt(v, 10);
    if (isNaN(n) || String(n) !== trim(String(v)).replace(/^\+/, "")) throw new BackendError(400, "bad_param", name);
    return n;
}
function pChannel(v, name) {
    if (v === undefined || v === null || v === "") throw new BackendError(400, "missing_param", name || "channel");
    return checkChannel(String(v));
}
function pTs(v, name, required) {
    if (v === undefined || v === null || v === "") {
        if (required !== false) throw new BackendError(400, "missing_param", name || "ts");
        return null;
    }
    return checkTs(String(v), name);
}
function health() {
    return { ok: true, app: "symbslack-direct", version: VERSION, proto: 2, auth_required: false, authed: true,
             demo: false, direct: true, ready: !!(bridge && bridge.ready), me: me(), epoch: hub.epoch, seq: hub.seq,
             signed_in: account.signedIn };
}
function needAccount() { if (!account.signedIn) throw new BackendError(409, "signed_out", "Not signed in to Slack"); }

// One protocol request -> Task of [status, json]
function route(method, path, body) {
    var p = parseQuery(path), q = p.q, b = body || {};
    var GET = method === "GET", POST = method === "POST";
    switch (p.path) {
    case "/health": return GET ? health() : null;
    case "/bootstrap": return GET ? bootstrap() : null;
    case "/guilds": return GET ? { guilds: guildList() } : null;
    case "/channels":
        if (!GET) return null;
        var gid = qp(q, "guild", true, 32);
        return { guild: gid, channels: channelList(gid) };
    case "/sections": return GET ? { sections: bridge ? cloneSections(bridge.sections) : [] } : null;
    case "/messages":
        if (GET) {
            var ch = pChannel(q.channel);
            return messages(ch, pTs(q.after, "after", false), pTs(q.before, "before", false),
                            Math.max(1, Math.min(100, qint(q, "limit", 50)))).then(function (r) {
                return extend({ channel: ch }, r);
            });
        }
        if (POST) {
            var tts = pTs(b.thread_ts || b.reply_to, "thread_ts", false);
            return send(pChannel(b.channel), String(b.content === undefined ? "" : b.content),
                        b.nonce ? String(b.nonce).substring(0, 64) : null, tts,
                        bool(b.broadcast, false) && !!tts).then(function (m) { return { message: m }; });
        }
        return null;
    case "/around":
        if (!GET) return null;
        var ach = pChannel(q.channel);
        return around(ach, pTs(q.ts), Math.max(10, Math.min(100, qint(q, "limit", 40)))).then(function (r) {
            return extend({ channel: ach }, r);
        });
    case "/thread": return GET ? thread(pChannel(q.channel), pTs(q.ts), qp(q, "cursor")) : null;
    case "/upload":
        if (POST) throw new BackendError(501, "not_in_direct", "Sending photos needs relay mode for now");
        return null;
    case "/edit":
        return POST ? edit(pChannel(b.channel), pTs(b.message || b.ts), String(b.content === undefined ? "" : b.content))
            .then(function (m) { return { message: m }; }) : null;
    case "/delete":
        return POST ? remove(pChannel(b.channel), pTs(b.message || b.ts)).then(function () { return { ok: true }; }) : null;
    case "/react":
        return POST ? react(pChannel(b.channel), pTs(b.message || b.ts), String(b.emoji || "").substring(0, 80),
                            bool(b.on, true)).then(function () { return { ok: true }; }) : null;
    case "/typing":
        if (!POST) return null;
        info(pChannel(b.channel));
        return { ok: true };          // the web client types over its WebSocket: not in direct mode
    case "/read":
        if (!POST) return null;
        needAccount();
        var rch = pChannel(b.channel);
        return extend({ channel: rch }, markRead(rch, pTs(b.ts || b.message_id, "ts", false)));
    case "/unread-from":
        if (!POST) return null;
        var uch = pChannel(b.channel);
        return unreadFrom(uch, pTs(b.ts)).then(function (st) { return extend({ channel: uch }, st); });
    case "/status":
        return POST ? setStatus(String(b.status || "").substring(0, 16)).then(function (s) { return { status: s }; }) : null;
    case "/pins":
        if (!GET) return null;
        var pch = pChannel(q.channel);
        info(pch);
        return bPins(pch).then(function (ms) { return { channel: pch, messages: ms }; });
    case "/close":
        if (!POST) return null;
        var cch = pChannel(b.channel), cinf = info(cch);
        if (cinf.kind !== "dm" && cinf.kind !== "group") throw new BackendError(400, "not_a_dm", "only DMs and group DMs can be hidden");
        return bCloseDm(cch).then(function () { publish("tree"); return { ok: true }; });
    case "/mute":
        if (!POST) return null;
        var mch = pChannel(b.channel);
        info(mch);
        var mw = bucketTake();   // mute write-backs share the send bucket, like the relay
        if (mw) throw new RateLimited(mw);
        return bSetMuted(mch, bool(b.on, true)).then(function () { publish("tree"); return { ok: true }; });
    case "/permalink":
        if (!GET) return null;
        needAccount();
        return resolvePermalink(qp(q, "url", true, 400)).then(function (quote) {
            if (!quote) throw new BackendError(404, "unknown_message", "not a message this account can see");
            return { quote: quote };
        });
    case "/threads": return GET ? bThreads(qp(q, "cursor")) : null;
    case "/threads/read":
        return POST ? threadRead(pChannel(b.channel), pTs(b.thread_ts, "thread_ts"), pTs(b.ts, "ts", false))
            .then(function () { return { ok: true }; }) : null;
    case "/threads/follow":
    case "/threads/unfollow":
        if (!POST) return null;
        var on = p.path === "/threads/follow" ? bool(b.on, true) : false;
        return threadFollow(pChannel(b.channel), pTs(b.thread_ts, "thread_ts"), on)
            .then(function () { return { ok: true, following: on }; });
    case "/activity": return GET ? activity(qp(q, "cursor", false, 400), qp(q, "view", false, 64)) : null;
    case "/mentions": return GET ? activity(qp(q, "cursor", false, 400), "mentions") : null;
    case "/activity/views": return GET ? bActivityViews().then(function (v) { return { views: v }; }) : null;
    case "/activity/read":
    case "/activity/unread":
        if (!POST) return null;
        var entries = b.entries;
        if (typeof entries === "string") {
            try { entries = JSON.parse(entries); } catch (e) { throw new BackendError(400, "bad_param", "entries"); }
        }
        if (!isArray(entries)) throw new BackendError(400, "missing_param", "entries");
        return activityMark(entries, p.path === "/activity/read").then(function () { return { ok: true }; });
    case "/search":
        return GET ? search(qp(q, "q", true), qp(q, "module") || "messages", qp(q, "sort") || "score",
                            qp(q, "cursor", false, 400)) : null;
    case "/emoji/list": return GET ? bEmojiList().then(function (l) { return { emoji: l }; }) : null;
    case "/emoji/top": return GET ? { emoji: bridge ? bridge.top.slice(0) : [] } : null;
    case "/dnd":
        if (GET) return bDnd(bridge);
        if (POST) {
            var raw = b.minutes, minutes;
            if (raw === undefined || raw === null || raw === "" || raw === "off" || raw === 0 || raw === "0") minutes = null;
            else {
                minutes = parseInt(raw, 10);
                if (isNaN(minutes)) throw new BackendError(400, "bad_param", "minutes");
            }
            return setDnd(minutes);
        }
        return null;
    // ---- sign-in (the phone itself holds the session in this mode)
    case "/login": return GET ? accountStatus() : null;
    case "/login/team":
        if (!POST) return null;
        needSignedOut();
        return loginTeam(String(b.domain || "").substring(0, 120)).then(accountStatus);
    case "/login/email":
        if (!POST) return null;
        needSignedOut();
        return loginEmail(String(b.email || "").substring(0, 200)).then(accountStatus);
    case "/login/code":
        if (!POST) return null;
        needSignedOut();
        return loginCode(String(b.link || "").substring(0, 2000), String(b.pin || "").substring(0, 12) || null).then(accountStatus);
    case "/login/sso":
        if (!POST) return null;
        needSignedOut();
        return loginSsoStart().then(accountStatus);
    case "/login/sso_finish":
        if (!POST) return null;
        needSignedOut();
        return loginSsoFinish(String(b.redirect || "").substring(0, 4000)).then(accountStatus);
    case "/login/token":
        if (!POST) return null;
        needSignedOut();
        return loginToken(String(b.token || "").substring(0, 400), String(b.d || "").substring(0, 2000)).then(accountStatus);
    case "/login/handoff":
        if (!POST) return null;
        throw new BackendError(400, "not_in_direct", "Direct mode signs in on the phone: paste the session here");
    case "/login/reset":
        if (!POST) return null;
        account.login = newLogin();
        return accountStatus();
    case "/logout":
        if (!POST) return null;
        if (b.confirm !== "yes") throw new BackendError(400, "confirm_required", 'send {"confirm":"yes"}');
        return signOut(true).then(accountStatus);
    }
    return null;
}

// Answer a thrown/failed error like api.py's middleware.
function errorReply(e) {
    if (e && e.rate) return [429, { error: "rate_limited", retry_after: e.retry_after }];
    if (e && e.backend) {
        if (e.code === "slack_rate_limited") return [429, { error: "rate_limited", retry_after: 5, detail: e.detail }];
        var p = { error: e.code };
        if (e.detail) p.detail = e.detail;
        return [e.status, p];
    }
    if (e && e.authFailed) return [400, { error: e.code, detail: e.message }];
    if (e && e.slack) return [502, { error: "slack_error", detail: e.error }];
    log("unhandled error: " + e);
    return [500, { error: "internal" }];
}

// What Client.qml calls instead of XMLHttpRequest. cb(status, json), always later.
// Returns a handle with abort(), like the XMLHttpRequest it replaces: an aborted request
// never answers, and an aborted long-poll stops waiting.
function request(method, path, body, cb, timeoutMs) {
    var finished = false, waiter = null;
    var handle = { abort: function () {
        finished = true;
        if (waiter && !waiter.over) {
            waiter.over = true;
            env.clearTimeout(waiter.timer);
            var i = indexOf(hub.waiters, waiter);
            if (i >= 0) hub.waiters.splice(i, 1);
        }
    } };
    function answer(status, data) {
        if (finished) return;
        finished = true;
        // A copy: pages may keep what they get, and the cache must not change under them.
        var text = JSON.stringify(data);
        env.setTimeout(function () { if (!stopped) cb(status, JSON.parse(text)); }, 0);
    }
    var t;
    try {
        if (!env || stopped) throw new BackendError(503, "stopped");
        path = String(path);
        var p = parseQuery(path);
        if (p.path === "/events" && method === "GET") {
            var q = p.q, tmo = parseFloat(q.timeout);
            tmo = isNaN(tmo) ? 25 : Math.max(0, Math.min(LONGPOLL_MAX, tmo));
            var ech = q.channel ? checkChannel(q.channel) : null;
            var eth = q.thread ? checkTs(q.thread, "thread") : null;
            waiter = hubWait(qint(q, "since", 0), q.epoch, ech, tmo, eth, function (r) { answer(200, r); });
            return handle;
        }
        var r = route(method, path, body || {});
        if (r === null) { answer(404, { error: "not_found" }); return handle; }
        t = done(r);
    } catch (e) {
        t = failed(e);
    }
    t.then(function (data) { answer(200, data); }, function (e) { var x = errorReply(e); answer(x[0], x[1]); });
    return handle;
}

// ======================================================================== images
// The relay serves /media, /avatar and /emoji; here the image://symbslack provider
// (native/imageprovider.cpp) fetches, shrinks and caches them on the phone.
var emojiCodes = null;
function emojiCode(name) {     // "thumbsup" -> "1f44d"
    if (!emojiCodes) {
        emojiCodes = {};
        var table = env.emoji ? env.emoji.TABLE.split("|") : [];
        for (var i = 0; i < table.length; i++) {
            var e = table[i], colon = e.indexOf(":");
            if (colon <= 0) continue;
            var cps = e.substring(0, colon).split("."), hex = [];
            for (var j = 0; j < cps.length; j++) hex.push(parseInt(cps[j], 36).toString(16));
            var n = e.substring(colon + 1);
            if (!own(emojiCodes, n)) emojiCodes[n] = hex.join("-");
        }
    }
    return own(emojiCodes, name) ? emojiCodes[name] : "";
}
// VERIFY-LIVE (docs/VERIFY-LIVE.md): Slack's standard emoji images by code point.
var STANDARD_EMOJI = "https://a.slack-edge.com/production-standard-emoji-assets/14.0/google-medium/";

function clampSize(v, d) { var n = parseInt(v, 10); if (isNaN(n)) n = d; return Math.max(16, Math.min(360, n)); }
function imageUrl(path) {
    if (!path) return "";
    path = String(path);
    if (path.indexOf("image:") === 0 || path.indexOf("file:") === 0 || path.indexOf("images/") === 0) return path;
    var p = parseQuery(path), q = p.q;
    if (p.path === "/media" && q.u)
        return "image://symbslack/m/" + clampSize(q.s, 360) + "/" + (q.shape === "circle" ? "c" : "s") + "/" + b64(q.u);
    if (p.path === "/avatar")
        return "image://symbslack/l/" + clampSize(q.s, 40) + "/" + R.avatarColor(q.id || "").substring(1) + "/" +
               b64(q.name || "?");
    if (p.path === "/emoji") {
        var name = String(q.name || "").replace(/^:+|:+$/g, "").split("::")[0];
        var url = emojiUrl(name);
        if (!url) { var code = emojiCode(name); url = code ? STANDARD_EMOJI + code + ".png" : ""; }
        return "image://symbslack/e/" + clampSize(q.s, 20) + "/" + (url ? b64(url) : "-") + "/" + b64(name || "?");
    }
    return "";
}

// ======================================================================== lifecycle
// env: now, setTimeout, clearTimeout, log, http(method, url, headers, body, cb(status, text, retryAfter)),
//      kvGet, kvSet, setSession(token, d), signInCookie(), clearSignInCookie(), randomHex(n),
//      render (js/render.js), emoji (js/emoji.js), active() (app in front), apiBase (tests)
function init(e) {
    env = e;
    R = e.render;
    stopped = false;
    gen++;
    softLast = {};
    bucket = { tokens: SEND_BURST, updated: now() };
    loadStore();
    hub = newHub();
    account = { signedIn: false, ended: "", login: newLogin() };
    bridge = null;
    synced = {}; floors = {}; sentCache = {}; quoteCache = {}; lastUsed = {};
    var s = null;
    try { s = JSON.parse(env.kvGet("session") || "null"); } catch (x) { s = null; }
    if (s && s.token && s.d) startBridge(s);
    else applySession(null);
}
function shutdown() {
    stopped = true;
    stopBridge();
    if (saveTimer) { env.clearTimeout(saveTimer); saveTimer = null; }
    if (usersTimer) { env.clearTimeout(usersTimer); usersTimer = null; }
    saveNow();
    if (hub) {
        var ws = hub.waiters.slice();
        for (var i = 0; i < ws.length; i++) { ws[i].over = true; env.clearTimeout(ws[i].timer); }
        hub.waiters = [];
    }
}

// Tests reach in here; nothing on the phone uses these.
var testing = {
    tsBefore: tsBefore, tsAfter: tsAfter, magicTokenFrom: magicTokenFrom, mergeUnread: mergeUnread,
    formEncode: formEncode, base64url: base64url, b64: b64, expandMentions: expandMentions,
    state: function () { return { bridge: bridge, hub: hub, store: store, account: account, session: session }; },
    poll: function () { return bridge ? pollOnce(bridge) : done(null); },
    ingest: function (m) { ingest(m); },
    rawSig: rawSig, perf: perf
};
