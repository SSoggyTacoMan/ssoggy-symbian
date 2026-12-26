// Part of direct.js (Qt.include'd there; one shared scope).

// ==========================================================================
// The relay core (relay/symrelay/core.py)
// ==========================================================================

function unreadState(cid, lastMessageId, ackedId) {
    var lastRead = store.lastRead(cid);
    if (ackedId && (lastRead === null || sfCmp(ackedId, lastRead) > 0)) {
        store.setLastRead(cid, ackedId);       // read on another device: follow it
        lastRead = ackedId;
    }
    if (lastRead === null) {                    // first sight: everything so far is read
        var start = sfMax(lastMessageId, store.newestId(cid)) || "0";
        store.setLastRead(cid, start);
        lastRead = start;
    }
    var c = store.countsSince(cid, lastRead);
    var has = c[0] > 0 || (!!lastMessageId && sfCmp(lastMessageId, lastRead) > 0);
    return { unread: c[0], mentions: c[1], has_unread: has };
}

function publishUnread(cid, ping, activity) {
    var info = channelInfo(cid);
    if (!info) return;
    var st = unreadState(cid, info.last_message_id, info.acked_id);
    var f = { channel: cid, guild: info.guild, unread: st.unread, mentions: st.mentions,
              has_unread: st.has_unread };
    if (activity && info.guild === DM_GUILD) f.activity = true;
    if (ping) f.ping = { author: ping.author.name, text: snippet(ping.text, 80), channel_name: info.name, id: ping.id };
    hub.publish("unread", f);
}

function ingest(msg) {
    var cid = msg.channel;
    if (store.lastRead(cid) === null) store.setLastRead(cid, sfDec(msg.id));
    store.put(msg);
    hub.publish("msg", { channel: cid, message: msg });
    if (msg.mine) store.setLastRead(cid, msg.id);
    publishUnread(cid, msg.highlight ? msg : null, true);
}

function ingestEdit(msg) {
    if (store.get(msg.channel, msg.id)) store.put(msg);   // never adds a stray old message
    hub.publish("edit", { channel: msg.channel, message: msg });
}

// Apply deltas to held messages and mark any overlapping history snapshots.
function copyMsg(m) {
    var c = {}, k;
    for (k in m) if (own(m, k)) c[k] = m[k];
    return c;
}

function ingestReaction(cid, mid, entry, delta, mine) {
    if (!entry) return;
    noteHistoryReaction(cid, mid);
    var msg = store.get(cid, mid);
    if (!msg) return;
    var c = copyMsg(msg);          // published events keep the copy they were sent with
    c.reactions = applyReaction(msg.reactions, entry, delta, mine);
    ingestEdit(c);
}

function ingestReactionClear(cid, mid, key) {
    noteHistoryReaction(cid, mid);
    var msg = store.get(cid, mid);
    if (!msg) return;
    var c = copyMsg(msg), keep = [], rs = msg.reactions || [];
    var identity = key === null ? null : reactionIdentity(key);
    for (var i = 0; i < rs.length; i++)
        if (identity !== null && reactionIdentity(rs[i].key) !== identity) keep.push(rs[i]);
    c.reactions = keep;
    ingestEdit(c);
}

function ingestDelete(cid, id) {
    // Remember the tombstone: a history page fetched just before this delete can
    // still arrive afterwards and must not put the message back.
    var k = cid + ":" + id;
    if (!own(deletedMsgs, k)) deletedMsgsCount++;
    deletedMsgs[k] = now();
    if (deletedMsgsCount > 2000) pruneDeletedMsgs();
    store.remove(cid, id);
    hub.publish("del", { channel: cid, id: id });
    publishUnread(cid);
}

function pruneDeletedMsgs() {
    var cutoff = now() - 600000, keep = {}, n = 0, k;
    for (k in deletedMsgs)
        if (own(deletedMsgs, k) && deletedMsgs[k] >= cutoff) { keep[k] = deletedMsgs[k]; n++; }
    deletedMsgs = keep;
    deletedMsgsCount = n;
}

function wasDeleted(cid, id) {
    return own(deletedMsgs, cid + ":" + id);
}

