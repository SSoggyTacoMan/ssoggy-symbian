// Source guard: the pairing token is a bearer secret. It goes in the
// X-Symspot-Token header on API calls; only GET media/audio URLs (QML Image
// and the audio element can't send headers) may carry it as ?t= / &t=.
// The relay refuses nothing here (it accepts t= on GETs), but a POST with
// the token in the URL would land in access logs and proxies — never build one.
"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const QML = path.join(__dirname, "..", "qml");
const files = [];
for (const name of fs.readdirSync(QML).sort()) {
    if (name.endsWith(".qml")) files.push(name);
    const sub = path.join(QML, name);
    if (fs.statSync(sub).isDirectory()) {
        for (const n of fs.readdirSync(sub).sort())
            if (n.endsWith(".qml") || n.endsWith(".js")) files.push(path.join(name, n));
    }
}
for (const name of fs.readdirSync(path.join(QML, "js")).sort())
    if (name.endsWith(".js")) files.push(path.join("js", name));

test("the pairing token never rides in a request() path or POST URL", () => {
    for (const rel of files) {
        const src = fs.readFileSync(path.join(QML, rel), "utf8");
        for (const m of src.matchAll(/request\(\s*"[A-Z]+"[^\n]*[?&]t=/g))
            assert.fail(rel + ": request() path carries the token in the query: " + m[0].trim());
        for (const m of src.matchAll(/xhr\.open\([^\n]*[?&]t=/g))
            assert.fail(rel + ": xhr.open() URL carries the token in the query: " + m[0].trim());
        // a POST whose URL is built with the token appended anywhere on the line
        for (const line of src.split("\n")) {
            if (/\bPOST\b/.test(line) && /[?&]t=/.test(line) && !/\/\//.test(line))
                assert.fail(rel + ": POST line builds a token-carrying URL: " + line.trim());
        }
    }
});
