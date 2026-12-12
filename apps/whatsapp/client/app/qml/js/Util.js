.pragma library

var PALETTE = ["#E57373", "#F06292", "#BA68C8", "#9575CD", "#7986CB", "#4FA3E0",
               "#4DB6AC", "#6DBF73", "#E0A040", "#A1887F", "#90A4AE", "#D4776B"];

function hash(s) {
    var h = 0;
    for (var i = 0; i < s.length; i++)
        h = (h * 31 + s.charCodeAt(i)) & 0x7fffffff;
    return h;
}

function avatarColor(id) {
    return PALETTE[hash(id || "") % PALETTE.length];
}

function pad(n) {
    return n < 10 ? "0" + n : "" + n;
}

function hhmm(ts) {
    var d = new Date(ts * 1000);
    return pad(d.getHours()) + ":" + pad(d.getMinutes());
}

function startOfDay(d) {
    return new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
}

var WEEKDAYS = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];
var MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August",
              "September", "October", "November", "December"];

// Chat list: time today, "Yesterday", weekday this week, else d.m.yy
function listTime(ts) {
    if (!ts)
        return "";
    var d = new Date(ts * 1000);
    var days = Math.round((startOfDay(new Date()) - startOfDay(d)) / 86400000);
    if (days <= 0)
        return hhmm(ts);
    if (days === 1)
        return "Yesterday";
    if (days < 7)
        return WEEKDAYS[d.getDay()].substring(0, 3);
    return d.getDate() + "." + (d.getMonth() + 1) + "." + ("" + d.getFullYear()).substring(2);
}

// Section key for date separators in a conversation
function dayKey(ts) {
    var d = new Date(ts * 1000);
    return d.getFullYear() + "-" + pad(d.getMonth() + 1) + "-" + pad(d.getDate());
}

function dayLabel(key) {
    if (!key)
        return "";
    var p = key.split("-");
    var d = new Date(parseInt(p[0], 10), parseInt(p[1], 10) - 1, parseInt(p[2], 10));
    var days = Math.round((startOfDay(new Date()) - d.getTime()) / 86400000);
    if (days <= 0)
        return "Today";
    if (days === 1)
        return "Yesterday";
    if (days < 7)
        return WEEKDAYS[d.getDay()];
    return d.getDate() + " " + MONTHS[d.getMonth()] + " " + d.getFullYear();
}

function clientId() {
    var s = "";
    var chars = "abcdefghijklmnopqrstuvwxyz0123456789";
    for (var i = 0; i < 16; i++)
        s += chars.charAt(Math.floor(Math.random() * chars.length));
    return (new Date().getTime()).toString(36) + "-" + s;
}

function snippetText(c) {
    var t = c.snippet || "";
    return c.snippet_me ? "You: " + t : t;
}

function duration(ms) {
    if (!ms || ms < 0)
        return "0:00";
    var s = Math.round(ms / 1000);
    return Math.floor(s / 60) + ":" + pad(s % 60);
}

// A wait the relay asked for, as the banner says it: seconds under a minute, then whole minutes.
function waitText(seconds) {
    if (!seconds || seconds < 0)
        return "0 s";
    if (seconds < 60)
        return Math.ceil(seconds) + " s";
    return Math.ceil(seconds / 60) + " min";
}

function friendlyError(status, data) {
    if (data && data.error)
        return data.error.charAt(0).toUpperCase() + data.error.substring(1);
    if (status === 0)
        return "Can't reach the server";
    if (status === 401)
        return "Key not accepted";
    return "Error " + status;
}

function sameReaction(a, b) {
    return a.replace(/\uFE0F/g, "") === b.replace(/\uFE0F/g, "");
}

