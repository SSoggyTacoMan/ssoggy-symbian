// Source guards for the phone code: the Qt 4.7 JavaScript engine on the N8 parses ES3
// only, and in a .pragma library js file a redefined top-level function *silently replaces*
// the earlier one (apps/discord/CLAUDE.md). Both are invisible to the desktop harness.
//
//   node --test phone/tests/
//
// The shell twin (phone/tools/check_qml.sh) checks imports and the qrc; this file owns the
// syntax scan and the duplicate-name scan.

"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const QML = path.join(__dirname, "..", "qml");
const files = [];
for (const name of fs.readdirSync(QML).sort()) {
    if (name.endsWith(".qml")) files.push(path.join("qml", name));
}
for (const name of fs.readdirSync(path.join(QML, "js")).sort()) {
    if (name.endsWith(".js")) files.push(path.join("qml", "js", name));
}
const read = (rel) => fs.readFileSync(path.join(QML, "..", rel), "utf8");
// direct.js and the parts it Qt.include()s share one scope: some guards read them as one.
const DIRECT = [path.join("qml", "js", "direct.js")].concat(
    fs.readdirSync(path.join(QML, "js", "direct")).sort().map((n) => path.join("qml", "js", "direct", n)));
files.push(...DIRECT.slice(1));
const directSource = () => DIRECT.map(read).join("\n");

// Replace comments, string literals, template literals and regex literals with spaces so
// only real code is scanned. A "/" is a regex when the previous significant token cannot
// end an expression (identifier, number, ), ], }, string), otherwise it is division.
function stripNonCode(src) {
    const out = src.split("");
    let i = 0, prev = "";
    const blank = (a, b) => { for (let k = a; k < b; k++) if (out[k] !== "\n") out[k] = " "; };
    while (i < src.length) {
        const c = src[i], n = src[i + 1];
        if (c === "/" && n === "/") { const s = i; while (i < src.length && src[i] !== "\n") i++; blank(s, i); continue; }
        if (c === "/" && n === "*") { const s = i; i += 2; while (i < src.length && !(src[i] === "*" && src[i + 1] === "/")) i++; i = Math.min(i + 2, src.length); blank(s, i); continue; }
        if (c === "'" || c === '"' || c === "`") {
            const q = c, s = i; i++;
            while (i < src.length && src[i] !== q) { if (src[i] === "\\") i++; i++; }
            i = Math.min(i + 1, src.length); blank(s, i); prev = q; continue;
        }
        if (c === "/" && n !== "/" && n !== "*" && !/[A-Za-z0-9_$\)\]\}"'"`]/.test(prev)) {
            const s = i; i++;
            let inClass = false;
            while (i < src.length) {
                if (src[i] === "\\") { i += 2; continue; }
                if (src[i] === "[") inClass = true;
                else if (src[i] === "]") inClass = false;
                else if (src[i] === "/" && !inClass) { i++; break; }
                else if (src[i] === "\n") break;  // not a regex after all; bail out
                i++;
            }
            while (i < src.length && /[a-z]/.test(src[i])) i++;  // flags
            blank(s, i); prev = "/"; continue;
        }
        if (!/\s/.test(c)) prev = c;
        i++;
    }
    return out.join("");
}

const ES_SYNTAX = [
    [/\blet\s+[A-Za-z_$]/, "let"],
    [/\bconst\s+[A-Za-z_$]/, "const"],
    [/=>/, "arrow function"],
    [/`/, "template string"],
    [/\.\.\./, "spread/rest"],
    [/\bclass\s+[A-Za-z_$]/, "class"],
    [/\bObject\.(keys|assign|entries|values|fromEntries)\s*\(/, "ES5+ Object helper"],
    // JSON is fine: Qt 4.7's JavaScriptCore already has it and the app relies on it
    // (util.js, direct.js, mute.js all call JSON.parse/stringify).
];

test("QML and JS parse as ES3 (Qt 4.7 JavaScriptCore)", () => {
    for (const rel of files) {
        const code = stripNonCode(read(rel));
        for (const [re, what] of ES_SYNTAX) {
            const m = code.match(new RegExp(re.source, re.flags.includes("g") ? re.flags : re.flags + "g"));
            if (m) {
                const line = code.slice(0, m.index).split("\n").length;
                assert.fail(rel + ":" + line + ": " + what + " — Qt 4.7 JSC is ES3 only");
            }
        }
    }
});

test("no duplicate top-level names in the .pragma library js files", () => {
    // A redefinition silently replaces the earlier binding; direct.js is the file the
    // app's own CLAUDE.md warns about (a second B64 helper broke an unrelated test once).
    for (const rel of files.filter((f) => f.endsWith(".js") && DIRECT.indexOf(f) < 0).concat("direct.js + parts")) {
        const code = stripNonCode(rel === "direct.js + parts" ? directSource() : read(rel));
        const names = [];
        for (const m of code.matchAll(/^(?:function|var)\s+([A-Za-z_$][\w$]*)/gm)) names.push(m[1]);
        const seen = new Set(), dupes = new Set();
        for (const n of names) { if (seen.has(n)) dupes.add(n); seen.add(n); }
        assert.deepEqual([...dupes], [], rel + ": duplicate top-level name(s) " + [...dupes].join(", "));
    }
});

