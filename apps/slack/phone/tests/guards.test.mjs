// Source guard for the .pragma library js files: they share one scope, so a redefined
// top-level function or var silently replaces the earlier binding. The phone would only
// show it as a wrong behaviour somewhere unrelated.
//   node --test 'phone/tests/*.test.mjs'
import { test } from "node:test";
import assert from "node:assert/strict";
import { readdirSync, readFileSync } from "node:fs";

const jsDir = new URL("../qml/js/", import.meta.url);

test("no duplicate top-level names in the .pragma library js files", () => {
    for (const name of readdirSync(jsDir).filter((f) => f.endsWith(".js")).sort()) {
        const src = readFileSync(new URL(name, jsDir), "utf8");
        const names = [...src.matchAll(/^(?:function|var)\s+([A-Za-z_$][\w$]*)/gm)].map((m) => m[1]);
        const seen = new Set();
        const dupes = new Set();
        for (const n of names) {
            if (seen.has(n)) dupes.add(n);
            seen.add(n);
        }
        assert.deepEqual([...dupes], [], name + ": duplicate top-level name(s) " + [...dupes].join(", "));
    }
});
