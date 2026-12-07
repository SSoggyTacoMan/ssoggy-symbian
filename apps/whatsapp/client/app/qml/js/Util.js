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
