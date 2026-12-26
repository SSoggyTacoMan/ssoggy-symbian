// Part of direct.js (Qt.include'd there; one shared scope).

// ==========================================================================
// Message cache + read markers (relay/symrelay/store.py), in memory.
// Read markers persist (kv "rs"); messages are refetched after a restart.
// ==========================================================================

var store = {
    chans: {},        // channel id -> [rendered message, ...] oldest first
    lru: [],          // channel ids, least recently touched first
    read: {},         // channel id -> last read message id
    readDirty: false,

    list: function (cid) {
        var arr = this.chans[cid];
        var i = this.lru.indexOf(cid);
        if (i >= 0) this.lru.splice(i, 1);
        this.lru.push(cid);
        if (!arr) {
            arr = this.chans[cid] = [];
            while (this.lru.length > CACHED_CHANNELS) {
                var old = this.lru.shift();
                delete this.chans[old];
                delete synced[old];
                delete floors[old];
            }
        }
        return arr;
    },
    find: function (arr, id) {       // index of the first message with id >= `id`
        var lo = 0, hi = arr.length;
        while (lo < hi) {
            var mid = (lo + hi) >> 1;
            if (sfCmp(arr[mid].id, id) < 0) lo = mid + 1; else hi = mid;
        }
        return lo;
    },
    put: function (msg) {
        var arr = this.list(msg.channel);
        var i = this.find(arr, msg.id);
        if (i < arr.length && arr[i].id === msg.id) arr[i] = msg;
        else arr.splice(i, 0, msg);
        if (arr.length > KEEP_PER_CHANNEL + 20) arr.splice(0, arr.length - KEEP_PER_CHANNEL);
    },
    putMany: function (msgs) { for (var i = 0; i < msgs.length; i++) this.put(msgs[i]); },
    get: function (cid, id) {
        var arr = this.chans[cid];
        if (!arr) return null;
        var i = this.find(arr, id);
        return i < arr.length && arr[i].id === id ? arr[i] : null;
    },
    remove: function (cid, id) {
        var arr = this.chans[cid];
        if (!arr) return;
        var i = this.find(arr, id);
        if (i < arr.length && arr[i].id === id) arr.splice(i, 1);
    },
    latest: function (cid, limit) {
        var arr = this.chans[cid] || [];
        return arr.slice(Math.max(0, arr.length - limit));
    },
    after: function (cid, id, limit) {
        var arr = this.chans[cid] || [];
        var i = this.find(arr, id);
        if (i < arr.length && arr[i].id === id) i++;
        return arr.slice(i, i + limit);
    },
    before: function (cid, id, limit) {
        var arr = this.chans[cid] || [];
        var i = this.find(arr, id);
        return arr.slice(Math.max(0, i - limit), i);
    },
    newestId: function (cid) {
        var arr = this.chans[cid];
        return arr && arr.length ? arr[arr.length - 1].id : null;
    },
    recentAuthors: function (cid) {   // lowercased display name -> author id
        var arr = this.chans[cid] || [];
        var out = {}, n = 0;
        for (var i = arr.length - 1; i >= 0 && n < 200; i--, n++) {
            var name = arr[i].author.name.toLowerCase();
            if (!own(out, name)) out[name] = arr[i].author.id;
        }
        return out;
    },
    countsSince: function (cid, since) {
        var arr = this.chans[cid] || [];
        var unread = 0, mentions = 0;
        for (var i = arr.length - 1; i >= 0; i--) {
            if (sfCmp(arr[i].id, since) <= 0) break;
            if (arr[i].mine) continue;
            unread++;
            if (arr[i].highlight) mentions++;
        }
        return [unread, mentions];
    },
    lastRead: function (cid) { return own(this.read, cid) ? this.read[cid] : null; },
    setLastRead: function (cid, id, force) {
        if (!id) return;
        var cur = this.lastRead(cid);
        if (cur !== null && sfCmp(id, cur) <= 0 && !force) return;  // normal reads move forwards only
        this.read[cid] = String(id);
        this.saveRead();
    },
    saveRead: function () {
        if (this.readDirty) return;
        this.readDirty = true;
        var self = this;
        E.setTimeout(function () {
            self.readDirty = false;
            E.kvSet("rs", JSON.stringify(self.read));
        }, 3000);
    },
    loadRead: function () {
        this.read = {};
        try { this.read = JSON.parse(E.kvGet("rs") || "{}") || {}; } catch (e) {}
    },
    reset: function () {
        this.chans = {};
        this.lru = [];
        this.read = {};
        E.kvSet("rs", null);
    }
};

