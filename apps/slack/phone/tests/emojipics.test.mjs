// node --test 'phone/tests/*.test.mjs'   The emoji pictures bundled in the app (js/emojipics.js).
import { test } from "node:test";
import assert from "node:assert/strict";
import { existsSync } from "node:fs";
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
