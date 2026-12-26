// Part of direct.js (Qt.include'd there; one shared scope).

// ==========================================================================
// Discord state (what discord.py-self keeps for the relay)
// ==========================================================================

var token = "";
var sessionGen = 0;             // init/shutdown/account change: stale callbacks are dropped
var me = null;                 // {id, username, global_name, avatar, discriminator}
var users = {};                // id -> user
var guilds = {};               // id -> guild (see addGuild)
var channels = {};             // id -> channel (see addChannel)
var acked = {};                // channel id -> last acked message id (Discord read state)
var members = {};              // gid + ":" + uid -> {nick, roles, avatar}, from messages
var membersCount = 0;
var deletedMsgs = {};          // cid + ":" + id -> when removed (history fetch races)
var deletedMsgsCount = 0;
var pendingGuilds = {};        // current role fetch snapshot by guild
var ready = false;             // gateway session up
var everReady = false;         // a READY arrived since sign-in
var synced = {};               // channels whose latest page was fetched this session
var floors = {};               // channel -> oldest id from which the cache is gap-free
var historyGen = 0;            // fresh READY invalidates snapshots; RESUMED preserves them
var historyFetches = [];       // in-flight pages whose reaction snapshots may race the gateway
var sends = {};                // nonce -> {t, done, msg, err, waiters[]}
var ackToken = null;
var subscribed = {};           // guild id -> channel id subscribed to (op 37)
var statusRevision = 0;
var myStatus = "online";       // online | idle | dnd | invisible, from the account's settings

function displayName(u) {
    if (!u) return null;
    return u.global_name || u.username || null;
}

function rememberUser(u) {
    if (!u || !u.id) return;
    var old = users[u.id];
    if (!old || u.username) users[u.id] = u;
}

function rememberMember(gid, uid, m) {
    if (!gid || !uid || !m) return;
    if (membersCount > 3000) { members = {}; membersCount = 0; }
    var k = gid + ":" + uid;
    if (!own(members, k)) membersCount++;
    members[k] = { nick: m.nick || null, roles: m.roles || [], avatar: m.avatar || null };
    if (me && uid === me.id && guilds[gid]) guilds[gid].member = members[k];
}

function memberOf(gid, uid) {
    if (!gid || gid === DM_GUILD) return null;
    var k = gid + ":" + uid;
    return own(members, k) ? members[k] : null;
}

function nameIn(gid, user) {
    if (!user) return null;
    var m = memberOf(gid, user.id);
    return (m && m.nick) || displayName(user);
}

function roleColor(gid, roleIds) {
    var g = guilds[gid];
    if (!g || !roleIds) return null;
    var best = null;
    for (var i = 0; i < roleIds.length; i++) {
        var r = g.roles[roleIds[i]];
        if (r && r.color && (!best || r.position > best.position)) best = r;
    }
    if (!best) return null;
    var hex = best.color.toString(16);
    while (hex.length < 6) hex = "0" + hex;
    return "#" + hex;
}

function cdnAvatar(user, gid, member) {
    if (member && member.avatar && gid && gid !== DM_GUILD)
        return "https://cdn.discordapp.com/guilds/" + gid + "/users/" + user.id + "/avatars/" +
               member.avatar + ".png?size=64";
    if (user.avatar)
        return "https://cdn.discordapp.com/avatars/" + user.id + "/" + user.avatar + ".png?size=64";
    var idx = (!user.discriminator || user.discriminator === "0")
        ? sfDiv(user.id, 4194304).q % 6
        : parseInt(user.discriminator, 10) % 5;
    return "https://cdn.discordapp.com/embed/avatars/" + idx + ".png";
}

function addGuild(g) {
    if (g.properties) {
        for (var k in g.properties) if (own(g.properties, k) && !own(g, k)) g[k] = g.properties[k];
    }
    var old = guilds[g.id];
    var roles = {};
    var everyone = 0;
    var rl = g.roles || [];
    for (var i = 0; i < rl.length; i++) {
        var r = rl[i];
        roles[r.id] = { name: r.name, color: r.color || 0, position: r.position || 0,
                        perms: low32(r.permissions) };
        if (r.id === g.id) everyone = roles[r.id].perms;
    }
    var guild = {
        id: g.id,
        name: g.name || (old ? old.name : "?"),
        icon: g.icon !== undefined ? g.icon : (old ? old.icon : null),
        owner: g.owner_id || (old ? old.owner : null),
        roles: rl.length ? roles : (old ? old.roles : {}),
        everyone: rl.length ? everyone : (old ? old.everyone : 0),
        member: old ? old.member : null,
        unavailable: !!g.unavailable
    };
    guilds[g.id] = guild;
    if (me) {
        var mine = memberOf(g.id, me.id);
        if (mine) guild.member = mine;
    }
    addGuildChannels(g);
    var ms = g.members || [];
    for (var n = 0; n < ms.length; n++)
        if (ms[n].user) rememberMember(g.id, ms[n].user.id, ms[n]);
}

