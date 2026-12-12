// node --test 'phone/tests/*.test.mjs'   Direct mode's js/render.js against the relay's render.py:
// same inputs, the same bytes out. Needs relay/.venv (skipped without it).
import { test } from "node:test";
import assert from "node:assert/strict";
import { existsSync } from "node:fs";
import { execFileSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import { load } from "./load.mjs";

const root = fileURLToPath(new URL("../../", import.meta.url));
const py = root + "relay/.venv/bin/python";
const haveVenv = existsSync(py);
const V = haveVenv
    ? JSON.parse(execFileSync(py, [root + "phone/tests/render_vectors.py"], { encoding: "utf8", maxBuffer: 1 << 24 }))
    : null;

const R = load("render.js");
R.setEmoji(load("emoji.js"));

function names() {
    return {
        me: "U0ME",
        user: (u) => R.userName(V.users[u]) || null,
        channel: (c) => V.channels[c] || null,
    };
}
// Plain objects from the vm context compare unequal to this realm's; round-trip them.
const plainJson = (x) => JSON.parse(JSON.stringify(x));

test("mrkdwn: text, html, links and flags match render.py", { skip: !haveVenv }, () => {
    for (const v of V.mrkdwn) {
        const r = plainJson(R.mrkdwn(v.src, names()));
        assert.equal(r.text, v.text, "text of " + JSON.stringify(v.src));
        assert.equal(r.html, v.html, "html of " + JSON.stringify(v.src));
        assert.deepEqual(r.links, v.links, "links of " + JSON.stringify(v.src));
        assert.equal(r.mentionsMe, v.mentionsMe, "mentionsMe of " + JSON.stringify(v.src));
        assert.equal(r.broadcast, v.broadcast, "broadcast of " + JSON.stringify(v.src));
    }
});

test("plain without names, editable, snippet match render.py", { skip: !haveVenv }, () => {
    for (const v of V.plainNoNames) assert.equal(R.plain(v.src), v.text, JSON.stringify(v.src));
    for (const v of V.editable) assert.equal(R.editable(v.src, names()), v.text, JSON.stringify(v.src));
    for (const v of V.snippet) assert.equal(R.snippet(v.src, 20), v.out, JSON.stringify(v.src));
});

test("helpers: short links, group DM names, avatar colours, permalinks", { skip: !haveVenv }, () => {
    for (const v of V.shortUrl) assert.equal(R.shortUrl(v.src), v.out, v.src);
    for (const v of V.mpim) assert.equal(R.mpimName(v.src), v.out, v.src);
    for (const v of V.groupName)
        assert.equal(R.groupName(v.src, { ann: "Ann", bob: "Bobby B" }, v.me), v.out, v.src);
    for (const v of V.avatarColor) assert.equal(R.avatarColor(v.src), v.out, v.src);
    // The QML fallback disc (theme.js) must match the relay-drawn avatar's colour.
    const T = load("theme.js");
    for (const v of V.avatarColor) assert.equal(T.colorFor(v.src).toLowerCase(), v.out, v.src);
    for (const v of V.permalinks) assert.deepEqual(plainJson(R.findPermalinks(v.src)), v.out, v.src);
});

test("buildMessage: whole protocol message objects match render.py", { skip: !haveVenv }, () => {
    for (const v of V.messages) {
        const ctx = { channel: "C0GENERAL", guild: "T0TEAM", me: "U0ME", names: names(),
                      users: (u) => V.users[u] || null, words: ["relay"] };
        assert.deepEqual(plainJson(R.buildMessage(v.raw, ctx)), v.out, "message " + v.raw.ts);
    }
});

test("tsCmp orders Slack timestamps as strings, never floats", () => {
    assert.equal(R.tsCmp("1700000000.000100", "1700000000.000099"), 1);
    assert.equal(R.tsCmp("1700000000.0001", "1700000000.000100"), 0);
    assert.equal(R.tsCmp("", "1.0"), -1);
});

test("highlight words match whole words, including punctuation-ending ones", () => {
    const mk = (text, words) => R.buildMessage({ ts: "1700000000.000100", user: "U0AINO", text },
        { channel: "C0GEN", guild: "T0", me: "U0ME", names: names(), users: () => null, words });
    assert.equal(mk("i like c++ a lot", ["c++"]).highlight, true);   // \b would never match after '+'
    assert.equal(mk("deployment went fine", ["deploy"]).highlight, false);
    assert.equal(mk("the n8x is new", ["n8"]).highlight, false);
    assert.equal(mk("my *N8*", ["n8"]).highlight, true);
});
