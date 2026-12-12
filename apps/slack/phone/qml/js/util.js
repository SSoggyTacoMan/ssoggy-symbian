.pragma library
// Pure helpers. Written in ES3-ish JavaScript on purpose: Qt 4.7/4.8's
// JavaScriptCore is old, so no let/const, arrows, template strings or Object.keys.
//
// Slack message ids are timestamps as strings ("1700000000.000100"). They stay strings:
// qreal is a 32-bit float on Symbian/ARM, and even a JS double can't hold every ts exactly.
// tsCmp() orders them; tsSec() is for clocks and day labels only.

var GROUP_SECONDS = 5 * 60;
var MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
var DAYS = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];

function trim(s) {
    return String(s).replace(/^\s+|\s+$/g, "");
}

function pad2(n) {
    return n < 10 ? "0" + n : "" + n;
}

// "1700000000.000100" -> 1700000000 (seconds; enough for clocks and days).
function tsSec(ts) {
    var s = String(ts || "0");
    var dot = s.indexOf(".");
    return parseInt(dot >= 0 ? s.substring(0, dot) : s, 10) || 0;
}

// Compare two Slack timestamps exactly: integer part, then the fraction, as numbers.
function tsCmp(a, b) {
    a = String(a || "0").split(".");
    b = String(b || "0").split(".");
    var ai = a[0].replace(/^0+/, ""), bi = b[0].replace(/^0+/, "");
    if (ai.length !== bi.length) return ai.length < bi.length ? -1 : 1;
    if (ai !== bi) return ai < bi ? -1 : 1;
    var af = (a[1] || "") + "000000", bf = (b[1] || "") + "000000";
    var n = Math.max(af.length, bf.length);
    while (af.length < n) af += "0";
    while (bf.length < n) bf += "0";
    return af === bf ? 0 : (af < bf ? -1 : 1);
}

function dayKey(ts) {
    var d = new Date(tsSec(ts) * 1000);
    return d.getFullYear() + "-" + d.getMonth() + "-" + d.getDate();
}

function nowSec() { return Math.floor(new Date().getTime() / 1000); }

// Slack's day dividers: "Today", "Yesterday", "Monday, 7 December" (this year), "7 Dec 2025".
function dayLabel(ts) {
    var now = nowSec();
    var k = dayKey(ts);
    if (k === dayKey(now)) return "Today";
    if (k === dayKey(now - 86400)) return "Yesterday";
    var d = new Date(tsSec(ts) * 1000);
    if (d.getFullYear() === new Date().getFullYear())
        return DAYS[d.getDay()] + ", " + d.getDate() + " " + MONTHS[d.getMonth()];
    return d.getDate() + " " + MONTHS[d.getMonth()] + " " + d.getFullYear();
}

function clock(ts) {
    var d = new Date(tsSec(ts) * 1000);
    return pad2(d.getHours()) + ":" + pad2(d.getMinutes());
}

function fullTime(ts) {
    var d = new Date(tsSec(ts) * 1000);
    return DAYS[d.getDay()] + " " + d.getDate() + " " + MONTHS[d.getMonth()] + " " + d.getFullYear() + " at " + clock(ts);
}

// List rows (DMs, activity): a clock today, "Yesterday", a weekday this week, else a date.
function shortTime(ts) {
    if (!ts || ts === "0") return "";
    var s = tsSec(ts), now = nowSec();
    var k = dayKey(s);
    if (k === dayKey(now)) return clock(ts);
    if (k === dayKey(now - 86400)) return "Yesterday";
    var d = new Date(s * 1000);
    if (now - s < 6 * 86400) return DAYS[d.getDay()].substring(0, 3);
    return d.getDate() + " " + MONTHS[d.getMonth()];
}

// "just now", "5m ago", "2h ago", "3d ago" (thread rows).
function ago(ts) {
    var dt = nowSec() - tsSec(ts);
    if (dt < 60) return "just now";
    if (dt < 3600) return Math.floor(dt / 60) + "m ago";
    if (dt < 86400) return Math.floor(dt / 3600) + "h ago";
    if (dt < 7 * 86400) return Math.floor(dt / 86400) + "d ago";
    return shortTime(ts);
}

function humanSize(bytes) {
    if (!bytes) return "";
    if (bytes < 1024) return bytes + " B";
    if (bytes < 1048576) return Math.round(bytes / 1024) + " KB";
    return (Math.round(bytes / 104857.6) / 10) + " MB";
}

// "E:/Images/a.jpg" (or a Unix path) -> a file: URL for Image.source.
function fileUrl(path) {
    path = String(path).replace(/\\/g, "/");
    return "file:///" + path.replace(/^\/+/, "");
}

function nonce() {
    return "p" + new Date().getTime() + "" + Math.floor(Math.random() * 1000000);
}

// A relay avatar path at another size: "/avatar?s=32&id=U1&name=A" -> s=72.
// How many people a group DM title names: "Aino, Ville" -> 2, "a, b, c +2" -> 5.
function groupCount(name) {
    name = String(name || "");
    if (name === "") return 0;
    var n = name.split(",").length;
    var more = /\+(\d+)\s*$/.exec(name);
    return more ? n + parseInt(more[1], 10) : n;
}

function sized(path, size) {
    path = String(path || "");
    if (path === "") return "";
    if (/[?&]s=\d+/.test(path)) return path.replace(/([?&]s=)\d+/, "$1" + size);
    return path + (path.indexOf("?") >= 0 ? "&" : "?") + "s=" + size;
}

