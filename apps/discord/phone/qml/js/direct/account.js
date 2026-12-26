// Part of direct.js (Qt.include'd there; one shared scope).

// ==========================================================================
// Account: token on the phone (direct mode's accepted trade-off), sign-in, sign-out
// ==========================================================================

var bootWaiters = [];

function flushBootstrapWaiters() {
    var w = bootWaiters;
    bootWaiters = [];
    for (var i = 0; i < w.length; i++) {
        E.clearTimeout(w[i].timer);
        w[i].cb();
    }
}

function looksLikeToken(t) {
    var parts = t.split(".");
    return parts.length === 3 && parts[0] !== "" && parts[1] !== "" && parts[2] !== "" &&
           t.length >= 50 && t.indexOf(" ") < 0;
}

function saveToken(t) {
    token = t;
    E.kvSet("token", t);
}

function signIn(t) {
    t = String(t).replace(/^\s+/, "").replace(/\s+$/, "");
    gwStop();
    sessionGen++;
    saveToken(t);
    me = null;
    users = {};
    guilds = {};
    channels = {};
    acked = {};
    members = {};
    membersCount = 0;
    subscribed = {};
    everReady = false;
    ready = false;
    ackToken = null;
    store.reset();          // the old account's cache and read markers are not ours
    resetSession();
    hub.reset();            // stale cursors must reset, not see the old account's events
    hub.publish("tree", {});
    gwConnect();
}

function signOut(revoke) {
    var old = token;
    gwStop();
    sessionGen++;
    if (revoke && old) {
        // Invalidate the token at Discord too: it was stored on this phone.
        var headers = { "Authorization": old, "Content-Type": "application/json" };
        if (superProps || applyIdentity()) headers["X-Super-Properties"] = superProps;
        E.http("POST", API + "/auth/logout", headers,
               JSON.stringify({ provider: null, voip_provider: null }), function () {});
    }
    token = "";
    E.kvSet("token", null);
    E.kvSet("account_id", null);
    me = null;
    myStatus = "online";
    users = {};
    guilds = {};
    channels = {};
    acked = {};
    members = {};
    membersCount = 0;
    subscribed = {};
    everReady = false;
    ready = false;
    store.reset();
    resetSession();
    hub.reset();            // no private messages from the ended session can be replayed
    flushBootstrapWaiters();
    hub.publish("status", { ready: false });
    hub.publish("tree", {});
}

// Discord said 401 / 4004: the token is dead (password change, "log out all devices",
// ban). Like the relay, delete it rather than keep retrying.
function tokenRejected(reason) {
    if (!token) return;
    E.log("direct: signing out: " + reason);
    signOut(false);
    // Not "done": a rejected token must leave the login page usable, with the reason.
    qrSet("failed", { error: reason });
}

// ==========================================================================
// QR sign-in (relay/symrelay/remote_auth.py), with the key made on the phone
// ==========================================================================

var qr = {
    state: "idle",            // idle | preparing | starting | qr | scanned | done | expired | cancelled | failed
    serial: 0,
    url: "",
    user: null,
    error: "",
    expiresAt: 0,
    beat: null,
    open: false
};

function qrSet(state, extra) {
    qr.state = state;
    if (state !== "qr") { qr.url = ""; E.setQrText(""); }
    if (extra && extra.error !== undefined) qr.error = extra.error;
    E.log("direct: QR sign-in: " + state);
}

function qrRunning() {
    return qr.state === "preparing" || qr.state === "starting" || qr.state === "qr" || qr.state === "scanned";
}

function qrPublic() {
    var out = { state: qr.state, serial: qr.serial };
    if (qr.user) out.user = qr.user.name;
    if (qr.error) out.error = qr.error;
    if (qr.state === "qr") out.expires_in = Math.max(0, Math.floor((qr.expiresAt - now()) / 1000));
    return out;
}

function qrStart() {
    if (qrRunning()) return;
    qr.serial++;
    qr.user = null;
    qr.error = "";
    if (!E.crypto.hasKey()) {
        // RSA-2048 keygen takes tens of seconds on an N8 (on a worker thread).
        qrSet("preparing");
        E.crypto.prepare();
        return;
    }
    qrConnect();
}

