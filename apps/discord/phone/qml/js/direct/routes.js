// Part of direct.js (Qt.include'd there; one shared scope).

// ==========================================================================
// The relay's HTTP API, in process (relay/symrelay/api.py)
// ==========================================================================

function errBody(e) {
    var b = { error: e.code };
    if (e.detail) b.detail = e.detail;
    if (e.retryAfter !== undefined) b.retry_after = e.retryAfter;
    return b;
}

function intParam(v) {
    if (v === undefined || v === null || v === "") return null;
    v = String(v);
    if (!/^\d{1,20}$/.test(v)) throw new BackendError(400, "bad_param");
    return v.replace(/^0+(?=\d)/, "");
}

// cb(status, data) is always called later, never from inside request().
function request(method, path, body, cb, timeoutMs) {
    var finished = false, inner = null;
    var guard = E.setTimeout(function () { reply(0, null); }, timeoutMs || 30000);
    function reply(status, data) {
        if (finished) return;
        finished = true;
        E.clearTimeout(guard);
        later(function () { cb(status, data); });
    }
    function done(err, data) {
        if (err) reply(err.status || 500, errBody(err));
        else reply(200, data);
    }
    var handle = {
        abort: function () {
            finished = true;
            E.clearTimeout(guard);
            if (inner && inner.abort) inner.abort();
        }
    };
    try {
        inner = route(method, parseQuery(path), body || {}, done);
    } catch (e) {
        if (e instanceof BackendError) done(e);
        else {
            E.log("direct: " + method + " " + path + " failed: " + e);
            reply(500, { error: "internal" });
        }
    }
    return handle;
}

function needSignIn() {
    if (!token) throw new BackendError(409, "signed_out");
}

// Profile card (D6), same shape as the relay's Bridge.user_profile: name, avatar, bio,
// roles in the guild (capped), mutual guilds (capped), presence when known.
function userProfile(uid, gid) {
    var u = users[uid];
    if (!u) throw new BackendError(404, "unknown_user");
    var name = displayName(u) || u.username || "?";
    var member = gid && gid !== DM_GUILD ? memberOf(gid, uid) : null;
    var roles = [];
    if (member && member.roles && guilds[gid]) {
        for (var i = 0; i < member.roles.length; i++) {
            var r = guilds[gid].roles[member.roles[i]];
            if (r && r.name !== "@everyone") {
                var hex = r.color ? r.color.toString(16) : "";
                while (hex.length < 6) hex = "0" + hex;
                roles.push({ id: String(member.roles[i]), name: r.name,
                             color: r.color ? "#" + hex : null });
            }
        }
        roles.sort(function (a, b) { return a.name.toLowerCase() < b.name.toLowerCase() ? -1 : 1; });
        roles = roles.slice(0, 12);
    }
    var mutual = [];
    for (var g in guilds) {
        if (own(guilds, g) && !guilds[g].unavailable && memberOf(g, uid))
            mutual.push({ id: g, name: guilds[g].name || "?" });
        if (mutual.length >= 10) break;
    }
    return {
        id: String(uid),
        name: name,
        username: u.username || "?",
        avatar: mediaPath(cdnAvatar(u, gid, member), 80, true),
        bio: "",                       // direct mode has no profile endpoint cached; the relay has the bio
        bot: !!u.bot,
        status: null,                  // presences aren't tracked per user here; the relay has them
        roles: roles,
        mutual: mutual,
        guild: gid ? String(gid) : null
    };
}

