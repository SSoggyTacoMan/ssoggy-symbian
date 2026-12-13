// node --test 'phone/tests/*.test.mjs'   The emoji pictures bundled in the app (js/emojipics.js).
import { test } from "node:test";
import assert from "node:assert/strict";
import { existsSync, readdirSync, readFileSync } from "node:fs";
import { load } from "./load.mjs";

const P = load("emojipics.js");
const E = load("emojis.js");
const dir = new URL("../qml/emoji/", import.meta.url);

test("Slack aliases share one bundled picture", () => {
    assert.equal(P.code("+1"), "1f44d");
    assert.equal(P.code("thumbsup"), "1f44d");
    assert.equal(P.code("heart"), "2764");          // U+FE0F is never part of a file name
    assert.equal(P.code("no_such_emoji"), "");
    assert.equal(P.code("hasOwnProperty"), "");
});

test("every emoji the picker shows is bundled, and every file exists", () => {
    const names = [...E.COMMON];
    for (const c of E.CATEGORIES) names.push(...c.names);
    for (const n of names) {
        const code = P.code(n);
        assert.ok(code, "not bundled: " + n);
        assert.ok(existsSync(new URL(code + ".png", dir)), "missing file for " + n);
    }
});

test("the whole table, the files on disk, and the .qrc are the same set", () => {
    // No orphan png, no missing png, nothing unpackaged: renaming one side without the
    // others would blank emoji in the app.
    const listed = new Set(P.TABLE.split("|").map((e) => e.substring(e.lastIndexOf(":") + 1)));
    assert.ok(listed.size >= 400);
    const disk = new Set(readdirSync(dir).filter((f) => f.endsWith(".png")).map((f) => f.slice(0, -4)));
    const qrc = readFileSync(new URL("../symbslack.qrc", import.meta.url), "utf8");
    const packaged = new Set([...qrc.matchAll(/<file>qml\/emoji\/([0-9a-f-]+)\.png<\/file>/g)].map((m) => m[1]));
    assert.deepEqual(disk, listed);
    assert.deepEqual(packaged, listed);
});