// ==========================================================================
// Event hub (relay/symrelay/hub.py): numbered log, long-poll waiters
// ==========================================================================

var CHANNEL_SCOPED = { msg: 1, edit: 1, del: 1, typing: 1 };

var epochGeneration = 0;
function nextEpoch() {
    // A cursor generation, not a secret. Distinct even across resets in the same tick.
    return now().toString(36) + "-" + (++epochGeneration).toString(36);
}

var hub = {
    epoch: "",
    seq: 0,
    log: [],
    waiters: [],

    reset: function () {          // waiters get {reset:true}: they re-bootstrap
        this.epoch = nextEpoch();
        this.log = [];
        var w = this.waiters;
        this.waiters = [];
        for (var i = 0; i < w.length; i++) {
            E.clearTimeout(w[i].timer);
            w[i].cb({ epoch: this.epoch, seq: this.seq, reset: true, events: [] });
        }
    },
    publish: function (type, fields) {
        this.seq++;
        var ev = { seq: this.seq, type: type };
        for (var k in fields) if (own(fields, k)) ev[k] = fields[k];
        this.log.push(ev);
        if (this.log.length > HUB_MAX) this.log.splice(0, this.log.length - HUB_MAX);
        if (this.waiters.length) {
            var self = this;
            later(function () { self.wake(); });
        }
        return ev;
    },
    collect: function (since, channel) {
        var out = [];
        for (var i = 0; i < this.log.length; i++) {
            var ev = this.log[i];
            if (ev.seq <= since) continue;
            if (CHANNEL_SCOPED[ev.type] && ev.channel !== channel) continue;
            out.push(ev);
        }
        return out;
    },
    wake: function () {
        var keep = [];
        var w = this.waiters;
        this.waiters = [];
        for (var i = 0; i < w.length; i++) {
            var evs = this.collect(w[i].since, w[i].channel);
            if (evs.length) {
                E.clearTimeout(w[i].timer);
                w[i].cb({ epoch: this.epoch, seq: evs[evs.length - 1].seq, events: evs });
            } else {
                keep.push(w[i]);
            }
        }
        for (var j = 0; j < this.waiters.length; j++) keep.push(this.waiters[j]);
        this.waiters = keep;
    },
    // cb({epoch, seq, events}) or {reset:true}; returns {abort()}
    wait: function (since, epoch, channel, timeoutMs, cb) {
        var oldest = this.log.length ? this.log[0].seq : this.seq + 1;
        if (epoch !== this.epoch || since > this.seq || (this.log.length && since < oldest - 1)) {
            cb({ epoch: this.epoch, seq: this.seq, reset: true, events: [] });
            return { abort: function () {} };
        }
        var evs = this.collect(since, channel);
        if (evs.length || timeoutMs <= 0) {
            cb({ epoch: this.epoch, seq: evs.length ? evs[evs.length - 1].seq : this.seq, events: evs });
            return { abort: function () {} };
        }
        var self = this;
        var w = { since: since, channel: channel, cb: cb, timer: null };
        w.timer = E.setTimeout(function () {
            var i = self.waiters.indexOf(w);
            if (i < 0) return;
            self.waiters.splice(i, 1);
            // A publish may have queued a wake just before the deadline: deliver those
            // events rather than advancing the cursor past them.
            var evs = self.collect(w.since, w.channel);
            cb({ epoch: self.epoch, seq: evs.length ? evs[evs.length - 1].seq : self.seq, events: evs });
        }, timeoutMs);
        this.waiters.push(w);
        return {
            abort: function () {
                var i = self.waiters.indexOf(w);
                if (i >= 0) self.waiters.splice(i, 1);
                E.clearTimeout(w.timer);
            }
        };
    }
};

