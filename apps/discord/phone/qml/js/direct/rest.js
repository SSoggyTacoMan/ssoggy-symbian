// Part of direct.js (Qt.include'd there; one shared scope).

// ==========================================================================
// Discord REST
// ==========================================================================

var superProps = "";

function superProperties(build) {
    var p = {
        os: "Windows", browser: "Chrome", device: "", system_locale: "en-US",
        has_client_mods: false, browser_user_agent: USER_AGENT, browser_version: CHROME + ".0.0.0",
        os_version: "10", referrer: "", referring_domain: "", referrer_current: "",
        referring_domain_current: "", release_channel: "stable", client_build_number: build,
        client_event_source: null, client_launch_id: launchId, client_app_state: "unfocused",
        client_heartbeat_session_id: heartbeatSessionId
    };
    return p;
}

var launchId = "";
var heartbeatSessionId = "";

function browserHeaders() {
    return {
        "User-Agent": USER_AGENT,
        "Origin": ORIGIN,
        "Referer": ORIGIN + "/channels/@me",
        "Accept-Language": "en-US,en;q=0.9",
        "Sec-CH-UA": '"Chromium";v="' + CHROME + '", "Google Chrome";v="' + CHROME + '", "Not_A Brand";v="99"',
        "Sec-CH-UA-Mobile": "?0",
        "Sec-CH-UA-Platform": '"Windows"',
        "Sec-Fetch-Dest": "empty",
        "Sec-Fetch-Mode": "cors",
        "Sec-Fetch-Site": "same-origin"
    };
}

// Build number: Discord's web client sends it everywhere. Looked up from discord.com
// once a day like discord.py-self does; the fallback keeps things working meanwhile.
var buildNumber = FALLBACK_BUILD;

function loadBuildNumber(cb) {
    var cached = parseInt(E.kvGet("build") || "", 10);
    var at = parseFloat(E.kvGet("build_at") || "0");
    if (cached > 0) buildNumber = cached;
    if (cached > 0 && now() - at < 86400000) return cb();
    E.http("GET", ORIGIN + "/login", { "Accept": "text/html" }, null, function (st, text) {
        var m = st === 200 && text ? /assets\/(sentry\.\w+)\.js/.exec(text) : null;
        if (!m) return cb();
        E.http("GET", "https://static.discord.com/assets/" + m[1] + ".js", { "Accept": "*/*" }, null,
               function (st2, js) {
            var b = st2 === 200 && js ? /buildNumber\D+(\d+)"/.exec(js) : null;
            if (b) {
                buildNumber = parseInt(b[1], 10);
                E.kvSet("build", String(buildNumber));
                E.kvSet("build_at", String(now()));
            }
            cb();
        });
    });
}

function applyIdentity() {
    if (!launchId) launchId = uuid4();
    if (!heartbeatSessionId) heartbeatSessionId = uuid4();
    if (!launchId || !heartbeatSessionId) return false;
    superProps = base64(utf8(JSON.stringify(superProperties(buildNumber))), false);
    return true;
}

// cb(err, data). err: BackendError (+ retryAfter on 429)
function apiHeaders() {
    return {
        "Authorization": token,
        "Accept": "*/*",
        "X-Super-Properties": superProps,
        "X-Discord-Locale": "en-US",
        "X-Debug-Options": "bugReporterEnabled"
    };
}

function api(method, path, body, cb) {
    if (!token) return later(function () { cb(new BackendError(409, "signed_out")); });
    if (!superProps && !applyIdentity())
        return later(function () { cb(new BackendError(503, "entropy_unavailable")); });
    var headers = apiHeaders();
    var data = null;
    if (body !== null && body !== undefined) {
        headers["Content-Type"] = "application/json";
        data = JSON.stringify(body);
    }
    E.http(method, API + path, headers, data, apiAnswer(cb));
}

