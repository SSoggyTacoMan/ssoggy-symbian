// Part of direct.js (Qt.include'd there; one shared scope).

// ==========================================================================
// Small helpers
// ==========================================================================

function now() { return E.now(); }
function own(o, k) { return Object.prototype.hasOwnProperty.call(o, k); }

function later(fn) { return E.setTimeout(fn, 0); }

function BackendError(status, code, detail) {
    this.status = status;
    this.code = code;
    this.detail = detail || "";
}

function clip(text, n) { return text.length <= n ? text : text.substring(0, n); }

// ---- snowflakes: always decimal strings (64-bit; JS numbers stop at 2^53) ----

function sfCmp(a, b) {
    a = String(a); b = String(b);
    if (a.length !== b.length) return a.length < b.length ? -1 : 1;
    return a < b ? -1 : a > b ? 1 : 0;
}
function sfMax(a, b) {
    if (!a) return b || null;
    if (!b) return a;
    return sfCmp(a, b) >= 0 ? a : b;
}
function sfDec(a) {             // a - 1, for a > 0
    var d = String(a).split("");
    var i = d.length - 1;
    while (i >= 0 && d[i] === "0") { d[i] = "9"; i--; }
    if (i < 0) return "0";
    d[i] = String(d[i].charCodeAt(0) - 49);
    var s = d.join("").replace(/^0+/, "");
    return s === "" ? "0" : s;
}
function sfDiv(a, n) {          // {q, r} of a / n; q must stay below 2^53
    var q = 0, r = 0, s = String(a);
    for (var i = 0; i < s.length; i++) {
        var cur = r * 10 + (s.charCodeAt(i) - 48);
        var qd = Math.floor(cur / n);
        r = cur - qd * n;
        q = q * 10 + qd;
    }
    return { q: q, r: r };
}
function sfTime(id) {           // unix seconds the snowflake was made
    return Math.floor((sfDiv(id, 4194304).q + 1420070400000) / 1000);
}
function low32(s) {             // the low 32 bits of a decimal permission string
    var v = 0;
    s = String(s || "0");
    for (var i = 0; i < s.length; i++) v = (v * 10 + (s.charCodeAt(i) - 48)) % 4294967296;
    return v;
}
function isSnowflake(s) { return typeof s === "string" && /^\d{1,20}$/.test(s); }

// ---- UTF-8 / base64 (QML 1 has no btoa) ----

function utf8(s) {
    var out = [];
    for (var i = 0; i < s.length; i++) {
        var c = s.charCodeAt(i);
        if (c >= 0xD800 && c <= 0xDBFF && i + 1 < s.length) {
            var lo = s.charCodeAt(i + 1);
            if (lo >= 0xDC00 && lo <= 0xDFFF) {
                c = 0x10000 + ((c - 0xD800) << 10) + (lo - 0xDC00);
                i++;
            }
        }
        if (c < 0x80) out.push(c);
        else if (c < 0x800) out.push(0xC0 | (c >> 6), 0x80 | (c & 63));
        else if (c < 0x10000) out.push(0xE0 | (c >> 12), 0x80 | ((c >> 6) & 63), 0x80 | (c & 63));
        else out.push(0xF0 | (c >> 18), 0x80 | ((c >> 12) & 63), 0x80 | ((c >> 6) & 63), 0x80 | (c & 63));
    }
    return out;
}
var B64 = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
function base64(bytes, url) {
    var out = "";
    for (var i = 0; i < bytes.length; i += 3) {
        var n = (bytes[i] << 16) | ((bytes[i + 1] || 0) << 8) | (bytes[i + 2] || 0);
        out += B64.charAt(n >> 18) + B64.charAt((n >> 12) & 63);
        out += i + 1 < bytes.length ? B64.charAt((n >> 6) & 63) : (url ? "" : "=");
        out += i + 2 < bytes.length ? B64.charAt(n & 63) : (url ? "" : "=");
    }
    return url ? out.replace(/\+/g, "-").replace(/\//g, "_") : out;
}

function unbase64(s) {
    s = String(s || "").replace(/[^A-Za-z0-9+\/]/g, "");
    var out = [], acc = 0, bits = 0;
    for (var i = 0; i < s.length; i++) {
        acc = (acc << 6) | B64.indexOf(s.charAt(i));
        bits += 6;
        if (bits >= 8) {
            bits -= 8;
            out.push((acc >> bits) & 255);
            acc &= (1 << bits) - 1;
        }
    }
    return out;
}

function uuid4() {
    var h = E.randomHex(16);
    if (!/^[0-9a-f]{32}$/i.test(h)) return "";
    return h.substring(0, 8) + "-" + h.substring(8, 12) + "-4" + h.substring(13, 16) + "-" +
           "89ab".charAt(parseInt(h.charAt(16), 16) & 3) + h.substring(17, 20) + "-" + h.substring(20, 32);
}

function parseQuery(path) {
    var out = { path: path, q: {} };
    var i = path.indexOf("?");
    if (i < 0) return out;
    out.path = path.substring(0, i);
    var parts = path.substring(i + 1).split("&");
    for (var j = 0; j < parts.length; j++) {
        if (!parts[j]) continue;
        var eq = parts[j].indexOf("=");
        var k = eq < 0 ? parts[j] : parts[j].substring(0, eq);
        var v = eq < 0 ? "" : parts[j].substring(eq + 1);
        try { out.q[decodeURIComponent(k)] = decodeURIComponent(v.replace(/\+/g, " ")); } catch (e) {}
    }
    return out;
}