// native.raReady / raFailed, from DirectBackend.qml
function cryptoDone(ok, why) {
    if (qr.state !== "preparing") return;
    if (!ok) return qrSet("failed", { error: "Couldn't make a sign-in key (" + (why || "?") + ")." });
    qrConnect();
}

function qrConnect() {
    qrSet("starting");
    qr.open = true;
    E.ra.open(RA_GATEWAY, ORIGIN);
}

function qrStop() {
    if (qr.beat) E.clearTimeout(qr.beat);
    qr.beat = null;
    if (qr.open) E.ra.close(1000);
    qr.open = false;
}

function qrBeat() {
    qr.beat = E.setTimeout(function () {
        if (!qr.open) return;
        E.ra.send('{"op":"heartbeat"}');
        qrBeat();
    }, qr.interval);
}

function raOpened() {}

function raMessage(text) {
    if (!qr.open) return;          // a frame queued after sign-in ended or mode changed
    var msg;
    try { msg = JSON.parse(text); } catch (e) { return; }
    var c = E.crypto;
    if (msg.op === "hello") {
        qr.expiresAt = now() + (msg.timeout_ms || 120000);
        qr.interval = Math.floor((msg.heartbeat_interval || 41250) * 0.9);
        qrBeat();
        E.ra.send(JSON.stringify({ op: "init", encoded_public_key: c.publicKey() }));
    } else if (msg.op === "nonce_proof") {
        var proof = c.decryptB64Url(msg.encrypted_nonce || "");
        if (!proof) return qrFail("Sign-in handshake failed; try again.");
        E.ra.send(JSON.stringify({ op: "nonce_proof", nonce: proof }));
    } else if (msg.op === "pending_remote_init") {
        if (msg.fingerprint !== c.fingerprint()) return qrFail("Discord echoed a different key; try again.");
        qr.url = QR_PREFIX + msg.fingerprint;
        E.setQrText(qr.url);
        qr.state = "qr";
        E.log("direct: QR sign-in: qr");
    } else if (msg.op === "pending_ticket") {
        var payload = c.decryptText(msg.encrypted_user_payload || "");
        var parts = payload.split(":");
        if (parts.length >= 4)
            qr.user = { id: parts[0], discriminator: parts[1], avatar: parts[2] === "0" ? null : parts[2],
                        name: parts.slice(3).join(":") };
        qrSet("scanned");
    } else if (msg.op === "pending_login") {
        qrExchange(msg.ticket || "");
    } else if (msg.op === "cancel") {
        qrStop();
        qrSet("cancelled");
    }
}

function qrExchange(ticket) {
    if (!superProps && !applyIdentity())
        return qrFail("Secure randomness is not ready. Try signing in again.");
    var serial = qr.serial;
    E.http("POST", RA_TICKET, { "Content-Type": "application/json", "X-Super-Properties": superProps },
           JSON.stringify({ ticket: ticket }), function (status, text) {
        if (qr.serial !== serial) return;
        var d = null;
        try { d = JSON.parse(text); } catch (e) {}
        qrStop();
        if (status !== 200 || !d || !d.encrypted_token) {
            if (d && d.captcha_key)
                return qrSet("failed", { error: "Discord asked for a captcha. Sign in with a token instead (menu)." });
            return qrSet("failed", { error: "Discord refused the login (HTTP " + status + ")." });
        }
        var t = E.crypto.decryptText(d.encrypted_token);
        if (!t) return qrSet("failed", { error: "Couldn't read the token Discord sent." });
        E.crypto.forget();
        qrSet("done");
        signIn(t);
    });
}

function qrFail(why) {
    qrStop();
    qrSet("failed", { error: why });
}

function raClosed(code, reason) {
    var wasOpen = qr.open;
    qr.open = false;
    if (qr.beat) E.clearTimeout(qr.beat);
    qr.beat = null;
    if (!wasOpen) return;
    if (qr.state === "qr" || qr.state === "starting" || qr.state === "scanned") {
        if (code === -1) qrSet("failed", { error: "Couldn't reach Discord's login service (" + reason + ")." });
        else qrSet("expired", { error: code === 1000 || code === 4003 ? "" : "closed " + code });
    }
}