// [{e, n, me}] after changing our own reaction from `from` to `to` ("" = none).
function withMyReaction(list, from, to) {
    var out = [];
    for (var i = 0; i < list.length; i++) {
        var g = { e: list[i].e, n: list[i].n, me: list[i].me };
        if (from !== "" && g.me && sameReaction(g.e, from)) {
            g.n--;
            g.me = false;
        }
        if (g.n > 0)
            out.push(g);
    }
    if (to !== "") {
        for (var j = 0; j < out.length; j++) {
            if (sameReaction(out[j].e, to)) {
                out[j].n++;
                out[j].me = true;
                return out;
            }
        }
        out.push({ e: to, n: 1, me: true });
    }
    return out;
}

// Bytes as the phone's File manager says them: "820 B", "14 kB", "3.2 MB". 0 or unknown: "".
function sizeLabel(bytes) {
    if (!bytes || bytes <= 0)
        return "";
    if (bytes < 1000)
        return bytes + " B";
    if (bytes < 1000 * 1000)
        return Math.round(bytes / 1000) + " kB";
    var mb = bytes / (1000 * 1000);
    return (mb < 10 ? Math.round(mb * 10) / 10 : Math.round(mb)) + " MB";
}

// Under a video still: "1:05 · 3.2 MB", either part when only one is known.
function videoLabel(secs, bytes) {
    var parts = [];
    if (secs > 0)
        parts.push(duration(secs * 1000));
    var size = sizeLabel(bytes);
    if (size !== "")
        parts.push(size);
    return parts.join(" \u00b7 ");
}

// Under a document's name: "PDF · 240 kB", from the name's extension.
function fileLabel(bytes, name) {
    var m = /\.([A-Za-z0-9]{1,8})$/.exec(name || "");
    var parts = [];
    if (m)
        parts.push(m[1].toUpperCase());
    var size = sizeLabel(bytes);
    if (size !== "")
        parts.push(size);
    return parts.length ? parts.join(" \u00b7 ") : "Document";
}

// One line for a message in the reply bar: "Photo", "Voice message", or the text.
function messagePreview(type, body) {
    if (type === "image")
        return body !== "" ? "Photo: " + body : "Photo";
    if (type === "audio")
        return "Voice message";
    if (type === "sticker")
        return "Sticker";
    return body;
}

// ------------------------------------------------------------ links in messages
// Like the phone's own Messages app: web addresses, e-mail addresses and phone numbers in a message
// can be tapped, and open in the Web browser, the mail editor or the dialler (Platform.openUrl).

function escapeHtml(s) {
    return s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
}

// The phone number to call for a chat: one-to-one chats only, and only ids that are a number.
// "31611111111@c.us" -> "+31611111111"; groups and privacy ids (@lid) give "".
function phoneOf(chatId) {
    var m = /^(\d{6,15})@(c\.us|s\.whatsapp\.net)$/.exec(chatId || "");
    return m ? "+" + m[1] : "";
}

// Whether a run of digits, spaces, dashes and brackets found in a message is worth offering as a
// phone number. `raw` is the text as written, `digits` the same without the punctuation.
function looksLikePhone(raw, digits) {
    if (raw.charAt(0) === "+")
        return digits.length >= 8 && digits.length <= 15;  // international: always a number
    // National numbers: long enough not to be a price, a year or a short code.
    return digits.length >= 9 && digits.length <= 12 && raw.charAt(0) === "0";
}

