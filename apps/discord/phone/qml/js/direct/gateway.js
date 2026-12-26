// Part of direct.js (Qt.include'd there; one shared scope).

// ==========================================================================
// Gateway (discord.py-self's DiscordWebSocket, the parts a quiet client needs)
// ==========================================================================

var gw = {
    state: "idle",             // idle | connecting | open | closing
    seq: null,
    sessionId: null,
    resumeUrl: null,
    interval: 41250,
    beatTimer: null,
    acked: true,
    retry: 0,
    reconnectTimer: null,
    closeWatch: null,
    resuming: false,
    halted: ""                 // why automatic reconnects stopped; "" while they run
};

function gwConnect() {
    if (!token || gw.state !== "idle") return;
    E.clearTimeout(gw.reconnectTimer);
    if (gw.halted) {           // every explicit connect is a fresh try
        gw.halted = "";
        hub.publish("status", { ready: false });   // clears "stopped" on the phone
    }
    if (!superProps && !applyIdentity()) {
        gw.reconnectTimer = E.setTimeout(gwConnect, 1000);
        return;
    }
    gw.state = "connecting";
    var base = gw.sessionId && gw.resumeUrl ? gw.resumeUrl.replace(/\/+$/, "") : GATEWAY;
    E.gw.open(base + GATEWAY_QUERY, ORIGIN);
}

function gwSend(obj) { E.gw.send(JSON.stringify(obj)); }

function gwOpened() {
    if (gw.state !== "connecting") return;
    gw.state = "open";
}

function stopBeat() {
    if (gw.beatTimer) E.clearTimeout(gw.beatTimer);
    gw.beatTimer = null;
}

function beat(first) {
    stopBeat();
    gw.beatTimer = E.setTimeout(function () {
        if (gw.state !== "open") return;
        if (!gw.acked) {                       // zombie connection: reconnect and resume
            E.log("direct: heartbeat not acknowledged, reconnecting");
            gwDrop(4000);
            return;
        }
        gw.acked = false;
        gwSend({ op: 1, d: gw.seq });
        beat(false);
    }, first ? Math.floor(gw.interval * Math.random()) : gw.interval);
}

function identify() {
    var props = superProperties(buildNumber);
    props.is_fast_connect = false;
    props.latest_headless_tasks = [];
    props.latest_headless_task_run_seconds_before = null;
    props.gateway_connect_reasons = "AppSkeleton";
    gwSend({ op: 2, d: {
        token: token, capabilities: CAPABILITIES, properties: props,
        presence: { status: "unknown", since: 0, activities: [], afk: false },
        compress: false, client_state: { guild_versions: {} }
    } });
}

function gwMessage(text) {
    // A socket can deliver a queued frame after logout/shutdown closed it. Only the
    // live session may change state (READY included).
    if (gw.state !== "open") return;
    var p;
    try { p = JSON.parse(text); } catch (e) { E.log("direct: bad gateway frame"); return; }
    if (p.s !== null && p.s !== undefined) gw.seq = p.s;
    switch (p.op) {
    case 10:
        gw.interval = p.d.heartbeat_interval;
        gw.acked = true;
        beat(true);
        if (gw.sessionId && gw.seq !== null) {
            gw.resuming = true;
            gwSend({ op: 6, d: { token: token, session_id: gw.sessionId, seq: gw.seq } });
        } else {
            gw.resuming = false;
            identify();
        }
        break;
    case 11:
        gw.acked = true;
        break;
    case 1:
        gwSend({ op: 1, d: gw.seq });
        break;
    case 7:
        gwDrop(4000);
        break;
    case 9:
        if (!p.d) { gw.sessionId = null; gw.seq = null; }
        gwDrop(4000, 1000 + Math.floor(Math.random() * 4000));
        break;
    case 0:
        try {
            dispatch(p.t, p.d);
        } catch (e) {
            E.log("direct: " + p.t + " handler failed: " + e);
        }
        break;
    }
}