function addGuildChannels(g) {
    var chs = g.channels || [];
    for (var j = 0; j < chs.length; j++) {
        chs[j].guild_id = g.id;
        addChannel(chs[j]);
    }
}

// The native socket drops `members` from frames over 64 KiB, so a GUILD_CREATE for a
// big or newly joined guild can arrive without our own member. Fetch it before the
// channel tree is built: role-gated channels depend on those roles.
function fetchSelfMember(g) {
    pendingGuilds[g.id] = g;
    // Apply channels now so later gateway updates and deletes win while we fetch
    // the member. Refresh known guild metadata before checking channel permissions.
    if (own(guilds, g.id)) addGuild(g);
    else addGuildChannels(g);
    g.channels = [];
    api("GET", "/users/@me/guilds/" + g.id + "/member", null, function (err, m) {
        if (!token || pendingGuilds[g.id] !== g) return;
        delete pendingGuilds[g.id];
        if (!err && m && m.user && me && m.user.id === me.id)
            rememberMember(g.id, me.id, m);
        if (!own(guilds, g.id)) {
            addGuild(g);
        } else if (me) {
            var mine = memberOf(g.id, me.id);
            if (mine) guilds[g.id].member = mine;
        }
        hub.publish("tree", {});
        subscribeAll();
    });
}

function addChannel(c) {
    var old = channels[c.id];
    var ch = {
        id: c.id,
        type: c.type,
        guild: c.guild_id || (c.type === 1 || c.type === 3 ? DM_GUILD : (old ? old.guild : null)),
        name: c.name || "",
        position: c.position || 0,
        parent: c.parent_id || null,
        overwrites: c.permission_overwrites || (old ? old.overwrites : []),
        topic: c.topic || "",
        last: c.last_message_id || (old ? old.last : null),
        recipients: []
    };
    if (c.recipient_ids) ch.recipients = c.recipient_ids;
    else if (c.recipients) {
        for (var i = 0; i < c.recipients.length; i++) {
            rememberUser(c.recipients[i]);
            ch.recipients.push(c.recipients[i].id);
        }
    }
    if (c.available_tags) ch.available_tags = c.available_tags;   // forum channels
    channels[c.id] = ch;
}

function removeGuild(gid) {
    for (var cid in channels) if (own(channels, cid) && channels[cid].guild === gid) delete channels[cid];
    delete guilds[gid];
    delete subscribed[gid];
}

// Discord's permission algorithm, low 32 bits (everything Symbiscord checks is there).
function permsFor(ch) {
    var g = guilds[ch.guild];
    if (!g || !me) return 0;
    if (g.owner === me.id) return P_ALL;
    var myRoles = g.member ? g.member.roles : [];
    var p = g.everyone;
    var i, r;
    for (i = 0; i < myRoles.length; i++) {
        r = g.roles[myRoles[i]];
        if (r) p = (p | r.perms) >>> 0;
    }
    if (p & P_ADMIN) return P_ALL;
    var ow = ch.overwrites || [];
    var roleAllow = 0, roleDeny = 0, memberOw = null;
    for (i = 0; i < ow.length; i++) {
        var o = ow[i];
        if (o.id === g.id) {
            p = ((p & ~low32(o.deny)) | low32(o.allow)) >>> 0;
        } else if (o.type === 1 || o.type === "member") {
            if (o.id === me.id) memberOw = o;
        } else if (myRoles.indexOf(o.id) >= 0) {
            roleAllow = (roleAllow | low32(o.allow)) >>> 0;
            roleDeny = (roleDeny | low32(o.deny)) >>> 0;
        }
    }
    p = ((p & ~roleDeny) | roleAllow) >>> 0;
    if (memberOw) p = ((p & ~low32(memberOw.deny)) | low32(memberOw.allow)) >>> 0;
    return p;
}

