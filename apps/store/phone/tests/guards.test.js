// Source guards for the store's QML/JS: the .sis loads qrc:/qml/main.qml, Qt 4.7's JS
// engine is ES3 only, a redefined top-level name in a .pragma library silently replaces
// the earlier one, and remote strings must render as Text.PlainText (AutoText would
// rich-text-detect them).   node --test apps/store/phone/tests/*.test.js
"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const QML = path.join(__dirname, "..", "qml");
const qmlFiles = fs.readdirSync(QML).filter((f) => f.endsWith(".qml")).map((f) => path.join("qml", f));
const jsFiles = fs.readdirSync(path.join(QML, "js")).filter((f) => f.endsWith(".js")).map((f) => path.join("qml", "js", f));
const read = (rel) => fs.readFileSync(path.join(QML, "..", rel), "utf8");

// Line comments stripped, so prose doesn't count.
const code = (rel) => read(rel).split("\n").map((l) => l.replace(/\/\/.*$/, "")).join("\n");

test("no ES5+/ES6 syntax the Qt 4.7 engine cannot parse", () => {
    for (const rel of qmlFiles.concat(jsFiles)) {
        const c = code(rel);
        assert.ok(!/(^|[^A-Za-z_.])(let|const)\s+[A-Za-z_]/.test(c), rel + ": let/const");
        assert.ok(!/=>/.test(c), rel + ": arrow function");
        assert.ok(!/`/.test(c), rel + ": template string");
        assert.ok(!/\.\.\.[A-Za-z_[\]]/.test(c), rel + ": spread");
    }
});

test("no duplicate top-level names in the .pragma library js files", () => {
    for (const rel of jsFiles) {
        const names = [...read(rel).matchAll(/^(?:function|var)\s+([A-Za-z_$][\w$]*)/gm)].map((m) => m[1]);
        const seen = new Set(), dupes = new Set();
        for (const n of names) { if (seen.has(n)) dupes.add(n); seen.add(n); }
        assert.deepEqual([...dupes], [], rel + ": duplicate top-level name(s) " + [...dupes].join(", "));
    }
});

test("every qml/js/image file is in app.qrc and no qrc entry is orphaned", () => {
    const qrc = fs.readFileSync(path.join(QML, "..", "app.qrc"), "utf8");
    const listed = new Set([...qrc.matchAll(/<file>([^<]+)<\/file>/g)].map((m) => m[1]));
    const walk = (dir, prefix) => fs.readdirSync(dir, { withFileTypes: true }).flatMap((e) =>
        e.isDirectory() ? walk(path.join(dir, e.name), prefix + e.name + "/")
                        : /\.(qml|js|png|wav|svg)$/.test(e.name) ? [prefix + e.name] : []);
    for (const f of walk(QML, "qml/")) assert.ok(listed.has(f), f + " missing from app.qrc");
    for (const f of listed) assert.ok(fs.existsSync(path.join(QML, "..", f)), "app.qrc lists missing file " + f);
});

test("Text showing catalog/remote data is Text.PlainText, never AutoText", () => {
    const remote = /\btext:\s*[^\n]*\b(row\.name|row\.desc|row\.changelog|row\.version|modelData\.(name|summary)|model\.(name|detail|label|text)|app\.name|title)\b/;
    // device-local diagnostics output, nothing remote there
    const localPages = new Set(["qml/DiagnosticsPage.qml"]);
    for (const rel of qmlFiles) {
        if (localPages.has(rel)) continue;
        const src = read(rel);
        for (const m of src.matchAll(/\b(?:ListItemText|Text|Label|Button)\s*\{/g)) {
            let depth = 1, i = m.index + m[0].length;
            while (i < src.length && depth) {
                if (src[i] === "{") depth++;
                else if (src[i] === "}") depth--;
                i++;
            }
            const block = src.slice(m.index + m[0].length, i);
            if (/textFormat|StyledText|RichText/.test(block)) continue;
            const t = block.match(/\btext:\s*([^\n]+)/);
            if (t && remote.test(t[0])) {
                const line = src.slice(0, m.index).split("\n").length;
                assert.fail(rel + ":" + line + ": remote text without PlainText: " + t[1].trim());
            }
        }
    }
});

// A network Image without sourceSize decodes the full file — expensive on a 680 MHz phone.
const REMOTE_IMG = /\bsource:\s*[^\n"]*(https?:\/\/|\/icon|\/media|avatar|cover|thumb)/i;
const SIZED_IMG = /sourceSize|\?[a-z]*s=|&s=|&w=/;

test("remote Image elements have sourceSize", () => {
    for (const rel of qmlFiles) {
        const src = read(rel);
        for (const m of src.matchAll(/\bImage\s*\{/g)) {
            let depth = 1, i = m.index + m[0].length;
            while (i < src.length && depth) {
                if (src[i] === "{") depth++;
                else if (src[i] === "}") depth--;
                i++;
            }
            const block = src.slice(m.index + m[0].length, i);
            if (/sourceSize/.test(block)) continue;
            if (REMOTE_IMG.test(block) && !SIZED_IMG.test(block)) {
                const line = src.slice(0, m.index).split("\n").length;
                assert.fail(rel + ":" + line + ": remote Image without sourceSize");
            }
        }
    }
});

// The phone runs Qt Quick 1.1 / Symbian components only; anything else fails at load on
// device, not in the Qt 6 harness.
const IMPORT_OK = /^import (QtQuick 1\.1|com\.nokia\.symbian 1\.1|com\.nokia\.extras 1\.1|"js\/[A-Za-z_]+\.js" as [A-Za-z]+)$/;

test("qml imports stay on the Qt Quick 1.1 whitelist", () => {
    for (const rel of qmlFiles) {
        for (const line of read(rel).split("\n")) {
            if (line.startsWith("import ")) {
                assert.ok(IMPORT_OK.test(line.trim()), rel + ": " + line.trim());
            }
        }
    }
});

test("direct fetch is the default and no QML or version.h ships a relay host", () => {
    const versionH = read("src/version.h");
    const host = versionH.match(/#define\s+STORE_DEFAULT_RELAY_HOST\s+"([^"]*)"/);
    assert.ok(!host || host[1] === "", "src/version.h must not compile in a default relay host");
    for (const rel of qmlFiles.concat(["src/version.h", "src/fetcher.cpp"])) {
        const src = read(rel);
        assert.ok(!/belle\.ssoggy\.com/i.test(src), rel + " still points at the dead relay");
        assert.ok(!/relayHost"\s*,\s*"[^"]+"/.test(src), rel + " has a non-empty relayHost fallback");
    }
    assert.match(read("src/fetcher.cpp"), /get\(QLatin1String\("mode"\), QLatin1String\("direct"\)\)/);
    assert.match(read("qml/SettingsPage.qml"), /config\.get\("mode", "direct"\)/);
});