var LINK_RE = /(https?:\/\/[^\s<>"]+|www\.[^\s<>"]+)|([A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,})|(\(?\+?\d[\d \-()]{5,}\d)/g;

// The URL a link opens, or "" when the match isn't one we offer.
function linkTarget(m) {
    if (m[1])
        return m[1].indexOf("www.") === 0 ? "http://" + m[1] : m[1];
    if (m[2])
        return "mailto:" + m[2];
    var raw = m[3].replace(/^\(/, "");  // "(020) 123 4567": the area code's bracket is part of the number
    var digits = raw.replace(/[^\d]/g, "");
    return looksLikePhone(raw, digits) ? "tel:" + (raw.charAt(0) === "+" ? "+" : "") + digits : "";
}

// Where an address found in running text really ends: a sentence's closing punctuation after it
// isn't part of it, but a ")" that closes a "(" inside it is ("…/Function_(mathematics)").
function urlEnd(url) {
    var open = 0, end = url.length;
    for (var i = 0; i < url.length; i++) {
        if (url.charAt(i) === "(") open++;
        else if (url.charAt(i) === ")") open--;
    }
    while (end > 0) {
        var c = url.charAt(end - 1);
        if (c === ")" && open >= 0)
            break;  // balanced: the path's own bracket
        if (".,!?:;'\")]".indexOf(c) < 0)
            break;
        if (c === ")")
            open++;
        end--;
    }
    return end;
}

// The links in a message body, in order: [{start, shown, target}] (start and shown in the body's
// own characters, target what tapping opens).
function findLinks(text) {
    var links = [], m;
    if (!text || text.length > 4000)
        return links;
    LINK_RE.lastIndex = 0;
    while ((m = LINK_RE.exec(text)) !== null) {
        var shown = m[0];
        if (m[1]) {  // a sentence's closing punctuation isn't part of the address
            var end = urlEnd(shown);
            if (end < shown.length) {
                LINK_RE.lastIndex -= shown.length - end;
                shown = shown.substring(0, end);
                m[1] = shown;
            }
        }
        var start = m.index;
        if (m[3] && shown.charAt(0) === "(" && shown.indexOf(")") < 0) {
            shown = shown.substring(1);  // "(0612345678)": the bracket wraps the number, it isn't an area code
            m[3] = shown;
            start++;
        }
        var target = linkTarget(m);
        if (target !== "")
            links.push({ start: start, shown: shown, target: target });
    }
    return links;
}

// What tapping a message opens: one URL per link, in order.
function linkTargets(text) {
    var links = findLinks(text), targets = [];
    for (var i = 0; i < links.length; i++)
        targets.push(links[i].target);
    return targets;
}

// Rich text for a message body with its links coloured, or "" when it has none (the delegate then
// keeps cheap plain text: rich text costs layout time on a 680 MHz phone). Styled spans, not <a href>:
// Qt 4.7's Text takes the press on an anchor, and the bubble needs every press for hold and swipe.
// A tap on the bubble opens the links (linkTargets).
function linkify(text, color) {
    var links = findLinks(text);
    if (links.length === 0)
        return "";
    var out = "", last = 0;
    for (var i = 0; i < links.length; i++) {
        out += escapeHtml(text.substring(last, links[i].start))
             + "<span style=\"color:" + color + ";text-decoration:underline\">" + escapeHtml(links[i].shown) + "</span>";
        last = links[i].start + links[i].shown.length;
    }
    return "<span style=\"white-space:pre-wrap\">" + out + escapeHtml(text.substring(last)) + "</span>";
}

// Whether a tick may replace the one shown: ticks only move forward (a late "delivered" never
// undoes "read"); "failed" only replaces a message that hasn't reached anyone yet, and a later
// tick after "failed" means it went out after all. Same rule as the relay's.
var ACK_RANK = { "": 0, "pending": 1, "sent": 2, "delivered": 3, "read": 4 };

function ackAdvances(current, next) {
    if (next === current)
        return false;
    if (next === "failed")
        return (ACK_RANK[current] || 0) < ACK_RANK["delivered"];
    if (current === "failed")
        return next !== "" && next !== "pending";
    return (ACK_RANK[next] || 0) > (ACK_RANK[current] || 0);
}

// ------------------------------------------------------------ search hits
// A message search hit shown on one line: when the match sits far into a long message, start the line a
// few words before it ("…bring the cables tonight") so the elided row still shows why it matched.
function hitExcerpt(text, query, lead) {
    text = (text || "").replace(/\s+/g, " ");
    lead = lead || 12;
    var q = (query || "").toLowerCase();
    var at = q === "" ? -1 : text.toLowerCase().indexOf(q);
    if (at <= lead)
        return text;
    var from = at - lead;
    var space = text.indexOf(" ", from);
    if (space >= 0 && space < at)
        from = space + 1;  // start on a word
    return "…" + text.substring(from);
}

// ------------------------------------------------------------ voice notes (W7)
// Hold-to-record, as in WhatsApp: while the mic is held, sliding left far enough cancels the note and
// sliding up far enough locks the recording on (the finger may then let go). dx and dy are how far the
// finger moved from where it went down; left and up are negative.
function holdGesture(dx, dy, cancelAt, lockAt) {
    cancelAt = cancelAt || 110;
    lockAt = lockAt || 80;
    if (-dx >= cancelAt && -dx >= -dy)
        return "cancel";
    if (-dy >= lockAt)
        return "lock";
    return "";
}

// ------------------------------------------------------------ notifications (W7)
// Quiet hours from `fromHour` up to (not including) `toHour`, both 0-23; a range that passes midnight
// (22 -> 7) wraps. Equal hours mean no quiet hours at all.
function inQuietHours(hour, fromHour, toHour) {
    if (fromHour === toHour || fromHour < 0 || toHour < 0)
        return false;
    if (fromHour < toHour)
        return hour >= fromHour && hour < toHour;
    return hour >= fromHour || hour < toHour;
}

// Whether to remind about unread messages again: every `everyMin` minutes after the first popup at
// `firstAt` (ms), at most `max` times. everyMin 0 means reminders are off.
function reminderDue(now, firstAt, sent, everyMin, max) {
    if (!(everyMin > 0) || firstAt <= 0 || sent >= max)
        return false;
    return now >= firstAt + (sent + 1) * everyMin * 60000;
}

// "2 of 3" under the quick-reply popup; nothing for a single message.
// Settings subtitles for quiet hours and reminders (W7).
function quietLabel(fromHour, toHour) {
    if (fromHour < 0 || toHour < 0 || fromHour === toHour)
        return "Off";
    return pad(fromHour) + ":00 to " + pad(toHour) + ":00, no tone or vibration";
}

function remindLabel(everyMin) {
    return everyMin > 0 ? "Every " + everyMin + " minutes, at most 3 times" : "Off";
}

function textSizeLabel(boost) {
    return boost >= 4 ? "Larger" : (boost >= 2 ? "Large" : "Normal");
}

function countLabel(i, n) {
    return n > 1 ? (i + 1) + " of " + n : "";
}

// A local file path as a URL the audio player takes ("C:/Data/x.amr" or "/home/x.amr").
function fileUrl(path) {
    if (path.indexOf("file:") === 0)
        return path;
    return path.charAt(0) === "/" ? "file://" + path : "file:///" + path;
}

// History cap (docs/PERFORMANCE.md): at most `max` message rows in memory per chat.
// dropOldest=true when new messages arrive at the bottom (live chat grows unbounded
// otherwise): remove from the top. dropOldest=false while the user scrolls up loading
// older pages: remove from the bottom, the end that is off-screen. Returns how many rows
// were removed so the caller can fix index-based state (the unread marker).
function trimModel(model, max, dropOldest) {
    var over = model.count - max;
    for (var i = 0; i < over; i++) {
        if (dropOldest)
            model.remove(0);
        else
            model.remove(model.count - 1);
    }
    return over > 0 ? over : 0;
}

// "Unread chats first" setting: stable partition — rows with unread > 0 first, each
// group keeps its incoming order (the relay's recency order). No Array.sort, so the
// order is guaranteed on Qt 4.7's old JavaScriptCore too.
function unreadFirst(rows) {
    var hot = [], cold = [];
    for (var i = 0; i < rows.length; i++)
        (rows[i].unread > 0 ? hot : cold).push(rows[i]);
    return hot.concat(cold);
}

// Local-archive membership: adds id when on and missing, drops it when off and present.
// Mutates and returns the list (it is a fresh copy from Store each call), ES3-safe.
function toggleInList(list, id, on) {
    var i = list.indexOf(id);
    if (on && i < 0)
        list.push(id);
    if (!on && i >= 0)
        list.splice(i, 1);
    return list;
}