// Close our side; gwClosed() reconnects. delay: ms before the next attempt.
function gwDrop(code, delay) {
    if (gw.state === "idle" || gw.state === "closing") return;
    gw.state = "closing";
    gw.nextDelay = delay || 500;
    stopBeat();
    E.gw.close(code);
    E.clearTimeout(gw.closeWatch);
    gw.closeWatch = E.setTimeout(function () {   // the close handshake never finished
        if (gw.state === "closing") gwClosed(-2, "close timeout");
    }, 5000);
}

function gwClosed(code, reason) {
    if (gw.state === "idle") return;
    var deliberate = gw.state === "closing";
    E.clearTimeout(gw.closeWatch);
    stopBeat();
    gw.state = "idle";
    if (ready) {
        ready = false;
        hub.publish("status", { ready: false });
    }
    if (!token) return;
    if (code === 4004) return tokenRejected("Discord rejected the token");
    if (code >= 4010 && code <= 4014) {
        E.log("direct: gateway refused us (" + code + " " + reason + ")");
        return tokenRejected("Discord closed the session (" + code + ")");
    }
    if (code === 4007 || code === 4009) { gw.sessionId = null; gw.seq = null; }
    if (code === 1009) {
        // A message too big for this phone: the same READY (or replayed event) comes
        // back on every retry, and each retry without a session is a fresh IDENTIFY,
        // which Discord caps per day. Wait for the app to ask again (/bootstrap).
        gw.halted = "message too big (" + reason + ")";
        E.log("direct: gateway closed (1009 " + reason + "), not retrying on a timer");
        hub.publish("status", { ready: false, stopped: gw.halted });
        flushBootstrapWaiters();   // a launch waiting for READY hears "stopped" now
        return;
    }
    var delay;
    if (deliberate) delay = gw.nextDelay || 500;
    else {
        var steps = [1000, 2000, 4000, 8000, 15000, 30000];
        delay = steps[Math.min(gw.retry, steps.length - 1)];
        gw.retry++;
        E.log("direct: gateway closed (" + code + " " + reason + "), retrying in " + delay + " ms");
    }
    gw.reconnectTimer = E.setTimeout(gwConnect, delay);
}

function gwStop() {
    E.clearTimeout(gw.reconnectTimer);
    E.clearTimeout(gw.closeWatch);
    stopBeat();
    // Idle first: a socket that reports "closed" synchronously must not look like a
    // dropped connection to gwClosed (which would schedule a reconnect).
    var open = gw.state !== "idle";
    gw.state = "idle";
    if (open) E.gw.close(1000);
    gw.sessionId = null;
    gw.seq = null;
    gw.resumeUrl = null;
    gw.halted = "";
}

// Guild subscriptions (op 37): without them Discord leaves out messages and typing
// from bigger servers. Every guild gets typing; the open channel's guild also gets
// that channel, the way the web client subscribes to what's on screen.
function subscribeAll() {
    var subs = {}, any = false;
    for (var gid in guilds) {
        if (!own(guilds, gid) || guilds[gid].unavailable) continue;
        subs[gid] = { typing: true, threads: false, activities: false, member_updates: false };
        var cid = subscribed[gid];
        if (cid && channels[cid]) { subs[gid].channels = {}; subs[gid].channels[cid] = [[0, 99]]; }
        any = true;
    }
    if (any && gw.state === "open") gwSend({ op: 37, d: { subscriptions: subs } });
}

function subscribeChannel(cid) {
    var ch = channels[cid];
    if (!ch || ch.guild === DM_GUILD || !readable(ch) || subscribed[ch.guild] === cid) return;
    subscribed[ch.guild] = cid;
    if (gw.state !== "open" || !ready) return;
    var s = {};
    s[ch.guild] = { typing: true, threads: false, activities: false, member_updates: false, channels: {} };
    s[ch.guild].channels[cid] = [[0, 99]];
    gwSend({ op: 37, d: { subscriptions: s } });
}

