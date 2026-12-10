// node --test 'phone/tests/*.test.mjs'   (js/util.js and js/emojis.js, against demo-relay JSON)
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { load } from "./load.mjs";

const U = load("util.js");
const E = load("emojis.js");
const general = JSON.parse(readFileSync(new URL("./fixtures/general.json", import.meta.url), "utf8"));

test("tsCmp orders Slack timestamps exactly, past float precision", () => {
    assert.equal(U.tsCmp("1700000000.000100", "1700000000.000099"), 1);
    assert.equal(U.tsCmp("1700000000.0001", "1700000000.000100"), 0);
    assert.equal(U.tsCmp("999999999.9", "1000000000.0"), -1);
    assert.equal(U.tsCmp("", "0"), 0);
});

test("toItem flattens every relay message into stable, non-null roles", () => {
    let first = null;
    for (const m of general.messages) {
        const it = U.toItem(m);
        for (const [k, v] of Object.entries(it)) {
            assert.notEqual(v, null, `${k} is null for ${m.id}`);
            assert.notEqual(v, undefined, `${k} is undefined for ${m.id}`);
            assert.notEqual(typeof v, "object", `${k} is nested for ${m.id}`);
        }
        if (!first) first = Object.keys(it).sort().join(",");
        assert.equal(Object.keys(it).sort().join(","), first, "every item has the same roles");
        assert.equal(typeof it.ts, "string");
    }
});

test("grouped: same author within five minutes groups; New line, threads and days break it", () => {
    const a = { authorId: "U1", app: false, isSystem: false, quoteText: "", threadReplies: 0, ts: "1796700000.000100", newLine: false };
    const b = { ...a, ts: "1796700120.000100" };
    assert.equal(U.grouped(a, b), true);
    assert.equal(U.grouped(a, { ...b, ts: "1796700400.000100" }), false, "over five minutes");
    assert.equal(U.grouped(a, { ...b, authorId: "U2" }), false, "other author");
    assert.equal(U.grouped(a, { ...b, newLine: true }), false, "the New divider starts a group");
    assert.equal(U.grouped({ ...a, threadReplies: 2 }, b), false, "a thread row ends a group");
    assert.equal(U.grouped(null, b), false);
});

test("the demo channel groups and splits days the way the chat shows them", () => {
    const items = general.messages.map((m) => U.toItem(m));
    let groups = 0;
    for (let i = 0; i < items.length; i++) if (!U.grouped(items[i - 1], items[i])) groups++;
    assert.ok(groups >= 1 && groups <= items.length);
    assert.notEqual(U.dayBreak(null, items[0]), "", "the first message gets a day label");
});

test("rank: prefix, then word start, then anywhere; recent breaks ties", () => {
    const people = [{ id: "U1", name: "Ville" }, { id: "U2", name: "Aino Virtanen" }, { id: "U3", name: "Kaisa" }, { id: "U4", name: "Vivi" }];
    assert.deepEqual(Array.from(U.rank(people, "vi"), (p) => p.id), ["U1", "U4", "U2"]);
    assert.deepEqual(Array.from(U.rank(people, "vi", ["U4"]), (p) => p.id), ["U4", "U1", "U2"]);
    assert.deepEqual(Array.from(U.rank(people, "ais"), (p) => p.id), ["U3"]);
    assert.equal(U.rank(people, "").length, 4);
});

test("snippet strips StyledText to one decoded line", () => {
    assert.equal(U.snippet("the <b>Belle</b><br>refresh &amp; more &lt;3"), "the Belle refresh & more <3");
    assert.equal(U.snippet("x".repeat(200), 10), "xxxxxxxxx…");
    assert.equal(U.snippet(""), "");
});

test("escapeHtml keeps typed text inert in StyledText", () => {
    assert.equal(U.escapeHtml("<script>&\n"), "&lt;script&gt;&amp;<br>");
});

test("sized swaps or adds the s= size of a relay image path", () => {
    assert.equal(U.sized("/avatar?s=32&id=U1&name=A", 72), "/avatar?s=72&id=U1&name=A");
    assert.equal(U.sized("/media?u=x", 40), "/media?u=x&s=40");
    assert.equal(U.sized("", 40), "");
});

test("emoji match: prefix first, most used and custom ahead, no duplicates", () => {
    const r = E.match("par", ["party_blob"], 6, ["partyparrot"]);
    assert.equal(r[0], "party_blob");
    assert.equal(r[1], "partyparrot");
    assert.equal(new Set(r).size, r.length);
    assert.ok(E.match("thumbs_never_an_emoji", [], 5).length === 0);
});

test("emoji categories: unique names, a known icon each", () => {
    for (const c of E.CATEGORIES) {
        assert.equal(new Set(c.names).size, c.names.length, c.key + " has duplicates");
        assert.ok(c.names.length >= 30, c.key + " is short");
        assert.ok(c.icon !== "", c.key + " needs an icon");
    }
    assert.equal(new Set(E.COMMON).size, E.COMMON.length, "COMMON has duplicates");
});

test("jumbo: emoji-only messages keep up to three image paths as one flat role", () => {
    const base = general.messages[0];
    assert.equal(U.toItem({ ...base, jumbo: ["/emoji?name=tada&s=40", "/emoji?name=fire&s=40"] }).jumbo,
                 "/emoji?name=tada&s=40\n/emoji?name=fire&s=40");
    assert.equal(U.toItem({ ...base, jumbo: ["a", "b", "c", "d"] }).jumbo.split("\n").length, 3);
    assert.equal(U.toItem({ ...base, jumbo: [] }).jumbo, "");
    assert.equal(U.toItem({ ...base, jumbo: undefined }).jumbo, "");
});

test("customEmoji: the workspace emoji a message names, space-padded for a whole-word lookup", () => {
    const base = general.messages[0];
    assert.equal(U.toItem({ ...base, emoji: ["partyparrot", "hackclub"] }).customEmoji, " partyparrot hackclub ");
    assert.equal(U.toItem({ ...base, emoji: [] }).customEmoji, "");
    assert.equal(U.toItem({ ...base, emoji: undefined }).customEmoji, "");
});

test("groupCount counts the people a group DM title names", () => {
    assert.equal(U.groupCount("Aino, Ville"), 2);
    assert.equal(U.groupCount("a, b, c +2"), 5);
    assert.equal(U.groupCount("solo"), 1);
    assert.equal(U.groupCount(""), 0);
});
