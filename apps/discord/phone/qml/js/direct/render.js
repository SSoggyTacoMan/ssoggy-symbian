// Part of direct.js (Qt.include'd there; one shared scope).

// ==========================================================================
// Rendering (relay/symrelay/render.py)
// ==========================================================================

var MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
function pad2(n) { return n < 10 ? "0" + n : "" + n; }

function fmtTs(unix) {          // "%d %b %Y %H:%M", local time
    var d = new Date(unix * 1000);
    if (isNaN(d.getTime())) return String(unix);
    return pad2(d.getDate()) + " " + MONTHS[d.getMonth()] + " " + d.getFullYear() + " " +
           pad2(d.getHours()) + ":" + pad2(d.getMinutes());
}

var emojiMap = null;
function emojiTable() {
    if (emojiMap) return emojiMap;
    emojiMap = {};
    var entries = E.emoji ? E.emoji.TABLE.split("|") : [];
    for (var i = 0; i < entries.length; i++) {
        var e = entries[i];
        var colon = e.indexOf(":");
        if (colon <= 0) continue;
        var cps = e.substring(0, colon).split(".");
        var key = "";
        for (var j = 0; j < cps.length; j++) {
            var cp = parseInt(cps[j], 36);
            if (cp > 0xFFFF) {
                cp -= 0x10000;
                key += String.fromCharCode(0xD800 + (cp >> 10), 0xDC00 + (cp & 0x3FF));
            } else {
                key += String.fromCharCode(cp);
            }
        }
        emojiMap[key] = e.substring(colon) + ":";
    }
    return emojiMap;
}

// Unicode emoji -> :shortcode:, longest match first (Symbian fonts have no emoji).
function demojize(s) {
    if (!/[^\x00-\x7f]/.test(s)) return s;
    var table = emojiTable();
    var longest = E.emoji ? E.emoji.LONGEST : 0;
    s = s.replace(/\uFE0F/g, "");
    var out = "", i = 0;
    while (i < s.length) {
        var c = s.charCodeAt(i);
        var hit = 0;
        if (c >= 0xA9 || s.charCodeAt(i + 1) === 0x20E3) {   // keycaps start with "#*0-9"
            for (var n = Math.min(longest, s.length - i); n > 0; n--) {
                if (own(table, s.substr(i, n))) { hit = n; break; }
            }
        }
        if (hit) {
            out += table[s.substr(i, hit)];
            i += hit;
        } else {
            out += s.charAt(i);
            i++;
        }
    }
    return out;
}

// render.emojize: :shortcode: (as demojize shows it) back to the emoji, for sending.
// The table holds emoji without U+FE0F; add it back where Discord's clients send it:
// after a lone BMP symbol (❤ → ❤️) and inside a keycap (#⃣ → #️⃣).
var shortcodeMap = null;
function emojize(s) {
    if (s.indexOf(":") < 0) return s;
    if (!shortcodeMap) {
        shortcodeMap = {};
        var t = emojiTable(), k;
        for (k in t) if (own(t, k) && !own(shortcodeMap, t[k])) shortcodeMap[t[k]] = k;
    }
    return s.replace(/:[^:\s]{1,80}:/g, function (code) {
        if (!own(shortcodeMap, code)) return code;
        var e = shortcodeMap[code];
        if (e.length === 2 && e.charCodeAt(1) === 0x20E3) return e.charAt(0) + "\uFE0F\u20E3";
        if (e.length === 1 && e.charCodeAt(0) >= 0xA9) return e + "\uFE0F";
        return e;
    });
}

// render.editable: your own message's content for the edit box.
function editable(raw) { return demojize(raw).replace(/\uFE0F/g, ""); }