function readElsewhere(cid, id) {
    var last = store.lastRead(cid);
    if (last === null || sfCmp(id, last) > 0) {
        store.setLastRead(cid, id);
        publishUnread(cid);
    }
}

function guildList() {
    var out = [];
    var gs = guildEntries();
    for (var i = 0; i < gs.length; i++) {
        var g = gs[i];
        var chs = guildChannels(g.id);
        var unread = 0, mentions = 0, has = false;
        for (var j = 0; j < chs.length; j++) {
            var st = unreadState(chs[j].id, chs[j].last_message_id, chs[j].acked_id);
            unread += st.unread;
            mentions += st.mentions;
            has = has || st.has_unread;
        }
        out.push({ id: g.id, name: g.name, icon: g.icon, unread: unread, mentions: mentions, has_unread: has });
    }
    return out;
}

function channelList(gid) {
    var out = [];
    var chs = guildChannels(gid);
    for (var i = 0; i < chs.length; i++) {
        var c = chs[i];
        var st = unreadState(c.id, c.last_message_id, c.acked_id);
        out.push({ id: c.id, name: c.name, kind: c.kind, icon: c.icon || null, category: c.category, position: c.position,
                   topic: c.topic, guild: c.guild, unread: st.unread, mentions: st.mentions,
                   has_unread: st.has_unread });
    }
    return out;
}

function bootstrapData() {
    var gs = guildList();
    for (var i = 0; i < gs.length; i++) gs[i].channels = channelList(gs[i].id);
    return { epoch: hub.epoch, seq: hub.seq, ready: ready, stopped: gw.halted, signed_in: !!token,
             me: meInfo(), guilds: gs };
}

// /messages: the relay's synced / floor / gap logic. cb(err, result)
function messages(cid, after, before, limit, cb) {
    if (!channelInfo(cid)) return cb(new BackendError(404, "unknown_channel"));
    limit = Math.max(1, Math.min(100, limit || 50));
    if (!synced[cid]) {
        history(cid, 50, null, function (err, page, rawCount, oldest) {
            if (err) return cb(err);
            store.putMany(page);
            synced[cid] = true;
            floors[cid] = rawCount < 50 ? "0" : oldest;
            messagesSynced(cid, after, before, limit, cb);
        });
        return;
    }
    messagesSynced(cid, after, before, limit, cb);
}

function messagesSynced(cid, after, before, limit, cb) {
    var floor = floors[cid] || "0";
    if (before) {
        var local = store.before(cid, before, limit);
        if (local.length === limit && sfCmp(local[0].id, floor) >= 0)
            return cb(null, { messages: local, more_before: true });
        history(cid, limit, before, function (err, page, rawCount, oldest) {
            if (err) return cb(err);
            store.putMany(page);
            if (sfCmp(before, floor) >= 0) {
                // min(floor, oldest) like the relay; a floor of 0 (no gap) stays 0
                floors[cid] = rawCount < limit ? "0"
                    : (floor !== "0" && sfCmp(oldest, floor) < 0 ? oldest : floor);
            }
            cb(null, { messages: page, more_before: rawCount === limit });
        });
        return;
    }
    if (after) {
        if (sfCmp(after, floor) < 0) return cb(null, { messages: store.latest(cid, limit), gap: true });
        var newer = store.after(cid, after, limit + 1);
        if (newer.length > limit) return cb(null, { messages: store.latest(cid, limit), gap: true });
        return cb(null, { messages: newer });
    }
    var latest = store.latest(cid, limit);
    // A floor of "0" means Discord had nothing older. A nonzero floor still marks a
    // full REST page when deletes shrink the cache.
    var more = latest.length === limit ||
        (floor !== "0" && (!latest.length || sfCmp(latest[0].id, floor) >= 0));
    cb(null, { messages: latest, more_before: more });
}

function markRead(cid, messageId) {
    var info = channelInfo(cid);
    if (!info) throw new BackendError(404, "unknown_channel");
    if (!messageId) messageId = sfMax(info.last_message_id, store.newestId(cid));
    if (messageId) {
        store.setLastRead(cid, messageId);
        ack(cid, messageId);                 // your other devices stop showing it as unread
    }
    publishUnread(cid);
    info = channelInfo(cid);
    return unreadState(cid, info.last_message_id, info.acked_id);
}