function route(method, p, body, done) {
    var q = p.q;
    var key = method + " " + p.path;
    switch (key) {
    case "GET /health":
        done(null, { ok: true, app: "symrelay", version: VERSION, auth_required: false, authed: true,
                     ready: ready, stopped: gw.halted, me: meInfo(), epoch: hub.epoch, seq: hub.seq, direct: true });
        return null;
    case "GET /bootstrap":
        // After a 1009 the gateway waits for the app: launch or resync tries once more.
        if (token && gw.halted && gw.state === "idle") gwConnect();
        if (token && !everReady) {
            // Launch: answer once the gateway's first READY is in (or give up waiting),
            // so the phone gets the real server list instead of an empty one.
            var w = { cb: function () { done(null, bootstrapData()); }, timer: null };
            w.timer = E.setTimeout(function () {
                var i = bootWaiters.indexOf(w);
                if (i >= 0) { bootWaiters.splice(i, 1); w.cb(); }
            }, READY_WAIT);
            bootWaiters.push(w);
            if (gw.state === "idle") gwConnect();
            return { abort: function () {
                var i = bootWaiters.indexOf(w);
                if (i >= 0) bootWaiters.splice(i, 1);
                E.clearTimeout(w.timer);
            } };
        }
        done(null, bootstrapData());
        return null;
    case "GET /guilds":
        done(null, { guilds: guildList() });
        return null;
    case "GET /channels":
        var gid = intParam(q.guild);
        if (gid === null) throw new BackendError(400, "missing_param", "guild");
        done(null, { guild: gid, channels: channelList(gid) });
        return null;
    case "GET /messages":
        var cid = intParam(q.channel);
        if (cid === null) throw new BackendError(400, "missing_param", "channel");
        var after = intParam(q.after), before = intParam(q.before);
        if (!after && !before) subscribeChannel(cid);
        messages(cid, after, before, parseInt(q.limit, 10) || 50, function (err, res) {
            if (err) return done(err);
            res.channel = cid;
            done(null, res);
        });
        return null;
    case "GET /thread/messages":
        // Same shape as /messages, addressed to a thread id (kept as its own route so
        // both modes answer the same paths).
        var tcid = intParam(q.channel);
        if (tcid === null) throw new BackendError(400, "missing_param", "channel");
        var taf = intParam(q.after), tbef = intParam(q.before);
        if (!taf && !tbef) subscribeChannel(tcid);
        messages(tcid, taf, tbef, parseInt(q.limit, 10) || 50, function (err, res) {
            if (err) return done(err);
            res.channel = tcid;
            done(null, res);
        });
        return null;
    case "GET /threads":
        needSignIn();
        var twait = readBucket.take();
        if (twait) {
            var te = new BackendError(429, "rate_limited");
            te.retryAfter = twait;
            return done(te);
        }
        var tgid = intParam(q.guild), tpar = intParam(q.channel);
        if (tgid === null && tpar === null) throw new BackendError(400, "missing_param", "guild or channel");
        if (tpar !== null) {
            if (!channelInfo(tpar)) throw new BackendError(404, "unknown_channel");
            var tpath = (q.archived === "1" || q.archived === "true")
                ? "/channels/" + tpar + "/threads/archived/public?limit=50"
                : "/channels/" + tpar + "/threads/active";
            api("GET", tpath, null, function (err, data) {
                if (err) return done(err);
                var rows = [], ts = (data && data.threads) || [];
                for (var i = 0; i < ts.length; i++) { rememberThread(ts[i]); var r = threadRow(ts[i]); if (r) rows.push(r); }
                done(null, { channel: tpar, threads: rows });
            });
        } else {
            api("GET", "/guilds/" + tgid + "/threads/active", null, function (err, data) {
                if (err) return done(err);
                var rows2 = [], ts2 = (data && data.threads) || [];
                for (var j = 0; j < ts2.length; j++) {
                    rememberThread(ts2[j]);
                    var r2 = threadRow(ts2[j]);
                    if (r2 && !r2.archived) rows2.push(r2);   // channel-list rows: active threads only
                }
                done(null, { guild: tgid, threads: rows2 });
            });
        }
        return null;
    case "GET /attachment":
        // Direct mode has no relay to proxy the bytes: answer with the attachment's own
        // CDN URL (allow-listed in native saveAttachment) and let the phone download it.
        // Deliberate mode difference, documented in docs/DIRECT-MODE.md.
        needSignIn();
        var acid = intParam(q.channel), amsg = intParam(q.msg);
        if (acid === null || amsg === null) throw new BackendError(400, "missing_param", "channel or msg");
        var aidx = intParam(q.idx) || 0;
        var await_ = readBucket.take();
        if (await_) {
            var ae = new BackendError(429, "rate_limited");
            ae.retryAfter = await_;
            return done(ae);
        }
        if (!channelInfo(acid)) throw new BackendError(404, "unknown_channel");
        var am = store.get(acid, amsg);
        var aatts = (am && am.attachments) || [];
        if (aidx < 0 || aidx >= aatts.length) throw new BackendError(404, "unknown_attachment");
        var aa = aatts[aidx];
        if (!aa.url || !/^https:\/\/cdn\.discordapp\.com\//.test(aa.url))
            throw new BackendError(400, "bad_url", "only Discord CDN attachment URLs are downloadable");
        if ((aa.size || 0) > 25 * 1024 * 1024) throw new BackendError(413, "too_big", "max 25 MiB");
        done(null, { channel: acid, msg: amsg, idx: aidx, url: aa.url,
                     name: aa.name || "file", size: aa.size || 0,
                     content_type: "application/octet-stream" });
        return null;
    case "GET /search":
        // D6: message search over the local cache (relay mode asks Discord's search API;
        // direct mode has no search endpoint cached, so it searches what it has —
        // a deliberate difference, documented in docs/DIRECT-MODE.md).
        // Own bucket, mirroring Relay.search_bucket: 1 per 2 s, no burst.
        needSignIn();
        var swait = searchBucket.take();
        if (swait) {
            var se = new BackendError(429, "rate_limited");
            se.retryAfter = swait;
            return done(se);
        }
        var sq = String(q.q || "").replace(/\s+/g, " ").replace(/^\s+|\s+$/g, "").substring(0, 80);
        if (!sq) throw new BackendError(400, "missing_param", "q");
        var scid = intParam(q.channel), sgid = intParam(q.guild), saud = intParam(q.author);
        if (scid === null && sgid === null) throw new BackendError(400, "missing_param", "channel or guild");
        var sscope = {};
        if (scid !== null) {
            if (!channelInfo(scid)) throw new BackendError(404, "unknown_channel");
            sscope.channel = scid;
        } else sscope.guild = sgid;
        var shas = q.has ? String(q.has).substring(0, 40) : null;
        if (shas && !/^[a-z0-9:_-]+$/.test(shas)) throw new BackendError(400, "bad_param", "has");
        var soff = Math.max(0, intParam(q.cursor) ? parseInt(q.cursor, 10) : 0);
        var slq = sq.toLowerCase();
        var hits = [];
        for (var c in store.chans) {
            if (!own(store.chans, c)) continue;
            if (scid !== null && c !== scid) continue;
            if (sgid !== null) {
                var ci = channelInfo(c);
                if (!ci || String(ci.guild) !== sgid) continue;
            }
            var msgs = store.chans[c];
            for (var mi = 0; mi < msgs.length; mi++) {
                var m = msgs[mi];
                if (slq && (m.text || "").toLowerCase().indexOf(slq) < 0) continue;
                if (saud !== null && String(m.author.id) !== saud) continue;
                hits.push(m);
            }
        }
        hits.sort(function (a, b) { return sfCmp(b.id, a.id); });
        var stotal = hits.length;
        var spage = hits.slice(soff, soff + 25);
        var sres = { q: sq };
        for (var sk in sscope) sres[sk] = sscope[sk];
        sres.messages = spage;
        sres.total = stotal;
        sres.next = (soff + spage.length < stotal) ? soff + spage.length : null;
        done(null, sres);
        return null;
    case "GET /user":
        // D6: profile card, same shape as the relay's Bridge.user_profile. Read-rate-limited.
        needSignIn();
        var uwait = readBucket.take();
        if (uwait) {
            var ue = new BackendError(429, "rate_limited");
            ue.retryAfter = uwait;
            return done(ue);
        }
        var uid = intParam(q.id);
        if (uid === null) throw new BackendError(400, "missing_param", "id");
        done(null, userProfile(uid, intParam(q.guild)));
        return null;
    case "POST /dm/open":
        // D6: create/open a DM with a user. Counts against the send bucket like the relay.
        needSignIn();
        var dwait = bucket.take();
        if (dwait) {
            var de = new BackendError(429, "rate_limited");
            de.retryAfter = dwait;
            return done(de);
        }
        var duid = intParam(body ? body.user : null);
        if (duid === null) throw new BackendError(400, "missing_param", "user");
        api("POST", "/users/@me/channels", { recipient_id: duid }, function (err, data) {
            if (err) return done(err);
            addChannel(data);
            var row = chanInfo(channels[String(data.id)]);
            var st = unreadState(String(data.id), row.last_message_id, row.acked_id);
            delete row.last_message_id;
            delete row.acked_id;
            for (var k in st) row[k] = st[k];
            done(null, { channel: row });
        });
        return null;
    case "GET /settings/mutes":
        // D7: synced mutes. READY_SUPPLEMENTAL's user_guild_settings are dropped in wire.c
        // (memory), so fetch per-guild REST settings — capped at 30 guilds, read-limited.
        needSignIn();
        var mw = readBucket.take();
        if (mw) {
            var me_ = new BackendError(429, "rate_limited");
            me_.retryAfter = mw;
            return done(me_);
        }
        var gids = [];
        for (var g in guilds)
            if (own(guilds, g) && !guilds[g].unavailable && gids.length < 30) gids.push(g);
        var mout = { guilds: {}, channels: {} };
        var mleft = gids.length;
        if (!mleft) { done(null, mout); return null; }
        for (var gi = 0; gi < gids.length; gi++) {
            (function (gid) {
                api("GET", "/users/@me/guilds/" + gid + "/settings", null, function (err, data) {
                    if (!err && data) {
                        if (data.muted)
                            mout.guilds[gid] = { muted: true,
                                until: data.mute_config && data.mute_config.end_time ? String(data.mute_config.end_time) : null };
                        var ovs = data.channel_overrides || [];
                        for (var i = 0; i < ovs.length; i++)
                            if (ovs[i] && ovs[i].muted)
                                mout.channels[String(ovs[i].channel_id)] = { muted: true,
                                    until: ovs[i].mute_config && ovs[i].mute_config.end_time ? String(ovs[i].mute_config.end_time) : null };
                    }
                    if (--mleft === 0) done(null, mout);
                });
            })(gids[gi]);
        }
        return null;
    case "POST /settings/mute":
        // D7: write a mute to Discord. PATCH user-guild-settings (guild) or its
        // channel_overrides (channel). A write, so it uses the send bucket.
        needSignIn();
        var bw = bucket.take();
        if (bw) {
            var be = new BackendError(429, "rate_limited");
            be.retryAfter = bw;
            return done(be);
        }
        var bkind = body && body.kind === "channel" ? "channel" : (body && body.kind === "guild" ? "guild" : null);
        var bid = intParam(body ? body.id : null);
        if (!bkind || bid === null) throw new BackendError(400, "missing_param", "kind or id");
        var bgid = intParam(body ? body.guild : null);
        if (bkind === "channel") {
            if (!channelInfo(bid)) throw new BackendError(404, "unknown_channel");
            bgid = channels[bid].guild;
        } else {
            bgid = bid;   // guild mute: the guild is the id
        }
        var mbody = bkind === "guild" ? { muted: !!(body && body.on) }
                                      : { channel_overrides: [{ channel_id: bid, muted: !!(body && body.on) }] };
        api("PATCH", "/users/@me/guilds/" + bgid + "/settings", mbody, function (err) {
            if (err) return done(err);
            done(null, { kind: bkind, id: bid, muted: !!(body && body.on) });
        });
        return null;
    case "GET /forum":
        needSignIn();
        var fcid = intParam(q.channel);
        if (fcid === null) throw new BackendError(400, "missing_param", "channel");
        var finfo = channelInfo(fcid);
        if (!finfo || finfo.kind !== "forum") throw new BackendError(404, "unknown_channel");
        var fwait = readBucket.take();
        if (fwait) {
            var fe = new BackendError(429, "rate_limited");
            fe.retryAfter = fwait;
            return done(fe);
        }
        var foff = parseInt(q.cursor, 10) || 0;
        var fqs = "?sort_order=" + (q.sort === "1" ? "1" : "0") + "&limit=25&offset=" + foff;
        if (q.tag) fqs += "&tags=" + encodeURIComponent(String(q.tag));
        api("GET", "/channels/" + fcid + "/threads/search" + fqs, null, function (err, data) {
            if (err) return done(err);
            var fch = channels[fcid] || {};
            var names = {}, at = fch.available_tags || [], tags = [];
            for (var i = 0; i < at.length; i++) {
                names[String(at[i].id)] = String(at[i].name || at[i].id);
                tags.push({ id: String(at[i].id), name: String(at[i].name || at[i].id) });
            }
            var posts = [], ts = (data && data.threads) || [];
            for (var j = 0; j < ts.length; j++) { rememberThread(ts[j]); var p = threadRow(ts[j], names, true); if (p) posts.push(p); }
            var more = !!(data && data.has_more);
            done(null, { channel: fcid, tags: tags, posts: posts,
                         more: more, next: more ? foff + ts.length : null });
        });
        return null;
    case "POST /messages":
        needSignIn();
        var ch = intParam(body.channel);
        if (ch === null) throw new BackendError(400, "missing_param", "channel");
        send(ch, String(body.content || ""), body.nonce ? clip(String(body.nonce), 25) : null,
             intParam(body.reply_to), function (err, msg) {
            if (err) return done(err);
            done(null, { message: msg });
        });
        return null;
    case "POST /upload":
        needSignIn();
        var uc = intParam(body.channel);
        if (uc === null) throw new BackendError(400, "missing_param", "channel");
        sendPhoto(uc, String(body.content || ""), body.nonce ? clip(String(body.nonce), 25) : null,
                  intParam(body.reply_to), String(body.path || ""), function (err, msg) {
            if (err) return done(err);
            done(null, { message: msg });
        });
        return null;
    case "POST /voice":
        needSignIn();
        var vc = intParam(body.channel);
        if (vc === null) throw new BackendError(400, "missing_param", "channel");
        sendVoice(vc, body.nonce ? clip(String(body.nonce), 25) : null, intParam(body.reply_to),
                  String(body.path || ""), function (err, msg) {
            if (err) return done(err);
            done(null, { message: msg });
        });
        return null;
    case "POST /edit":
        needSignIn();
        var ec = intParam(body.channel), em = intParam(body.message);
        if (ec === null || em === null) throw new BackendError(400, "missing_param", ec === null ? "channel" : "message");
        editMessage(ec, em, String(body.content || ""), function (err, msg) {
            if (err) return done(err);
            done(null, { message: msg });
        });
        return null;
    case "POST /delete":
        needSignIn();
        var dc = intParam(body.channel), dm = intParam(body.message);
        if (dc === null || dm === null) throw new BackendError(400, "missing_param", dc === null ? "channel" : "message");
        deleteMessage(dc, dm, function (err) { done(err, err ? null : { ok: true }); });
        return null;
    case "POST /forward":
        needSignIn();
        var fc = intParam(body.channel), fm = intParam(body.message), ft = intParam(body.to);
        if (fc === null) throw new BackendError(400, "missing_param", "channel");
        if (fm === null) throw new BackendError(400, "missing_param", "message");
        if (ft === null) throw new BackendError(400, "missing_param", "to");
        forward(fc, fm, ft, body.nonce ? clip(String(body.nonce), 25) : null, function (err, msg) {
            done(err, err ? null : { message: msg });
        });
        return null;
    case "POST /thread/new":
        needSignIn();
        var nc = intParam(body.channel);
        if (nc === null) throw new BackendError(400, "missing_param", "channel");
        newThread(nc, body.name, body.content, intParam(body.message), body.tag ? String(body.tag) : null,
                  body.nonce ? clip(String(body.nonce), 25) : null, function (err, row) {
            done(err, err ? null : { thread: row });
        });
        return null;
    case "POST /react":
        needSignIn();
        var rc2 = intParam(body.channel), rm = intParam(body.message);
        if (rc2 === null || rm === null) throw new BackendError(400, "missing_param", rc2 === null ? "channel" : "message");
        react(rc2, rm, clip(String(body.emoji || ""), 80), body.on !== false, function (err) {
            done(err, err ? null : { ok: true });
        });
        return null;
    case "POST /status":
        needSignIn();
        setStatus(clip(String(body.status || ""), 16), function (err, st) {
            done(err, err ? null : { status: st });
        });
        return null;
    case "GET /mentions":
        needSignIn();
        mentions(intParam(q.before), parseInt(q.limit, 10) || 25, done);
        return null;
    case "GET /pins":
        needSignIn();
        var pc = intParam(q.channel);
        if (pc === null) throw new BackendError(400, "missing_param", "channel");
        pins(pc, done);
        return null;
    case "GET /emojis":
        needSignIn();
        var ec = intParam(q.channel);
        if (ec === null) throw new BackendError(400, "missing_param", "channel");
        serverEmojis(ec, done);
        return null;
    case "GET /gifs":
        needSignIn();
        gifs(q.q, done);
        return null;
    case "POST /typing":
        needSignIn();
        typing(intParam(body.channel), function (err) { done(err, err ? null : { ok: true }); });
        return null;
    case "POST /read":
        var rc = intParam(body.channel);
        if (rc === null) throw new BackendError(400, "missing_param", "channel");
        var st = markRead(rc, intParam(body.message_id));
        done(null, { channel: rc, unread: st.unread, mentions: st.mentions, has_unread: st.has_unread });
        return null;
    case "POST /unread-from":
        var uc = intParam(body.channel);
        if (uc === null) throw new BackendError(400, "missing_param", "channel");
        var us = markUnread(uc, intParam(body.message_id));
        done(null, { channel: uc, unread: us.unread, mentions: us.mentions, has_unread: us.has_unread });
        return null;
    case "GET /events":
        var t = parseFloat(q.timeout);
        t = isNaN(t) ? 25 : Math.max(0, Math.min(30, t));
        if (q.channel && isSnowflake(q.channel)) subscribeChannel(q.channel);
        return hub.wait(parseInt(q.since, 10) || 0, q.epoch || null, q.channel || null, t * 1000,
                        function (res) { done(null, res); });
    case "GET /login":
        done(null, loginStatus());
        return null;
    case "POST /login/qr":
        if (token) throw new BackendError(409, "already_signed_in");
        qrStart();
        done(null, loginStatus());
        return null;
    case "POST /login/token":
        var tk = String(body.token || "").replace(/^\s+/, "").replace(/\s+$/, "");
        if (!looksLikeToken(tk)) throw new BackendError(400, "bad_token", "That doesn't look like a Discord token.");
        qr.serial++;             // a QR ticket POST still in flight must not undo this
        qrStop();
        qrSet("done");
        signIn(tk);
        done(null, loginStatus());
        return null;
    case "POST /logout":
        if (body.confirm !== "yes") throw new BackendError(400, "confirm_required", 'send {"confirm":"yes"}');
        qr.serial++;             // and a pending QR sign-in must not sign us back in
        qrStop();
        qrSet("idle");
        signOut(true);
        done(null, loginStatus());
        return null;
    }
    throw new BackendError(404, "not_found");
}

function loginStatus() {
    return { signed_in: !!token, ready: ready, user: token && me ? displayName(me) : null, qr: qrPublic() };
}
