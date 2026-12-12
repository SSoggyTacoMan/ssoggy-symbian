.pragma library
// Direct mode's copy of relay/slackrelay/render.py: Slack messages -> the protocol's JSON.
//
// Must give the same bytes as the Python (phone/tests/render.test.mjs compares both on the
// same inputs). Keep the two in step: every function here names its Python twin.
//
// ES3 on purpose (Qt 4.7's JS engine): no let/const, arrows, Object.keys, Function.bind,
// and no regex lookbehind, so the Python's (?<!...) checks are done by hand.

var MENTION_COLOR = "#1d9bd1";
var MENTION_ME_COLOR = "#e8912d";
var CODE_COLOR = "#f2658b";
var LINK_COLOR = "#1d9bd1";
var DIM_COLOR = "#8e9093";
var EMOJI_COLOR = "#abadb0";
var QUOTE_COLOR = "#abadb0";

var JUMBO_MAX = 3;
var JUMBO_SIZE = 40;
var CUSTOM_MAX = 20;          // render.CUSTOM_MAX
var LINK_LABEL_MAX = 38;
var PH_BASE = 0xE000;

var AVATAR_PALETTE = ["#1264a3", "#007a5a", "#e8912d", "#4a154b", "#167d8e",
                      "#c05b8c", "#608813", "#de8969", "#921d21", "#112377"];

var SYSTEM_SUBTYPES = {
    channel_join: 1, channel_leave: 1, channel_topic: 1, channel_purpose: 1, channel_name: 1,
    channel_archive: 1, channel_unarchive: 1, group_join: 1, group_leave: 1, group_topic: 1,
    group_purpose: 1, group_name: 1, pinned_item: 1, unpinned_item: 1, channel_convert_to_private: 1
};