// Is `cur` a continuation of `prev` (same author, close in time)? Then the
// delegate skips avatar + name, which makes busy channels far more compact.
function grouped(prev, cur) {
    if (!prev || cur.newLine) return false;             // the "New" line starts a fresh group
    if (cur.isSystem || prev.isSystem || cur.quoteText !== "") return false;
    if (prev.authorId !== cur.authorId || prev.app !== cur.app) return false;
    if (prev.threadReplies > 0) return false;           // a thread row ends a group, as in Slack
    if (dayKey(prev.ts) !== dayKey(cur.ts)) return false;
    return tsSec(cur.ts) - tsSec(prev.ts) < GROUP_SECONDS;
}

function dayBreak(prev, cur) {
    if (prev && dayKey(prev.ts) === dayKey(cur.ts)) return "";
    return dayLabel(cur.ts);
}

// Flatten the relay's message JSON into ListModel-safe roles: every role is
// always present with a stable type (never null / undefined, never nested).
function toItem(m) {
    var files = m.files && m.files.length ? m.files : (m.attachments || []);
    var img = null, other = null;
    for (var i = 0; i < files.length; i++) {
        if (!img && files[i].thumb) img = files[i];
        else if (!other && !files[i].thumb) other = files[i];
    }
    var emb = (m.embeds && m.embeds.length) ? m.embeds[0] : null;
    var th = m.thread || null;
    var q = m.quote || null;
    var author = m.author || {};
    return {
        mid: String(m.id),
        ts: String(m.ts || m.id || "0"),
        nonce: m.nonce ? String(m.nonce) : "",
        authorId: String(author.id || ""),
        author: author.name || "?",
        avatar: author.avatar || "",
        bot: !!author.bot,
        app: !!m.app,
        body: m.text || "",
        raw: m.raw || "",                       // your own messages: the text to edit
        bodyHtml: m.html || "",
        edited: !!m.edited,
        mine: !!m.mine,
        hl: !!m.highlight,
        isSystem: !!m.system,
        subtype: m.subtype || "",
        threadTs: m.thread_ts ? String(m.thread_ts) : "",
        broadcast: !!m.broadcast,
        // the "N replies" row under a thread parent
        threadReplies: th ? (th.replies | 0) : 0,
        threadLatest: th && th.latest ? String(th.latest) : "",
        threadUnread: th ? !!th.unread : false,
        threadFollowing: th ? !!th.following : false,
        threadUsers: th && th.users ? th.users.slice(0, 3).join(",") : "",
        // permalink preview card
        quoteAuthor: q ? String(q.author || "") : "",
        quoteText: q ? String(q.text || "") : "",
        quoteWhere: q ? String(q.where || "") : "",
        quoteAvatar: q ? String(q.avatar || "") : "",
        thumb: img ? img.thumb : "",
        full: img ? String(img.full || img.thumb) : "",     // the viewer's 360 px copy
        thumbW: img && img.w ? img.w : 0,
        thumbH: img && img.h ? img.h : 0,
        fileName: other ? String(other.name || "file") : "",
        fileSize: other ? humanSize(other.size) : "",
        moreFiles: files.length > 1 ? files.length - 1 : 0,
        embedTitle: emb && emb.title ? emb.title : "",
        embedText: emb && emb.text ? emb.text : "",
        embedColor: emb && emb.color ? emb.color : "",
        link: m.links && m.links.length ? String(m.links[0]) : "",
        // emoji-only message: up to 3 emoji image paths, newline-joined (roles must be flat)
        jumbo: m.jumbo && m.jumbo.length ? m.jumbo.slice(0, 3).join("\n") : "",
        // workspace emoji named in the text, space-joined: drawn inline from the relay
        customEmoji: m.emoji && m.emoji.length ? " " + m.emoji.join(" ") + " " : "",
        // ListModel roles must be flat: reactions travel as JSON, parsed by the chip row.
        reactions: m.reactions && m.reactions.length ? JSON.stringify(m.reactions) : "",
        grouped: false,
        day: "",
        newLine: false,         // the red "New" divider sits above this message
        sendState: "",          // "", "sending", "queued", "waiting", "failed"
        sendNote: ""
    };
}

function parseReactions(json) {
    if (!json) return [];
    try { return JSON.parse(json) || []; } catch (e) { return []; }
}

// Escape user text for an optimistic (not yet echoed) StyledText message.
function escapeHtml(s) {
    return String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/\n/g, "<br>");
}

// Rank names for the @ / # autocompletion: prefix matches first, then word starts,
// then anywhere; `recent` (ids, most recent first) breaks ties.
function rank(items, query, recent) {
    query = String(query || "").toLowerCase();
    var out = [];
    for (var i = 0; i < items.length; i++) {
        var n = String(items[i].name).toLowerCase();
        var score = -1;
        if (query === "" || n.indexOf(query) === 0) score = 0;
        else if (n.indexOf(" " + query) >= 0 || n.indexOf("-" + query) >= 0 || n.indexOf("_" + query) >= 0) score = 1;
        else if (n.indexOf(query) > 0) score = 2;
        if (score < 0) continue;
        var r = recent ? recent.indexOf(items[i].id) : -1;
        out.push({ item: items[i], score: score * 1000 + (r < 0 ? 999 : r) });
    }
    out.sort(function (a, b) { return a.score - b.score; });
    var res = [];
    for (var j = 0; j < out.length; j++) res.push(out[j].item);
    return res;
}

// One line of a rendered (StyledText) body, for previews: tags dropped, entities decoded.
function snippet(html, max) {
    var t = String(html || "").replace(/<br\s*\/?>/gi, " ").replace(/<[^>]*>/g, "")
        .replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&quot;/g, "\"").replace(/&#39;/g, "'")
        .replace(/&nbsp;/g, " ").replace(/&amp;/g, "&").replace(/\s+/g, " ");
    t = trim(t);
    max = max || 120;
    return t.length > max ? t.substring(0, max - 1) + "…" : t;
}