function onReady(d) {
    me = d.user;
    users = {};
    statusRevision++;
    myStatus = (d.user_settings_proto && statusFromProto(d.user_settings_proto)) || "online";
    rememberUser(me);
    if (d.auth_token) saveToken(d.auth_token);   // Discord rotated it
    accountSeen(me.id);
    gw.sessionId = d.session_id;
    gw.resumeUrl = d.resume_gateway_url || null;
    gw.retry = 0;
    var i, j, us = d.users || [];
    for (i = 0; i < us.length; i++) rememberUser(us[i]);
    guilds = {};
    channels = {};
    acked = {};
    var merged = d.merged_members || [];
    var gs = d.guilds || [];
    for (i = 0; i < gs.length; i++) {
        var mm = merged[i] || [];
        for (j = 0; j < mm.length; j++)
            if (mm[j].user_id === me.id) rememberMember(gs[i].id, me.id, mm[j]);
        addGuild(gs[i]);
    }
    var pcs = d.private_channels || [];
    for (i = 0; i < pcs.length; i++) addChannel(pcs[i]);
    var rs = d.read_state ? (d.read_state.entries || d.read_state) : [];
    for (i = 0; i < rs.length; i++) {
        var e = rs[i];
        if (e && e.id && e.last_message_id && (e.read_state_type === undefined || e.read_state_type === 0))
            acked[e.id] = String(e.last_message_id);
    }
    var again = everReady;
    everReady = true;
    resetSession();
    ready = true;
    // A new session after an old one ended: events in between are lost, so phones
    // must reload (a new epoch makes their long-poll answer reset:true).
    if (again) hub.reset();
    hub.publish("status", { ready: true });
    hub.publish("tree", {});
    subscribeAll();
    flushBootstrapWaiters();
}