// Discord's answer -> cb(err, json), the same for every kind of request.
function apiAnswer(cb) {
    var gen = sessionGen;            // an account switch or shutdown ends this request
    var sentWith = token;
    return function (status, text, retryAfter) {
        if (gen !== sessionGen) return;          // another account is signed in now
        var json = null;
        try { json = text ? JSON.parse(text) : null; } catch (e) {}
        if (status >= 200 && status < 300) return cb(null, json);
        if (status === 401 && sentWith === token) tokenRejected("Discord rejected the token");
        var err;
        if (status === 0) err = new BackendError(502, "discord_unreachable", "can't reach Discord");
        else if (status === 429) {
            err = new BackendError(429, "rate_limited");
            err.retryAfter = (json && json.retry_after) || parseFloat(retryAfter) || 2;
        } else if (status === 403) err = new BackendError(403, "forbidden", json && json.message ? json.message : "");
        else if (status === 404) err = new BackendError(404, "not_found", json && json.message ? json.message : "");
        else if (status === 401) err = new BackendError(409, "signed_out", "Discord rejected the token");
        else err = new BackendError(502, "discord_error",
                                    clip(json && json.message ? json.message : "HTTP " + status, 200));
        if (json && json.captcha_key) err.captcha = true;
        cb(err, json);
    };
}

function noteHistoryReaction(cid, mid) {
    for (var i = 0; i < historyFetches.length; i++) {
        var fetch = historyFetches[i];
        if (fetch.cid === cid && (!fetch.before || sfCmp(mid, fetch.before) < 0))
            fetch.changed[mid] = (fetch.changed[mid] || 0) + 1;
    }
}

// Newest `limit` messages (before `before`), rendered, oldest first.
function history(cid, limit, before, cb, retried) {
    var gen = historyGen, account = sessionGen;
    var fetch = { cid: cid, before: before, changed: {}, edits: {} };
    var finished = false;
    historyFetches.push(fetch);

    function untrack() {
        var index = historyFetches.indexOf(fetch);
        if (index >= 0) historyFetches.splice(index, 1);
    }

    function finish(err, page, count, oldest) {
        if (finished) return;
        finished = true;
        untrack();
        cb(err, page, count, oldest);
    }

    function stale(err) {
        if (finished) return true;
        if (account !== sessionGen) {
            // apiAnswer can sign us out while processing this very request's 401.
            if (err && err.code === "signed_out") finish(err);
            return true;
        }
        if (gen === historyGen) return false;
        finish(new BackendError(409, "history_changed", "connection changed; reload messages"));
        return true;
    }

    function reconcile(page, count, oldest, rounds) {
        var dirty = [], out = [];
        for (var i = 0; i < page.length; i++) {
            var msg = page[i];
            if (!msg || wasDeleted(cid, msg.id)) continue;
            if (fetch.changed[msg.id]) dirty.push(i);
            var edit = fetch.edits[msg.id];
            if (edit) {
                var reactions = msg.reactions;
                msg = copyMsg(edit);
                msg.reactions = reactions;
            }
            out.push(msg);
        }
        if (!dirty.length) return finish(null, out, count, oldest);
        if (rounds >= 3)
            return finish(new BackendError(502, "discord_error", "reactions changed while loading history"));

        // A page may already include the gateway event. Get a new snapshot of
        // just the affected messages; never apply those deltas to the page.
        var remaining = dirty.length, failed = false;
        function refresh(index) {
            var msg = page[index], revision = fetch.changed[msg.id];
            // User sessions fetch one message through the channel history route.
            var path = "/channels/" + cid + "/messages?limit=1&around=" + msg.id;
            api("GET", path, null, function (err, list) {
                if (failed || stale(err)) return;
                var raw = list && list[0];
                if (wasDeleted(cid, msg.id)) page[index] = null;
                else if (err || !raw || String(raw.id) !== msg.id) {
                    failed = true;
                    return finish(err || new BackendError(502, "discord_error", "missing history message"));
                } else if (fetch.changed[msg.id] === revision) {
                    page[index] = renderMsg(raw);
                    delete fetch.changed[msg.id];
                }
                if (--remaining === 0) reconcile(page, count, oldest, rounds + 1);
            });
        }
        for (var j = 0; j < dirty.length; j++) refresh(dirty[j]);
    }

    var path = "/channels/" + cid + "/messages?limit=" + limit + (before ? "&before=" + before : "");
    api("GET", path, null, function (err, list) {
        if (stale(err)) return;
        if (err) {
            if (err.status === 429 && !retried && err.retryAfter <= 5) {
                untrack();
                return E.setTimeout(function () {
                    if (!stale()) history(cid, limit, before, cb, true);
                }, err.retryAfter * 1000 + 100);
            }
            if (err.status === 403) err = new BackendError(403, "forbidden", "you can't read this channel's history");
            return finish(err);
        }
        var out = [];
        list = list || [];
        var oldest = null;
        for (var i = list.length - 1; i >= 0; i--) {
            var id = String(list[i].id);
            if (oldest === null || sfCmp(id, oldest) < 0) oldest = id;
            // A delete that raced this fetch wins: never store or return the old copy.
            if (wasDeleted(cid, id)) continue;
            out.push(renderMsg(list[i]));
        }
        out.sort(function (a, b) { return sfCmp(a.id, b.id); });
        reconcile(out, list.length, oldest, 0);
    });
}