test("every qml file is listed in symbiscord.qrc and vice versa", () => {
    // The release build loads qrc:/qml/main.qml: a file missing from the qrc is a page
    // that cannot open on the phone while the desktop harness (a copied tree) is fine.
    const qrc = fs.readFileSync(path.join(QML, "..", "symbiscord.qrc"), "utf8");
    const listed = new Set([...qrc.matchAll(/<file>([^<]+)<\/file>/g)].map((m) => m[1]));
    const onDisk = [];
    for (const dir of ["", "js", "js/direct", "icons", "sounds", "emoji"]) {
        const d = path.join(QML, dir);
        for (const name of fs.readdirSync(d)) {
            if (/\.(qml|js|png|wav)$/.test(name)) onDisk.push(path.posix.join("qml", dir, name));
        }
    }
    assert.deepEqual(onDisk.filter((f) => !listed.has(f)).sort(), [], "files missing from symbiscord.qrc");
    const qmlDir = path.join(QML, "..");
    assert.deepEqual([...listed].filter((f) => !fs.existsSync(path.join(qmlDir, f))).sort(), [],
        "qrc entries with no file on disk");
});

// Qt Quick's default textFormat is AutoText: rich text auto-detects on remote input
// (and <a> becomes clickable). Only relay-rendered HTML may use StyledText.
const REMOTE_TEXT = /\btext:\s*[^\n]*\b(author|replyAuthor|replyText|channelName|guildName|userName)\b/;

test("Text showing remote roles is Text.PlainText, never AutoText", () => {
    for (const rel of files.filter((f) => f.endsWith(".qml"))) {
        const code = stripNonCode(read(rel));
        for (const m of code.matchAll(/\b(?:ListItemText|Text|Label|Button)\s*\{/g)) {
            let depth = 1, i = m.index + m[0].length;
            while (i < code.length && depth) {
                if (code[i] === "{") depth++;
                else if (code[i] === "}") depth--;
                i++;
            }
            const block = code.slice(m.index + m[0].length, i);
            if (/textFormat|StyledText|RichText/.test(block)) continue;
            const t = block.match(/\btext:\s*([^\n]+)/);
            if (t && REMOTE_TEXT.test(t[0])) {
                const line = code.slice(0, m.index).split("\n").length;
                assert.fail(rel + ":" + line + ": remote text without textFormat: Text.PlainText: " + t[1].trim());
            }
        }
    }
});

// Protocol parity is the first law: every route the relay serves must be answered by
// direct.js too — or be on the allowlist below, where DIRECT-MODE.md documents the
// deliberate difference (media/avatar/gif/voice bytes are fetched by the phone itself
// through the image provider or the raw allow-listed CDN URL; the QR png is drawn by
// the image provider as well).
const PARITY_ALLOWLIST = new Set([
    "GET /avatar", "GET /gif", "GET /login/qr.png", "GET /media", "GET /voice",
]);

test("every relay route is answered by direct.js (or on the DIRECT-MODE allowlist)", () => {
    const api = fs.readFileSync(path.join(__dirname, "..", "..", "relay", "symrelay", "api.py"), "utf8");
    const routes = new Set();
    for (const m of api.matchAll(/add_(?:get|post)\("([^"]+)"/g)) {
        routes.add((m[0].includes("add_get") ? "GET " : "POST ") + m[1]);
    }
    const direct = directSource();
    const handled = new Set();
    for (const m of direct.matchAll(/case "((?:GET|POST) \/[^"]+)"/g)) handled.add(m[1]);
    const missing = [...routes].filter((r) => !handled.has(r) && !PARITY_ALLOWLIST.has(r)).sort();
    assert.deepEqual(missing, [], "relay routes direct.js does not answer: " + missing.join(", "));
});

// A network Image without sourceSize decodes the full file — expensive on a 680 MHz phone.
// Relay endpoints that take a size parameter (?s=, ?w=...) or sized helpers are exempt.
const REMOTE_IMG = /\bsource:\s*[^\n"]*(relay|\/media\/|\/gif|\/voice|https?:\/\/|avatar|cover|thumb)/i;
const SIZED = /sourceSize|\?[a-z]*s=|&s=|&w=|avatarUrl\(|emojiUrl\(|coverUrl\(/;

test("remote Image elements have sourceSize", () => {
    for (const rel of files.filter((f) => f.endsWith(".qml"))) {
        const code = stripNonCode(read(rel));
        for (const m of code.matchAll(/\bImage\s*\{/g)) {
            let depth = 1, i = m.index + m[0].length;
            while (i < code.length && depth) {
                if (code[i] === "{") depth++;
                else if (code[i] === "}") depth--;
                i++;
            }
            const block = code.slice(m.index + m[0].length, i);
            if (/sourceSize/.test(block)) continue;
            if (REMOTE_IMG.test(block) && !SIZED.test(block)) {
                const line = code.slice(0, m.index).split("\n").length;
                assert.fail(rel + ":" + line + ": remote Image without sourceSize");
            }
        }
    }
});

// The relay key is a bearer secret: it goes in the X-Relay-Key header on calls; only
// GET image URLs (QML Image can't send headers) may carry it as ?key=. The relay refuses
// ?key= on POSTs; this guard keeps the phone from ever building such a URL.
test("the relay key never rides in a request() path or xhr.open() URL", () => {
    for (const rel of files) {
        const src = read(rel);
        for (const m of src.matchAll(/request\(\s*"[A-Z]+"[^\n]*[?&]key=/g))
            assert.fail(rel + ": request() path carries the key in the query: " + m[0].trim());
        for (const m of src.matchAll(/xhr\.open\([^\n]*[?&]key=/g))
            assert.fail(rel + ": xhr.open() URL carries the key in the query: " + m[0].trim());
    }
});