function dispatch(t, d) {
    var ch, i;
    switch (t) {
    case "READY":
        onReady(d);
        break;
    case "READY_SUPPLEMENTAL":
        var mm = d.merged_members || [], gs = d.guilds || [], learned = false;
        for (i = 0; i < mm.length; i++) {
            for (var j = 0; j < (mm[i] || []).length; j++) {
                var m = mm[i][j];
                if (me && m.user_id === me.id && gs[i] && guilds[gs[i].id] && !guilds[gs[i].id].member) {
                    rememberMember(gs[i].id, me.id, m);
                    learned = true;
                }
            }
        }
        if (learned) hub.publish("tree", {});
        break;
    case "RESUMED":
        gw.retry = 0;
        ready = true;
        hub.publish("status", { ready: true });
        break;
    case "GUILD_CREATE":
        delete pendingGuilds[d.id];
        if (me && d.members) {
            for (i = 0; i < d.members.length; i++)
                if (d.members[i].user && d.members[i].user.id === me.id) rememberMember(d.id, me.id, d.members[i]);
        }
        if (me && !memberOf(d.id, me.id)) {
            fetchSelfMember(d);      // roles first: the channel tree needs them
            break;
        }
        addGuild(d);
        hub.publish("tree", {});
        subscribeAll();
        break;
    case "GUILD_UPDATE":
        if (guilds[d.id]) {
            d.channels = undefined;
            addGuild(d);
            hub.publish("tree", {});
        }
        break;
    case "GUILD_DELETE":
        delete pendingGuilds[d.id];
        if (d.unavailable && guilds[d.id]) guilds[d.id].unavailable = true;
        else {
            removeGuild(d.id);
        }
        hub.publish("tree", {});
        break;
    case "CHANNEL_CREATE":
    case "CHANNEL_UPDATE":
        addChannel(d);
        hub.publish("tree", {});
        break;
    case "CHANNEL_DELETE":
        delete channels[d.id];
        for (var sg in subscribed)
            if (own(subscribed, sg) && subscribed[sg] === d.id) delete subscribed[sg];
        hub.publish("tree", {});
        break;
    case "GUILD_ROLE_CREATE":
    case "GUILD_ROLE_UPDATE":
        if (guilds[d.guild_id] && d.role) {
            var r = d.role, g = guilds[d.guild_id];
            g.roles[r.id] = { name: r.name, color: r.color || 0, position: r.position || 0, perms: low32(r.permissions) };
            if (r.id === g.id) g.everyone = g.roles[r.id].perms;
            hub.publish("tree", {});
        }
        break;
    case "GUILD_ROLE_DELETE":
        if (guilds[d.guild_id]) {
            delete guilds[d.guild_id].roles[d.role_id];
            hub.publish("tree", {});
        }
        break;
    case "GUILD_MEMBER_UPDATE":
        if (d.user) {
            rememberUser(d.user);
            rememberMember(d.guild_id, d.user.id, d);
            if (me && d.user.id === me.id) hub.publish("tree", {});
        }
        break;
    case "MESSAGE_CREATE":
        ch = channels[d.channel_id];
        if (!ch) break;
        ch.last = sfMax(ch.last, d.id);
        if (readable(ch)) ingest(renderMsg(d));
        break;
    case "MESSAGE_UPDATE":
        ch = channels[d.channel_id];
        if (ch && d.author && readable(ch)) {
            var upd = renderMsg(d);
            if (d.reactions === undefined) {       // an update that doesn't carry them keeps them
                var held = store.get(d.channel_id, d.id);
                if (held) upd.reactions = held.reactions || [];
            }
            for (i = 0; i < historyFetches.length; i++) {
                var fetch = historyFetches[i];
                if (fetch.cid === d.channel_id && (!fetch.before || sfCmp(d.id, fetch.before) < 0))
                    fetch.edits[d.id] = upd;
            }
            if (d.reactions !== undefined) noteHistoryReaction(d.channel_id, d.id);
            ingestEdit(upd);
        }
        break;
    case "MESSAGE_DELETE":
        if (channels[d.channel_id]) ingestDelete(d.channel_id, d.id);
        break;
    case "USER_SETTINGS_PROTO_UPDATE":      // changed on another device
        if (d.settings && d.settings.type === 1 && d.settings.proto) {
            var status = statusFromProto(d.settings.proto);
            if (status) {
                statusRevision++;
                if (status !== myStatus) sendPresence(status);
                noteStatus(status);
            }
        }
        break;
    case "MESSAGE_REACTION_ADD":
    case "MESSAGE_REACTION_REMOVE":
        if (channels[d.channel_id] && d.emoji)
            ingestReaction(d.channel_id, d.message_id, reactionEntry(d.emoji.name, d.emoji.id, 1, false),
                           t === "MESSAGE_REACTION_ADD" ? 1 : -1, !!(me && d.user_id === me.id));
        break;
    case "MESSAGE_REACTION_REMOVE_ALL":
        if (channels[d.channel_id]) ingestReactionClear(d.channel_id, d.message_id, null);
        break;
    case "MESSAGE_REACTION_REMOVE_EMOJI":
        if (channels[d.channel_id] && d.emoji) {
            var gone = reactionEntry(d.emoji.name, d.emoji.id, 1, false);
            if (gone) ingestReactionClear(d.channel_id, d.message_id, gone.key);
        }
        break;
    case "MESSAGE_DELETE_BULK":
        if (channels[d.channel_id])
            for (i = 0; i < (d.ids || []).length; i++) ingestDelete(d.channel_id, d.ids[i]);
        break;
    case "TYPING_START":
        ch = channels[d.channel_id];
        if (!ch || !readable(ch) || (me && d.user_id === me.id)) break;
        var who = d.member && d.member.user ? d.member.user : users[d.user_id];
        if (d.member) rememberMember(d.guild_id, d.user_id, d.member);
        hub.publish("typing", { channel: d.channel_id, user: (d.member && d.member.nick) || nameIn(ch.guild, who) || "someone",
                                user_id: d.user_id });
        break;
    case "MESSAGE_ACK":
        if (d.channel_id && d.message_id) {
            acked[d.channel_id] = sfMax(acked[d.channel_id], d.message_id);
            if (channels[d.channel_id]) readElsewhere(d.channel_id, d.message_id);
        }
        break;
    case "PASSIVE_UPDATE_V1":
    case "PASSIVE_UPDATE_V2":
        var up = d.updated_channels || d.channels || [];
        for (i = 0; i < up.length; i++) {
            ch = channels[up[i].id];
            if (ch && up[i].last_message_id && sfCmp(up[i].last_message_id, ch.last || "0") > 0) {
                ch.last = up[i].last_message_id;
                if (readable(ch)) publishUnread(ch.id);
            }
        }
        break;
    }
}