function daysSince2015() {
    return Math.floor((now() - Date.UTC(2015, 0, 1)) / 86400000 + 0.5);
}

function ack(cid, mid) {
    api("POST", "/channels/" + cid + "/messages/" + mid + "/ack",
        { token: ackToken, last_viewed: daysSince2015() }, function (err, d) {
        if (err) E.log("direct: ack failed: " + err.code);
        else if (d && d.token !== undefined) ackToken = d.token;
    });
}

function typing(cid, cb) {
    if (!channelInfo(cid)) return cb(new BackendError(404, "unknown_channel"));
    if (sendBucketOr429(cb)) return;
    api("POST", "/channels/" + cid + "/typing", null, function () { cb(null); });
}

// core.Relay._own_message: edit and delete act only on the user's own messages we've seen.
function ownMessage(cid, mid) {
    if (!channelInfo(cid)) throw new BackendError(404, "unknown_channel");
    var msg = store.get(cid, mid);
    if (!msg) throw new BackendError(404, "unknown_message");
    if (!msg.mine) throw new BackendError(403, "not_yours", "you can only change your own messages");
    return msg;
}

function messagePath(cid, mid) { return "/channels/" + cid + "/messages/" + mid; }

function editMessage(cid, mid, content, cb) {
    content = emojize(String(content || "").replace(/^\s+/, "").replace(/\s+$/, ""));
    if (!content) return cb(new BackendError(400, "empty_message"));
    if (content.length > MAX_CONTENT) return cb(new BackendError(400, "too_long", "max " + MAX_CONTENT + " characters"));
    ownMessage(cid, mid);
    var wait = bucket.take();
    if (wait) {
        var e = new BackendError(429, "rate_limited");
        e.retryAfter = wait;
        return cb(e);
    }
    api("PATCH", messagePath(cid, mid),
        { content: expandMentions(cid, content), allowed_mentions: { parse: ["users"], replied_user: false } },
        function (err, m) {
        if (err) {
            if (err.status === 403) err = new BackendError(403, "forbidden", "you can't edit this message");
            return cb(err);
        }
        var msg = renderMsg(m);
        var held = store.get(cid, mid);
        if (held) msg.reactions = held.reactions || [];
        ingestEdit(msg);
        cb(null, msg);
    });
}

function deleteMessage(cid, mid, cb) {
    ownMessage(cid, mid);
    if (sendBucketOr429(cb)) return;
    api("DELETE", messagePath(cid, mid), null, function (err) {
        if (err && err.status !== 404) {          // 404: already gone, which is what was asked
            if (err.status === 403) err = new BackendError(403, "forbidden", "you can't delete this message");
            return cb(err);
        }
        ingestDelete(cid, mid);
        cb(null);
    });
}