// core.Relay.mark_unread: unread from `messageId` on. Locally the marker moves to the message
// before it; Discord gets read-states/ack with manual=true (moves the marker backwards;
// verified against discord-userdoccers read-state docs, recorded in docs/VERIFY-LIVE.md).
function markUnread(cid, messageId) {
    var info = channelInfo(cid);
    if (!info) throw new BackendError(404, "unknown_channel");
    if (!messageId) messageId = sfMax(info.last_message_id, store.newestId(cid));
    var target = sfDec(messageId);
    if (sfCmp(target, "0") > 0) {
        store.setLastRead(cid, target, true);  // mark-as-unread moves the marker back
        api("POST", "/channels/" + cid + "/read-states/ack",
            { message_id: target, manual: true }, function (err) {
            if (err) E.log("direct: mark-unread ack failed: " + err.code);
        });
    }
    publishUnread(cid);
    info = channelInfo(cid);
    return unreadState(cid, info.last_message_id, info.acked_id);
}

// '@Alice' typed on the phone becomes a real <@id> ping for authors seen recently.
function expandMentions(cid, content) {
    var authors = store.recentAuthors(cid);
    return content.replace(/(^|[^\w<])@([^\s@<>]+)/g, function (m, pre, name) {
        var uid = own(authors, name.toLowerCase()) ? authors[name.toLowerCase()] : null;
        return uid ? pre + "<@" + uid + ">" : m;
    });
}

function send(cid, content, nonce, replyTo, cb) {
    content = emojize(String(content || "").replace(/^\s+/, "").replace(/\s+$/, ""));
    if (!content) return cb(new BackendError(400, "empty_message"));
    if (content.length > MAX_CONTENT) return cb(new BackendError(400, "too_long", "max " + MAX_CONTENT + " characters"));
    if (!channelInfo(cid)) return cb(new BackendError(404, "unknown_channel"));

    var t = now(), k;
    for (k in sends) if (own(sends, k) && t - sends[k].t > NONCE_TTL) delete sends[k];
    if (nonce && own(sends, nonce)) {
        // A retry of a send we already performed (or are performing): same answer, no repost.
        var s = sends[nonce];
        if (s.done) return cb(null, s.msg);
        s.waiters.push(cb);
        return;
    }
    var wait = bucket.take();
    if (wait) {
        var e = new BackendError(429, "rate_limited");
        e.retryAfter = wait;
        return cb(e);
    }
    var entry = { t: t, done: false, msg: null, waiters: [cb] };
    if (nonce) sends[nonce] = entry;
    var body = { content: expandMentions(cid, content), tts: false, flags: 0,
                 allowed_mentions: { parse: ["users"], replied_user: false } };
    if (nonce) {
        body.nonce = nonce;
        body.enforce_nonce = true;   // a retry returns the message Discord already made
    }
    if (replyTo) body.message_reference = { message_id: String(replyTo), channel_id: cid, fail_if_not_exists: false };
    api("POST", "/channels/" + cid + "/messages", body, function (err, m) {
        var w = entry.waiters;
        entry.waiters = [];
        if (err) {
            if (nonce && sends[nonce] === entry) delete sends[nonce];   // allow a genuine retry
            if (err.status === 403) err = new BackendError(403, "forbidden", "you can't send messages here");
            for (var i = 0; i < w.length; i++) w[i](err);
            return;
        }
        var msg = renderMsg(m);
        entry.done = true;
        entry.msg = msg;
        for (var j = 0; j < w.length; j++) w[j](null, msg);
    });
}