var EMOJI_NAME_RE = /^[a-z0-9_+'\-]{1,80}(::skin-tone-[2-6])?$/;
var PERMALINK_SRC = "https://[A-Za-z0-9-]+\\.slack\\.com/archives/([A-Z0-9]+)/p(\\d{10,})(\\?[^\\s|>]*)?";
var URL_SRC = "(?:https?://|mailto:|tel:)[^\\s<>|]+";
// render.SHORTCODE_RE without its (?<!\w), which shortcodeMatches() checks by hand.
var SHORTCODE_SRC = ":((?=[a-z0-9_+'\\-]*[a-z+])[a-z0-9_+'\\-]{1,64}(?:::skin-tone-[2-6])?):(?![0-9A-Za-z_])";
// render.INLINE_RE (backticks written as \u0060); the underscore branch's lookbehind
// (no word character or backtick before it) is checked by hand.
var INLINE_SRC = "\u0060([^\u0060\\n]+?)\u0060|\\*([^*\\n]+?)\\*|~([^~\\n]+?)~|_([^_\\n]+?)_(?![0-9A-Za-z_\u0060])";

var emojiModule = null;   // emoji.js ({LONGEST, TABLE}), set by setEmoji()

function setEmoji(m) { emojiModule = m; emojiMap = null; }

function own(o, k) { return Object.prototype.hasOwnProperty.call(o, k); }
function trim(s) { return String(s).replace(/^\s+|\s+$/g, ""); }

// Python's \w for one character: ASCII word characters, plus letters and digits outside
// ASCII (approximated: not punctuation blocks, not the private-use placeholders).
function isWord(ch) {
    if (!ch) return false;
    if (/[0-9A-Za-z_]/.test(ch)) return true;
    var c = ch.charCodeAt(0);
    if (c < 0xC0 || c === 0xD7 || c === 0xF7) return false;
    if (c >= 0x2000 && c <= 0x2BFF) return false;      // punctuation, arrows, symbols
    if (c >= 0x3000 && c <= 0x303F) return false;      // CJK punctuation
    if (c >= 0xE000 && c <= 0xF8FF) return false;      // private use (our placeholders)
    if (c >= 0xD800 && c <= 0xDFFF) return false;      // astral: emoji are already text
    if (c >= 0xFE00 && c <= 0xFE0F) return false;
    return true;
}

// render.esc: html.escape(s, quote=True)
function esc(s) {
    return String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
                    .replace(/"/g, "&quot;").replace(/'/g, "&#x27;");
}

// Python's urllib.parse.quote(s, safe=""): UTF-8, everything but A-Za-z0-9_.-~ escaped.
function quote(s) {
    return encodeURIComponent(String(s)).replace(/[!'()*]/g, function (c) {
        return "%" + c.charCodeAt(0).toString(16).toUpperCase();
    });
}

// ---------------------------------------------------------------- emoji
var emojiMap = null;
function emojiTable() {
    if (emojiMap) return emojiMap;
    emojiMap = {};
    var entries = emojiModule ? emojiModule.TABLE.split("|") : [];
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

// render.demojize: unicode emoji -> :shortcode:, longest match first.
function demojize(s) {
    if (!s || !/[^\x00-\x7f]/.test(s)) return s || "";
    var table = emojiTable();
    var longest = emojiModule ? emojiModule.LONGEST : 0;
    s = s.replace(/️/g, "");
    var out = "", i = 0;
    while (i < s.length) {
        var c = s.charCodeAt(i);
        var hit = 0;
        if (c >= 0xA9 || s.charCodeAt(i + 1) === 0x20E3) {
            for (var n = Math.min(longest, s.length - i); n > 0; n--) {
                if (own(table, s.substr(i, n))) { hit = n; break; }
            }
        }
        if (hit) { out += table[s.substr(i, hit)]; i += hit; }
        else { out += s.charAt(i); i++; }
    }
    return out;
}

// ---------------------------------------------------------------- small helpers
function avatarColor(uid) {
    var h = 0, s = uid || "?";
    for (var i = 0; i < s.length; i++) h = (h * 31 + s.charCodeAt(i)) % 2147483648;
    return AVATAR_PALETTE[h % AVATAR_PALETTE.length];
}

function snippet(text, n) {
    if (n === undefined) n = 80;
    text = trim(String(text || "").replace(/\s+/g, " "));
    // Count code points like Python's len(), not UTF-16 units: an astral emoji is one.
    var cps = [], i = 0;
    while (i < text.length) {
        var c = text.charCodeAt(i);
        var w = c >= 0xD800 && c <= 0xDBFF && i + 1 < text.length ? 2 : 1;
        cps.push(text.substr(i, w));
        i += w;
    }
    return cps.length <= n ? text : cps.slice(0, n - 1).join("") + "…";
}

function shortUrl(url, n) {
    if (n === undefined) n = LINK_LABEL_MAX;
    var s = url.replace(/^(?:https?:\/\/|mailto:)/, "").replace(/^www\./, "").replace(/\/+$/, "");
    if (s.length <= n) return s;
    var slash = s.indexOf("/");
    if (slash < 0 || slash >= n - 4) return s.substring(0, n - 1) + "…";
    var host = s.substring(0, slash), rest = s.substring(slash + 1);
    return host + "/" + rest.substring(0, n - host.length - 2) + "…";
}

// All SHORTCODE_RE matches in s, honouring the (?<!\w) the regex can't express.
function shortcodeMatches(s) {
    var re = new RegExp(SHORTCODE_SRC, "g"), out = [], m;
    while ((m = re.exec(s)) !== null) {
        if (m.index > 0 && isWord(s.charAt(m.index - 1))) { re.lastIndex = m.index + 1; continue; }
        out.push({ index: m.index, text: m[0], name: m[1] });
    }
    return out;
}

function dimShortcodes(html) {
    var ms = shortcodeMatches(html);
    if (!ms.length) return html;
    var out = "", at = 0;
    for (var i = 0; i < ms.length; i++) {
        out += html.substring(at, ms[i].index) + '<font color="' + EMOJI_COLOR + '">' + ms[i].text + "</font>";
        at = ms[i].index + ms[i].text.length;
    }
    return out + html.substring(at);
}

function jumbo(text) {
    var ms = shortcodeMatches(text || "");
    var rest = "", at = 0, i;
    for (i = 0; i < ms.length; i++) {
        rest += text.substring(at, ms[i].index) + " ";
        at = ms[i].index + ms[i].text.length;
    }
    rest += (text || "").substring(at);
    if (trim(rest) !== "") return [];
    var names = [];
    for (i = 0; i < ms.length; i++) names.push(ms[i].name);
    return names.length > 0 && names.length <= JUMBO_MAX ? names : [];
}

// render.custom_in: the workspace emoji named in text (no skin tones, each once, at most CUSTOM_MAX).
function customIn(text, names) {
    var out = [];
    if (!names || !names.emoji) return out;
    var ms = shortcodeMatches(text || "");
    for (var i = 0; i < ms.length && out.length < CUSTOM_MAX; i++) {
        var n = ms[i].name.split("::")[0];
        if (out.indexOf(n) < 0 && names.emoji(n)) out.push(n);
    }
    return out;
}

function unescape(s) {
    return s.replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&amp;/g, "&");
}

// ---------------------------------------------------------------- entities
// names: {me, user(id) -> name|null, channel(id) -> name|null}
function entity(body, names) {
    var bar, id, label, name;
    if (body.charAt(0) === "@") {
        bar = body.indexOf("|");
        id = bar < 0 ? body.substring(1) : body.substring(1, bar);
        label = bar < 0 ? "" : body.substring(bar + 1);
        if (names.me && id === names.me) {
            name = names.user(id) || label || "you";
            return { text: "@" + name, html: '<font color="' + MENTION_ME_COLOR + '"><b>@' + esc(name) + "</b></font>",
                     mentionsMe: true };
        }
        name = label || names.user(id) || "someone";
        return { text: "@" + name, html: '<font color="' + MENTION_COLOR + '">@' + esc(name) + "</font>" };
    }
    if (body.charAt(0) === "#") {
        bar = body.indexOf("|");
        id = bar < 0 ? body.substring(1) : body.substring(1, bar);
        label = bar < 0 ? "" : body.substring(bar + 1);
        name = label || names.channel(id) || "channel";
        return { text: "#" + name, html: '<font color="' + MENTION_COLOR + '">#' + esc(name) + "</font>" };
    }
    if (body.charAt(0) === "!") {
        bar = body.indexOf("|");
        var inner = bar < 0 ? body.substring(1) : body.substring(1, bar);
        label = bar < 0 ? "" : body.substring(bar + 1);
        if (inner === "here" || inner === "channel" || inner === "everyone") {
            return { text: "@" + inner, html: '<font color="' + MENTION_ME_COLOR + '"><b>@' + inner + "</b></font>",
                     broadcast: true };
        }
        if (inner.indexOf("subteam^") === 0) {
            name = label || "@group";
            if (name.charAt(0) !== "@") name = "@" + name;
            return { text: name, html: '<font color="' + MENTION_COLOR + '">' + esc(name) + "</font>" };
        }
        if (inner.indexOf("date^") === 0) {
            var parts = inner.split("^");
            var t = label || parts[parts.length - 1];
            return { text: t, html: esc(t) };
        }
        return { text: label || "", html: esc(label || "") };
    }
    var m = /^((?:https?:\/\/|mailto:|tel:)[^|]+)(?:\|([\s\S]*))?$/.exec(body);
    if (m) {
        var url = m[1], lbl = m[2];
        var shown = lbl ? lbl : shortUrl(url);
        return { text: shown, html: '<font color="' + LINK_COLOR + '"><u>' + esc(shown) + "</u></font>", url: url };
    }
    return null;
}

function noNames() {
    return { me: "", user: function () { return null; }, channel: function () { return null; } };
}

// ---------------------------------------------------------------- mrkdwn
// render.mrkdwn -> {text, html, links, mentionsMe, broadcast}
function mrkdwn(source, names) {
    names = names || noNames();
    source = demojize(source || "");
    source = source.replace(/[-]/g, "");
    var entities = [], links = [], i;

    var work = source.replace(/<([^<>\n]{1,500})>/g, function (whole, body) {
        var ent = entity(body, names);
        if (ent === null) return whole;
        entities.push(ent);
        if (ent.url && indexOf(links, ent.url) < 0) links.push(ent.url);
        return String.fromCharCode(PH_BASE + entities.length - 1);
    });
    work = unescape(work);
    work = work.replace(/:skin-tone-[2-6]:/g, "");
    var urlRe = new RegExp(URL_SRC, "g"), um;
    while ((um = urlRe.exec(work)) !== null) {
        if (indexOf(links, um[0]) < 0) links.push(um[0]);
    }

    function expand(s, asHtml) {
        var out = "";
        for (var k = 0; k < s.length; k++) {
            var o = s.charCodeAt(k);
            if (o >= PH_BASE && o < PH_BASE + entities.length) {
                var e = entities[o - PH_BASE];
                out += asHtml ? e.html : e.text;
            } else {
                out += asHtml ? esc(s.charAt(k)) : s.charAt(k);
            }
        }
        return out;
    }

    function words(s, asHtml) {
        return asHtml ? dimShortcodes(expand(s, true)) : expand(s, false);
    }

    function inline(s, asHtml) {
        var out = "", cursor = 0, re = new RegExp(INLINE_SRC, "g"), m;
        while ((m = re.exec(s)) !== null) {
            // Unmatched groups are undefined in ES5 but "" in some older engines: test both.
            if (present(m[4]) && !present(m[1]) && !present(m[2]) && !present(m[3])) {
                var prev = m.index > 0 ? s.charAt(m.index - 1) : "";
                if (prev === "\u0060" || isWord(prev)) { re.lastIndex = m.index + 1; continue; }
            }
            out += words(s.substring(cursor, m.index), asHtml);
            if (present(m[1])) {
                out += asHtml ? '<font color="' + CODE_COLOR + '">' + expand(m[1], true) + "</font>" : expand(m[1], false);
            } else if (present(m[2])) {
                out += asHtml ? "<b>" + inline(m[2], true) + "</b>" : inline(m[2], false);
            } else if (present(m[3])) {
                out += asHtml ? '<font color="' + DIM_COLOR + '">~' + inline(m[3], true) + "~</font>" : inline(m[3], false);
            } else {
                out += asHtml ? "<i>" + inline(m[4], true) + "</i>" : inline(m[4], false);
            }
            cursor = m.index + m[0].length;
        }
        return out + words(s.substring(cursor), asHtml);
    }

    function lines(s, asHtml) {
        if (!s) return "";
        var out = "", ls = s.split("\n");
        for (var k = 0; k < ls.length; k++) {
            if (k) out += asHtml ? "<br>" : "\n";
            var line = ls[k];
            if (line.charAt(0) === ">") {
                var body = line.substring(1);
                if (body.charAt(0) === " ") body = body.substring(1);
                out += asHtml ? '<font color="' + DIM_COLOR + '">| </font><font color="' + QUOTE_COLOR + '">' +
                                inline(body, true) + "</font>"
                              : "> " + inline(body, false);
            } else {
                out += inline(line, asHtml);
            }
        }
        return out;
    }

    function render(asHtml) {
        var out = "", cursor = 0, re = /\x60\x60\x60([\s\S]*?)\x60\x60\x60/g, m;
        while ((m = re.exec(work)) !== null) {
            out += lines(work.substring(cursor, m.index), asHtml);
            var code = m[1].replace(/^\n+|\n+$/g, "");
            out += asHtml ? '<font color="' + CODE_COLOR + '">' + expand(code, true).replace(/\n/g, "<br>") + "</font>"
                          : expand(code, false);
            cursor = m.index + m[0].length;
        }
        return out + lines(work.substring(cursor), asHtml);
    }

    var mentionsMe = false, broadcast = false;
    for (i = 0; i < entities.length; i++) {
        if (entities[i].mentionsMe) mentionsMe = true;
        if (entities[i].broadcast) broadcast = true;
    }
    return { text: trim(render(false)), html: render(true), links: links, mentionsMe: mentionsMe, broadcast: broadcast };
}

function present(v) { return v !== undefined && v !== null && v !== ""; }
function indexOf(a, v) { for (var i = 0; i < a.length; i++) if (a[i] === v) return i; return -1; }

function plain(source, names) { return mrkdwn(source, names).text; }

// render.editable
function editable(source, names) {
    names = names || noNames();
    var out = String(source || "").replace(/<([^<>\n]{1,500})>/g, function (whole, body) {
        if (/^(?:http:\/\/|https:\/\/|mailto:)/.test(body)) return body.split("|")[0];
        var ent = entity(body, names);
        return ent ? ent.text : whole;
    });
    return unescape(out);
}

// ---------------------------------------------------------------- permalinks, names
function findPermalinks(text) {
    var re = new RegExp(PERMALINK_SRC, "g"), out = [], m;
    while ((m = re.exec(text || "")) !== null) {
        var digits = m[2];
        if (digits.length <= 6) continue;
        var ts = digits.substring(0, digits.length - 6) + "." + digits.substring(digits.length - 6);
        var thread = null;
        if (m[3]) {
            var parts = m[3].substring(1).split("&");
            for (var i = 0; i < parts.length; i++) {
                if (parts[i].indexOf("thread_ts=") === 0) thread = parts[i].substring(10);
            }
        }
        out.push({ url: m[0], channel: m[1], ts: ts, thread_ts: thread });
    }
    return out;
}

function mpimName(name, maxNamed) {
    if (maxNamed === undefined) maxNamed = 3;
    if (name.indexOf("mpdm-") !== 0) return name;
    var core = name.substring(5);
    if (core.length >= 2 && core.substring(core.length - 2) === "-1") core = core.substring(0, core.length - 2);
    var parts = core.split("--"), members = [];
    for (var i = 0; i < parts.length; i++) if (parts[i]) members.push(parts[i]);
    if (!members.length) return name;
    if (members.length <= maxNamed) return members.join(", ");
    return members.slice(0, maxNamed).join(", ") + " +" + (members.length - maxNamed);
}

// render.py group_name: the other people's display names, without you.
function groupName(name, names, meHandle, maxNamed) {
    if (maxNamed === undefined) maxNamed = 3;
    if (name.indexOf("mpdm-") !== 0) return name;
    var core = name.substring(5);
    if (core.length >= 2 && core.substring(core.length - 2) === "-1") core = core.substring(0, core.length - 2);
    var parts = core.split("--"), handles = [], others = [], shown = [], i;
    for (i = 0; i < parts.length; i++) if (parts[i]) handles.push(parts[i]);
    for (i = 0; i < handles.length; i++) if (handles[i] !== (meHandle || "")) others.push(handles[i]);
    if (!others.length) others = handles;
    if (!others.length) return name;
    for (i = 0; i < others.length; i++) {
        var n = names && Object.prototype.hasOwnProperty.call(names, others[i]) ? names[others[i]] : "";
        shown.push(n || others[i]);
    }
    if (shown.length <= maxNamed) return shown.join(", ");
    return shown.slice(0, maxNamed).join(", ") + " +" + (shown.length - maxNamed);
}

function userName(user) {
    if (!user) return "";
    var p = user.profile || {};
    var vs = [p.display_name, p.real_name, user.real_name, user.name];
    for (var i = 0; i < vs.length; i++) {
        if (vs[i] && trim(String(vs[i]))) return trim(String(vs[i]));
    }
    return user.id || "";
}

// ---------------------------------------------------------------- reactions, media paths
function emojiImg(name, size) {
    if (size === undefined) size = 16;
    return "/emoji?name=" + quote(name.split("::")[0]) + "&s=" + size;
}

function reactions(raw, me) {
    var out = [];
    raw = raw || [];
    for (var i = 0; i < raw.length; i++) {
        var name = raw[i].name || "";
        if (!EMOJI_NAME_RE.test(name)) continue;
        var users = raw[i].users || [];
        out.push({ key: name, label: ":" + name + ":", n: parseInt(raw[i].count || users.length || 0, 10),
                   me: indexOf(users, me) >= 0, img: emojiImg(name) });
    }
    return out;
}

function applyReaction(rs, name, delta, mine) {
    var out = [], found = false, i;
    rs = rs || [];
    for (i = 0; i < rs.length; i++) {
        out.push({ key: rs[i].key, label: rs[i].label, n: rs[i].n, me: rs[i].me, img: rs[i].img });
    }
    for (i = 0; i < out.length; i++) {
        if (out[i].key !== name) continue;
        found = true;
        if (mine && (delta > 0) === !!out[i].me) break;
        out[i].n = Math.max(0, out[i].n + delta);
        if (mine) out[i].me = delta > 0;
        break;
    }
    if (!found && delta > 0) out.push({ key: name, label: ":" + name + ":", n: 1, me: mine, img: emojiImg(name) });
    var kept = [];
    for (i = 0; i < out.length; i++) if (out[i].n > 0) kept.push(out[i]);
    return kept;
}

function mediaPath(url, size, circle) {
    return "/media?s=" + size + "&u=" + quote(url) + (circle ? "&shape=circle" : "");
}

function letterAvatarPath(uid, name, size) {
    return "/avatar?s=" + size + "&id=" + quote(uid || "") + "&name=" + quote((name || "?").substring(0, 32));
}

function authorOf(raw, users) {
    var uid = raw.user || raw.bot_id || "";
    var bot = !!raw.bot_id || raw.subtype === "bot_message";
    var u = raw.user ? users(raw.user) : null;
    var name = userName(u);
    if (!name) {
        var bp = raw.bot_profile || {};
        name = raw.username || bp.name || (bot ? "App" : uid || "?");
    }
    var prof = (u || {}).profile || {};
    var icons = (raw.bot_profile || {}).icons || {};
    var img = prof.image_72 || prof.image_48 || icons.image_72 || icons.image_48;
    if (u && u.is_bot) bot = true;
    return { id: uid, name: name, avatar: img ? mediaPath(img, 32, true) : letterAvatarPath(uid, name, 32),
             color: "", bot: bot };
}

function fileInfo(f) {
    var mime = f.mimetype || "";
    var image = mime.indexOf("image/") === 0 && mime !== "image/svg+xml";
    var thumb = f.thumb_360 || f.thumb_480 || (image ? f.url_private : null);
    var full = f.thumb_720 || f.thumb_1024 || f.url_private;
    var out = { id: f.id || "", name: f.name || f.title || "file", size: parseInt(f.size || 0, 10),
                image: !!(image && thumb),
                w: parseInt(f.thumb_360_w || f.original_w || 0, 10), h: parseInt(f.thumb_360_h || f.original_h || 0, 10) };
    if (out.image) {
        out.thumb = mediaPath(thumb, 240);
        out.full = mediaPath(full || thumb, 360);
    }
    return out;
}

function embeds(raw, names) {
    var out = [], atts = raw.attachments || [];
    for (var i = 0; i < atts.length; i++) {
        var a = atts[i];
        if (a.is_msg_unfurl) continue;
        var title = a.title || a.author_name || "";
        var text = a.text || a.fallback || "";
        if (!(title || text)) continue;
        var color = String(a.color || "");
        if (color && color.charAt(0) !== "#") color = /^[0-9a-fA-F]{6}$/.test(color) ? "#" + color : "";
        out.push({ title: snippet(plain(title, names), 120), text: snippet(plain(text, names), 300),
                   color: color, url: a.title_link || a.from_url || "" });
    }
    return out.slice(0, 3);
}

function systemText(raw, author) {
    var st = raw.subtype;
    if (st === "channel_join" || st === "group_join") return author + " joined";
    if (st === "channel_leave" || st === "group_leave") return author + " left";
    if (st === "channel_topic" || st === "group_topic") return author + " set the topic: " + plain(raw.topic || "");
    if (st === "channel_purpose" || st === "group_purpose") return author + " set the description: " + plain(raw.purpose || "");
    if (st === "channel_name" || st === "group_name") return author + " renamed the channel to #" + (raw.name || "");
    if (st === "channel_archive") return author + " archived the channel";
    if (st === "pinned_item") return author + " pinned a message";
    return "";
}

// ---------------------------------------------------------------- ts
function tsKey(ts) {     // [seconds, nanoseconds] as numbers (each exact in a double)
    if (!ts || !/^\d{1,12}(\.\d{1,9})?$/.test(ts)) return [0, 0];
    var dot = ts.indexOf(".");
    var sec = dot < 0 ? ts : ts.substring(0, dot);
    var frac = dot < 0 ? "0" : ts.substring(dot + 1);
    while (frac.length < 9) frac += "0";
    return [parseInt(sec, 10), parseInt(frac.substring(0, 9), 10)];
}

function tsCmp(a, b) {
    var ka = tsKey(a), kb = tsKey(b);
    if (ka[0] !== kb[0]) return ka[0] < kb[0] ? -1 : 1;
    if (ka[1] !== kb[1]) return ka[1] < kb[1] ? -1 : 1;
    return 0;
}

// ---------------------------------------------------------------- messages
// ctx: {channel, guild, me, names, users(id) -> user|null, words: []}
function buildMessage(raw, ctx) {
    var ts = raw.ts || "";
    var author = authorOf(raw, ctx.users);
    var r = mrkdwn(raw.text || "", ctx.names);
    var subtype = raw.subtype || "";
    var system = own(SYSTEM_SUBTYPES, subtype);
    var text = r.text, bodyHtml = r.html, i;
    if (system) {
        text = systemText(raw, author.name) || text;
        bodyHtml = esc(text);
    }
    var mine = !!ctx.me && raw.user === ctx.me;
    var highlight = false;
    if (!mine && !system) {
        highlight = r.mentionsMe || r.broadcast;
        if (!highlight && ctx.words && ctx.words.length) {
            var low = text.toLowerCase();
            for (i = 0; i < ctx.words.length && !highlight; i++) {
                var w = ctx.words[i].replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
                // (^|\W)w(\W|$), not \b: a word ending in punctuation ("c++") has no boundary after it
                highlight = new RegExp("(^|\\W)" + w + "(\\W|$)").test(low);
            }
        }
    }
    var thread = null;
    var threadTs = raw.thread_ts || "";
    if (raw.reply_count && threadTs === ts) {
        var latest = raw.latest_reply || "";
        var lastRead = raw.last_read || "";
        var following = !!raw.subscribed;
        thread = {
            ts: ts,
            replies: parseInt(raw.reply_count || 0, 10),
            latest: latest,
            following: following,
            unread: following && !!latest && (!lastRead || tsCmp(latest, lastRead) > 0),
            users: (raw.reply_users || []).slice(0, 5)
        };
    }
    var files = [], rawFiles = raw.files || [];
    for (i = 0; i < rawFiles.length; i++) if (rawFiles[i].mode !== "tombstone") files.push(fileInfo(rawFiles[i]));
    if (!text && files.length && !system) text = files[0].name;
    var attachments = [];
    for (i = 0; i < files.length; i++) {
        var f = files[i];
        var a = { name: f.name, size: f.size, image: f.image, w: f.w, h: f.h };
        if (f.thumb) { a.thumb = f.thumb; a.full = f.full; }
        attachments.push(a);
    }
    var jumboPaths = [];
    if (!system) {
        var jn = jumbo(text);
        for (i = 0; i < jn.length; i++) jumboPaths.push(emojiImg(jn[i], JUMBO_SIZE));
    }
    var perma = findPermalinks(raw.text || ""), permalinks = [];
    for (i = 0; i < perma.length && i < 2; i++) permalinks.push(perma[i].url);
    var msg = {
        id: ts, ts: ts, channel: ctx.channel, guild: ctx.guild, author: author,
        text: text, html: bodyHtml, edited: !!raw.edited, mine: mine, highlight: highlight,
        system: system, subtype: subtype, app: author.bot,
        nonce: raw.client_msg_id || null,
        thread_ts: threadTs && threadTs !== ts ? threadTs : "",
        broadcast: subtype === "thread_broadcast",
        thread: thread, reply: null, quote: null,
        files: files, attachments: attachments,
        embeds: embeds(raw, ctx.names),
        reactions: reactions(raw.reactions, ctx.me),
        links: r.links.slice(0, 5),
        jumbo: jumboPaths,
        emoji: system ? [] : customIn(text, ctx.names),
        permalinks: permalinks
    };
    if (mine) msg.raw = editable(raw.text || "", ctx.names);
    return msg;
}

function quoteOf(msg, label) {
    return { channel: msg.channel, ts: msg.id, where: label, author: msg.author.name,
             avatar: msg.author.avatar, text: snippet(msg.text, 200) };
}