// ==========================================================================
// Send limiter (relay/symrelay/ratelimit.py)
// ==========================================================================

var bucket = {
    tokens: SEND_BURST,
    updated: 0,
    take: function () {           // 0 = go, else seconds to wait
        var t = now();
        this.tokens = Math.min(SEND_BURST, this.tokens + (t - this.updated) / SEND_INTERVAL);
        this.updated = t;
        if (this.tokens >= 1) {
            this.tokens -= 1;
            return 0;
        }
        return Math.round((1 - this.tokens) * SEND_INTERVAL / 10) / 100;
    }
};

// The relay counts every mutation against the send bucket (core.py), so direct mode does
// too: a burst of reacts/typing/deletes is exactly what flags a self-bot.
function sendBucketOr429(cb) {
    var wait = bucket.take();
    if (!wait) return false;
    var e = new BackendError(429, "rate_limited");
    e.retryAfter = wait;
    cb(e);
    return true;
}

// Read limiter for the listing calls that are new call types (threads/forum), mirroring
// Relay.read_bucket: burst 2, then 1 per 2 s.
var readBucket = {
    tokens: 2,
    updated: 0,
    take: function () {
        var t = now();
        this.tokens = Math.min(2, this.tokens + (t - this.updated) / 2000);
        this.updated = t;
        if (this.tokens >= 1) {
            this.tokens -= 1;
            return 0;
        }
        return Math.round((1 - this.tokens) * 20) / 10;
    }
};

// Search limiter (D6), mirroring Relay.search_bucket: 1 per 2 s, no burst —
// search is the most scraper-like call the app makes.
var searchBucket = {
    tokens: 1,
    updated: 0,
    take: function () {
        var t = now();
        this.tokens = Math.min(1, this.tokens + (t - this.updated) / 2000);
        this.updated = t;
        if (this.tokens >= 1) {
            this.tokens -= 1;
            return 0;
        }
        return Math.round((1 - this.tokens) * 20) / 10;
    }
};

// render.thread_view: a thread / forum post channel as a list row (parity-tested).
// `tagNames` maps tag id -> name (from the forum channel's available_tags).
function threadView(raw, tagNames, post) {
    if (!raw || typeof raw !== "object") return null;
    var meta = raw.thread_metadata || {};
    var names = tagNames || {};
    var tags = [];
    var at = raw.applied_tags || [];
    for (var i = 0; i < at.length; i++) {
        var tid = String(at[i]);
        tags.push({ id: tid, name: own(names, tid) ? names[tid] : tid });
    }
    var replies = parseInt(raw.message_count, 10); if (isNaN(replies)) replies = 0;
    var members = parseInt(raw.member_count, 10); if (isNaN(members)) members = 0;
    var lmi = raw.last_message_id ? String(raw.last_message_id) : null;
    return { id: String(raw.id || ""), name: String(raw.name || "thread"),
             kind: post ? "forum_post" : "thread",
             parent: raw.parent_id ? String(raw.parent_id) : null,
             guild: raw.guild_id ? String(raw.guild_id) : null,
             replies: replies, members: members, last_message_id: lmi,
             archived: !!meta.archived, locked: !!meta.locked, tags: tags };
}

// Threads arrive via REST listings, not READY: register them so channelInfo/messages work.
function rememberThread(raw) {
    if (!raw || !raw.id || channels[String(raw.id)]) return;
    addChannel({ id: String(raw.id), type: raw.type || 11, guild_id: String(raw.guild_id || ""),
                 name: String(raw.name || "thread"), parent_id: String(raw.parent_id || ""),
                 position: 0, last_message_id: raw.last_message_id ? String(raw.last_message_id) : null });
}

// A thread row with the local unread state merged in (core.Relay._thread_row).
function threadRow(raw, tagNames, post) {
    var row = threadView(raw, tagNames, post);
    if (!row) return null;
    var st = unreadState(row.id, row.last_message_id, (acked[row.id] || null));
    row.unread = st.unread; row.mentions = st.mentions; row.has_unread = st.has_unread;
    return row;
}