function react(cid, mid, emoji, on, cb) {
    if (!EMOJI_KEY_RE.test(emoji)) throw new BackendError(400, "bad_emoji");
    if (!channelInfo(cid)) throw new BackendError(404, "unknown_channel");
    if (!store.get(cid, mid)) throw new BackendError(404, "unknown_message");
    if (sendBucketOr429(cb)) return;
    // The gateway's MESSAGE_REACTION_ADD/REMOVE echo updates the message.
    api(on ? "PUT" : "DELETE",
        messagePath(cid, mid) + "/reactions/" + encodeURIComponent(emoji) + "/@me?location=Message&type=0",
        null, function (err) {
        if (err && err.status === 403) err = new BackendError(403, "forbidden", "you can't react here");
        cb(err || null);
    });
}

// Discord's own forward (Message.forward): a message whose reference has type 1. Counted
// against the send limit, and a nonce de-duplicates retries like send().
function forward(cid, mid, to, nonce, cb) {
    if (!channelInfo(to)) return cb(new BackendError(404, "unknown_channel"));
    var t = now(), k;
    for (k in sends) if (own(sends, k) && t - sends[k].t > NONCE_TTL) delete sends[k];
    if (nonce && own(sends, nonce)) {
        var s = sends[nonce];
        if (s.done) return cb(null, s.msg);
        s.waiters.push(cb);
        return;
    }
    // A repeated nonce got its answer above, even if the source has since become unreadable.
    if (!channelInfo(cid)) return cb(new BackendError(404, "unknown_channel"));
    var wait = bucket.take();
    if (wait) {
        var e = new BackendError(429, "rate_limited");
        e.retryAfter = wait;
        return cb(e);
    }
    var entry = { t: t, done: false, msg: null, waiters: [cb] };
    if (nonce) sends[nonce] = entry;
    var src = channels[cid];
    var ref = { type: 1, message_id: String(mid), channel_id: cid, fail_if_not_exists: true };
    if (src && src.guild && src.guild !== DM_GUILD) ref.guild_id = src.guild;
    var body = { content: "", tts: false, flags: 0, message_reference: ref };
    if (nonce) {
        body.nonce = nonce;
        body.enforce_nonce = true;
    }
    api("POST", "/channels/" + to + "/messages", body, function (err, m) {
        var w = entry.waiters;
        entry.waiters = [];
        if (err) {
            if (nonce && sends[nonce] === entry) delete sends[nonce];
            if (err.status === 404) err = new BackendError(404, "unknown_message");
            else if (err.status === 403) err = new BackendError(403, "forbidden", "you can't send messages there");
            for (var i = 0; i < w.length; i++) w[i](err);
            return;
        }
        var msg = renderMsg(m);
        entry.done = true;
        entry.msg = msg;
        for (var j = 0; j < w.length; j++) w[j](null, msg);
    });
}

// A new forum post (name, first message, at most one tag), or a thread on a message of a
// text channel (core.Relay.new_thread). Counted against the send limit like any message.
function newThread(cid, name, content, mid, tag, nonce, cb) {
    name = clip(String(name || "").replace(/\s+/g, " ").replace(/^ | $/g, ""), 100);
    if (!name) return cb(new BackendError(400, "missing_param", "name"));
    var info = channelInfo(cid);
    if (!info) return cb(new BackendError(404, "unknown_channel"));
    var forum = info.kind === "forum", path, body;
    if (forum) {
        content = emojize(String(content || "").replace(/^\s+/, "").replace(/\s+$/, ""));
        if (!content) return cb(new BackendError(400, "empty_message"));
        if (content.length > MAX_CONTENT) return cb(new BackendError(400, "too_long", "max " + MAX_CONTENT + " characters"));
        path = "/channels/" + cid + "/threads?use_nested_fields=true";
        body = { name: name, applied_tags: tag ? [String(tag)] : [],
                 message: { content: expandMentions(cid, content), allowed_mentions: { parse: ["users"] } } };
    } else {
        if (info.kind !== "text") return cb(new BackendError(400, "bad_channel", "threads start in server text channels"));
        if (mid === null) return cb(new BackendError(400, "missing_param", "message"));
        if (!store.get(cid, mid)) return cb(new BackendError(404, "unknown_message"));
        path = messagePath(cid, mid) + "/threads";
        body = { name: name, type: 11, auto_archive_duration: 1440, location: "Message" };
    }
    var t = now(), k;
    for (k in sends) if (own(sends, k) && t - sends[k].t > NONCE_TTL) delete sends[k];
    if (nonce && own(sends, nonce)) {
        var s = sends[nonce];
        if (s.done) return cb(null, s.msg);
        s.waiters.push(cb);
        return;
    }
    if (sendBucketOr429(cb)) return;
    var entry = { t: t, done: false, msg: null, waiters: [cb] };
    if (nonce) sends[nonce] = entry;
    api("POST", path, body, function (err, raw) {
        var w = entry.waiters;
        entry.waiters = [];
        if (err) {
            if (nonce && sends[nonce] === entry) delete sends[nonce];
            if (err.status === 403) err = new BackendError(403, "forbidden",
                                                           forum ? "you can't post here" : "you can't start threads here");
            for (var i = 0; i < w.length; i++) w[i](err);
            return;
        }
        if (!raw.parent_id) raw.parent_id = cid;
        if (!raw.guild_id) raw.guild_id = info.guild;
        rememberThread(raw);
        entry.done = true;
        entry.msg = threadRow(raw, null, forum);
        for (var j = 0; j < w.length; j++) w[j](null, entry.msg);
    });
}