function readable(ch) {
    if (!ch) return false;
    if (ch.type === 1 || ch.type === 3) return true;
    if (ch.type !== 0 && ch.type !== 5 && ch.type !== 15 && ch.type !== 11 && ch.type !== 12) return false;
    var g = guilds[ch.guild];
    if (!g || g.unavailable) return false;
    var p = permsFor(ch);
    return (p & P_VIEW) !== 0 && (p & P_HISTORY) !== 0;
}

function dmName(ch) {
    if (ch.type === 1) {
        var u = users[ch.recipients[0]];
        return displayName(u) || "Unknown user";
    }
    if (ch.name) return ch.name;
    var names = [];
    for (var i = 0; i < ch.recipients.length; i++) {
        var n = displayName(users[ch.recipients[i]]);
        if (n) names.push(n);
    }
    return names.length ? names.join(", ") : "Group";
}

// The relay's Bridge._chan(): what /bootstrap and /channels list
function chanInfo(ch) {
    if (ch.type === 1 || ch.type === 3) {
        var name = dmName(ch), peer = ch.type === 1 ? users[ch.recipients[0]] : null;
        return { id: ch.id, name: name, kind: ch.type === 1 ? "dm" : "group", category: null,
                 icon: peer ? mediaPath(cdnAvatar(peer, null, null), 40, true) : avatarPath(name, 40),
                 position: 0, topic: "", guild: DM_GUILD, last_message_id: ch.last,
                 acked_id: acked[ch.id] || null };
    }
    var cat = ch.parent ? channels[ch.parent] : null;
    var kind = ch.type === 15 ? "forum" : (ch.type === 11 || ch.type === 12) ? "thread" : "text";
    return { id: ch.id, name: ch.name, kind: kind, parent: ch.parent || null,
             category: cat ? cat.name : null,
             position: (cat ? cat.position : -1) * 10000 + (ch.position || 0),
             topic: snippet(ch.topic || "", 120),
             guild: ch.guild, last_message_id: ch.last, acked_id: acked[ch.id] || null };
}

function channelInfo(cid) {
    var ch = channels[cid];
    return ch && readable(ch) ? chanInfo(ch) : null;
}

function guildChannels(gid) {
    var out = [], cid, ch;
    if (gid === DM_GUILD) {
        for (cid in channels) {
            ch = channels[cid];
            if (own(channels, cid) && (ch.type === 1 || ch.type === 3)) out.push(chanInfo(ch));
        }
        out.sort(function (a, b) { return sfCmp(b.last_message_id || "0", a.last_message_id || "0"); });
        out = out.slice(0, DM_LIMIT);
        for (var i = 0; i < out.length; i++) out[i].position = i;
        return out;
    }
    for (cid in channels) {
        ch = channels[cid];
        if (own(channels, cid) && ch.guild === gid && readable(ch)) out.push(chanInfo(ch));
    }
    out.sort(function (a, b) { return a.position - b.position || sfCmp(a.id, b.id); });
    return out;
}

function guildEntries() {
    var out = [], list = [];
    for (var cid in channels) {
        if (own(channels, cid) && channels[cid].guild === DM_GUILD) {
            out.push({ id: DM_GUILD, name: "Direct Messages", icon: avatarPath("@", 48) });
            break;
        }
    }
    for (var gid in guilds) if (own(guilds, gid) && !guilds[gid].unavailable) list.push(guilds[gid]);
    list.sort(function (a, b) {
        var x = a.name.toLowerCase(), y = b.name.toLowerCase();
        return x < y ? -1 : x > y ? 1 : 0;
    });
    for (var i = 0; i < list.length; i++) {
        var g = list[i];
        out.push({ id: g.id, name: g.name,
                   icon: g.icon ? mediaPath("https://cdn.discordapp.com/icons/" + g.id + "/" + g.icon + ".png?size=64", 48, true)
                                : avatarPath(g.name, 48) });
    }
    return out;
}

function meInfo() {
    if (!token) return { id: null, name: "(signed out)", avatar: null };
    if (!me) return { id: null, name: "(connecting)", avatar: null };
    return { id: me.id, name: displayName(me), avatar: mediaPath(cdnAvatar(me, null, null), 40, true),
             status: myStatus };
}

// ==========================================================================
// Discord message -> phone JSON (discord_bridge.Bridge.render)
// ==========================================================================

