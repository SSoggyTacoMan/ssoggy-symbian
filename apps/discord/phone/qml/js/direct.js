.pragma library
// Direct mode: the relay, running inside the app (docs/DIRECT-MODE.md).
//
// Client.qml talks to this exactly as it talks to the relay: request(method, path,
// body, cb) with the paths and JSON shapes of docs/PROTOCOL.md. Behind it this file
// does what relay/symrelay does: a Discord gateway session as your own account,
// a message cache with read markers, the numbered event log the long-poll reads,
// the send limiter and nonce de-duplication, and the same text/HTML rendering.
// Each section names the relay module it follows; keep the two in step.
//
// Everything platform-specific comes in through init(env) (DirectBackend.qml builds
// it; the Node tests in phone/tests fake it):
//   now() ms, setTimeout(fn, ms) -> handle, clearTimeout(handle), log(text)
//   http(method, url, headers, body|null, cb(status, text, retryAfterHeader))
//   upload(url, headers, fields, fileField, path, cb(status, text, retryAfterHeader))
//            a picture file, shrunk to a JPEG, as multipart/form-data (optional)
//   gw / ra: {open(url, origin), send(text), close(code)}  (DirectSocket; events come
//            back through gwOpened/gwMessage/gwClosed and raOpened/raMessage/raClosed)
//   kvGet(k) -> string|null, kvSet(k, v|null)    (null deletes)
//   randomHex(bytes), setDiscordHeaders(map), setQrText(text)
//   crypto: {prepare(), hasKey(), publicKey(), fingerprint(), decryptB64Url(b64),
//            decryptText(b64), forget()}; prepare() finishes with cryptoDone(ok, why)
//   emoji: the emoji.js module ({LONGEST, TABLE})
//
// Written in ES3-ish JavaScript on purpose (see util.js): no let/const, arrows,
// Object.keys, Function.bind, regex lookbehind, or reserved words as property names.

var VERSION = "direct-1";

var API = "https://discord.com/api/v9";
var GATEWAY = "wss://gateway.discord.gg";
var GATEWAY_QUERY = "/?encoding=json&v=9&compress=zlib-stream";
var ORIGIN = "https://discord.com";
var RA_GATEWAY = "wss://remote-auth-gateway.discord.gg/?v=2";
var RA_TICKET = API + "/users/@me/remote-auth/login";
var QR_PREFIX = "https://discord.com/ra/";

// Browser identity. Discord expects user accounts to look like its own web client.
var CHROME = "142";
var USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 " +
                 "(KHTML, like Gecko) Chrome/" + CHROME + ".0.0.0 Safari/537.36";
// Used only when the live build number can't be fetched (it is looked up once a day).
var FALLBACK_BUILD = 470000;
var CAPABILITIES = 22525;

var MAX_CONTENT = 2000;
var MAX_REACTIONS = 20;        // render.MAX_REACTIONS
var STATUSES = { online: 1, idle: 1, dnd: 1, invisible: 1 };   // core.STATUSES
var MENTIONS_MAX = 50;         // core.MENTIONS_MAX
// render.EMOJI_KEY_RE: name:id for a custom emoji, else the emoji itself (UTF-16 here).
var EMOJI_KEY_RE = /^(?:[A-Za-z0-9_~]{1,32}:\d{1,20}|[#*0-9]?[^\x00-\x7f]{1,32})$/;
var NONCE_TTL = 600000;        // ms a send nonce is remembered (core.NONCE_TTL)
var SEND_BURST = 4;            // ratelimit.TokenBucket defaults (config.py)
var SEND_INTERVAL = 1500;
var HUB_MAX = 1000;            // hub.Hub log length (the relay keeps 2000)
var KEEP_PER_CHANNEL = 150;    // store.KEEP_PER_CHANNEL is 500 on the relay
var CACHED_CHANNELS = 40;      // channels with cached messages (LRU), phone memory
var DM_GUILD = "0";
var DM_LIMIT = 40;
var READY_WAIT = 18000;        // /bootstrap waits this long for the first READY

var MENTION_COLOR = "#c9cdfb";
var CODE_COLOR = "#e8a87c";
var LINK_COLOR = "#00a8fc";
var DIM_COLOR = "#949ba4";

var P_ADMIN = 8;
var P_VIEW = 1024;
var P_HISTORY = 65536;
var P_ALL = 4294967295;

var E = null;

// The rest of direct mode, one part per concern. They share this file's scope.
Qt.include("direct/helpers.js");
Qt.include("direct/render.js");
Qt.include("direct/store.js");
Qt.include("direct/discord.js");
Qt.include("direct/core.js");
Qt.include("direct/rest.js");
Qt.include("direct/gateway.js");
Qt.include("direct/account.js");
Qt.include("direct/routes.js");

// ==========================================================================
// Start-up
// ==========================================================================

function init(env) {
    E = env;
    var gen = ++sessionGen;
    // .pragma library state outlives DirectBackend.qml: start clean after a mode switch.
    gw.state = "idle";
    gw.sessionId = null;
    gw.seq = null;
    gw.halted = "";
    qr.open = false;
    qr.state = "idle";
    ready = false;
    everReady = false;
    me = null;
    guilds = {};
    channels = {};
    store.chans = {};
    store.lru = [];
    resetSession();
    hub.epoch = nextEpoch();
    hub.log = [];
    bucket.updated = now();
    launchId = "";
    heartbeatSessionId = "";
    superProps = "";
    E.setDiscordHeaders(browserHeaders());
    store.loadRead();
    token = E.kvGet("token") || "";
    applyIdentity();
    loadBuildNumber(function () {
        if (gen !== sessionGen) return;    // direct mode was left while this was in flight
        applyIdentity();
        if (token && !gw.halted) gwConnect();  // /bootstrap may have already connected and halted
    });
}

// Leaving direct mode (switched to relay mode in settings): drop the sessions.
function shutdown() {
    sessionGen++;
    historyFetches = [];
    qr.serial++;               // a pending QR ticket exchange belongs to the old session
    gwStop();
    qrStop();
    if (qr.state === "preparing") qrSet("idle");  // a late keygen must not start QR sign-in
}