// A photo (a picture file on the phone), with optional text: Discord's multipart create
// message. The native side shrinks and re-encodes it (no EXIF leaves the phone).
// Nonces de-duplicate retries exactly like send().
function sendPhoto(cid, content, nonce, replyTo, path, cb) {
    content = emojize(String(content || "").replace(/^\s+/, "").replace(/\s+$/, ""));
    if (content.length > MAX_CONTENT) return cb(new BackendError(400, "too_long", "max " + MAX_CONTENT + " characters"));
    if (!/\.(jpe?g|png)$/i.test(path)) return cb(new BackendError(400, "bad_photo", "only JPEG and PNG pictures"));
    if (!E.upload) return cb(new BackendError(501, "not_supported", "this build can't send photos"));
    sendFile(cid, content, nonce, replyTo, path, "photo.jpg", E.upload, "you can't send pictures here", "bad_photo", cb);
}

// A recording (native VoiceRecorder) as an audio file. Discord only makes OGG/Opus into
// voice messages, which the phone can't encode: other clients show this as an audio
// file with a play button. Relay mode sends a real voice message instead.
function sendVoice(cid, nonce, replyTo, path, cb) {
    var ext = /\.(m4a|aac|amr|wav)$/i.exec(path);
    if (!ext) return cb(new BackendError(400, "bad_audio", "not a recording"));
    if (!E.uploadVoice) return cb(new BackendError(501, "not_supported", "this build can't send voice messages"));
    sendFile(cid, "", nonce, replyTo, path, "voice-message." + ext[1].toLowerCase(), E.uploadVoice,
             "you can't send voice messages here", "bad_audio", cb);
}

function sendFile(cid, content, nonce, replyTo, path, filename, upload, forbidden, badCode, cb) {
    if (!channelInfo(cid)) return cb(new BackendError(404, "unknown_channel"));
    if (!superProps && !applyIdentity()) return cb(new BackendError(503, "entropy_unavailable"));

    var t = now(), k;
    for (k in sends) if (own(sends, k) && t - sends[k].t > NONCE_TTL) delete sends[k];
    if (nonce && own(sends, nonce)) {
        var s = sends[nonce];
        if (s.done) return cb(null, s.msg);
        s.waiters.push(cb);
        return;
    }
    var wait = bucket.take();
    if (wait) {
        var e = new BackendError(429, "rate_limited");
        e.retryAfter = wait;
        return cb(e);
    }
    var entry = { t: t, done: false, msg: null, waiters: [cb] };
    if (nonce) sends[nonce] = entry;
    var payload = { content: expandMentions(cid, content), tts: false, flags: 0,
                    allowed_mentions: { parse: ["users"], replied_user: false },
                    attachments: [{ id: "0", filename: filename }] };
    if (nonce) {
        payload.nonce = nonce;
        payload.enforce_nonce = true;
    }
    if (replyTo) payload.message_reference = { message_id: String(replyTo), channel_id: cid, fail_if_not_exists: false };
    upload(API + "/channels/" + cid + "/messages", apiHeaders(), { payload_json: JSON.stringify(payload) },
           "files[0]", path, apiAnswer(function (err, m) {
        var w = entry.waiters;
        entry.waiters = [];
        if (!err && !(m && m.id)) err = new BackendError(502, "discord_error", "no message in Discord's answer");
        if (err) {
            if (nonce && sends[nonce] === entry) delete sends[nonce];
            if (err.status === 403) err = new BackendError(403, "forbidden", forbidden);
            // The file itself was refused on the phone (unreadable, not a picture).
            if (err.status === 502 && m && m.error === "bad_photo") err = new BackendError(400, badCode, m.detail || "");
            for (var i = 0; i < w.length; i++) w[i](err);
            return;
        }
        var msg = renderMsg(m);
        entry.done = true;
        entry.msg = msg;
        for (var j = 0; j < w.length; j++) w[j](null, msg);
    }));
}

function resetSession() {
    pendingGuilds = {};
    synced = {};
    floors = {};
    historyGen++;
    historyFetches = [];
    sends = {};
}

function accountSeen(uid) {
    var prev = E.kvGet("account_id");
    if (prev && prev !== uid) {
        sessionGen++;       // drop REST replies that still belong to the old account
        store.reset();
        resetSession();
        members = {};
        membersCount = 0;
        hub.reset();        // never replay the previous account's events
    }
    E.kvSet("account_id", uid);
}