var SYSTEM_TEXT = {
    1: "{a} added someone to the group.",
    2: "{a} removed someone from the group.",
    3: "{a} started a call.",
    4: "{a} changed the channel name: {c}",
    5: "{a} changed the channel icon.",
    6: "{a} pinned a message to this channel.",
    7: "{a} joined the server.",
    8: "{a} just boosted the server!",
    9: "{a} just boosted the server! It reached Level 1!",
    10: "{a} just boosted the server! It reached Level 2!",
    11: "{a} just boosted the server! It reached Level 3!",
    12: "{a} added a channel to follow.",
    18: "{a} started a thread: {c}",
    21: "Thread starter message",
    24: "AutoMod flagged a message.",
    46: "A poll has closed."
};

function resolvers(gid, msg) {
    var names = {};
    var ms = (msg && msg.mentions) || [];
    for (var i = 0; i < ms.length; i++) {
        var u = ms[i];
        rememberUser(u);
        if (u.member) rememberMember(gid, u.id, u.member);
        names[u.id] = (u.member && u.member.nick) || nameIn(gid, u) || displayName(u);
    }
    return {
        user: function (id) { return names[id] || nameIn(gid, users[id]) || null; },
        role: function (id) {
            var g = guilds[gid];
            return g && g.roles[id] ? g.roles[id].name : null;
        },
        channel: function (id) { return channels[id] ? (channels[id].name || dmName(channels[id])) : null; }
    };
}

// render.reaction / render.apply_reaction
function reactionEntry(name, emojiId, count, me) {
    var key, label;
    if (emojiId) {
        key = (name || "_") + ":" + emojiId;
        label = ":" + (name || "emoji") + ":";
    } else if (name) {
        key = name;
        label = demojize(name).replace(/\uFE0F/g, "");
    } else return null;
    return { key: key, label: label, n: Math.max(0, count | 0), me: !!me };
}

function reactionIdentity(key) {
    var custom = /^[\w~]+:(\d+)$/.exec(key);
    return custom ? ":" + custom[1] : key;
}

function applyReaction(reactions, entry, delta, mine) {
    var out = [], hit = null, i;
    var identity = reactionIdentity(entry.key);
    reactions = reactions || [];
    for (i = 0; i < reactions.length; i++) {
        var r = reactions[i];
        var c = { key: r.key, label: r.label, n: r.n, me: r.me };
        if (reactionIdentity(c.key) === identity) {
            hit = c;
            // Nameless events can identify a custom emoji but cannot rename it.
            if (entry.key !== "_" + identity || entry.label !== ":emoji:") {
                hit.key = entry.key;
                hit.label = entry.label;
            }
        }
        out.push(c);
    }
    if (!hit) {
        if (delta <= 0 || out.length >= MAX_REACTIONS) return out;
        hit = { key: entry.key, label: entry.label, n: 0, me: false };
        out.push(hit);
    }
    if (mine) {
        if (hit.me === (delta > 0)) return out;   // already so: our own echo
        hit.me = delta > 0;
    }
    hit.n = Math.max(0, hit.n + (delta > 0 ? 1 : -1));
    var kept = [];
    for (i = 0; i < out.length; i++) if (out[i].n > 0) kept.push(out[i]);
    return kept;
}

function renderReactions(rx) {
    var reactions = [];
    rx = rx || [];
    for (var i = 0; i < rx.length && reactions.length < MAX_REACTIONS; i++) {
        var emoji = rx[i].emoji || {};
        var item = reactionEntry(emoji.name, emoji.id, rx[i].count || 0, rx[i].me);
        if (item) reactions.push(item);
    }
    return reactions;
}