// ---- status (Client.change_presence): saved in the account's settings proto, like the
// official clients, so it sticks across sessions and devices.

// PreloadedUserSettings { status (11): StatusSettings { status (1): StringValue { value (1) } } }
var STATUS_PATH = [11, 1, 1];

function statusProto(s) {
    var b = utf8(s), n = b.length;
    return base64([0x5a, n + 4, 0x0a, n + 2, 0x0a, n].concat(b));
}

function pbVarint(b, p) {
    var v = 0, mul = 1, c;
    do {
        if (p.i >= p.end || mul > 72057594037927936) return -1;
        c = b[p.i++];
        v += (c & 127) * mul;
        mul *= 128;
    } while (c & 128);
    return v;
}

// The first length-delimited field `field` in b[start, end), as {s, e}; null if absent.
function pbFind(b, start, end, field) {
    var p = { i: start, end: end };
    while (p.i < end) {
        var key = pbVarint(b, p);
        if (key < 0) return null;
        var wt = key % 8, f = Math.floor(key / 8);
        if (wt === 0) {
            if (pbVarint(b, p) < 0) return null;
        } else if (wt === 1) p.i += 8;
        else if (wt === 5) p.i += 4;
        else if (wt === 2) {
            var len = pbVarint(b, p);
            if (len < 0 || p.i + len > end) return null;
            if (f === field) return { s: p.i, e: p.i + len };
            p.i += len;
        } else return null;
    }
    return null;
}

function statusFromProto(b64) {
    var b = unbase64(b64), r = { s: 0, e: b.length };
    for (var k = 0; k < STATUS_PATH.length; k++) {
        r = pbFind(b, r.s, r.e, STATUS_PATH[k]);
        if (!r) return null;
    }
    var s = "";
    for (var i = r.s; i < r.e && i - r.s < 16; i++) s += String.fromCharCode(b[i]);
    return own(STATUSES, s) ? s : null;
}

function noteStatus(s) {
    if (!s || s === myStatus) return;
    myStatus = s;
    hub.publish("presence", { status: s });
}

function sendPresence(s) {
    if (gw.state === "open") gwSend({ op: 3, d: { status: s, since: 0, activities: [], afk: false } });
}

function setStatus(s, cb) {
    if (!own(STATUSES, s)) throw new BackendError(400, "bad_status", "one of online, idle, dnd, invisible");
    var revision = statusRevision;
    api("PATCH", "/users/@me/settings-proto/1", { settings: statusProto(s) }, function (err) {
        if (err) return cb(err);
        if (revision !== statusRevision) return cb(null, myStatus);
        sendPresence(s);
        noteStatus(s);
        cb(null, s);
    });
}

// ---- mentions inbox and pins (core.Relay.mentions / pins)

