// What the app decides without Qt, so node can test it: addresses, list rows, article blocks and
// the queue of read marks and stars that still have to reach the relay.
.pragma library

var LIST_LIMIT = 100;
var TEXT_SIZES = [16, 18, 20, 23, 27];

// What someone types ("192.168.1.10:8790/") to "http://192.168.1.10:8790". "" when it can't be an address.
function relayUrl(typed) {
    var s = String(typed || "").replace(/\s+/g, "").replace(/\/+$/, "");
    if (s === "")
        return "";
    if (!/^https?:\/\//i.test(s)) {
        if (s.indexOf("://") >= 0)
            return "";
        s = "http://" + s;
    }
    var m = /^(https?):\/\/((?:[^\/?#@:]+|\[[0-9a-f:]+\])(?::\d{1,5})?)(\/[^?#]*)?$/i.exec(s);
    if (!m)
        return "";
    var port = /:\d+$/.test(m[2]) || m[1].toLowerCase() === "https" ? "" : ":8790";
    return m[1].toLowerCase() + "://" + m[2] + port + (m[3] || "");
}

function hasCode(typed) { return /^\d{6}$/.test(cleanCode(typed)); }
function cleanCode(typed) { return String(typed || "").replace(/\s+/g, ""); }

// Titles in places that can't be told to show plain text (InfoBanner, Belle's dialogs).
function plain(text) { return String(text === undefined || text === null ? "" : text).replace(/</g, "‹"); }

function letter(title) {
    var t = String(title || "").replace(/^(de|het|een)\s+/i, "");
    return t === "" ? "?" : t.charAt(0).toUpperCase();
}

// ---- lists
// An entry from the relay as a list row. Every row has the same keys with the same types: a ListModel
// takes them from its first row.
function row(e, ms, day, time) {
    return {
        eid: e.id, feedId: e.feed_id, feedTitle: e.feed_title || "", title: e.title || "", summary: e.summary || "",
        published: e.published_at || "", day: day, time: time, unread: !!e.unread, starred: !!e.starred, hasAudio: !!e.audio
    };
}

// The `before` for "mark all read": the newest time that is on screen.
function newest(entries) {
    var best = "";
    for (var i = 0; i < entries.length; i++)
        if ((entries[i].published_at || "") > best)
            best = entries[i].published_at;
    return best;
}

function indexOfEntry(entries, id) {
    for (var i = 0; i < entries.length; i++)
        if (entries[i].id === id)
            return i;
    return -1;
}

// The unread entry after `id`, else the first unread one that isn't `id`. null when there is none.
function nextUnread(entries, id) {
    var from = indexOfEntry(entries, id), n = entries.length;
    for (var k = 1; k <= n; k++) {
        var e = entries[(from + k + n) % n];
        if (e && e.unread && e.id !== id)
            return e;
    }
    return null;
}

// ---- the queue: [{id, kind: "read"|"star", on}], at most one per entry and kind
function queueAdd(queue, id, kind, on) {
    var out = [];
    for (var i = 0; i < queue.length; i++)
        if (queue[i].id !== id || queue[i].kind !== kind)
            out.push(queue[i]);
    out.push({ id: id, kind: kind, on: !!on });
    return out;
}

// The next request for the relay, and the queue items it settles. null when the queue is empty.
function queueNext(queue) {
    if (!queue.length)
        return null;
    var first = queue[0], items = [], ids = [];
    if (first.kind === "star")
        return { path: "/entries/" + first.id + "/star", body: { starred: first.on }, items: [first] };
    for (var i = 0; i < queue.length && items.length < 500; i++) {
        if (queue[i].kind === "read" && queue[i].on === first.on) {
            items.push(queue[i]);
            ids.push(queue[i].id);
        }
    }
    return { path: "/entries/read", body: { ids: ids, read: first.on }, items: items };
}

// The queue without the settled items. One that changed again meanwhile stays.
function queueDone(queue, items) {
    var out = [];
    for (var i = 0; i < queue.length; i++) {
        var settled = false;
        for (var k = 0; k < items.length; k++)
            if (items[k].id === queue[i].id && items[k].kind === queue[i].kind && items[k].on === queue[i].on)
                settled = true;
        if (!settled)
            out.push(queue[i]);
    }
    return out;
}

// Entries as they are once the queue has reached the relay.
function withQueue(entries, queue) {
    for (var i = 0; i < queue.length; i++) {
        var at = indexOfEntry(entries, queue[i].id);
        if (at >= 0) {
            if (queue[i].kind === "read")
                entries[at].unread = !queue[i].on;
            else
                entries[at].starred = queue[i].on;
        }
    }
    return entries;
}

// ---- articles
// Markup (docs/PROTOCOL.md) to blocks: {kind: text|head|quote|item|image, text, rich, image}
function blocks(markup, images, linkColor) {
    var out = [], parts = String(markup || "").split("\n\n");
    for (var i = 0; i < parts.length; i++) {
        var p = parts[i], m = /^\[\[img:(\d+)\]\]$/.exec(p);
        if (p === "")
            continue;
        if (m) {
            var src = (images || [])[m[1] - 1];
            if (src)
                out.push({ kind: "image", text: "", rich: false, image: src });
            continue;
        }
        var kind = "text";
        if (p.indexOf("&gt; ") === 0) {
            kind = "quote";
            p = p.substring(5);
        } else if (/^(• |\d+\. )/.test(p)) {
            kind = "item";
        } else if (/^<b>[^<]*<\/b>$/.test(p) && p.length < 200) {
            kind = "head";
            p = p.substring(3, p.length - 4);
        }
        var rich = p.indexOf("<") >= 0;
        if (linkColor)      // Qt 4 draws links in a dark blue that can't be read on black
            p = p.replace(/(<a href="[^"]*">)(.*?)<\/a>/g, '$1<font color="' + linkColor + '">$2</font></a>');
        out.push({ kind: kind, text: rich ? p : unescape_(p), rich: rich, image: "" });
    }
    return out;
}

function unescape_(s) {
    return s.replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&quot;/g, '"').replace(/&amp;/g, "&");
}

// A new account on the relay: its feeds are there, their first articles are still on the way.
function stillFetching(feeds) {
    var waiting = false;
    for (var i = 0; i < feeds.length; i++) {
        if (feeds[i].enabled === false)
            continue;
        if (feeds[i].last_ok_at || feeds[i].last_error)
            return false;
        waiting = true;
    }
    return waiting;
}

// The note under a title: "Volledig artikel", or "Samenvatting" with the reason.
function sourceNote(d, s) {
    if (!d.partial)
        return d.truncated ? s.fullArticle + ". " + s.truncated : s.fullArticle;
    if (d.pending)
        return s.summaryOnly + ". " + s.pagePending;
    return s.summaryOnly + (s.reasons[d.reason] ? ". " + s.reasons[d.reason] : "");
}

// Is the copy on the phone good enough to skip the relay? A summary may have become a whole article.
function articleIsFinal(d) {
    return !!d && !d.pending && (!d.partial || !(d.reason === "network" || d.reason === "timeout" || d.reason === "http"));
}

function textSize(step) { return TEXT_SIZES[Math.max(0, Math.min(TEXT_SIZES.length - 1, step))]; }

// Pause before the next try of the long-poll, after `failures` in a row.
function backoff(failures) { return [2000, 5000, 15000, 60000][Math.max(0, Math.min(3, failures - 1))]; }

function safeLink(url) { return /^https?:\/\/[^\s]+$/i.test(String(url || "")); }