function renderMsg(m) {
    var ch = channels[m.channel_id];
    var gid = m.guild_id || (ch ? ch.guild : null) || DM_GUILD;
    var author = m.author || { id: "0", username: "unknown" };
    rememberUser(author);
    if (m.member) rememberMember(gid, author.id, m.member);
    var r = resolvers(gid, m);
    var raw = m.content || "";
    var type = m.type || 0;
    // A forward carries the original in a snapshot; show that, under a "Forwarded" label.
    var snaps = m.message_snapshots;
    var fwd = m.message_reference && m.message_reference.type === 1 && snaps instanceof Array &&
              snaps.length && snaps[0] && snaps[0].message ? snaps[0].message : null;
    if (fwd) raw = fwd.content || "";
    var src = fwd || m;
    var name = (m.member && m.member.nick) || nameIn(gid, author) || "unknown";

    var sysText = null;
    if (type !== 0 && type !== 19 && type !== 20 && type !== 23) {
        var tpl = SYSTEM_TEXT[type];
        sysText = tpl ? tpl.replace("{a}", name).replace("{c}", toText(raw, r)) : (raw ? toText(raw, r) : "System message");
    }

    var text = raw ? toText(raw, r) : "";
    var attachments = [];
    var at = src.attachments || [];
    for (var i = 0; i < at.length; i++) {
        var a = at[i];
        var isImg = String(a.content_type || "").indexOf("image/") === 0;
        attachments.push({ name: a.filename, size: a.size, image: isImg,
                           w: a.width === undefined ? null : a.width, h: a.height === undefined ? null : a.height,
                           thumb: isImg ? mediaPath(a.proxy_url || a.url, 240) : null,
                           url: a.url ? String(a.url) : null });   // /attachment downloads from it
    }
    var embeds = [];
    var em = src.embeds || [];
    for (var j = 0; j < em.length && j < 2; j++) {
        var e = em[j];
        var title = e.title || (e.author ? e.author.name : null);
        var desc = e.description || "";
        if (title || desc) {
            var col = null;
            if (e.color) {
                col = e.color.toString(16);
                while (col.length < 6) col = "0" + col;
                col = "#" + col;
            }
            var thumbUrl = null;
            if (e.thumbnail) thumbUrl = e.thumbnail.proxy_url || e.thumbnail.url;
            embeds.push({ title: toText(title || "", r), text: snippet(toText(desc, r), 280), color: col,
                          thumb: thumbUrl ? mediaPath(thumbUrl, 200) : null });
        }
    }
    var gif = messageGif(at, em);
    var voice = messageVoice(at);
    // A message that is only a GIF link shows just the GIF, like Discord does.
    var bare = String(raw || "").replace(/^\s+|\s+$/g, "");
    var onlyLink = false;
    if (gif && !sysText && bare !== "" && bare.indexOf(" ") < 0)
        for (var g = 0; g < em.length; g++) if (em[g].url === bare) onlyLink = true;
    var reply = null;
    var refId = m.message_reference ? m.message_reference.message_id : null;
    var ref = fwd ? null : m.referenced_message;
    if (ref && ref.id) {
        rememberUser(ref.author);
        reply = { id: ref.id, author: nameIn(gid, ref.author) || "unknown",
                  text: snippet(toText(ref.content || "", resolvers(gid, ref)) || "[attachment]", 80) };
    }

    var mine = !!(me && author.id === me.id);
    var dm = gid === DM_GUILD;
    var mentioned = {}, roles = {};
    var ms = m.mentions || [];
    for (var k = 0; k < ms.length; k++) mentioned[ms[k].id] = true;
    var mr = m.mention_roles || [];
    for (var n = 0; n < mr.length; n++) roles[mr[n]] = true;
    var parent = refId && ch ? store.get(ch.id, refId) : null;
    var myMember = me ? memberOf(gid, me.id) : null;
    var myRoles = {};
    if (myMember)
        for (var ri = 0; ri < myMember.roles.length; ri++)
            myRoles[myMember.roles[ri]] = true;
    var highlight = isHighlight({
        text: text, authorId: author.id, mentionedUserIds: mentioned, mentionedRoleIds: roles,
        mentionsEveryone: !!m.mention_everyone, replyToMine: !!(parent && parent.mine), isMine: mine
    }, me ? me.id : null, myRoles, null) || (dm && !mine);   // a DM to you always counts

    var member = m.member || memberOf(gid, author.id);
    var out = {
        id: m.id,
        channel: m.channel_id,
        guild: gid,
        author: {
            id: author.id,
            name: name,
            avatar: mediaPath(cdnAvatar(author, gid, member), 40, true),
            color: member ? roleColor(gid, member.roles) : null,
            bot: !!author.bot
        },
        text: sysText || (onlyLink ? "" : text),
        html: sysText ? "<i>" + escapeHtml(sysText, true) + "</i>"
            : fwd ? forwardedHtml(onlyLink ? "" : toHtml(raw, r)) : (onlyLink ? "" : toHtml(raw, r)),
        system: !!sysText,
        ts: sfTime(m.id),
        edited: !!m.edited_timestamp,
        mine: mine,
        highlight: highlight,
        nonce: m.nonce === undefined || m.nonce === null ? null : String(m.nonce),
        reply: reply,
        attachments: attachments,
        embeds: embeds,
        gif: gif,
        voice: voice,
        reactions: renderReactions(m.reactions),
        emojis: emojiView(raw),   // custom emoji as small static images (D5)
        poll: pollView(src.poll, r),
        stickers: stickerView(src.sticker_items || m.sticker_items)
    };
    if (mine && !sysText && !fwd) out.raw = editable(raw);   // Discord can't edit a forward
    return out;
}