function escapeHtml(s, quote) {
    s = s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
    if (quote) s = s.replace(/"/g, "&quot;").replace(/'/g, "&#x27;");
    return s;
}

var USER_RE = /<@!?(\d+)>/g;
var ROLE_RE = /<@&(\d+)>/g;
var CHANNEL_RE = /<#(\d+)>/g;
var CUSTOM_EMOJI_RE = /<a?:(\w+):\d+>/g;
var CUSTOM_EMOJI_ID_RE = /<a?:(\w+):(\d{1,20})>/g;
var MAX_MSG_EMOJIS = 8;

// The custom emoji a message uses, as small static PNGs on Discord's CDN (D5).
// Mirrors render.py emoji_view; parity-tested.
function emojiView(raw) {
    var out = [], seen = {};
    var m;
    CUSTOM_EMOJI_ID_RE.lastIndex = 0;
    while ((m = CUSTOM_EMOJI_ID_RE.exec(raw || "")) !== null && out.length < MAX_MSG_EMOJIS) {
        if (seen[m[2]]) continue;
        seen[m[2]] = true;
        out.push({ id: m[2], name: m[1],
                   img: mediaPath("https://cdn.discordapp.com/emojis/" + m[2] + ".png", 32) });
    }
    return out;
}
var TIMESTAMP_RE = /<t:(-?\d+)(?::[tTdDfFR])?>/g;
var URL_RE = /https?:\/\/[^\s<]+/g;

// r: {user(id), role(id), channel(id)} -> name or null
function toText(raw, r) {
    var s = raw.replace(USER_RE, function (m, id) { return "@" + (r.user(id) || "unknown"); });
    s = s.replace(ROLE_RE, function (m, id) { return "@" + (r.role(id) || "role"); });
    s = s.replace(CHANNEL_RE, function (m, id) { return "#" + (r.channel(id) || "channel"); });
    s = s.replace(CUSTOM_EMOJI_RE, function (m, name) { return ":" + name + ":"; });
    s = s.replace(TIMESTAMP_RE, function (m, t) { return fmtTs(parseInt(t, 10)); });
    return demojize(s);
}

function font(color, inner, bold) {
    if (bold) inner = "<b>" + inner + "</b>";
    return '<font color="' + color + '">' + inner + "</font>";
}

// render.forwarded_html: a dim label line above a forward's original text.
function forwardedHtml(body) {
    var label = font(DIM_COLOR, "<i>Forwarded</i>");
    return body ? label + "<br>" + body : label;
}

// The StyledText subset (<b> <i> <u> <font color> <br>). Input is untrusted: escape
// first, then add tags. JavaScriptCore here has no lookbehind, so the italic rules
// match the character before as a group and put it back.
function toHtml(raw, r) {
    var stash = [];
    function keep(fragment) {
        stash.push(fragment);
        return "\x00" + (stash.length - 1) + "\x00";
    }
    // Stash placeholders are \x00<index>\x00: a NUL in the message itself must never
    // be read back as one (it would inject another fragment, or return undefined).
    var s = String(raw).replace(/\x00/g, "");
    // 1) Code first, so nothing inside it is treated as markdown or mentions.
    s = s.replace(/```(?:\w+\n)?([\s\S]*?)```/g, function (m, code) {
        code = code.replace(/^\n+/, "").replace(/\n+$/, "");
        return keep(font(CODE_COLOR, escapeHtml(code, true).replace(/\n/g, "<br>")));
    });
    s = s.replace(/`([^`\n]+)`/g, function (m, code) { return keep(font(CODE_COLOR, escapeHtml(code, true))); });
    // 2) Mentions and friends become pre-rendered spans.
    s = s.replace(USER_RE, function (m, id) {
        return keep(font(MENTION_COLOR, "@" + escapeHtml(r.user(id) || "unknown", true), true));
    });
    s = s.replace(ROLE_RE, function (m, id) {
        return keep(font(MENTION_COLOR, "@" + escapeHtml(r.role(id) || "role", true), true));
    });
    s = s.replace(CHANNEL_RE, function (m, id) {
        return keep(font(MENTION_COLOR, "#" + escapeHtml(r.channel(id) || "channel", true), true));
    });
    s = s.replace(/@(everyone|here)\b/g, function (m, w) { return keep(font(MENTION_COLOR, "@" + w, true)); });
    s = s.replace(CUSTOM_EMOJI_RE, function (m, name) { return keep(font(DIM_COLOR, ":" + escapeHtml(name, true) + ":")); });
    s = s.replace(TIMESTAMP_RE, function (m, t) { return keep(font(MENTION_COLOR, fmtTs(parseInt(t, 10)))); });
    s = s.replace(URL_RE, function (m) { return keep(font(LINK_COLOR, escapeHtml(m, true))); });
    // 3) Escape the remaining user text, then apply inline markdown.
    s = escapeHtml(demojize(s), false);
    s = s.replace(/\|\|(.+?)\|\|/g, function () { return font(DIM_COLOR, "[spoiler]"); });
    s = s.replace(/\*\*(.+?)\*\*/g, "<b>$1</b>");
    s = s.replace(/__(.+?)__/g, "<u>$1</u>");
    s = s.replace(/(^|[^\w*])\*(?!\s)(.*?\S)\*(?![\w*])/g, "$1<i>$2</i>");
    s = s.replace(/(^|[^\w_])_(?!\s)(.*?\S)_(?![\w_])/g, "$1<i>$2</i>");
    s = s.replace(/~~(.+?)~~/g, function (m, inner) { return font(DIM_COLOR, inner); });
    s = s.replace(/^&gt; ?(.*)$/gm, function (m, inner) { return font(DIM_COLOR, "| " + inner); });
    // Line-level constructs (headers, lists, subtext) come after inline, per line.
    s = s.replace(/^#{1,3}\s+(.*)$/gm, "<b>$1</b>");
    s = s.replace(/^\s*(\d+[.)])\s+(.*)$/gm, "$1 $2");
    s = s.replace(/^\s*[-*+]\s+(.*)$/gm, "• $1");
    s = s.replace(/^-#\s+(.*)$/gm, function (m, inner) { return font(DIM_COLOR, inner); });
    s = s.replace(/\n/g, "<br>");
    // 4) Put the stashed fragments back (out-of-range means a foreign NUL pair: keep it).
    return s.replace(/\x00(\d+)\x00/g, function (m, i) {
        var k = parseInt(i, 10);
        return k < stash.length ? stash[k] : m;
    });
}

// Counts code points like Python, so an emoji's surrogate pair is never cut in half.
function snippet(text, n) {
    if (n === undefined) n = 80;
    text = text.replace(/\s+/g, " ").replace(/^ /, "").replace(/ $/, "");
    var cps = 0, i = 0, cut = -1;
    while (i < text.length) {
        if (cps === n - 1) cut = i;
        var c = text.charCodeAt(i);
        i += c >= 0xD800 && c <= 0xDBFF && i + 1 < text.length ? 2 : 1;
        cps++;
    }
    return cps <= n ? text : text.substring(0, cut) + "\u2026";
}

function mediaPath(url, size, circle) {
    if (!url) return null;
    var p = "/media?s=" + size + "&u=" + encodeURIComponent(url);
    return circle ? p + "&shape=circle" : p;
}

function avatarPath(name, size) {
    return "/avatar?s=" + (size || 40) + "&name=" + encodeURIComponent(name);
}

// GIFs: render.py's gif_url / message_gif / gif_result, kept in step with it.
var GIF_SIZE = 200;
var GIF_MAX_BYTES = 3 * 1024 * 1024;
var TENOR_RE = /^https:\/\/(?:media\d*|c)\.tenor\.com\/([A-Za-z0-9_-]{6,})\/([A-Za-z0-9_.-]+?)\.(?:gif|mp4|webm|png|webp|jpg)$/;
var GIPHY_RE = /^https:\/\/(?:media\d*|i)\.giphy\.com\/media\/(?:v1\.[^\/]+\/)?([A-Za-z0-9]+)\//;

function gifUrl(url) {
    if (!url) return null;
    var m = TENOR_RE.exec(url);
    if (m) return "https://media.tenor.com/" + m[1].substring(0, m[1].length - 5) + "AAAAM/" + m[2] + ".gif";
    m = GIPHY_RE.exec(url);
    if (m) return "https://media.giphy.com/media/" + m[1] + "/200w.gif";
    var parts = url.split("/");
    var host = url.indexOf("https://") === 0 && parts.length > 3 ? parts[2].toLowerCase() : "";
    var hostOk = host === "cdn.discordapp.com" || /\.discordapp\.net$/.test(host);
    if (hostOk && /\.gif$/.test(url.split("?")[0].toLowerCase())) return url;
    return null;
}

function gifPath(url, size) {
    return "/gif?s=" + (size || GIF_SIZE) + "&u=" + encodeURIComponent(url);
}

function messageGif(attachments, embeds) {
    var i;
    for (i = 0; i < attachments.length; i++) {
        var a = attachments[i];
        var name = String(a.filename || "").toLowerCase();
        if ((a.content_type === "image/gif" || /\.gif$/.test(name)) && (a.size || 0) <= GIF_MAX_BYTES) {
            var u = a.proxy_url || a.url;
            if (u) return { src: gifPath(u), thumb: mediaPath(u, 240),
                            w: a.width === undefined ? null : a.width, h: a.height === undefined ? null : a.height };
        }
    }
    for (i = 0; i < embeds.length; i++) {
        var e = embeds[i];
        if (e.type !== "gifv" && e.type !== "image") continue;
        var thumb = e.thumbnail || {}, video = e.video || {};
        var src = gifUrl(video.url) || gifUrl(e.url) || gifUrl(thumb.url);
        if (!src) continue;
        var still = thumb.proxy_url || thumb.url;
        return { src: gifPath(src), thumb: still ? mediaPath(still, 240) : null,
                 w: thumb.width || video.width || null, h: thumb.height || video.height || null };
    }
    return null;
}

// Voice messages: render.py's wave_bars / voice_path / message_voice.
var WAVE_BARS = 40;
// Strict: anything but base64 (and trailing "=") is no waveform, like Python's validate=True.
function waveBytes(s) {
    var out = [], bits = 0, acc = 0;
    for (var i = 0; i < s.length; i++) {
        var v = B64.indexOf(s.charAt(i));
        if (v < 0) {
            if (s.charAt(i) === "=") break;
            return null;
        }
        acc = (acc << 6) | v;
        bits += 6;
        if (bits >= 8) {
            bits -= 8;
            out.push((acc >> bits) & 255);
            acc &= (1 << bits) - 1;
        }
    }
    return out;
}

function waveBars(waveform, bars) {
    bars = bars || WAVE_BARS;
    if (!waveform) return "";
    var amp = waveBytes(String(waveform));
    if (!amp || !amp.length) return "";
    var out = "";
    for (var i = 0; i < bars; i++) {
        var a = Math.floor(i * amp.length / bars);
        var b = Math.max(a + 1, Math.floor((i + 1) * amp.length / bars));
        var peak = 0;
        for (var j = a; j < b && j < amp.length; j++) if (amp[j] > peak) peak = amp[j];
        out += String(1 + Math.floor(peak * 8 / 255));
    }
    return out;
}

function voicePath(url) { return "/voice?u=" + encodeURIComponent(url); }

function messageVoice(attachments) {
    for (var i = 0; i < attachments.length; i++) {
        var a = attachments[i];
        var ct = String(a.content_type || "").toLowerCase();
        var name = String(a.filename || "").toLowerCase();
        var voice = a.duration_secs !== undefined && a.duration_secs !== null;
        if (!(voice || ct.indexOf("audio/") === 0)) continue;
        var u = a.url || a.proxy_url;
        if (!u) continue;
        var opus = voice || ct.indexOf("ogg") >= 0 || ct.indexOf("opus") >= 0 || /\.(ogg|opus)$/.test(name);
        return { src: voicePath(u), secs: Math.floor((a.duration_secs || 0) + 0.5),
                 wave: waveBars(a.waveform), opus: opus };
    }
    return null;
}

// render.poll_view: the message's poll, read-only (user-API shape verified against
// discord-userdoccers; mirrored in relay/symrelay/render.py — keep in step).
function pollView(poll, r) {
    if (!poll || typeof poll !== "object") return null;
    var q = poll.question || {};
    var question = toText(String(q.text || ""), r);
    var counts = {};
    var results = poll.results || {};
    var acs = results.answer_counts || [];
    for (var i = 0; i < acs.length; i++) {
        var ac = acs[i];
        var id = parseInt(ac.id, 10);
        if (isNaN(id)) continue;
        counts[id] = { n: parseInt(ac.count, 10) || 0, me: !!ac.me_voted };
    }
    var answers = [];
    var as = poll.answers || [];
    for (var j = 0; j < as.length; j++) {
        var a = as[j];
        var pm = a.poll_media || {};
        var aid = parseInt(a.answer_id, 10);
        if (isNaN(aid)) continue;
        var c = counts[aid] || { n: 0, me: false };
        answers.push({ text: toText(String(pm.text || ""), r), n: c.n, me: c.me });
    }
    if (!question && !answers.length) return null;
    return { question: question, answers: answers,
             ends: String(poll.expiry || ""), multi: !!poll.allow_multiselect };
}

// render.sticker_view: stills for PNG/APNG/GIF stickers, name only for Lottie.
var STICKER_CDN = "https://cdn.discordapp.com/stickers/";
function stickerView(stickers) {
    var out = [];
    var list = stickers || [];
    for (var i = 0; i < list.length && out.length < 3; i++) {
        var s = list[i] || {};
        var sid = String(s.id || "");
        if (!/^\d+$/.test(sid)) continue;
        var fmt = s.format_type;
        var thumb = (fmt === 1 || fmt === 2 || fmt === 4 || fmt === undefined || fmt === null)
                    ? mediaPath(STICKER_CDN + sid + ".png", 160) : null;
        out.push({ name: String(s.name || "sticker"), thumb: thumb });
    }
    return out;
}

function gifResult(item) {
    var page = item.url || "";
    if (page.indexOf("https://") !== 0) return null;
    var anim = gifUrl(item.gif_src) || gifUrl(item.src);
    return { url: page, title: snippet(item.title || "", 60),
             preview: item.preview ? mediaPath(item.preview, 112) : null,
             src: anim ? gifPath(anim) : null,
             w: item.width === undefined ? null : item.width, h: item.height === undefined ? null : item.height };
}

// Relay-style media paths -> the image://symbiscord/ provider (native/imageprovider.h).
function imageUrl(path) {
    if (!path) return "";
    if (path.indexOf("image:") === 0 || path.indexOf("http") === 0) return path;
    var p = parseQuery(path);
    var size = parseInt(p.q.s, 10) || 40;
    if (p.path === "/media" && p.q.u)
        return "image://symbiscord/m/" + size + "/" + (p.q.shape === "circle" ? "c" : "s") + "/" +
               base64(utf8(p.q.u), true);
    if (p.path === "/avatar")
        return "image://symbiscord/l/" + size + "/" + base64(utf8(p.q.name || "?"), true);
    // Animated: AnimatedImage can't use an image provider, so it loads the (already
    // small) GIF itself; only hosts message_gif produces are let through.
    if (p.path === "/gif" && p.q.u && /^https:\/\/(cdn\.discordapp\.com|[a-z0-9.-]+\.discordapp\.net|media\.tenor\.com|media\.giphy\.com)\//.test(p.q.u))
        return p.q.u;
    return "";
}

// ==========================================================================
// Highlight (relay/symrelay/highlight.py)
// ==========================================================================

// m: {text, authorId, mentionedUserIds{}, mentionedRoleIds{}, mentionsEveryone,
//     replyToMine, isMine}
function isHighlight(m, myId, myRoleIds, words) {
    if (m.isMine) return false;
    if (myId && own(m.mentionedUserIds, myId)) return true;
    // Same policy as the relay's highlight.py (Discord's own defaults):
    // a reply to one of your messages counts, a role ping counts when you hold
    // the role, @everyone/@here alone never pings, keywords match whole words.
    if (m.replyToMine) return true;
    if (myRoleIds)
        for (var r in m.mentionedRoleIds)
            if (myRoleIds[r]) return true;
    if (words)
        for (var i = 0; i < words.length; i++) {
            // old JSC has no lookbehind: (^|\W)word(\W|$), case-insensitive
            var re = new RegExp("(^|\\W)" + words[i].replace(/[.*+?^${}()|[\]\\]/g, "\\$&") + "(\\W|$)", "i");
            if (re.test(m.text)) return true;
        }
    return false;
}
