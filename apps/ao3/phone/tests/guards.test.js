// Source guards for the phone's QML/JS: the .sis loads qrc:/qml/main.qml on Qt 4.7, whose
// JavaScriptCore parses ES3 only, and whose Label/ListItemText/Text default to AutoText —
// remote strings must never auto-detect rich text.  node --test apps/ao3/phone/tests/
"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const PHONE = path.resolve(__dirname, "..");
const qmlFiles = fs.readdirSync(path.join(PHONE, "qml")).filter((f) => f.endsWith(".qml"))
    .map((f) => path.join("qml", f));
const jsFiles = fs.readdirSync(path.join(PHONE, "qml", "js")).filter((f) => f.endsWith(".js"))
    .map((f) => path.join("qml", "js", f));
const read = (rel) => fs.readFileSync(path.join(PHONE, rel), "utf8");

function stripCommentsAndStrings(src) {
    let out = "", i = 0;
    while (i < src.length) {
        const c = src[i];
        if (c === '"' || c === "'") {
            let j = i + 1;
            while (j < src.length && src[j] !== c) j += src[j] === "\\" ? 2 : 1;
            out += c + " ".repeat(j - i - 1) + c;
            i = j + 1;
        } else if (src.startsWith("//", i)) {
            let j = src.indexOf("\n", i);
            j = j < 0 ? src.length : j;
            out += " ".repeat(j - i);
            i = j;
        } else if (src.startsWith("/*", i)) {
            let j = src.indexOf("*/", i + 2);
            j = j < 0 ? src.length : j + 2;
            out += src.slice(i, j).replace(/[^\n]/g, " ");
            i = j;
        } else {
            out += c;
            i += 1;
        }
    }
    return out;
}

// block text of an element starting at m.index, given the opening "{"
function blockOf(src, m) {
    let depth = 1, i = m.index + m[0].length;
    while (i < src.length && depth) {
        if (src[i] === "{") depth++;
        else if (src[i] === "}") depth--;
        i++;
    }
    return src.slice(m.index + m[0].length, i);
}

const ES3_BAD = /(^|[^A-Za-z_.])(let|const)\s+[A-Za-z_]|=>|`|\.\.\.[A-Za-z_[\]]|Object\.(keys|assign|entries|values)\(/;
test("no ES5+/ES6 syntax the Qt 4.7 engine cannot parse", () => {
    for (const rel of qmlFiles.concat(jsFiles)) {
        const code = stripCommentsAndStrings(read(rel));
        const m = code.match(ES3_BAD);
        assert.ok(!m, rel + ": ES5+/ES6 syntax: " + (m && m[0]));
    }
});

test("every qml/js/icon file is in app.qrc and no qrc entry is orphaned", () => {
    const qrc = read("app.qrc");
    const listed = new Set([...qrc.matchAll(/<file[^>]*>([^<]+)<\/file>/g)].map((m) => m[1].trim()));
    const onDisk = [];
    for (const dir of ["qml", "qml/js", "icons"]) {
        for (const f of fs.readdirSync(path.join(PHONE, dir))) {
            if (/\.(qml|js|png|wav|svg)$/.test(f)) onDisk.push(dir + "/" + f);
        }
    }
    for (const f of onDisk) assert.ok(listed.has(f), f + " is not in app.qrc");
    for (const f of listed) assert.ok(fs.existsSync(path.join(PHONE, f)), "app.qrc lists " + f + ", which does not exist");
});

// Remote strings: Text must be PlainText (StyledText only for the relay-sanitized book HTML);
// Label/ListItemText/Button have no textFormat property and are AutoText inside, so remote
// bindings there must go through Api.esc().
// Api.globalHitLabel/Api.tocLabel/Api.pageLabel escape their remote parts internally.
const REMOTE = /\btext:\s*(?!")[^\n]*\b(modelData\.(title|author|snippet|name|label)|model\.(name|title|label)|book\.(title|author)|hit\.|\.error\b|[a-zA-Z_]+\.(title|author|snippet)\b)/;
test("remote strings never auto-detect rich text (PlainText on Text, Api.esc elsewhere)", () => {
    for (const rel of qmlFiles) {
        const src = read(rel);
        for (const m of src.matchAll(/\b(Text|Label|ListItemText|Button)\s*\{/g)) {
            const block = blockOf(src, m);
            if (/textFormat|StyledText|RichText/.test(block)) continue;
            const t = block.match(/\btext:\s*([^\n]+)/);
            if (!t || !REMOTE.test(t[0])) continue;
            const line = src.slice(0, m.index).split("\n").length;
            if (m[1] === "Text") {
                assert.fail(rel + ":" + line + ": Text remote text without PlainText: " + t[1].trim());
            }
            assert.ok(/\besc\(/.test(t[0]), rel + ":" + line + ": remote text in " + m[1] + " must be Api.esc(...): " + t[1].trim());
        }
    }
});