function whereLabel(ch) {
    if (ch.kind === "dm") return "@" + ch.name;
    if (ch.kind === "group") return ch.name;
    var g = guilds[ch.guild];
    return "#" + ch.name + (g && g.name ? " \u00b7 " + g.name : "");
}

function mentions(before, limit, cb) {
    limit = Math.max(1, Math.min(MENTIONS_MAX, limit || 25));
    api("GET", "/users/@me/mentions?limit=" + limit + "&roles=true&everyone=true" + (before ? "&before=" + before : ""),
        null, function (err, list) {
        if (err) return cb(err);
        list = list instanceof Array ? list : [];
        var out = [];
        for (var i = 0; i < list.length; i++) {
            var ch = list[i] ? channelInfo(list[i].channel_id) : null;
            if (!ch) continue;           // a channel we don't show
            var msg = renderMsg(list[i]);
            msg.where = whereLabel(ch);
            out.push(msg);
        }
        // `next`: the last ping Discord returned, shown or not (see the relay's mentions).
        var last = list.length ? list[list.length - 1] : null;
        cb(null, { messages: out, more: list.length >= limit, next: last && last.id ? String(last.id) : "" });
    });
}

function pins(cid, cb) {
    if (!channelInfo(cid)) throw new BackendError(404, "unknown_channel");
    api("GET", "/channels/" + cid + "/messages/pins?limit=50", null, function (err, res) {
        if (err) {
            if (err.status === 403) err = new BackendError(403, "forbidden", "you can't see this channel's pins");
            return cb(err);
        }
        var items = res && res.items instanceof Array ? res.items : [], out = [];
        for (var i = 0; i < items.length; i++)
            if (items[i] && items[i].message) out.push(renderMsg(items[i].message));
        cb(null, { channel: cid, messages: out });
    });
}

// React picker: the channel's server's own emoji (render.emoji_choices). The gateway's
// copy is dropped in wire.c to save memory, so ask Discord when the picker opens.
var EMOJI_NAME_RE = /^[A-Za-z0-9_~]{1,32}$/;
var MAX_SERVER_EMOJIS = 500;

function emojiChoices(raw) {
    var out = [], list = raw instanceof Array ? raw : [];
    for (var i = 0; i < list.length; i++) {
        var e = list[i] || {};
        var name = String(e.name || ""), eid = String(e.id || "");
        if (e.available === false || !EMOJI_NAME_RE.test(name) || !/^\d{1,20}$/.test(eid)) continue;
        out.push({ key: name + ":" + eid, label: ":" + name + ":", animated: !!e.animated });
    }
    out.sort(function (a, b) {
        var la = a.label.toLowerCase(), lb = b.label.toLowerCase();
        if (la !== lb) return la < lb ? -1 : 1;
        return a.key < b.key ? -1 : a.key > b.key ? 1 : 0;
    });
    return out.slice(0, MAX_SERVER_EMOJIS);
}

function serverEmojis(cid, cb) {
    var info = channelInfo(cid);
    if (!info) throw new BackendError(404, "unknown_channel");
    if (info.guild === DM_GUILD) return cb(null, { channel: cid, emojis: [] });
    api("GET", "/guilds/" + info.guild + "/emojis", null, function (err, res) {
        if (err) return cb(err);
        cb(null, { channel: cid, emojis: emojiChoices(res) });
    });
}

// GIF picker: Discord's own Tenor search, or trending for an empty query.
function gifs(query, cb) {
    query = String(query || "").replace(/\s+/g, " ").replace(/^ | $/g, "").substring(0, 80);
    var qs = "media_format=mp4&provider=tenor&locale=en-US";
    var path = query ? "/gifs/search?q=" + encodeURIComponent(query) + "&" + qs : "/gifs/trending-gifs?" + qs;
    api("GET", path, null, function (err, res) {
        if (err) return cb(err);
        var list = res instanceof Array ? res : [], out = [];
        for (var i = 0; i < list.length && i < 30; i++) {
            var g = list[i] ? gifResult(list[i]) : null;
            if (g) out.push(g);
        }
        cb(null, { query: query, gifs: out });
    });
}
